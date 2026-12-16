// 14-Dec: the six analytics tabs of the Production page, each read from its own GET /api/production/... with the
// page's filters (product, level, dates): Overview (tiles, levels, the reconciliation checks), Material variance
// (simulated: quantity and price parts per component and order; then the REAL-data check - MR issues against SI
// receipts per month, marked real and kept apart), Yield & scrap (per operation with its top defect reasons), Production
// time (planned against actual, slowest operations and runs, work centres, lead times, work in progress), Quality
// (first-pass acceptance per characteristic and operation, defect codes, open NCs) and Cost variance (per order and per
// finished unit, split into material, operations and scrap). The numbers are the server's; nothing is worked out here
// but the order of what is shown.
import {
  ArrowRight, Boxes, CircleCheck, CircleX, ClipboardCheck, Coins, Database, Gauge, Layers, ListChecks, Recycle, Scale,
  Timer, TriangleAlert, Wrench,
} from 'lucide-react'
import { useMemo } from 'react'
import { Badge } from '@/components/ui/badge'
import { productionApi, type ProductionQuery } from '../productionApi'
import type {
  ComponentVariance, DefectCode, DefectReason, OperationTime, OperationYield, OrderCost, OrderVariance,
  ProductionChoices, ProductionLevelRow, RealCheck, UnitCost,
} from '../productionTypes'
import { Link } from '../router'
import { NOTE, num } from './costShared'
import { maintenancePath } from './maintenanceData'
import { stampText } from './materialsData'
import { inr, levelName, minutes, orderPath, percent, signed, toneOf } from './productionData'
import {
  Bars, type Column, Nothing, Panel, RealMark, ReplyState, RowsTable, Signed, SimulatedMark, TILES, Tile, useReply,
} from './productionParts'

const count = (n: number | null | undefined) => num(n, 0)
const LINK = 'rounded-md font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring'
const keyOf = (f: ProductionQuery) => JSON.stringify([f.product, f.from, f.to, f.level])

/** An order number that opens the order's finished lot in Traceability (FL- + the number without PO-). */
// 15-Dec: an order number opens that order's BOM (the Orders tab; it links on to the order's finished lot)
function OrderLink({ order }: { order: string }) {
  return <Link to={orderPath(order)} className={LINK}>{order}</Link>
}

function ItemCell({ code, description }: { code: string; description?: string | null }) {
  return (
    <span className="block min-w-[150px]">
      <span className="block font-medium text-heading">{code}</span>
      {description && description !== code && <span className="block text-[11.5px] text-muted-foreground">{description}</span>}
    </span>
  )
}

const levelColumns: Column<ProductionLevelRow>[] = [
  { head: 'Level', cell: (r) => r.label },
  { head: 'Orders', num: true, cell: (r) => count(r.orders) },
  { head: 'Started', num: true, cell: (r) => count(r.started_qty) },
  { head: 'Good', num: true, cell: (r) => count(r.good_qty) },
  { head: 'Scrap', num: true, cell: (r) => count(r.scrap_qty) },
  { head: 'Rework', num: true, cell: (r) => count(r.rework_qty) },
  { head: 'Scrap %', num: true, cell: (r) => percent(r.scrap_pct) },
  { head: 'Yield %', num: true, cell: (r) => percent(r.yield_pct) },
  { head: 'First-pass yield %', num: true, cell: (r) => percent(r.first_pass_yield_pct) },
]

// ------------------------------------------------------------------------------------------------ Overview

