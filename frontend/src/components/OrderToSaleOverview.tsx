// 16-Dec: the Overview tab of the Order to sale page (GET /api/order-to-sale): the KPI tiles (revenue REAL, the cost
// SIMULATED then CALIBRATED - an assumption), the 14 handoffs of the chain as a vertical flow (from role -> to role,
// trigger, records in and out, the gate and its live check: ok / failed / not checked, what the real data lacks), the
// 12 roles, the calibration factor spread, the real-data checks and the notes, assumptions and definitions.
import { ArrowDown, ArrowRight, BadgeCheck, Database, GitCommitVertical, Scale, Users } from 'lucide-react'
import type { ReactNode } from 'react'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { orderToSaleApi } from '../orderToSaleApi'
import type { OtsCalibration, OtsChainStep, OtsKpis, OtsNote, OtsOverview, OtsRealData, OtsRole } from '../orderToSaleTypes'
import { CAPTION, NOTE, num } from './costShared'
import { gateState, stepsText, units } from './orderToSaleData'
import { BasisMark, CalibratedMark, Chips, GateBadge, OtsState } from './orderToSaleParts'
import { inr, minutes, percent } from './productionData'
import { Panel, RealMark, RowsTable, SimulatedMark, TILES, Tile, useReply } from './productionParts'

const count = (n: number | null | undefined) => num(n, 0)

// ------------------------------------------------------------------------------------------------ KPIs

function Kpis({ k }: { k: OtsKpis }) {
  const high = k.capacity.highest
  return (
    <ul className={TILES} aria-label="Order to sale figures">
      <Tile label="Orders" value={count(k.orders.so_lines)}
        sub={`pump order lines · ${count(k.orders.sales_orders)} sales orders · ${count(k.orders.customers)} customers · ${count(k.orders.pumps)} pumps`} />
      <Tile label="Units invoiced" value={units(k.invoicing.units)}
        sub={`${count(k.invoicing.serial_units)} with a serial · ${units(k.invoicing.no_serial_units)} from older stock (no serial)`} />
      <Tile label="On time" value={percent(k.delivery.on_time_pct)}
        sub={`${count(k.delivery.on_time)} of ${count(k.delivery.on_time + k.delivery.late)} delivered shipments (simulated delivery vs real promised date) · ${count(k.delivery.in_transit)} in transit`} />
      <Tile label="Revenue (real)" value={inr(k.money.revenue_inr)}
        sub={<>Real invoice lines, before GST and freight · credit notes {inr(k.money.credit_notes_inr)}</>} />
      <Tile label="Calibrated cost" value={inr(k.money.calibrated_cost_inr)}
        sub={`Simulated ${inr(k.money.simulated_cost_inr)} scaled to 70 % of the real price · covers ${percent(k.money.cost_coverage_pct)} of revenue`} />
      <Tile label="Margin (calibrated - assumption)" value={`${inr(k.money.margin_inr)} · ${percent(k.money.margin_pct)}`}
        sub={`About 30 % by construction, not a business number · uncalibrated ${percent(k.money.simulated_margin_pct)}`} />
      <Tile label="Returns" value={units(k.returns.units)}
        sub={`units credited · ${count(k.returns.credit_note_lines)} credit note lines · ${count(k.returns.quality_claims)} quality claims`} />
      <Tile label="Maintenance downtime" value={minutes(k.maintenance.downtime_min)}
        sub={`${count(k.maintenance.work_orders)} work orders · spares ${inr(k.maintenance.spare_parts_cost_inr)} · ${count(k.maintenance.affected_operations)} operations affected`} />
      <Tile label="Capacity: highest load" value={high ? percent(high.utilisation_pct) : '-'} tone={k.capacity.over_capacity ? 'over' : undefined}
        sub={high
          ? `${high.work_centre_code} in ${high.month} · ${count(k.capacity.over_capacity)} of ${count(k.capacity.work_centre_months)} work-centre months over capacity`
          : 'No capacity plan'} />
    </ul>
  )
}

// ------------------------------------------------------------------------------------------------ the chain

