// 16-Dec: the Maintenance work orders and Capacity plan tabs of the Order to sale page (both SIMULATED).
//   Maintenance (GET /api/order-to-sale/maintenance?machine=): one work order per machine fault - downtime, spare
//     parts and the production operations of the 7 days after; the machine filter is in the address (?machine=).
//   Capacity (GET /api/order-to-sale/capacity?month=&work_centre=): the planned load of each work centre against its
//     available hours, month by month; a utilisation bar per work centre for the month picked (?month=; without one,
//     the month with the highest load) with the over-capacity flag in words, and the rows as a table too.
import { CalendarRange, Gauge, TriangleAlert, Wrench } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { orderToSaleApi } from '../orderToSaleApi'
import type { OtsCapacity, OtsCapacityRow } from '../orderToSaleTypes'
import { useRouter } from '../router'
import { LABEL, NOTE, SELECT, num } from './costShared'
import { stampText } from './materialsData'
import { otsPath } from './orderToSaleData'
import { OtsState } from './orderToSaleParts'
import { inr, minutes, percent } from './productionData'
import { Nothing, Panel, RowsTable, SimulatedMark, TILES, Tile, useReply } from './productionParts'

const count = (n: number | null | undefined) => num(n, 0)

// ------------------------------------------------------------------------------------------------ maintenance