export function OverviewTab({ filters, onChoices }: { filters: ProductionQuery; onChoices: (c: ProductionChoices) => void }) {
  const state = useReply(() => productionApi.overview(filters).then((r) => { if (r.choices) onChoices(r.choices); return r }),
    `overview${keyOf(filters)}`, "The production overview can't be read right now.")
  return (
    <ReplyState state={state} label="the overview">
      {(r) => {
        const t = r.tiles
        if (!t) return null
        return (
          <>
            {!t.orders ? <Nothing>No production orders match these filters.</Nothing> : (
              <ul className={TILES} aria-label="Production summary">
                <Tile label="Production orders" value={count(t.orders)}
                  sub={`${count(t.finished_orders)} finished-product orders, ${count(t.finished_units)} pumps received`} />
                <Tile label="Scrap" value={percent(t.scrap_pct)} sub={`${count(t.scrap_qty)} units scrapped, ${count(t.rework_qty)} reworked`} />
                <Tile label="Material variance" value={percent(t.material_variance_pct, true)} tone={toneOf(t.material_variance_pct)}
                  sub={`${inr(t.actual_material_inr)} actual against ${inr(t.planned_material_inr)} planned`} />
                <Tile label="Operation cost variance" value={percent(t.operation_variance_pct, true)} tone={toneOf(t.operation_variance_pct)}
                  sub={`${inr(t.actual_operation_inr)} actual against ${inr(t.planned_operation_inr)} planned`} />
                <Tile label="First-pass acceptance" value={percent(t.first_pass_acceptance_pct)}
                  sub={`${count(t.inspection_results)} inspection results`} />
                <Tile label="Non-conformances" value={count(t.ncs)} sub={`${count(t.open_ncs)} open`} />
                <Tile label="Material lots used" value={count(t.material_lots_used)}
                  sub={`Scrap material ${inr(t.scrap_material_inr)}`} />
                <Tile label="Work in progress" value={count(t.wip_orders)} sub={t.wip_orders ? 'orders not closed' : 'no open orders'} />
              </ul>
            )}
            <p className={NOTE} data-production-period="">
              Orders dated {stampText(t.first_order_date)} – {stampText(t.last_order_date)}
              {r.stock_date ? `; stock ledger data up to ${stampText(r.stock_date)}.` : '.'}
            </p>
            {!!r.levels?.length && (
              <Panel id="levels" icon={Layers} title="By level" note="Finished pumps, their pump-head subassemblies and the machined parts that feed them.">
                <RowsTable label="Production by level" columns={levelColumns} rows={r.levels} rowKey={(l) => l.level} />
              </Panel>
            )}
            {!!r.checks?.length && (
              <Panel id="checks" icon={ListChecks} title="Reconciliation checks"
                note="The records always add up: these are checked on every read, on all records (the filters do not apply).">
                <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Reconciliation checks">
                  {r.checks.map((c) => (
                    <li key={c.key} className="flex items-start gap-2 text-[13px] leading-snug" data-check={c.key} data-ok={c.ok ? 'yes' : 'no'}>
                      {c.ok
                        ? <CircleCheck aria-label="Holds" className="mt-px size-4 flex-none text-success" />
                        : <CircleX aria-label="Fails" className="mt-px size-4 flex-none text-destructive" />}
                      <span className="min-w-0">
                        <span className="font-semibold text-heading">{c.label}</span>
                        <span className="text-muted-foreground"> ({count(c.checked)} checked{c.problems ? `, ${count(c.problems)} problems` : ''})</span>
                        <span className="block text-foreground">{c.detail}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              </Panel>
            )}
            {!!r.machines?.length && (
              <p className="m-0 text-[13px] text-foreground" data-production-machines="">
                CNC turning ran on{' '}
                {r.machines.map((m, i) => (
                  <span key={m.machine_id}>
                    {i > 0 && (i === r.machines!.length - 1 ? ' and ' : ', ')}
                    <Link to={maintenancePath({ machine: m.machine_id })} className={LINK}>{m.machine_id}</Link> ({count(m.operations)} operations)
                  </span>
                ))}
                {' '}- the same simulated lathes as Machine Health.
              </p>
            )}
            {r.wip_note && <p className={NOTE} data-wip-note="">{r.wip_note}</p>}
          </>
        )
      }}
    </ReplyState>
  )
}

// ------------------------------------------------------------------------------------------------ Material variance

const componentColumns: Column<ComponentVariance>[] = [
  { head: 'Component', cell: (r) => <ItemCell code={r.component_code} description={r.component_description} /> },
  { head: 'Used in', cell: (r) => <span className="block min-w-[120px]">{r.item_code}<span className="block text-[11.5px] text-muted-foreground">{levelName(r.level)} · line {r.line_no}</span></span> },
  { head: 'Planned qty', num: true, cell: (r) => num(r.planned_qty, 2) },
  { head: 'Issued qty', num: true, cell: (r) => num(r.issued_qty, 2) },
  { head: 'Qty variance', num: true, cell: (r) => <><Signed value={r.variance_qty} places={2} /> <span className="text-muted-foreground">({percent(r.variance_pct, true)})</span></> },
  { head: 'Planned', num: true, cell: (r) => inr(r.planned_inr) },
  { head: 'Actual', num: true, cell: (r) => inr(r.actual_inr) },
  { head: 'Quantity part', num: true, cell: (r) => <Signed value={r.quantity_variance_inr} /> },
  { head: 'Price part', num: true, cell: (r) => <Signed value={r.price_variance_inr} /> },
]

const orderVarianceColumns: Column<OrderVariance>[] = [
  { head: 'Order', cell: (r) => <OrderLink order={r.order_no} /> },
  { head: 'Item', cell: (r) => <span>{r.item_code}<span className="block text-[11.5px] text-muted-foreground">{levelName(r.level)}</span></span> },
  { head: 'Date', cell: (r) => stampText(r.order_date) },
  { head: 'Good', num: true, cell: (r) => count(r.good_qty) },
  { head: 'Planned', num: true, cell: (r) => inr(r.planned_inr) },
  { head: 'Actual', num: true, cell: (r) => inr(r.actual_inr) },
  { head: 'Variance', num: true, cell: (r) => <><Signed value={r.variance_inr} /> <span className="text-muted-foreground">({percent(r.variance_pct, true)})</span></> },
  { head: 'Quantity part', num: true, cell: (r) => <Signed value={r.quantity_variance_inr} /> },
  { head: 'Price part', num: true, cell: (r) => <Signed value={r.price_variance_inr} /> },
]

function RealCheckPanel({ check }: { check: RealCheck }) {
  const months = check.months
  const series = useMemo(() => [
    { name: 'Issued (MR)', values: months.map((m) => m.issue_inr), colour: 2 },
    { name: 'Received (SI)', values: months.map((m) => m.receipt_inr), colour: 0 },
  ], [months])
  const categories = useMemo(() => months.map((m) => m.month), [months])
  return (
    <Panel id="real" icon={Database} title="Real data check: material issued against finished goods received"
      aside={<RealMark />} note={check.note}>
      {check.error ? <p className={NOTE}>{check.error}</p> : !months.length ? <Nothing>No real issues or receipts in these dates.</Nothing> : (
        <>
          {check.totals && (
            <p className="m-0 text-[13px] text-foreground" data-real-totals="">
              In these months {inr(check.totals.issue_inr)} of raw materials and consumables were issued (MR) and
              {' '}{inr(check.totals.receipt_inr)} of finished goods were received (SI): issues are {percent(check.totals.issue_to_receipt_pct)} of receipts.
            </p>
          )}
          <Bars title="Real issues and receipts per month" categories={categories} series={series} unit="inr" />
          <RowsTable label="Real issues and receipts per month" rows={[...months].reverse()} rowKey={(m) => m.month_start} limit={12}
            columns={[
              { head: 'Month', cell: (m) => m.month },
              { head: 'Raw materials issued', num: true, cell: (m) => inr(m.raw_material_issue_inr) },
              { head: 'Consumables issued', num: true, cell: (m) => inr(m.consumables_issue_inr) },
              { head: 'Issued in all', num: true, cell: (m) => inr(m.issue_inr) },
              { head: 'Received (SI)', num: true, cell: (m) => inr(m.receipt_inr) },
              { head: 'Issued / received', num: true, cell: (m) => percent(m.issue_to_receipt_pct) },
            ]} />
        </>
      )}
    </Panel>
  )
}

export function MaterialTab({ filters }: { filters: ProductionQuery }) {
  const state = useReply(() => productionApi.material(filters), `material${keyOf(filters)}`, "The material variance can't be read right now.")
  return (
    <ReplyState state={state} label="the material variance">
      {(r) => (
        <>
          {r.totals && (
            <Panel id="material" icon={Scale} title="Material variance" aside={<SimulatedMark />} note={r.definition}>
              {!r.totals.orders ? <Nothing>No production orders match these filters.</Nothing> : (
                <>
                  <ul className={TILES} aria-label="Material variance totals">
                    <Tile label="Planned material" value={inr(r.totals.planned_inr)} sub={`${count(r.totals.orders)} orders`} />
                    <Tile label="Actual material" value={inr(r.totals.actual_inr)} sub="issues at their lot prices" />
                    <Tile label="Variance" value={signed(r.totals.variance_inr)} tone={toneOf(r.totals.variance_inr)} sub={percent(r.totals.variance_pct, true)} />
                    <Tile label="Quantity part" value={signed(r.totals.quantity_variance_inr)} tone={toneOf(r.totals.quantity_variance_inr)}
                      sub="more or less issued than the BOM, at standard prices" />
                    <Tile label="Price part" value={signed(r.totals.price_variance_inr)} tone={toneOf(r.totals.price_variance_inr)}
                      sub="lot prices against standard prices" />
                  </ul>
                  <h3 className="m-0 text-[13.5px] font-semibold text-heading">By component</h3>
                  <RowsTable label="Material variance by component" columns={componentColumns} rows={r.components ?? []}
                    rowKey={(c) => `${c.product_code}|${c.item_code}|${c.line_no}|${c.component_code}`} />
                  <h3 className="m-0 text-[13.5px] font-semibold text-heading">Orders with the biggest variance</h3>
                  <RowsTable label="Material variance by order" columns={orderVarianceColumns} rows={r.orders ?? []} rowKey={(o) => o.order_no} limit={10} />
                </>
              )}
            </Panel>
          )}
          {r.real_check && <RealCheckPanel check={r.real_check} />}
        </>
      )}
    </ReplyState>
  )
}

// ------------------------------------------------------------------------------------------------ Yield & scrap

function Reasons({ reasons }: { reasons: DefectReason[] }) {
  if (!reasons.length) return <span className="text-muted-foreground">-</span>
  return (
    <ul className="m-0 flex min-w-[200px] list-none flex-col gap-0.5 p-0 text-[11.5px]">
      {reasons.map((d) => (
        <li key={`${d.defect_code}|${d.disposition}`}>
          <span className="font-semibold text-heading">{d.defect_code}</span> {d.description} - {count(d.qty)} {d.disposition.toLowerCase()}
        </li>
      ))}
    </ul>
  )
}

const opName = (r: { item_code: string; op_no: number; description: string }) => `${r.item_code} op ${r.op_no} ${r.description}`

const yieldColumns: Column<OperationYield>[] = [
  { head: 'Operation', cell: (r) => <span className="block min-w-[160px]"><span className="font-medium text-heading">{r.op_no} {r.description}</span><span className="block text-[11.5px] text-muted-foreground">{r.item_code} · {r.work_centre_code}</span></span> },
  { head: 'Input', num: true, cell: (r) => count(r.input_qty) },
  { head: 'Scrap', num: true, cell: (r) => count(r.scrap_qty) },
  { head: 'Rework', num: true, cell: (r) => count(r.rework_qty) },
  { head: 'Scrap %', num: true, cell: (r) => percent(r.scrap_pct) },
  { head: 'Planned scrap %', num: true, cell: (r) => percent(r.planned_scrap_pct) },
  { head: 'First-pass yield %', num: true, cell: (r) => percent(r.first_pass_yield_pct) },
  { head: 'Top reasons', cell: (r) => <Reasons reasons={r.top_reasons} /> },
]

export function YieldTab({ filters }: { filters: ProductionQuery }) {
  const state = useReply(() => productionApi.yields(filters), `yield${keyOf(filters)}`, "Yield and scrap can't be read right now.")
  return (
    <ReplyState state={state} label="yield and scrap">
      {(r) => {
        const ops = r.by_operation ?? []
        const worst = [...ops].filter((o) => (o.scrap_qty || o.rework_qty)).sort((a, b) =>
          ((b.scrap_pct ?? 0) + (b.rework_pct ?? 0)) - ((a.scrap_pct ?? 0) + (a.rework_pct ?? 0))).slice(0, 10)
        return (
          <>
            <Panel id="yield" icon={Recycle} title="Yield and scrap by operation" aside={<SimulatedMark />} note={r.definition}>
              {!ops.length ? <Nothing>No operations match these filters.</Nothing> : (
                <>
                  <Bars title="Scrap and rework per operation" horizontal unit="pct" categories={worst.map(opName)}
                    series={[
                      { name: 'Scrap %', values: worst.map((o) => o.scrap_pct), colour: 6 },
                      { name: 'Rework %', values: worst.map((o) => o.rework_pct), colour: 2 },
                    ]} />
                  <RowsTable label="Yield and scrap by operation" columns={yieldColumns} rows={ops} rowKey={(o) => `${o.routing_id}|${o.op_no}`} />
                </>
              )}
            </Panel>
            {!!r.by_item?.length && (
              <Panel id="items" icon={Boxes} title="By item">
                <RowsTable label="Yield and scrap by item" rows={r.by_item} rowKey={(i) => i.item_code}
                  columns={[{ head: 'Item', cell: (i) => <ItemCell code={i.item_code} description={i.item_description} /> },
                    ...levelColumns.slice(1)]} />
              </Panel>
            )}
            {!!r.reasons?.length && (
              <Panel id="reasons" icon={TriangleAlert} title="Scrap and rework reasons" note="Every scrapped or reworked unit is on a non-conformance with its defect code.">
                <RowsTable label="Scrap and rework reasons" rows={r.reasons} rowKey={(d) => `${d.defect_code}|${d.disposition}`}
                  columns={[
                    { head: 'Defect', cell: (d) => <span><span className="font-semibold text-heading">{d.defect_code}</span> {d.description}</span> },
                    { head: 'Disposition', cell: (d) => d.disposition },
                    { head: 'Units', num: true, cell: (d) => count(d.qty) },
                    { head: 'NCs', num: true, cell: (d) => count(d.ncs) },
                    { head: 'Orders', num: true, cell: (d) => count(d.orders) },
                  ]} />
              </Panel>
            )}
          </>
        )
      }}
    </ReplyState>
  )
}

// ------------------------------------------------------------------------------------------------ Production time

const timeColumns: Column<OperationTime>[] = [
  { head: 'Operation', cell: (r) => <span className="block min-w-[160px]"><span className="font-medium text-heading">{r.op_no} {r.description}</span><span className="block text-[11.5px] text-muted-foreground">{r.item_code} · {r.work_centre_code}</span></span> },
  { head: 'Runs', num: true, cell: (r) => count(r.operations) },
  { head: 'Planned', num: true, cell: (r) => minutes(r.planned_min) },
  { head: 'Actual', num: true, cell: (r) => minutes(r.actual_min) },
  { head: 'Downtime', num: true, cell: (r) => minutes(r.downtime_min) },
  { head: 'Variance', num: true, cell: (r) => <Signed value={r.variance_pct} places={1} suffix=" %" /> },
  { head: 'Efficiency', num: true, cell: (r) => percent(r.efficiency_pct) },
]

export function TimeTab({ filters }: { filters: ProductionQuery }) {
  const state = useReply(() => productionApi.times(filters), `time${keyOf(filters)}`, "Production time can't be read right now.")
  return (
    <ReplyState state={state} label="production time">
      {(r) => {
        const slow = r.slowest_operations ?? []
        return (
          <>
            <Panel id="time" icon={Timer} title="Planned against actual time" aside={<SimulatedMark />} note={r.definition}>
              {!r.by_operation?.length ? <Nothing>No operations match these filters.</Nothing> : (
                <>
                  <h3 className="m-0 text-[13.5px] font-semibold text-heading">Slowest operations against plan</h3>
                  <Bars title="Planned and actual minutes of the slowest operations" horizontal unit="min" categories={slow.map(opName)}
                    series={[
                      { name: 'Planned', values: slow.map((o) => o.planned_min), colour: 0 },
                      { name: 'Actual', values: slow.map((o) => o.actual_min), colour: 2 },
                    ]} />
                  <RowsTable label="Time by operation" columns={timeColumns} rows={r.by_operation} rowKey={(o) => `${o.routing_id}|${o.op_no}`} />
                </>
              )}
            </Panel>
            {!!r.slowest_runs?.length && (
              <Panel id="runs" icon={Gauge} title="Slowest single runs" note="The operation logs that took longest against their own plan.">
                <RowsTable label="Slowest runs" rows={r.slowest_runs} rowKey={(s) => s.log_id} limit={10}
                  columns={[
                    { head: 'Order', cell: (s) => <OrderLink order={s.order_no} /> },
                    { head: 'Operation', cell: (s) => `${s.op_no} ${s.description}` },
                    { head: 'Work centre', cell: (s) => (s.machine_id ? `${s.work_centre_code} (${s.machine_id})` : s.work_centre_code) },
                    { head: 'Ended', cell: (s) => stampText(s.run_end) },
                    { head: 'Planned', num: true, cell: (s) => minutes(s.planned_min) },
                    { head: 'Actual', num: true, cell: (s) => minutes(s.actual_min) },
                    { head: 'x plan', num: true, cell: (s) => num(s.ratio, 2) },
                    { head: 'Downtime', cell: (s) => (s.downtime_min ? `${minutes(s.downtime_min)}${s.downtime_reason ? ` - ${s.downtime_reason}` : ''}` : '-') },
                  ]} />
              </Panel>
            )}
            {!!r.work_centres?.length && (
              <Panel id="centres" icon={Wrench} title="Work centres">
                <RowsTable label="Work centres" rows={r.work_centres} rowKey={(w) => w.work_centre_code}
                  columns={[
                    { head: 'Work centre', cell: (w) => <span><span className="font-medium text-heading">{w.work_centre_code}</span><span className="block text-[11.5px] text-muted-foreground">{w.name}{w.machine_id ? ` · ${w.machine_id}` : ''}</span></span> },
                    { head: 'Runs', num: true, cell: (w) => count(w.operations) },
                    { head: 'Planned hours', num: true, cell: (w) => num(w.planned_hours, 1) },
                    { head: 'Actual hours', num: true, cell: (w) => num(w.actual_hours, 1) },
                    { head: 'Downtime hours', num: true, cell: (w) => num(w.downtime_hours, 1) },
                    { head: 'Efficiency', num: true, cell: (w) => percent(w.efficiency_pct) },
                    { head: 'Rate / hour', num: true, cell: (w) => inr(w.hourly_rate_inr) },
                  ]} />
              </Panel>
            )}
            {!!r.lead_times?.length && (
              <Panel id="lead" icon={ArrowRight} title="Order lead time" note="From the first operation's setup to the last operation's end.">
                <RowsTable label="Lead times" rows={r.lead_times} rowKey={(l) => l.level}
                  columns={[
                    { head: 'Level', cell: (l) => l.label },
                    { head: 'Orders', num: true, cell: (l) => count(l.orders) },
                    { head: 'Planned average', num: true, cell: (l) => `${num(l.planned_avg_hours, 1)} h` },
                    { head: 'Actual average', num: true, cell: (l) => `${num(l.actual_avg_hours, 1)} h` },
                    { head: 'Longest', num: true, cell: (l) => `${num(l.actual_max_hours, 1)} h` },
                  ]} />
              </Panel>
            )}
            <Panel id="wip" icon={Layers} title="Work in progress">
              {r.wip?.orders.length ? (
                <RowsTable label="Work in progress" rows={r.wip.orders} rowKey={(w) => w.order_no}
                  columns={[
                    { head: 'Order', cell: (w) => w.order_no },
                    { head: 'Item', cell: (w) => w.item_code },
                    { head: 'Status', cell: (w) => w.status },
                    { head: 'Released', cell: (w) => stampText(w.released_at) },
                    { head: 'Days open', num: true, cell: (w) => count(w.age_days) },
                  ]} />
              ) : <Nothing>{r.wip?.note || 'No work in progress.'}</Nothing>}
            </Panel>
          </>
        )
      }}
    </ReplyState>
  )
}

// ------------------------------------------------------------------------------------------------ Quality

const defectColumns: Column<DefectCode>[] = [
  { head: 'Defect', cell: (d) => <span className="block min-w-[180px]"><span className="font-semibold text-heading">{d.defect_code}</span> {d.description}{d.recurring && <Badge variant="warning" className="ml-1.5">Recurring</Badge>}</span> },
  { head: 'NCs', num: true, cell: (d) => count(d.ncs) },
  { head: 'Units', num: true, cell: (d) => count(d.qty) },
  { head: 'Disposition', cell: (d) => d.dispositions.join(', ') },
  { head: 'Items', cell: (d) => d.items.join(', ') },
  { head: 'Open', num: true, cell: (d) => count(d.open) },
  { head: 'Last found', cell: (d) => stampText(d.last_detected) },
]

export function QualityTab({ filters }: { filters: ProductionQuery }) {
  const state = useReply(() => productionApi.quality(filters), `quality${keyOf(filters)}`, "Quality can't be read right now.")
  return (
    <ReplyState state={state} label="quality">
      {(r) => {
        const t = r.totals
        return (
          <>
            {t && (
              <Panel id="quality" icon={ClipboardCheck} title="Inspection results" aside={<SimulatedMark />} note={r.definition}>
                {!t.results ? <Nothing>No inspection results match these filters.</Nothing> : (
                  <ul className={TILES} aria-label="Quality totals">
                    <Tile label="First-pass acceptance" value={percent(t.first_pass_pct)} sub={`${count(t.first_passed)} of ${count(t.first_tests)} first tests passed`} />
                    <Tile label="Failed tests" value={count(t.failed)} sub={`${count(t.results)} results in all (retests included)`} />
                    <Tile label="Non-conformances" value={count(t.ncs)} sub={`${count(t.open_ncs)} open`} />
                    <Tile label="Recurring defect codes" value={count(t.recurring_codes)} sub="on 2 or more NCs" />
                  </ul>
                )}
              </Panel>
            )}
            {!!r.by_characteristic?.length && (
              <Panel id="characteristics" icon={ListChecks} title="By characteristic">
                <RowsTable label="First-pass acceptance by characteristic" rows={r.by_characteristic} rowKey={(c) => c.plan_id}
                  columns={[
                    { head: 'Characteristic', cell: (c) => <span className="block min-w-[170px]"><span className="font-medium text-heading">{c.characteristic}</span><span className="block text-[11.5px] text-muted-foreground">{c.item_code} op {c.op_no} {c.op_description} · {c.sampling}</span></span> },
                    { head: 'Limits', cell: (c) => `${num(c.lower_limit, 4)} – ${num(c.upper_limit, 4)} ${c.unit}` },
                    { head: 'Measured', num: true, cell: (c) => count(c.measured) },
                    { head: 'Failed', num: true, cell: (c) => count(c.failed) },
                    { head: 'First pass', num: true, cell: (c) => percent(c.first_pass_pct) },
                    { head: 'Range seen', num: true, cell: (c) => `${num(c.min_value, 4)} – ${num(c.max_value, 4)}` },
                  ]} />
              </Panel>
            )}
            {!!r.by_operation?.length && (
              <Panel id="ops" icon={Wrench} title="By operation">
                <RowsTable label="First-pass acceptance by operation" rows={r.by_operation} rowKey={(o) => `${o.item_code}|${o.op_no}`}
                  columns={[
                    { head: 'Operation', cell: (o) => `${o.item_code} op ${o.op_no} ${o.op_description}` },
                    { head: 'Characteristics', num: true, cell: (o) => count(o.characteristics) },
                    { head: 'Measured', num: true, cell: (o) => count(o.measured) },
                    { head: 'Failed', num: true, cell: (o) => count(o.failed) },
                    { head: 'First pass', num: true, cell: (o) => percent(o.first_pass_pct) },
                  ]} />
              </Panel>
            )}
            {!!r.defects?.length && (
              <Panel id="defects" icon={TriangleAlert} title="Defect codes" note="A recurring defect code is one on 2 or more non-conformances.">
                <RowsTable label="Defect codes" columns={defectColumns} rows={r.defects} rowKey={(d) => d.defect_code} />
              </Panel>
            )}
            <Panel id="open" icon={CircleX} title="Open non-conformances">
              {r.open_ncs?.length ? (
                <RowsTable label="Open non-conformances" rows={r.open_ncs} rowKey={(n) => n.nc_no}
                  columns={[
                    { head: 'NC', cell: (n) => <span className="font-medium text-heading">{n.nc_no}</span> },
                    { head: 'Order', cell: (n) => <OrderLink order={n.order_no} /> },
                    { head: 'Defect', cell: (n) => `${n.defect_code} ${n.defect_description}` },
                    { head: 'Disposition', cell: (n) => n.disposition },
                    { head: 'Units', num: true, cell: (n) => count(n.qty_affected) },
                    { head: 'Found', cell: (n) => stampText(n.detected_at) },
                    { head: 'Days open', num: true, cell: (n) => count(n.days_open) },
                  ]} />
              ) : <Nothing>No open non-conformances.</Nothing>}
              {r.stock_date && !!r.open_ncs?.length && <p className={NOTE}>Days open are counted to the data date, {stampText(r.stock_date)}.</p>}
            </Panel>
          </>
        )
      }}
    </ReplyState>
  )
}

// ------------------------------------------------------------------------------------------------ Cost variance

const orderCostColumns: Column<OrderCost>[] = [
  { head: 'Order', cell: (o) => <OrderLink order={o.order_no} /> },
  { head: 'Item', cell: (o) => <span>{o.item_code}<span className="block text-[11.5px] text-muted-foreground">{levelName(o.level)} · {count(o.good_qty)} good</span></span> },
  { head: 'Planned', num: true, cell: (o) => inr(o.planned_total_inr) },
  { head: 'Actual', num: true, cell: (o) => inr(o.actual_total_inr) },
  { head: 'Variance', num: true, cell: (o) => <><Signed value={o.variance_inr} /> <span className="text-muted-foreground">({percent(o.variance_pct, true)})</span></> },
  { head: 'Material', num: true, cell: (o) => <Signed value={o.material_variance_inr} /> },
  { head: 'of which quantity', num: true, cell: (o) => <Signed value={o.quantity_variance_inr} /> },
  { head: 'of which price', num: true, cell: (o) => <Signed value={o.price_variance_inr} /> },
  { head: 'Operations', num: true, cell: (o) => <Signed value={o.operation_variance_inr} /> },
  { head: 'Scrap material', num: true, cell: (o) => inr(o.scrap_material_inr) },
  { head: 'Per unit', num: true, cell: (o) => `${inr(o.actual_per_unit_inr)} / ${inr(o.planned_per_unit_inr)}` },
]

const unitColumns: Column<UnitCost>[] = [
  { head: 'Product', cell: (u) => <ItemCell code={u.product_code} description={u.description} /> },
  { head: 'Orders', num: true, cell: (u) => count(u.orders) },
  { head: 'Units', num: true, cell: (u) => count(u.units) },
  { head: 'Material planned', num: true, cell: (u) => inr(u.planned_material_per_unit_inr) },
  { head: 'Material actual', num: true, cell: (u) => inr(u.actual_material_per_unit_inr) },
  { head: 'Operations planned', num: true, cell: (u) => inr(u.planned_operation_per_unit_inr) },
  { head: 'Operations actual', num: true, cell: (u) => inr(u.actual_operation_per_unit_inr) },
  { head: 'Scrap material', num: true, cell: (u) => inr(u.scrap_material_per_unit_inr) },
  { head: 'Planned / unit', num: true, cell: (u) => inr(u.planned_per_unit_inr) },
  { head: 'Actual / unit', num: true, cell: (u) => inr(u.actual_per_unit_inr) },
  { head: 'Variance', num: true, cell: (u) => <Signed value={u.variance_pct} places={1} suffix=" %" /> },
]

export function CostTab({ filters }: { filters: ProductionQuery }) {
  const state = useReply(() => productionApi.cost(filters), `cost${keyOf(filters)}`, "The cost variance can't be read right now.")
  return (
    <ReplyState state={state} label="the cost variance">
      {(r) => {
        const t = r.totals
        const units = r.per_unit ?? []
        return (
          <>
            {t && (
              <Panel id="cost" icon={Coins} title="Planned against actual cost" aside={<SimulatedMark />} note={r.definition}>
                {!t.orders ? <Nothing>No production orders match these filters.</Nothing> : (
                  <ul className={TILES} aria-label="Cost totals">
                    <Tile label="Planned cost" value={inr(t.planned_total_inr)} sub={`${count(t.orders)} orders`} />
                    <Tile label="Actual cost" value={inr(t.actual_total_inr)} />
                    <Tile label="Variance" value={signed(t.variance_inr)} tone={toneOf(t.variance_inr)} sub={percent(t.variance_pct, true)} />
                    <Tile label="Material" value={signed(t.material_variance_inr)} tone={toneOf(t.material_variance_inr)}
                      sub={`quantity ${signed(t.quantity_variance_inr)}, price ${signed(t.price_variance_inr)}`} />
                    <Tile label="Operations" value={signed(t.operation_variance_inr)} tone={toneOf(t.operation_variance_inr)}
                      sub={`${inr(t.actual_operation_inr)} against ${inr(t.planned_operation_inr)}`} />
                    <Tile label="Scrap material" value={inr(t.scrap_material_inr)} sub="already in the actual material" />
                  </ul>
                )}
              </Panel>
            )}
            {!!units.length && (
              <Panel id="unit" icon={Boxes} title="Cost per finished pump"
                note="The finished-product order's material (made parts at their material cost) and the operations of its whole order tree, per pump received. The level filter does not change it.">
                <Bars title="Cost per finished pump" unit="inr" categories={units.map((u) => u.product_code)}
                  series={[
                    { name: 'Planned material', values: units.map((u) => u.planned_material_per_unit_inr), colour: 0 },
                    { name: 'Actual material', values: units.map((u) => u.actual_material_per_unit_inr), colour: 5 },
                    { name: 'Planned operations', values: units.map((u) => u.planned_operation_per_unit_inr), colour: 3 },
                    { name: 'Actual operations', values: units.map((u) => u.actual_operation_per_unit_inr), colour: 2 },
                  ]} />
                <RowsTable label="Cost per finished pump" columns={unitColumns} rows={units} rowKey={(u) => u.product_code} />
              </Panel>
            )}
            {!!r.orders?.length && (
              <Panel id="orders" icon={Scale} title="Orders with the biggest cost variance">
                <RowsTable label="Cost variance by order" columns={orderCostColumns} rows={r.orders} rowKey={(o) => o.order_no} limit={15} />
              </Panel>
            )}
          </>
        )
      }}
    </ReplyState>
  )
}