function Counts({ counts }: { counts: Partial<Record<string, number | null>> }) {
  const entries = Object.entries(counts).filter(([, v]) => v !== undefined)
  if (!entries.length) return null
  return (
    <dl className="m-0 flex flex-wrap gap-x-4 gap-y-1 text-[12px]">
      {entries.map(([name, value]) => (
        <div key={name} className="flex gap-1">
          <dt className="text-muted-foreground">{name.replace(/_/g, ' ')}</dt>
          <dd className="m-0 font-medium tabular-nums text-heading">{value == null ? 'not checked' : num(value, 2)}</dd>
        </div>
      ))}
    </dl>
  )
}

function ChainStep({ step, last }: { step: OtsChainStep; last: boolean }) {
  const state = gateState(step.live?.ok)
  const loop = step.step_no === 14
  return (
    <li className="relative flex gap-3 pb-4 last:pb-0" data-step={step.step_no} data-gate={state}>
      {/* the line down to the next step */}
      {!last && <span aria-hidden="true" className="absolute top-9 bottom-0 left-[17px] w-px bg-border" />}
      <span aria-hidden="true"
        className={cn('z-[1] flex size-9 flex-none items-center justify-center rounded-full border text-[13px] font-semibold',
          state === 'ok' ? 'border-success/40 bg-success-soft text-success'
            : state === 'failed' ? 'border-destructive/40 bg-danger-soft text-destructive' : 'border-border bg-card text-muted-foreground')}>
        {step.step_no}
      </span>
      <article aria-labelledby={`ots-step-${step.step_no}`}
        className="flex min-w-0 flex-1 flex-col gap-2 rounded-xl border border-border bg-card px-4 py-3 max-[760px]:px-3">
        <div className="flex flex-wrap items-center gap-2">
          <h3 id={`ots-step-${step.step_no}`} className="m-0 text-[14px] leading-snug font-semibold text-heading">
            <span className="sr-only">Step {step.step_no}: </span>{step.step_name}
          </h3>
          {loop && <Badge variant="info">Support loop</Badge>}
          <span className="ml-auto flex flex-wrap items-center gap-2">
            <BasisMark basis={step.data_basis} />
            <GateBadge ok={step.live?.ok} />
          </span>
        </div>
        <p className="m-0 flex flex-wrap items-center gap-1.5 text-[12.5px] text-foreground" data-roles="">
          <span className="font-medium">{step.from_role}</span>
          <ArrowRight aria-label="hands over to" className="size-3.5 text-muted-foreground" />
          <span className="font-medium">{step.to_role}</span>
          {step.next_role && <span className="text-muted-foreground">(then {step.next_role})</span>}
        </p>
        <p className="m-0 text-[12.5px] leading-relaxed text-foreground"><span className={CAPTION}>Trigger </span>{step.trigger_event}</p>
        <div className="grid grid-cols-1 gap-2 @min-[760px]:grid-cols-2">
          <div className="flex min-w-0 flex-col gap-1"><span className={CAPTION}>Records in</span><Chips items={step.input_records} label="Records in" /></div>
          <div className="flex min-w-0 flex-col gap-1"><span className={CAPTION}>Records out</span><Chips items={step.output_records} label="Records out" /></div>
        </div>
        <p className="m-0 text-[12.5px] leading-relaxed text-foreground"><span className={CAPTION}>Gate </span>{step.gate}</p>
        {step.live && (
          <div className={cn('flex flex-col gap-1 rounded-lg border px-3 py-2',
            state === 'failed' ? 'border-destructive/25 bg-danger-soft' : 'border-border bg-muted/40')} data-live="">
            <span className="text-[12.5px] font-medium text-heading">Live check - {step.live.label}</span>
            <span className="text-[12.5px] leading-relaxed text-foreground">{step.live.detail}</span>
            <Counts counts={step.live.counts ?? {}} />
          </div>
        )}
        <p className="m-0 text-[12px] leading-relaxed text-muted-foreground" data-gap="">
          <span className="font-semibold text-foreground">Real-data gap: </span>{step.real_data_gap || '-'}
        </p>
        <details className="text-[12px] text-muted-foreground">
          <summary className="cursor-pointer select-none font-medium text-foreground">How the gate is checked</summary>
          <p className="m-0 mt-1 leading-relaxed">{step.gate_check}</p>
        </details>
      </article>
    </li>
  )
}

