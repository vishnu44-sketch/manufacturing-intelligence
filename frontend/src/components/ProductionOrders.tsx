// 15-Dec: the Orders tab of the Production page (/production?tab=orders[&order=PO-TP-0001]). Pick a finished-product
// order (searched by part of its lot number or product code - GET /api/production/lots?kind=finished) or type an order
// number in full (also a pump head / machined part order, e.g. PO-TP-0001-RT), then GET /api/production/order:
//   the order (quantities, dates, route, its finished lot, the real receipt it is anchored on, its parent order);
//   the BOM revision it was released with (its lines were copied then: "frozen") and the item's other revisions, each
//     marked "Not used by this order" with the reason (later, proposed ...);
//   the requirement lines: required against issued, the variance, the issues by reason, the lots, substitutes and
//     deviations; issues on no requirement line; the deviations and non-conformances; the child orders; the pumps.
// The records are simulated (the banner above the tab says so); a finished-product order's quantity and date are real.
import { ClipboardList, FileWarning, GitBranch, Layers, Search } from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { productionApi } from '../productionApi'
import type { OrderBomOther, OrderBrief, OrderRequirement, ProductionLots, ProductionOrderBom } from '../productionTypes'
import { Link, useRouter } from '../router'
import { CAPTION, ErrorBox, NOTE, num } from './costShared'
import { stampText } from './materialsData'
import { ORDER_PATTERN, inr, orderPath, percent, productionPath } from './productionData'
import { Nothing, Panel, RealMark, ReplyState, RowsTable, Signed, SimulatedMark, TILES, Tile, useReply } from './productionParts'
import { Fact, LINK, LotLink, NcList, OrderLink } from './ProductionTrace'

const count = (n: number | null | undefined) => num(n, 0)
const qty = (n: number | null | undefined, uom?: string | null) => `${num(n, 3)}${uom ? ` ${uom}` : ''}`

// ------------------------------------------------------------------------------------------------ picking an order

