// 10-Dec: Material planning - one component (/materials?item=RM0001) and the small parts the page shares with it.
// From top to bottom: the component's numbers (stock on hand, reserved, usable, incoming, requirement, shortage,
// suggested order or quantity to make, order-by date with an Overdue mark), why there is NO recommendation when a
// required input is missing, the drilldown step by step (product demand -> finished stock -> planned production ->
// BOM quantity with revision, path and scrap -> stock, reserved and incoming supply -> net requirement -> suggested
// orders; the server's checks say whether each step adds up to the next), its months, its substitutes (shown, never
// used by the plan itself) and the finished products it is used in. Read-only, no AI call.
import { ChevronRight, CircleCheck, CircleX, ListOrdered, PackageSearch, Replace, Route, TriangleAlert } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { materialsApi } from '../materialsApi'
import type {
  MaterialDrilldown, MaterialIssue, MaterialItem, MaterialItemDetail, MaterialOrder, MaterialScenario, MaterialStatus,
} from '../materialsTypes'
import { Link } from '../router'
import { CAPTION, ErrorBox, NOTE, NUM, Section, WARN_BOX, money, num } from './costShared'
import { dayOf } from './maintenanceData'
import { STATUS_VARIANT, fullPath, materialsPath, perUnit, qty, rangeText, scenarioName } from './materialsData'

export const PATH_LINK = 'rounded-md font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring'
export const FRAME = 'overflow-x-auto rounded-lg border border-border'
const STEP = 'm-0 text-[13.5px] font-semibold text-heading'

export const leadTime = (days: number | null | undefined) => (Number.isFinite(days) ? `${num(days, 0)} day${days === 1 ? '' : 's'}` : '-')
const units = (n: number | null | undefined) => num(n, 1)

// ------------------------------------------------------------------------------------------------ shared small parts

/** The small mark on a generated item. */
export function SyntheticMark() {
  return (
    <Badge variant="outline" className="border-warning/50 text-warning" data-synthetic=""
      title="Generated for this pilot - a project assumption, not real engineering data">
      Synthetic
    </Badge>
  )
}

export function StatusBadge({ status }: { status: MaterialStatus }) {
  return <Badge variant={STATUS_VARIANT[status] ?? 'secondary'} data-status={status}>{status}</Badge>
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground">{children}</div>
}

/** An order-by date; "Overdue" when it is before the stock date. */
export function OrderBy({ date, overdue }: { date: string | null | undefined; overdue?: boolean }) {
  if (!date) return <>-</>
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5 whitespace-nowrap">
      {dayOf(date)}
      {overdue && <Badge variant="destructive" data-overdue="" title="The order-by date is before the stock date">Overdue</Badge>}
    </span>
  )
}

const SEVERITY: Record<string, { text: string; variant: 'destructive' | 'warning' | 'info' }> = {
  blocking: { text: 'Input missing', variant: 'destructive' },
  warning: { text: 'Check', variant: 'warning' },
  info: { text: 'Note', variant: 'info' },
}

const named = (codes: string[]) => (codes.length > 12 ? `${codes.slice(0, 12).join(', ')} and ${codes.length - 12} more` : codes.join(', '))

