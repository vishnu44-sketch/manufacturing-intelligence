// 16-Dec: the Orders tab of the Order to sale page: the REAL pump order lines (GET /api/order-to-sale/orders, newest
// first, at most 500 - the totals cover every match) with the filters product, customer, from - to, status and a
// search in the address (?product= &customer= &from= &to= &status= &q=); a line opens that order end to end
// (?line=, OrderToSaleOrder.tsx). "Example order" opens the FG00849 example (?example=1).
import { Search, Sparkles } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { type OtsOrderQuery, orderToSaleApi } from '../orderToSaleApi'
import type { OtsOrderRow, OtsOrders } from '../orderToSaleTypes'
import { Link, useRouter } from '../router'
import { LABEL, NOTE, SELECT, num } from './costShared'
import { EXAMPLE_PATH, fyText, orderLinePath, otsPath, units } from './orderToSaleData'
import { GateBadge, OtsState } from './orderToSaleParts'
import { LINK } from './ProductionTrace'
import { inr, percent } from './productionData'
import { Nothing, RowsTable, TILES, Tile, useReply } from './productionParts'

const count = (n: number | null | undefined) => num(n, 0)

export interface OrderFilter {
  product: string
  customer: string
  from: string
  to: string
  status: string
  q: string
}

export const hasOrderFilter = (f: OrderFilter) => !!(f.product || f.customer || f.from || f.to || f.status || f.q)

/** The delivery of an order line: not invoiced, in transit, delivered on time / late. */
export function DeliveryBadge({ row }: { row: Pick<OtsOrderRow, 'delivery_status' | 'on_time' | 'days_late'> }) {
  if (row.delivery_status === 'Delivered') {
    if (row.on_time === true) return <Badge variant="success" data-delivery="on_time">On time</Badge>
    if (row.on_time === false) {
      return <Badge variant="warning" data-delivery="late">Late{row.days_late ? ` ${count(row.days_late)} d` : ''}</Badge>
    }
    return <Badge variant="outline" data-delivery="delivered">Delivered</Badge>
  }
  if (row.delivery_status === 'In transit') return <Badge variant="info" data-delivery="in_transit">In transit</Badge>
  return <Badge variant="outline" data-delivery="not_invoiced">{row.delivery_status || 'Not invoiced'}</Badge>
}