export function MaintenanceTab({ machine }: { machine: string }) {
  const { navigate } = useRouter()
  const state = useReply(() => orderToSaleApi.maintenance(machine), `maintenance|${machine}`, "The maintenance work orders can't be read right now.")
  const machines = state.last?.machines ?? []
  const known = !machine || machines.some((m) => m.machine_id === machine)
  return (
    <div className="flex min-w-0 flex-col gap-4" data-ots-maintenance="">
      <form className="flex flex-wrap items-end gap-3" aria-label="Maintenance filters" onSubmit={(e) => e.preventDefault()}>
        <label className={cn(LABEL, 'w-[260px] max-[520px]:w-full')}>
          Machine
          <select className={SELECT} value={machine}
            onChange={(e) => navigate(otsPath({ tab: 'maintenance', machine: e.target.value }), { replace: true })}>
            <option value="">All machines</option>
            {!known && <option value={machine}>{machine}</option>}
            {machines.map((m) => <option key={m.machine_id} value={m.machine_id}>{m.machine_id} - {m.machine_name}</option>)}
          </select>
        </label>
      </form>
      <OtsState state={state} label="the maintenance work orders">
        {(r) => (
          <>
            {r.totals && (
              <ul className={TILES} aria-label="Maintenance totals">
                <Tile label="Work orders" value={count(r.totals.work_orders)} sub={`${count(r.totals.machines)} machines`} />
                <Tile label="Downtime" value={minutes(r.totals.downtime_min)} />
                <Tile label="Spare parts" value={inr(r.totals.spare_parts_cost_inr)} sub="fictional parts and prices" />
                <Tile label="Production hit" value={count(r.totals.affected_operations)}
                  sub={`operations of ${count(r.totals.affected_orders)} production orders, within 7 days of a fault`} />
              </ul>
            )}
            <Panel id="work-orders" icon={Wrench} title="Maintenance work orders" aside={<SimulatedMark />} note={r.definition}>
              {r.work_orders.length ? (
                <RowsTable label="Maintenance work orders" rows={r.work_orders} rowKey={(w) => w.wo_no} limit={20}
                  rowProps={(w) => ({ 'data-work-order': w.wo_no })}
                  columns={[
                    { head: 'Work order', cell: (w) => w.wo_no },
                    { head: 'Machine', cell: (w) => <span className="block min-w-[140px]">{w.machine_id}<span className="block text-[11.5px] text-muted-foreground">{w.machine_name}</span></span> },
                    { head: 'Fault', cell: (w) => w.fault },
                    { head: 'Action', cell: (w) => <span>{w.action}{w.action_outcome && <span className="block text-[11.5px] text-muted-foreground">{w.action_outcome}</span>}</span> },
                    { head: 'Started', cell: (w) => stampText(w.started_at) },
                    { head: 'Downtime', num: true, cell: (w) => minutes(w.downtime_min) },
                    { head: 'Spares', num: true, cell: (w) => <span title={w.spare_parts.join('\n')}>{inr(w.spare_parts_cost_inr)}</span> },
                    { head: 'Ops hit', num: true, cell: (w) => count(w.affected_operations) },
                    { head: 'Production', cell: (w) => (w.in_production_routes ? <Badge variant="warning">On a production route</Badge> : <Badge variant="outline">Not on a route</Badge>) },
                  ]} />
              ) : <Nothing>No maintenance work order{machine ? ` for ${machine}` : ''}.</Nothing>}
            </Panel>
            {r.by_machine.length > 1 && (
              <RowsTable label="Maintenance by machine" rows={r.by_machine} rowKey={(m) => m.machine_id}
                columns={[
                  { head: 'Machine', cell: (m) => `${m.machine_id} ${m.machine_name}` },
                  { head: 'Work centre', cell: (m) => m.work_centre_code ?? '-' },
                  { head: 'Work orders', num: true, cell: (m) => count(m.work_orders) },
                  { head: 'Downtime', num: true, cell: (m) => minutes(m.downtime_min) },
                  { head: 'Spares', num: true, cell: (m) => inr(m.spare_parts_cost_inr) },
                  { head: 'Ops hit', num: true, cell: (m) => count(m.affected_operations) },
                ]} />
            )}
          </>
        )}
      </OtsState>
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ capacity

/** One work centre's planned load against its available hours: a bar up to 100 %, the rest marked as over. */
function UtilisationBar({ row }: { row: OtsCapacityRow }) {
  const used = row.utilisation_pct ?? 0
  const width = Math.max(0, Math.min(100, used))
  const text = `${row.work_centre_code}: ${percent(row.utilisation_pct)} planned (${num(row.planned_load_hours, 1)} h of ${num(row.available_hours, 1)} h)`
    + `${row.actual_utilisation_pct != null ? `, ${percent(row.actual_utilisation_pct)} actual` : ''}${row.over_capacity ? ' - over capacity' : ''}`
  return (
    <li className="grid grid-cols-[110px_minmax(0,1fr)_auto] items-center gap-3 max-[520px]:grid-cols-[80px_minmax(0,1fr)]"
      data-work-centre={row.work_centre_code} data-over={row.over_capacity ? 'yes' : 'no'} title={text}>
      <span className="truncate text-[12.5px] font-medium text-heading">{row.work_centre_code}</span>
      <span role="meter" aria-label={text} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(width)}
        className="relative h-3 w-full overflow-hidden rounded-full bg-muted">
        <span className={cn('absolute inset-y-0 left-0 rounded-full', row.over_capacity ? 'bg-warning' : 'bg-primary')}
          style={{ width: `${Math.max(width, used > 0 ? 1 : 0)}%` }} />
      </span>
      <span className="flex items-center gap-2 text-[12px] tabular-nums text-foreground max-[520px]:col-span-2">
        {percent(row.utilisation_pct)}
        <span className="text-muted-foreground">{num(row.planned_load_hours, 1)} h / {num(row.available_hours, 0)} h</span>
        {row.over_capacity && (
          <Badge variant="warning"><TriangleAlert aria-hidden="true" />Over capacity</Badge>
        )}
      </span>
    </li>
  )
}

/** The month the bars show: the one picked, else the month of the highest load. */
export function barMonth(r: OtsCapacity, month: string): string {
  if (month) return month
  return r.totals?.highest?.month ?? r.months[r.months.length - 1] ?? ''
}

export function CapacityTab({ month, workCentre }: { month: string; workCentre: string }) {
  const { navigate } = useRouter()
  const state = useReply(() => orderToSaleApi.capacity(month, workCentre), `capacity|${month}|${workCentre}`,
    "The capacity plan can't be read right now.")
  const months = state.last?.months ?? []
  const centres = state.last?.work_centres ?? []
  const go = (change: { month?: string; work_centre?: string }) =>
    navigate(otsPath({ tab: 'capacity', month, work_centre: workCentre, ...change }), { replace: true })
  return (
    <div className="flex min-w-0 flex-col gap-4" data-ots-capacity="">
      <form className="flex flex-wrap items-end gap-3" aria-label="Capacity filters" onSubmit={(e) => e.preventDefault()}>
        <label className={cn(LABEL, 'w-[170px]')}>
          Month
          <select className={SELECT} value={month} onChange={(e) => go({ month: e.target.value })}>
            <option value="">All months</option>
            {month && !months.includes(month) && <option value={month}>{month}</option>}
            {months.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </label>
        <label className={cn(LABEL, 'w-[200px]')}>
          Work centre
          <select className={SELECT} value={workCentre} onChange={(e) => go({ work_centre: e.target.value })}>
            <option value="">All work centres</option>
            {workCentre && !centres.some((c) => c.work_centre_code === workCentre) && <option value={workCentre}>{workCentre}</option>}
            {centres.map((c) => <option key={c.work_centre_code} value={c.work_centre_code}>{c.work_centre_code}</option>)}
          </select>
        </label>
      </form>
      <OtsState state={state} label="the capacity plan">
        {(r) => {
          const shown = barMonth(r, month)
          const bars = r.rows.filter((row) => row.month === shown)
          const high = r.totals?.highest
          return (
            <>
              {r.totals && (
                <ul className={TILES} aria-label="Capacity totals">
                  <Tile label="Work-centre months" value={count(r.totals.rows)} />
                  <Tile label="Over capacity" value={count(r.totals.over_capacity)} tone={r.totals.over_capacity ? 'over' : undefined}
                    sub="planned load above the available hours" />
                  <Tile label="Highest load" value={high ? percent(high.utilisation_pct) : '-'}
                    sub={high ? `${high.work_centre_code} in ${high.month} · actual ${percent(high.actual_utilisation_pct)}` : undefined} />
                </ul>
              )}
              <Panel id="capacity-bars" icon={Gauge} title={shown ? `Utilisation by work centre, ${shown}` : 'Utilisation by work centre'}
                aside={<SimulatedMark />}
                note={month ? r.definition : `No month picked: showing ${shown || '-'}, the month with the highest load. ${r.definition ?? ''}`}>
                {bars.length ? (
                  <ul className="m-0 flex list-none flex-col gap-2.5 p-0" aria-label={`Utilisation in ${shown}`}>
                    {bars.map((row) => <UtilisationBar key={row.work_centre_code} row={row} />)}
                  </ul>
                ) : <Nothing>No planned load in this month.</Nothing>}
                <p className={NOTE}>The bar stops at 100 %; a work centre over capacity is amber and says so.</p>
              </Panel>
              {r.by_month.length > 0 && (
                <Panel id="capacity-months" icon={CalendarRange} title="Month by month">
                  <RowsTable label="Capacity by month" rows={r.by_month} rowKey={(m) => m.month} limit={12}
                    rowProps={(m) => ({ 'data-month': m.month })}
                    columns={[
                      { head: 'Month', cell: (m) => m.month },
                      { head: 'Operations', num: true, cell: (m) => count(m.operations) },
                      { head: 'Planned load', num: true, cell: (m) => `${num(m.planned_load_hours, 1)} h` },
                      { head: 'Available', num: true, cell: (m) => `${num(m.available_hours, 0)} h` },
                      { head: 'Highest', num: true, cell: (m) => `${percent(m.max_utilisation_pct)} ${m.max_work_centre ?? ''}` },
                      { head: 'Over capacity', cell: (m) => (m.over_capacity_centres.length ? <Badge variant="warning">{m.over_capacity_centres.join(', ')}</Badge> : 'None') },
                    ]} />
                </Panel>
              )}
              <RowsTable label="Capacity plan rows" rows={r.rows} rowKey={(row) => `${row.work_centre_code}|${row.month}`} limit={12}
                columns={[
                  { head: 'Work centre', cell: (row) => row.work_centre_code },
                  { head: 'Month', cell: (row) => row.month },
                  { head: 'Days', num: true, cell: (row) => count(row.working_days) },
                  { head: 'Available', num: true, cell: (row) => `${num(row.available_hours, 1)} h` },
                  { head: 'Planned', num: true, cell: (row) => `${num(row.planned_load_hours, 2)} h` },
                  { head: 'Actual', num: true, cell: (row) => (row.actual_load_hours == null ? '-' : `${num(row.actual_load_hours, 2)} h`) },
                  { head: 'Utilisation', num: true, cell: (row) => percent(row.utilisation_pct) },
                  { head: 'Load', cell: (row) => (row.over_capacity ? <Badge variant="warning">Over capacity</Badge> : <Badge variant="success">Fits</Badge>) },
                ]} />
            </>
          )
        }}
      </OtsState>
    </div>
  )
}