/** The missing or doubtful inputs, in the server's words, with the items / products each one is about. */
export function IssueList({ issues, label = 'Input checks' }: { issues: MaterialIssue[]; label?: string }) {
  return (
    <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label={label}>
      {issues.map((issue, i) => {
        const severity = issue.severity ?? 'blocking'
        const mark = SEVERITY[severity] ?? SEVERITY.blocking
        return (
          <li key={`${issue.code}-${i}`} data-issue={issue.code} data-severity={severity}
            className="flex items-start gap-2.5 rounded-lg border border-border bg-muted px-3 py-2 text-[13px] leading-relaxed text-foreground">
            <Badge variant={mark.variant} className="mt-0.5 flex-none">{mark.text}</Badge>
            <span className="min-w-0">
              {issue.text}
              {!!issue.items?.length && <span className="block text-[12px] text-muted-foreground" data-issue-items="">Items: {named(issue.items)}</span>}
              {!!issue.products?.length && <span className="block text-[12px] text-muted-foreground" data-issue-products="">Products: {named(issue.products)}</span>}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

/** The way down the bill of materials: FG... › SA-... › MC-... */
export function BomPath({ path }: { path: string[] }) {
  if (!path?.length) return <>-</>
  return (
    <ol className="m-0 flex list-none flex-wrap items-center gap-1 p-0" aria-label="BOM path">
      {path.map((code, i) => (
        <li key={`${i}-${code}`} className="flex items-center gap-1 whitespace-nowrap">
          {i > 0 && <ChevronRight aria-hidden="true" className="size-3 text-faint" />}
          <span className={cn('rounded-md border border-border bg-card px-1.5 py-px text-[11.5px] tabular-nums',
            i === path.length - 1 ? 'font-semibold text-heading' : 'text-foreground')}>{code}</span>
        </li>
      ))}
    </ol>
  )
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0" data-fact={label}>
      <dt className={CAPTION}>{label}</dt>
      <dd className="m-0 text-[14px] font-semibold text-heading tabular-nums">{children}</dd>
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the drilldown

function Orders({ orders, uom, blocked }: { orders: MaterialOrder[]; uom: string; blocked: boolean }) {
  if (!orders.length) {
    return <Empty>{blocked ? 'No order is suggested: a required input is missing.' : 'No order is suggested.'}</Empty>
  }
  return (
    <div className={FRAME}>
      <Table aria-label="Suggested orders" className="text-[12.5px]">
        <TableHeader>
          <TableRow>
            <TableHead>For month</TableHead>
            <TableHead className="text-right">Quantity</TableHead>
            <TableHead>Needed by</TableHead>
            <TableHead>Order by</TableHead>
            <TableHead className="text-right">Value</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {orders.map((o) => (
            <TableRow key={o.month} data-order={o.month}>
              <TableCell className="font-medium whitespace-nowrap text-heading">{o.month}</TableCell>
              <TableCell className={NUM}>{qty(o.qty, uom)}</TableCell>
              <TableCell className="whitespace-nowrap">{dayOf(o.need_by_date)}</TableCell>
              <TableCell><OrderBy date={o.order_by_date} overdue={o.overdue} /></TableCell>
              <TableCell className={NUM}>{money(o.value_inr)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

/** The recommendation step by step. Every number of a step is the input of the next one. */
function Drilldown({ item, drilldown }: { item: MaterialItem; drilldown: MaterialDrilldown }) {
  const uom = item.uom
  const made = item.action === 'Make'
  const blocked = !!item.blocked?.length
  const stock = drilldown.stock
  return (
    <Section id="drilldown" icon={ListOrdered} title="Step by step"
      note="From the product demand to the suggested order. The numbers of each step lead to the next one.">
      <div className="flex min-w-0 flex-col gap-3" data-step="demand">
        <h3 className={STEP}>1. Product demand, finished stock and planned production</h3>
        <p className={cn(NOTE, 'm-0')}>Planned production = demand - finished stock used (stock on hand and scheduled receipts).</p>
        {!drilldown.demand?.length ? <Empty>No finished product of the plan drives this component.</Empty> : drilldown.demand.map((p) => (
          <div key={p.product_code} className="flex min-w-0 flex-col gap-1.5" data-demand-product={p.product_code}>
            <p className="m-0 text-[12.5px] leading-relaxed text-foreground">
              <span className="font-semibold text-heading">{p.description || p.product_code}</span>
              {' '}· SAP code {p.product_code} · method: {p.method || '-'}{p.is_fallback ? ' (fallback rule)' : ''} · model version {p.model_version || '-'}
              {' '}· finished stock {p.finished_stock == null ? 'unknown' : units(p.finished_stock)} · scheduled receipts {units(p.finished_incoming)}
              {' '}· open customer orders {units(p.finished_reserved)} (already part of the forecast, not taken off again)
            </p>
            <div className={FRAME}>
              <Table aria-label={`Demand of ${p.product_code}`} className="text-[12.5px]">
                <TableHeader>
                  <TableRow>
                    <TableHead>Month</TableHead>
                    <TableHead className="text-right">Forecast</TableHead>
                    <TableHead className="text-right">80 % range</TableHead>
                    <TableHead className="text-right">Demand planned</TableHead>
                    <TableHead className="text-right">Scheduled receipts</TableHead>
                    <TableHead className="text-right">Finished stock used</TableHead>
                    <TableHead className="text-right">Planned production</TableHead>
                    <TableHead>BOM revision</TableHead>
                    <TableHead className="text-right">Forecast row</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {p.per_month.map((m) => (
                    <TableRow key={m.month}>
                      <TableCell className="font-medium whitespace-nowrap text-heading">{m.month}</TableCell>
                      <TableCell className={NUM}>{units(m.forecast_units)}</TableCell>
                      <TableCell className={NUM}>{rangeText(m.low_units, m.high_units)}</TableCell>
                      <TableCell className={NUM}>{units(m.demand)}</TableCell>
                      <TableCell className={NUM}>{units(m.scheduled_receipts)}</TableCell>
                      <TableCell className={NUM}>{units(m.stock_used)}</TableCell>
                      <TableCell className={cn(NUM, 'font-semibold text-heading')}>{units(m.planned_production)}</TableCell>
                      <TableCell>{m.bom_revision ?? '-'}</TableCell>
                      <TableCell className={NUM}>{m.forecast_id ?? '-'}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        ))}
      </div>

      <div className="flex min-w-0 flex-col gap-3" data-step="bom">
        <h3 className={STEP}>2. Bill of materials: quantity per product unit</h3>
        <p className={cn(NOTE, 'm-0')}>
          Each level needs quantity x (1 + scrap %). Requirement = planned production x quantity per product unit - what
          the stock of made items above already covers. The quantities are synthetic BOM assumptions.
        </p>
        {!drilldown.bom?.length ? <Empty>No BOM path leads to this component.</Empty> : drilldown.bom.map((b, i) => (
          <div key={`${b.product_code}-${i}`} className="flex min-w-0 flex-col gap-1.5" data-bom-path={b.product_code}>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-foreground">
              <BomPath path={fullPath(b.path, item.item_code)} />
              <span data-qty-per-unit="">
                Quantity per product unit: <span className="font-semibold text-heading tabular-nums">{perUnit(b.qty_per_unit, uom)}</span>
              </span>
              {b.qty_change && <Badge variant="warning" data-qty-change="">Changes with a later BOM revision: {b.qty_change}</Badge>}
            </div>
            {!!b.levels?.length && (
              <div className={FRAME}>
                <Table aria-label={`BOM levels from ${b.product_code}`} className="text-[12.5px]">
                  <TableHeader>
                    <TableRow>
                      <TableHead>Parent</TableHead>
                      <TableHead>Component</TableHead>
                      <TableHead>Revision</TableHead>
                      <TableHead className="text-right">Quantity</TableHead>
                      <TableHead className="text-right">Scrap</TableHead>
                      <TableHead className="text-right">With scrap</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {b.levels.map((l) => (
                      <TableRow key={`${l.parent}-${l.component}`}>
                        <TableCell>{l.parent}</TableCell>
                        <TableCell className="font-medium text-heading">{l.component}</TableCell>
                        <TableCell>{l.revision}</TableCell>
                        <TableCell className={NUM}>{num(l.qty_per, 4)}</TableCell>
                        <TableCell className={NUM}>{l.scrap_pct == null ? '-' : `${num(l.scrap_pct, 2)} %`}</TableCell>
                        <TableCell className={NUM}>{num(l.gross_qty_per, 4)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            <div className={FRAME}>
              <Table aria-label={`Requirement from ${b.product_code}`} className="text-[12.5px]">
                <TableHeader>
                  <TableRow>
                    <TableHead>Month</TableHead>
                    <TableHead className="text-right">Planned production</TableHead>
                    <TableHead className="text-right">Qty per unit</TableHead>
                    <TableHead className="text-right">Gross</TableHead>
                    <TableHead className="text-right">Covered by made-item stock</TableHead>
                    <TableHead className="text-right">Requirement</TableHead>
                    <TableHead>Revisions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {b.per_month.map((m) => (
                    <TableRow key={m.month}>
                      <TableCell className="font-medium whitespace-nowrap text-heading">{m.month}</TableCell>
                      <TableCell className={NUM}>{units(m.planned_production)}</TableCell>
                      <TableCell className={NUM}>{m.qty_per_unit == null ? '-' : num(m.qty_per_unit, 4)}</TableCell>
                      <TableCell className={NUM}>{qty(m.gross, uom)}</TableCell>
                      <TableCell className={NUM}>{qty(m.covered_by_made_stock, uom)}</TableCell>
                      <TableCell className={cn(NUM, 'font-semibold text-heading')}>{qty(m.requirement, uom)}</TableCell>
                      <TableCell>{m.revisions?.join(' › ') ?? '-'}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        ))}
      </div>

      {stock && (
        <div className="flex min-w-0 flex-col gap-3" data-step="stock">
          <h3 className={STEP}>3. Stock, reserved stock and incoming supply</h3>
          <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-3 @min-[640px]:grid-cols-3 @min-[980px]:grid-cols-5" aria-label="Stock and planning data">
            <Fact label="Stock on hand">{qty(stock.on_hand, uom)}</Fact>
            <Fact label="Reserved stock">{qty(stock.reserved, uom)}</Fact>
            <Fact label="Usable stock">{qty(stock.usable, uom)}</Fact>
            <Fact label="Incoming supply">{qty(stock.incoming, uom)}</Fact>
            <Fact label="Safety stock level">{qty(stock.safety_stock, uom)}</Fact>
            <Fact label="Minimum order">{qty(stock.min_order_qty, uom)}</Fact>
            <Fact label="Order multiple">{qty(stock.order_multiple, uom)}</Fact>
            <Fact label="Supplier lead time">{leadTime(stock.lead_time_days)}</Fact>
            <Fact label="Make time above">{leadTime(stock.offset_days)}</Fact>
            <Fact label="Stock date">{stock.as_of ? dayOf(stock.as_of) : '-'}</Fact>
          </dl>
          <p className={cn(NOTE, 'm-0')}>
            Usable stock = stock on hand - reserved. Make time above = the make time of the made items above this component;
            the need-by date is moved earlier by it.
          </p>
        </div>
      )}

      <div className="flex min-w-0 flex-col gap-3" data-step="netting">
        <h3 className={STEP}>4. Net requirement, month by month</h3>
        {made ? (
          <Empty>A made item is built lot for lot in the month it is needed: the quantity to make is what its own stock does not cover. Nothing is bought for it.</Empty>
        ) : blocked ? (
          <Empty>No net requirement is worked out: a required input is missing.</Empty>
        ) : (
          <>
            <p className={cn(NOTE, 'm-0')}>
              Net requirement = requirement + safety stock - stock at the start - incoming (never under zero). The suggested
              order is the net requirement rounded up to the lot size; what it rounds up stays for the later months.
            </p>
            <div className={FRAME}>
              <Table aria-label="Net requirement" className="text-[12.5px]">
                <TableHeader>
                  <TableRow>
                    <TableHead>Month</TableHead>
                    <TableHead className="text-right">Stock at start</TableHead>
                    <TableHead className="text-right">Incoming</TableHead>
                    <TableHead className="text-right">Requirement</TableHead>
                    <TableHead className="text-right">Safety stock</TableHead>
                    <TableHead className="text-right">Net requirement</TableHead>
                    <TableHead className="text-right">Suggested order</TableHead>
                    <TableHead className="text-right">Stock at end</TableHead>
                    <TableHead className="text-right">Short without an order</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(drilldown.netting ?? []).map((n) => (
                    <TableRow key={n.month} data-net-month={n.month}>
                      <TableCell className="font-medium whitespace-nowrap text-heading">{n.month}</TableCell>
                      <TableCell className={NUM}>{qty(n.stock_start, uom)}</TableCell>
                      <TableCell className={NUM}>{qty(n.incoming, uom)}</TableCell>
                      <TableCell className={NUM}>{qty(n.requirement, uom)}</TableCell>
                      <TableCell className={NUM}>{qty(n.safety_stock, uom)}</TableCell>
                      <TableCell className={NUM}>{qty(n.net_requirement, uom)}</TableCell>
                      <TableCell className={cn(NUM, n.planned_order > 0 && 'font-semibold text-heading')}>{n.planned_order > 0 ? qty(n.planned_order, uom) : '-'}</TableCell>
                      <TableCell className={NUM}>{qty(n.stock_end, uom)}</TableCell>
                      <TableCell className={cn(NUM, n.shortage_without_order > 0 && 'font-semibold text-destructive')}>
                        {n.shortage_without_order > 0 ? qty(n.shortage_without_order, uom) : '-'}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </>
        )}
      </div>

      {!made && (
        <div className="flex min-w-0 flex-col gap-3" data-step="orders">
          <h3 className={STEP}>5. Suggested orders and order-by dates</h3>
          <p className={cn(NOTE, 'm-0')}>
            One order per month that needs one. Needed by = the first day of the month, moved earlier by the make time
            above; order by = needed by - supplier lead time.
          </p>
          <Orders orders={drilldown.orders ?? []} uom={uom} blocked={blocked} />
        </div>
      )}

      {!!drilldown.checks?.length && (
        <ul className="m-0 flex list-none flex-col gap-1.5 rounded-lg border border-border bg-muted p-3" aria-label="The numbers add up">
          {drilldown.checks.map((c) => (
            <li key={c.text} className="flex items-start gap-2 text-[12.5px] leading-relaxed text-foreground"
              data-check={c.ok == null ? 'not-applicable' : c.ok ? 'ok' : 'failed'}>
              {c.ok === false ? <CircleX aria-hidden="true" className="mt-0.5 size-4 flex-none text-destructive" />
                : <CircleCheck aria-hidden="true" className={cn('mt-0.5 size-4 flex-none', c.ok ? 'text-success' : 'text-faint')} />}
              <span className="min-w-0">
                <span className="font-semibold text-heading">{c.ok == null ? 'Not applicable' : c.ok ? 'Adds up' : 'Does not add up'}:</span> {c.text}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}

// ------------------------------------------------------------------------------------------------ one component

export function ItemView({ code, scenario }: { code: string; scenario: MaterialScenario }) {
  const key = `${code}|${scenario}`
  const [reply, setReply] = useState<{ key: string; detail: MaterialItemDetail } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)

  useEffect(() => {
    let gone = false
    setError('')
    materialsApi.item(code, scenario)
      .then((detail) => { if (!gone) setReply({ key, detail }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The component could not be read - please try again.')) })
    return () => { gone = true }
  }, [key, code, scenario, tries])

  const detail = reply?.key === key ? reply.detail : null
  const item = detail?.item ?? null
  const usedIn = detail?.used_in ?? []
  const made = item?.action === 'Make'
  const blocked = item?.blocked ?? []
  const substitutes = item?.substitutes ?? []
  return (
    <>
      <nav aria-label="Material planning path" className="flex flex-wrap items-center gap-1 text-[13px]">
        <Link to={materialsPath({ scenario })} className={PATH_LINK}>Components</Link>
        <ChevronRight aria-hidden="true" className="size-3.5 text-faint" />
        <span aria-current="page" className="font-medium text-heading">{code}</span>
      </nav>
      {error ? <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>}>{error}</ErrorBox>
        : !detail ? (
          <>
            <span className="sr-only" role="status">Loading…</span>
            <div className="flex flex-col gap-4" aria-hidden="true">
              <Skeleton className="h-40 w-full rounded-xl" />
              <Skeleton className="h-56 w-full rounded-xl" />
            </div>
          </>
        ) : detail.error ? <ErrorBox>{detail.error}</ErrorBox>
        : !item ? <Empty>No component {code} in the plan.</Empty> : (
          <>
            <Card className="flex min-w-0 flex-col gap-4 px-5 py-4.5 max-[760px]:px-3.5">
              <section aria-label="Component" className="flex min-w-0 flex-col gap-4" data-item-detail={item.item_code}>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="m-0 text-[17px] leading-snug font-semibold text-heading">{item.description || item.item_code}</h2>
                  <StatusBadge status={item.status} />
                  {item.action && <Badge variant={made ? 'info' : 'secondary'} data-action={item.action}>{item.action}</Badge>}
                  {item.synthetic ? <SyntheticMark /> : <Badge variant="secondary" data-existing="">Existing stock item</Badge>}
                </div>
                <p className="m-0 -mt-2.5 text-[12.5px] text-muted-foreground">
                  {item.item_code} · {item.item_type} · unit {item.uom || '-'} · {scenarioName(scenario)}
                </p>
                {blocked.length > 0 && (
                  <div className={WARN_BOX} role="alert" data-item-blocked="">
                    <TriangleAlert aria-hidden="true" className="mt-px size-4 flex-none text-warning" />
                    <div className="min-w-0 flex-1">
                      <div className="font-semibold text-heading">No recommendation is shown for this item: a required input is missing.</div>
                      <ul className="m-0 mt-1 list-disc pl-5" aria-label="Missing inputs">
                        {blocked.map((b) => <li key={b.code} data-blocked={b.code}>{b.text}</li>)}
                      </ul>
                    </div>
                  </div>
                )}
                <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-3 @min-[640px]:grid-cols-3 @min-[980px]:grid-cols-6" aria-label="Component numbers">
                  <Fact label="On hand">{qty(item.on_hand, item.uom)}</Fact>
                  {item.reserved != null && <Fact label="Reserved">{qty(item.reserved, item.uom)}</Fact>}
                  {item.usable != null && <Fact label="Usable">{qty(item.usable, item.uom)}</Fact>}
                  <Fact label="Incoming">{qty(item.incoming, item.uom)}</Fact>
                  <Fact label="Safety stock">{qty(item.safety_stock, item.uom)}</Fact>
                  <Fact label="Requirement">{qty(item.requirement, item.uom)}</Fact>
                  {made ? <Fact label="To make">{qty(item.make_qty, item.uom)}</Fact> : (
                    <>
                      <Fact label="Shortage">
                        <span className={item.shortage_qty > 0 ? 'text-destructive' : undefined}>{item.shortage_qty > 0 ? qty(item.shortage_qty, item.uom) : 'None'}</span>
                      </Fact>
                      <Fact label="Suggested order">{item.suggested_order_qty > 0 ? qty(item.suggested_order_qty, item.uom) : 'None'}</Fact>
                      <Fact label="Order by"><OrderBy date={item.order_by_date} overdue={item.order_overdue} /></Fact>
                      <Fact label="Needed by">{item.need_by_date ? dayOf(item.need_by_date) : '-'}</Fact>
                      <Fact label="Lead time">{leadTime(item.lead_time_days)}</Fact>
                      <Fact label="Supplier">{item.supplier || '-'}</Fact>
                      {item.unit_cost_inr != null && <Fact label="Unit cost">{item.unit_cost_inr > 0 ? money(item.unit_cost_inr) : '-'}</Fact>}
                      <Fact label="Order value">{item.order_value_inr > 0 ? money(item.order_value_inr) : '-'}</Fact>
                    </>
                  )}
                </dl>
                {!made && (item.orders?.length ?? 0) > 1 && (
                  <p className={cn(NOTE, 'm-0')} data-item-orders-note="">
                    The suggested order is the sum of {item.orders?.length} orders, one per month; Order by and Needed by are those of the first one.
                  </p>
                )}
              </section>
            </Card>

            {detail.drilldown && <Drilldown item={item} drilldown={detail.drilldown} />}

            <Section id="months" icon={PackageSearch} title="Month by month"
              note="Each month of the plan without any new order: the requirement, the supply arriving, the stock left and what is short.">
              {!item.per_month?.length ? <Empty>No months for this component.</Empty> : (
                <div className={FRAME}>
                  <Table aria-label="Month by month" className="text-[12.5px]">
                    <TableHeader>
                      <TableRow>
                        <TableHead>Month</TableHead>
                        <TableHead className="text-right">Requirement</TableHead>
                        <TableHead className="text-right">Incoming</TableHead>
                        <TableHead className="text-right">Projected stock</TableHead>
                        <TableHead className="text-right">{made ? 'To make' : 'Shortage'}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {item.per_month.map((m) => (
                        <TableRow key={m.month} data-month={m.month}>
                          <TableCell className="font-medium whitespace-nowrap text-heading">{m.month}</TableCell>
                          <TableCell className={NUM}>{qty(m.requirement, item.uom)}</TableCell>
                          <TableCell className={NUM}>{m.incoming == null ? '-' : qty(m.incoming, item.uom)}</TableCell>
                          <TableCell className={cn(NUM, m.projected_stock < 0 && 'text-destructive')}>{qty(m.projected_stock, item.uom)}</TableCell>
                          {made ? <TableCell className={NUM}>{(m.make_qty ?? 0) > 0 ? qty(m.make_qty, item.uom) : '-'}</TableCell> : (
                            <TableCell className={cn(NUM, m.shortage > 0 && 'font-semibold text-destructive')}>
                              {m.shortage > 0 ? qty(m.shortage, item.uom) : '-'}
                            </TableCell>
                          )}
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </Section>

            {substitutes.length > 0 && (
              <Section id="substitutes" icon={Replace} title="Substitutes"
                note="Allowed alternatives and what each could spare after its own requirement and safety stock. The plan does not switch to a substitute by itself - that is a decision for a person.">
                <div className={FRAME}>
                  <Table aria-label="Substitutes" className="text-[12.5px]">
                    <TableHeader>
                      <TableRow>
                        <TableHead>Substitute</TableHead>
                        <TableHead className="text-right">On hand</TableHead>
                        <TableHead className="text-right">Ratio</TableHead>
                        <TableHead className="text-right">Could spare</TableHead>
                        <TableHead className="text-right">Could cover of the shortage</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {substitutes.map((s) => (
                        <TableRow key={s.item_code} data-substitute={s.item_code}>
                          <TableCell className="min-w-[200px]">
                            <Link to={materialsPath({ item: s.item_code, scenario })} className={PATH_LINK}>{s.item_code}</Link>
                            <span className="block text-foreground">{s.description}</span>
                          </TableCell>
                          <TableCell className={NUM}>{qty(s.on_hand, item.uom)}</TableCell>
                          <TableCell className={NUM}>{num(s.ratio ?? 1, 3)}</TableCell>
                          <TableCell className={NUM}>{s.spare_qty == null ? '-' : qty(s.spare_qty, item.uom)}</TableCell>
                          <TableCell className={NUM}>{s.can_cover_qty == null ? '-' : qty(s.can_cover_qty, item.uom)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </Section>
            )}

            <Section id="used-in" icon={Route} title="Used in"
              note="The finished products that drive this component's requirement. The quantity per unit and the path come from the synthetic bill of materials.">
              {!usedIn.length ? <Empty>No finished product in the pilot uses this component.</Empty> : (
                <div className={FRAME}>
                  <Table aria-label="Used in" className="text-[12.5px]">
                    <TableHeader>
                      <TableRow>
                        <TableHead>Finished product</TableHead>
                        <TableHead className="text-right">Qty per unit</TableHead>
                        <TableHead className="text-right">Demand planned</TableHead>
                        <TableHead className="text-right">Planned production</TableHead>
                        <TableHead className="text-right">Requirement</TableHead>
                        <TableHead>BOM path</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {usedIn.map((u, i) => (
                        <TableRow key={`${u.product_code}-${i}`} data-used-in={u.product_code}>
                          <TableCell className="min-w-[200px]">
                            <span className="block font-medium text-heading">{u.description || u.product_code}</span>
                            <span className="block text-[11.5px] text-muted-foreground">SAP code {u.product_code}</span>
                          </TableCell>
                          <TableCell className={NUM}>
                            {perUnit(u.qty_per_unit, item.uom)}
                            {u.qty_change && <span className="block text-[11.5px] font-normal text-warning" data-qty-change="">{u.qty_change}</span>}
                          </TableCell>
                          <TableCell className={NUM}>{num(u.forecast_units, 1)}</TableCell>
                          <TableCell className={NUM}>{u.planned_production == null ? '-' : num(u.planned_production, 1)}</TableCell>
                          <TableCell className={NUM}>{qty(u.requirement, item.uom)}</TableCell>
                          <TableCell><BomPath path={fullPath(u.path, item.item_code)} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </Section>
          </>
        )}
    </>
  )
}