function Filters({ filter, choices }: { filter: OrderFilter; choices: OtsOrders['choices'] }) {
  const { navigate } = useRouter()
  const [customer, setCustomer] = useState(filter.customer)
  const [text, setText] = useState(filter.q)
  const go = (change: Partial<OrderFilter>) => navigate(otsPath({ tab: 'orders', ...filter, ...change }), { replace: true })
  const products = choices?.products ?? []
  const statuses = choices?.statuses ?? []
  const knownProduct = !filter.product || products.some((p) => p.product_code === filter.product)
  const knownStatus = !filter.status || statuses.some((s) => s.key === filter.status)

  function submit(event: FormEvent) {
    event.preventDefault()
    go({ customer: customer.trim(), q: text.trim() })
  }

  return (
    <form className="flex flex-wrap items-end gap-3" aria-label="Order filters" onSubmit={submit}>
      <label className={cn(LABEL, 'w-[250px] max-[520px]:w-full')}>
        Product
        <select className={SELECT} value={filter.product} onChange={(e) => go({ product: e.target.value })}>
          <option value="">All pumps</option>
          {!knownProduct && <option value={filter.product}>{filter.product}</option>}
          {products.map((p) => <option key={p.product_code} value={p.product_code}>{p.product_code} - {p.description}</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[200px]')}>
        Status
        <select className={SELECT} value={filter.status} onChange={(e) => go({ status: e.target.value })}>
          <option value="">All statuses</option>
          {!knownStatus && <option value={filter.status}>{filter.status}</option>}
          {statuses.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[150px]')}>
        From
        <Input type="date" className="h-9" value={filter.from} onChange={(e) => go({ from: e.target.value })} />
      </label>
      <label className={cn(LABEL, 'w-[150px]')}>
        To
        <Input type="date" className="h-9" value={filter.to} onChange={(e) => go({ to: e.target.value })} />
      </label>
      <label className={cn(LABEL, 'w-[140px]')}>
        Customer
        <Input className="h-9" value={customer} onChange={(e) => setCustomer(e.target.value)} placeholder="C0014 or 14" maxLength={40} />
      </label>
      <label className={cn(LABEL, 'w-[200px]')}>
        Search
        <Input className="h-9" value={text} onChange={(e) => setText(e.target.value)} placeholder="SO, invoice, pump, customer" maxLength={60} />
      </label>
      <Button type="submit" size="sm"><Search aria-hidden="true" />Search</Button>
      {hasOrderFilter(filter) && (
        <Button type="button" variant="ghost" size="sm"
          onClick={() => { setCustomer(''); setText(''); navigate(otsPath({ tab: 'orders' }), { replace: true }) }}>
          Clear filters
        </Button>
      )}
    </form>
  )
}

/** The "Example order" button: one delivered FG00849 order through the whole chain. */
export function ExampleButton() {
  const { navigate } = useRouter()
  return (
    <Button type="button" variant="outline" size="sm" onClick={() => navigate(EXAMPLE_PATH)}>
      <Sparkles aria-hidden="true" />Example order
    </Button>
  )
}

export function OrderList({ filter }: { filter: OrderFilter }) {
  const query: OtsOrderQuery = filter
  const key = `orders|${filter.product}|${filter.customer}|${filter.from}|${filter.to}|${filter.status}|${filter.q}`
  const state = useReply(() => orderToSaleApi.orders(query), key, "The orders can't be read right now.")
  return (
    <div className="flex min-w-0 flex-col gap-4" data-ots-orders="">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <Filters key={key} filter={filter} choices={state.last?.choices ?? null} />
        <ExampleButton />
      </div>
      <OtsState state={state} label="the orders">
        {(r) => (
          <>
            {r.totals && (
              <ul className={TILES} aria-label="Order totals">
                <Tile label="Order lines" value={count(r.total)} sub={r.truncated ? `first ${count(r.shown)} listed` : `${units(r.totals.ordered_qty)} units ordered`} />
                <Tile label="Units invoiced" value={units(r.totals.invoiced_qty)}
                  sub={`${count(r.totals.serial_units)} with a serial · ${count(r.totals.no_serial_units)} from older stock`} />
                <Tile label="Revenue (real)" value={inr(r.totals.revenue_inr)} sub="Real invoice lines, before GST and freight" />
                <Tile label="Margin (calibrated - assumption)" value={percent(r.totals.margin_pct)} sub={inr(r.totals.margin_inr)} />
                <Tile label="On time" value={percent(r.totals.on_time_pct)}
                  sub={`${count(r.totals.on_time_lines)} of ${count(r.totals.delivered_lines)} delivered lines`} />
              </ul>
            )}
            {r.rows.length ? (
              <RowsTable label="Customer order lines" rows={r.rows} rowKey={(o) => String(o.sales_order_line_id)} limit={25}
                rowProps={(o) => ({ 'data-order-line': String(o.sales_order_line_id) })}
                columns={[
                  {
                    head: 'Sales order', cell: (o) => (
                      <Link to={orderLinePath(o.sales_order_line_id)} className={LINK}
                        aria-label={`Open SO ${o.so_number} line ${o.sales_order_line_id}`}>
                        SO {o.so_number}<span className="block text-[11.5px] font-normal text-muted-foreground">FY {fyText(o.so_financial_year)} · line {o.sales_order_line_id}</span>
                      </Link>
                    ),
                  },
                  { head: 'Ordered', cell: (o) => o.order_date },
                  { head: 'Promised', cell: (o) => o.promised_date ?? '-' },
                  { head: 'Customer', cell: (o) => <span className="block min-w-[130px]">{o.customer_name}<span className="block text-[11.5px] text-muted-foreground">{o.customer_code}</span></span> },
                  { head: 'Pump', cell: (o) => <span className="block min-w-[150px]">{o.product_code}<span className="block text-[11.5px] text-muted-foreground">{o.description}</span></span> },
                  { head: 'SO status', cell: (o) => o.so_line_status },
                  { head: 'Gate', cell: (o) => <GateBadge ok={o.gate_status ? o.gate_status === 'Passed' : null} okText="Passed" failedText={o.gate_status ?? 'Blocked'} /> },
                  { head: 'Qty', num: true, cell: (o) => `${units(o.invoiced_qty)} / ${units(o.ordered_qty)}` },
                  { head: 'Delivery', cell: (o) => <DeliveryBadge row={o} /> },
                  { head: 'Revenue', num: true, cell: (o) => inr(o.revenue_inr) },
                  { head: 'Margin', num: true, cell: (o) => (o.margin_pct === null ? '-' : percent(o.margin_pct)) },
                ]} />
            ) : <Nothing>No order line matches these filters.</Nothing>}
            {r.truncated && (
              <p className={NOTE}>Only the first {count(r.shown)} of {count(r.total)} order lines are listed - use the filters to narrow them down.</p>
            )}
            {r.definition && <p className={NOTE}>{r.definition}</p>}
          </>
        )}
      </OtsState>
    </div>
  )
}