function Chain({ chain }: { chain: OtsChainStep[] }) {
  const states = chain.map((s) => gateState(s.live?.ok))
  const failed = states.filter((s) => s === 'failed').length
  const unchecked = states.filter((s) => s === 'not_checked').length
  return (
    <Panel id="chain" icon={GitCommitVertical} title="The handoff chain: customer order to sale"
      note={`${chain.length} steps. Each role hands over to the next only when the gate holds. The live check runs the gate on the records now: `
        + `${chain.length - failed - unchecked} ok, ${failed} failed, ${unchecked} not checked.`}>
      <ol className="m-0 flex list-none flex-col p-0" aria-label="Handoff chain">
        {chain.map((step, i) => <ChainStep key={step.step_no} step={step} last={i === chain.length - 1} />)}
      </ol>
    </Panel>
  )
}

// ------------------------------------------------------------------------------------------------ roles

function Roles({ roles }: { roles: OtsRole[] }) {
  return (
    <Panel id="roles" icon={Users} title={`The ${roles.length} roles`}
      note="Labels on the records - the project has no departments. Each role owns its records and takes over at its steps.">
      <ul className="m-0 grid list-none grid-cols-1 gap-2 p-0 @min-[760px]:grid-cols-2 @min-[1100px]:grid-cols-3" aria-label="Roles">
        {roles.map((r) => (
          <li key={r.role_code} className="flex min-w-0 flex-col gap-1 rounded-lg border border-border px-3 py-2" data-role={r.role_code}>
            <span className="text-[13px] font-semibold text-heading">{r.role_name}</span>
            <span className="text-[12px] leading-relaxed text-foreground">{r.owns}</span>
            <span className={NOTE}>Takes over at {stepsText(r.takes_over_at)} · hands over at {stepsText(r.hands_over_at)}</span>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

// ------------------------------------------------------------------------------------------------ calibration

function Calibration({ c }: { c: OtsCalibration }) {
  const factor = (f: number | null | undefined) => (Number.isFinite(f) ? num(f, 3) : '-')
  return (
    <Panel id="calibration" icon={Scale} title="How the cost is calibrated" aside={<CalibratedMark />}
      note={c.note}>
      <ul className={TILES} aria-label="Calibration factor spread">
        <Tile label="Target cost share" value={percent(c.target_share * 100)} sub="of the real average price (assumption OTS-13)" />
        <Tile label="Lowest factor" value={factor(c.min?.factor)} sub={c.min?.product_code ?? '-'} />
        <Tile label="Median factor" value={factor(c.median)} sub={`${count(c.with_factor)} of ${count(c.pumps)} pumps have a factor`} />
        <Tile label="Highest factor" value={factor(c.max?.factor)} sub={c.max?.product_code ?? '-'} />
      </ul>
      <p className={NOTE}>
        Factor = 0.70 x real average price / average simulated cost. Below 1 the simulated cost was too high ({count(c.below_one)} pumps),
        above 1 too low ({count(c.above_one)} pumps). Factors outside {c.flag_limits.join(' - ')} are flagged:
        {' '}{c.low_flag.length + c.high_flag.length
          ? [...c.low_flag, ...c.high_flag].map((f) => `${f.product_code} (${factor(f.factor)})`).join(', ')
          : 'none'}.
      </p>
      {!!c.by_pump.length && (
        <RowsTable label="Calibration by pump" rows={c.by_pump} rowKey={(p) => p.product_code} limit={8}
          columns={[
            { head: 'Pump', cell: (p) => p.product_code },
            { head: 'Units invoiced', num: true, cell: (p) => units(p.invoiced_units) },
            { head: 'Real avg price', num: true, cell: (p) => inr(p.avg_real_price_inr) },
            { head: 'Costed units', num: true, cell: (p) => count(p.costed_units) },
            { head: 'Simulated cost / unit', num: true, cell: (p) => inr(p.simulated_cost_per_unit_inr) },
            { head: 'Factor', num: true, cell: (p) => factor(p.calibration_factor) },
            { head: 'Calibrated cost / unit', num: true, cell: (p) => inr(p.calibrated_cost_per_unit_inr) },
          ]} />
      )}
    </Panel>
  )
}

// ------------------------------------------------------------------------------------------------ real data, notes

const NOTE_MARK: Record<string, () => ReactNode> = {
  real: () => <RealMark />,
  simulated: () => <SimulatedMark />,
  calibrated: () => <CalibratedMark />,
}

function Notes({ notes, real }: { notes: OtsNote[]; real: OtsRealData | null }) {
  return (
    <Panel id="notes" icon={Database} title="Real and simulated: what is what"
      note="Read this before using any figure of this page.">
      <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Notes on the data">
        {notes.map((n) => (
          <li key={n.kind + n.text.slice(0, 20)} className="flex min-w-0 flex-col gap-1 rounded-lg border border-border px-3 py-2" data-note={n.kind}>
            <span>{NOTE_MARK[n.kind]?.() ?? <Badge variant="outline">{n.kind === 'gap' ? 'Real-data gap' : n.kind === 'delivery' ? 'On time' : n.kind}</Badge>}</span>
            <span className="text-[12.5px] leading-relaxed text-foreground">{n.text}</span>
          </li>
        ))}
      </ul>
      {real && (
        <div className="flex flex-col gap-1.5" data-real-checks="">
          <span className="flex items-center gap-2"><RealMark /><span className={CAPTION}>Checks on the real lines</span></span>
          <ul className="m-0 grid list-none grid-cols-1 gap-x-4 gap-y-1 p-0 text-[12.5px] @min-[760px]:grid-cols-2">
            <li><BadgeCheck aria-hidden="true" className="mr-1 inline size-3.5 text-success" />
              {count(real.linked_to_so_line)} of {count(real.sale_lines)} invoice lines belong to a sales order line</li>
            <li><BadgeCheck aria-hidden="true" className="mr-1 inline size-3.5 text-success" />
              {count(real.so_lines_over_invoiced)} sales order lines invoiced above the ordered quantity</li>
            <li><BadgeCheck aria-hidden="true" className="mr-1 inline size-3.5 text-success" />
              {count(real.credit_notes_with_original)} of {count(real.credit_note_lines)} credit note lines name their original invoice</li>
            <li><BadgeCheck aria-hidden="true" className="mr-1 inline size-3.5 text-success" />
              Invoiced by the promised date: {percent(real.invoiced_by_promised_pct)} (a real figure)</li>
          </ul>
        </div>
      )}
    </Panel>
  )
}

function Assumptions({ reply }: { reply: OtsOverview }) {
  const defs = Object.entries(reply.definitions ?? {})
  if (!reply.assumptions.length && !defs.length) return null
  return (
    <div className="flex flex-col gap-2">
      {!!reply.assumptions.length && (
        <details className="rounded-xl border border-border bg-card px-4 py-3" data-assumptions="">
          <summary className="cursor-pointer text-[13px] font-semibold text-heading">Assumptions ({reply.assumptions.length})</summary>
          <ul className="m-0 mt-2 flex list-none flex-col gap-1.5 p-0 text-[12.5px] leading-relaxed">
            {reply.assumptions.map((a) => (
              <li key={a.id}><span className="font-semibold text-heading">{a.id}</span> <span className="text-muted-foreground">({a.area})</span> {a.statement}</li>
            ))}
          </ul>
        </details>
      )}
      {!!defs.length && (
        <details className="rounded-xl border border-border bg-card px-4 py-3" data-definitions="">
          <summary className="cursor-pointer text-[13px] font-semibold text-heading">Definitions ({defs.length})</summary>
          <dl className="m-0 mt-2 flex flex-col gap-1.5 text-[12.5px] leading-relaxed">
            {defs.map(([name, text]) => (
              <div key={name}><dt className="inline font-semibold text-heading">{name.replace(/_/g, ' ')}: </dt><dd className="m-0 inline">{text}</dd></div>
            ))}
          </dl>
        </details>
      )}
    </div>
  )
}

export function OverviewTab() {
  const state = useReply(() => orderToSaleApi.overview(), 'overview', "The order-to-sale overview can't be read right now.")
  return (
    <OtsState state={state} label="the order-to-sale overview">
      {(r) => (
        <>
          {r.kpis && <Kpis k={r.kpis} />}
          <p className={cn(NOTE, 'flex items-center gap-1.5')}>
            <ArrowDown aria-hidden="true" className="size-3.5" />The chain below, then the roles, the calibration and the notes on the data.
          </p>
          <Chain chain={r.chain} />
          <Roles roles={r.roles} />
          {r.calibration && <Calibration c={r.calibration} />}
          <Notes notes={r.notes} real={r.real_data} />
          <Assumptions reply={r} />
        </>
      )}
    </OtsState>
  )
}