function OrderPicker({ current }: { current: string }) {
  const { navigate } = useRouter()
  const [text, setText] = useState('')
  const [search, setSearch] = useState('')
  const [reply, setReply] = useState<ProductionLots | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let gone = false
    setError('')
    productionApi.lots('finished', search)
      .then((r) => { if (!gone) setReply(r) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The orders can't be read right now.")) })
    return () => { gone = true }
  }, [search])

  function submit(event: FormEvent) {
    event.preventDefault()
    const typed = text.trim().toUpperCase()
    if (ORDER_PATTERN.test(typed)) navigate(orderPath(typed))
    else setSearch(typed)
  }

  const lots = reply?.finished_lots ?? []
  return (
    <Card className="flex min-w-0 flex-col gap-3 px-5 py-4 max-[760px]:px-3.5" data-order-picker="">
      <h2 className="m-0 text-[15px] font-semibold text-heading">Open a production order</h2>
      <form className="flex flex-wrap items-center gap-2" onSubmit={submit} role="search" aria-label="Find an order">
        <Input aria-label="Order number or product code" className="max-w-[320px]" value={text} onChange={(e) => setText(e.target.value)}
          placeholder="PO-TP-0001 or FG00849" maxLength={40} />
        <Button type="submit" size="sm"><Search aria-hidden="true" />Find</Button>
        {search && <Button type="button" variant="ghost" size="sm" onClick={() => { setSearch(''); setText('') }}>Show all</Button>}
      </form>
      <p className={NOTE}>A full order number opens that order (also a pump head or machined part order, e.g. PO-TP-0001-RT); anything else searches the finished-product orders.</p>
      {error ? <ErrorBox>{error}</ErrorBox> : reply && !reply.ready ? (
        <p className={NOTE}>{reply.not_ready?.text || 'The production records are not generated yet.'}</p>
      ) : reply && (
        !lots.length ? <Nothing>No finished-product order matches {search ? `"${search}"` : 'yet'}.</Nothing> : (
          <ul className="m-0 grid max-h-[260px] list-none grid-cols-[repeat(auto-fill,minmax(230px,1fr))] gap-2 overflow-auto p-0"
            aria-label="Finished-product orders">
            {lots.map((l) => (
              <li key={l.order_no}>
                <Link to={orderPath(l.order_no)} aria-current={l.order_no === current ? 'true' : undefined}
                  className={cn('flex flex-col rounded-lg border border-border bg-card px-3 py-2 text-[12.5px] no-underline hover:border-primary/50',
                    l.order_no === current && 'border-primary bg-primary-soft')}>
                  <span className="font-semibold text-heading">{l.order_no}</span>
                  <span className="text-muted-foreground">{l.item_code} · {count(l.qty)} pumps · {stampText(l.received_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )
      )}
      {reply?.truncated && <p className={NOTE}>Only the first orders are listed - search to narrow them down.</p>}
    </Card>
  )
}

// ------------------------------------------------------------------------------------------------ one order

function OrderHeaderCard({ r }: { r: ProductionOrderBom }) {
  const o = r.order!
  return (
    <Card className="flex min-w-0 flex-col gap-3 px-5 py-4 max-[760px]:px-3.5" data-order-header={o.order_no}>
      <div className="flex flex-wrap items-center gap-2">
        <ClipboardList aria-hidden="true" className="size-5 text-primary" />
        <h2 className="m-0 text-[16px] font-semibold text-heading">{o.order_no}</h2>
        <span className="text-[13px] text-muted-foreground">{o.level_label} · {o.item_code} {o.description}</span>
        <Badge variant="outline">{o.status}</Badge>
        <SimulatedMark />
      </div>
      <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2 @min-[760px]:grid-cols-4">
        <Fact label="Quantities">{count(o.planned_qty)} planned, {count(o.started_qty)} started, {count(o.good_qty)} good</Fact>
        <Fact label="Scrapped / reworked">{count(o.scrap_qty)} / {count(o.rework_qty)}</Fact>
        <Fact label="Order date">{stampText(o.order_date)} (released {stampText(o.released_at)})</Fact>
        <Fact label="Made">{stampText(o.actual_start)} – {stampText(o.actual_finish)}</Fact>
        <Fact label="Route">{o.routing_id || '-'}</Fact>
        <Fact label="Finished lot">{o.finished_lot_no ? <LotLink lot={o.finished_lot_no} /> : 'not received'}{o.received_at ? ` on ${stampText(o.received_at)}` : ''}</Fact>
        <Fact label="Material issued">{inr(o.actual_material_inr)}</Fact>
        <Fact label="Part of">{o.parent_order_no ? <OrderLink order={o.parent_order_no} /> : 'top order'}</Fact>
      </dl>
      {o.source_document_no && (
        <p className="m-0 flex flex-wrap items-center gap-2 text-[12.5px] text-foreground" data-real-anchor="">
          <RealMark /> Quantity and date from the real finished-goods receipt {o.source_document_no} row {o.source_doc_row}; everything inside the order is simulated.
        </p>
      )}
    </Card>
  )
}

function OtherRevision({ b }: { b: OrderBomOther }) {
  return (
    <li className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-dashed border-border px-3 py-2 text-[12.5px]" data-other-revision={b.bom_id}>
      <span className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-heading">{b.bom_id}</span>
        <span className="text-muted-foreground">revision {b.revision ?? '-'} · {b.approval_status || b.status || '-'} · effective {stampText(b.effective_from)}{b.effective_to ? ` – ${stampText(b.effective_to)}` : ''}</span>
        <Badge variant="outline">Not used by this order</Badge>
      </span>
      <span className="text-muted-foreground">{b.note}{b.change_note ? ` Change: ${b.change_note}.` : ''}</span>
    </li>
  )
}

function BomPanel({ r }: { r: ProductionOrderBom }) {
  const bom = r.bom!
  return (
    <Panel id="order-bom" icon={Layers} title="BOM revision used"
      note="The order's lines were copied from this revision when the order was released (frozen); a later or proposed revision never changes them.">
      <div className="flex flex-col gap-1 rounded-lg border border-primary/40 bg-primary-soft px-3 py-2 text-[12.5px]" data-bom-used={bom.bom_id}>
        <span className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-heading">{bom.bom_id}</span>
          <span className="text-foreground">revision {bom.revision ?? '-'} · {bom.status || '-'} · effective {stampText(bom.effective_from)}{bom.effective_to ? ` – ${stampText(bom.effective_to)}` : ''}</span>
          <Badge variant="success">Used by this order</Badge>
          {!bom.approved_for_production && <Badge variant="warning">Not approved for production</Badge>}
        </span>
        <span className="text-muted-foreground">Lines frozen on {stampText(bom.frozen_at)}{bom.change_note ? ` · ${bom.change_note}` : ''}</span>
      </div>
      {r.other_revisions?.length ? (
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label="Other BOM revisions">
          {r.other_revisions.map((b) => <OtherRevision key={b.bom_id} b={b} />)}
        </ul>
      ) : <p className={NOTE}>The item has no other BOM revision.</p>}
    </Panel>
  )
}

const reasonsText = (line: OrderRequirement) =>
  Object.entries(line.issued_by_reason).map(([reason, n]) => `${reason} ${num(n, 3)}`).join(', ') || '-'

function RequirementsPanel({ r }: { r: ProductionOrderBom }) {
  const t = r.totals
  return (
    <Panel id="order-lines" icon={ClipboardList} title="Planned against issued" aside={<SimulatedMark />} note={r.definition}>
      {t && (
        <ul className={TILES} aria-label="Requirement totals">
          <Tile label="Requirement lines" value={count(t.lines)} sub={`${count(t.issued_lines)} with issues`} />
          <Tile label="Over plan" value={count(t.over_lines)} tone={t.over_lines ? 'over' : undefined} sub="lines issued more than required" />
          <Tile label="Under plan" value={count(t.under_lines)} sub="lines issued less than required" />
          <Tile label="Issued cost" value={inr(t.issued_cost_inr)} sub={`${count(t.substitute_lines)} lines with a substitute`} />
        </ul>
      )}
      {r.requirements?.length ? (
        <RowsTable label="Requirement lines" rows={r.requirements} rowKey={(l) => String(l.line_no)} limit={15}
          rowProps={(l) => ({ 'data-line': String(l.line_no) })}
          columns={[
            { head: 'Line', num: true, cell: (l) => l.line_no },
            { head: 'Component', cell: (l) => <span className="block min-w-[150px]"><span className="font-medium text-heading">{l.component_item_code}</span><span className="block text-[11.5px] text-muted-foreground">{l.description}{l.role ? ` · ${l.role}` : ''}</span></span> },
            { head: 'Required', num: true, cell: (l) => qty(l.required_qty, l.uom) },
            { head: 'Issued', num: true, cell: (l) => qty(l.issued_qty, l.uom) },
            { head: 'Variance', num: true, cell: (l) => <><Signed value={l.variance_qty} places={3} /> <span className="text-muted-foreground">({percent(l.variance_pct, true)})</span></> },
            { head: 'Issued by reason', cell: (l) => reasonsText(l) },
            { head: 'Lots', cell: (l) => (l.lots.length ? <span className="flex flex-col">{l.lots.map((lot) => <LotLink key={lot} lot={lot} />)}</span> : '-') },
            { head: 'Substitute', cell: (l) => (l.substitute_item_code ? `${l.substitute_item_code} (ratio ${num(l.substitute_ratio, 2)}): ${num(l.substitute_issued_qty, 3)} issued` : '-') },
            { head: 'Deviations', cell: (l) => l.deviation_nos.join(', ') || '-' },
            { head: 'Cost', num: true, cell: (l) => inr(l.issued_cost_inr) },
          ]} />
      ) : <Nothing>This order has no frozen requirement lines.</Nothing>}
      {!!r.unplanned_issues?.length && (
        <div className="flex flex-col gap-1.5">
          <h3 className={CAPTION}>Issued on no requirement line</h3>
          <RowsTable label="Unplanned issues" rows={r.unplanned_issues} rowKey={(i) => i.issue_id}
            columns={[
              { head: 'Issue', cell: (i) => i.issue_id },
              { head: 'BOM line', num: true, cell: (i) => i.bom_line_no },
              { head: 'Item', cell: (i) => i.item_code },
              { head: 'Lot', cell: (i) => <LotLink lot={i.lot_no} /> },
              { head: 'Qty', num: true, cell: (i) => num(i.qty, 3) },
              { head: 'Reason', cell: (i) => i.reason },
            ]} />
        </div>
      )}
    </Panel>
  )
}

function OrderList({ label, orders }: { label: string; orders: OrderBrief[] }) {
  return (
    <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-[12.5px]" aria-label={label}>
      {orders.map((c) => (
        <li key={c.order_no} className="flex flex-wrap items-center gap-x-2 gap-y-1" data-child-order={c.order_no}>
          <OrderLink order={c.order_no} />
          <span className="text-muted-foreground">{c.level_label} · {c.item_code} {c.description}</span>
          <span>{count(c.good_qty)} good of {count(c.planned_qty)} planned</span>
          {c.finished_lot_no && <>· lot <LotLink lot={c.finished_lot_no} /></>}
        </li>
      ))}
    </ul>
  )
}

function OrderView({ order }: { order: string }) {
  const state = useReply(() => productionApi.order(order), `order|${order}`, "This order can't be read right now.")
  return (
    <ReplyState state={state} label={`order ${order}`}>
      {(r) => {
        if (!r.order) return null
        const s = r.serials
        return (
          <>
            <OrderHeaderCard r={r} />
            {s && (
              <Panel id="order-serials" icon={GitBranch} title="Pumps of this order"
                aside={<Link to={productionPath({ tab: 'serials', order: r.order.order_no })} className={cn(LINK, 'text-[13px]')}>See the pumps</Link>}>
                <ul className={TILES} aria-label="Pumps of this order">
                  <Tile label="Serial numbers" value={count(s.total)} />
                  <Tile label="Released" value={count(s.released)} />
                  <Tile label="Held" value={count(s.held)} tone={s.held ? 'over' : undefined} />
                  <Tile label="Scrapped" value={count(s.scrapped)} />
                </ul>
              </Panel>
            )}
            {r.bom && <BomPanel r={r} />}
            <RequirementsPanel r={r} />
            {(!!r.deviations?.length || !!r.ncs?.length) && (
              <Panel id="order-deviations" icon={FileWarning} title="Deviations and non-conformances">
                {!!r.deviations?.length && (
                  <RowsTable label="Deviations" rows={r.deviations} rowKey={(d) => d.deviation_no}
                    columns={[
                      { head: 'Deviation', cell: (d) => d.deviation_no },
                      { head: 'Kind', cell: (d) => d.kind },
                      { head: 'Lot', cell: (d) => (d.lot_no ? <LotLink lot={d.lot_no} /> : '-') },
                      { head: 'NC', cell: (d) => d.nc_no || '-' },
                      { head: 'Reason', cell: (d) => d.reason || '-' },
                      { head: 'Status', cell: (d) => <Badge variant={d.status === 'Approved' ? 'success' : 'warning'}>{d.status}</Badge> },
                      { head: 'Approved', cell: (d) => (d.approved_by ? `${d.approved_by}, ${stampText(d.approved_at)}` : '-') },
                    ]} />
                )}
                {!!r.ncs?.length && <NcList ncs={r.ncs} />}
              </Panel>
            )}
            {(!!r.children?.length || r.parent) && (
              <Panel id="order-family" icon={GitBranch} title="Related orders" note="The order this one fed, and the orders that fed it.">
                {r.parent && <OrderList label="Parent order" orders={[r.parent]} />}
                {!!r.children?.length && <OrderList label="Child orders" orders={r.children} />}
              </Panel>
            )}
          </>
        )
      }}
    </ReplyState>
  )
}

export function OrdersTab({ order }: { order: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-4" data-production-orders="">
      <OrderPicker current={order} />
      {order ? <OrderView key={order} order={order} /> : (
        <p className={NOTE}>Pick an order to see the BOM revision it was built to and each line planned against issued.</p>
      )}
    </div>
  )
}
