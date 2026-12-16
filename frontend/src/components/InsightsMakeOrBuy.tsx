// 16-Dec: the Make or buy tab of the Manufacturing insights page (GET /api/thread/make-or-buy?item= | ?product=): per
// machined component, making it in house (from the simulated records) against buying it. No real quote exists, so the
// buy option is an ASSUMPTION - every place it shows says "Assumption - replace with a real quote". The comparison is
// cost, lead time, quality and CNC capacity; the recommendation gives its reasons. The pick is in the address
// (?tab=make-or-buy&product=..&item=..).
import { Cpu, Gauge, Scale, Search, TriangleAlert } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { insightsApi } from '../insightsApi'
import type { MobItem, ThreadMakeOrBuy } from '../insightsTypes'
import { Link, useRouter } from '../router'
import { LABEL, NOTE, num } from './costShared'
import { insightsPath, nameOf } from './insightsData'
import { BasisBadge, HowWorkedOut, InsightsState } from './insightsParts'
import { inr, percent } from './productionData'
import { LINK } from './ProductionTrace'
import { Nothing, Panel, RowsTable, Signed, useReply } from './productionParts'

export interface MobPick {
  product: string
  item: string
}

export const ASSUMPTION_TEXT = 'Assumption - replace with a real quote'

const days = (n: number | null | undefined) => (Number.isFinite(n) ? `${num(n, 1)} days` : '-')
const mobPath = (pick: Partial<MobPick>) => insightsPath({ tab: 'make-or-buy', ...pick })

/** The label of every buy figure: it is assumed, not quoted. */
export function AssumptionLabel({ text }: { text?: string | null }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-warning/60 bg-warning-soft px-1.5 py-px text-[11px] font-bold text-warning"
      data-buy-assumption="">
      <TriangleAlert aria-hidden="true" className="size-3" />{(text || ASSUMPTION_TEXT).replace(/\.$/, '')}
    </span>
  )
}

function Filters({ pick }: { pick: MobPick }) {
  const { navigate } = useRouter()
  const [product, setProduct] = useState(pick.product)
  const [item, setItem] = useState(pick.item)
  function submit(event: FormEvent) {
    event.preventDefault()
    navigate(mobPath({ product: product.trim().toUpperCase(), item: item.trim().toUpperCase() }), { replace: true })
  }
  return (
    <form className="flex flex-wrap items-end gap-3" aria-label="Make or buy filters" onSubmit={submit}>
      <label className={cn(LABEL, 'w-[170px]')}>
        Product
        <Input className="h-9" value={product} onChange={(e) => setProduct(e.target.value)} placeholder="All, or FG00849" maxLength={40} />
      </label>
      <label className={cn(LABEL, 'w-[200px]')}>
        Machined part
        <Input className="h-9" value={item} onChange={(e) => setItem(e.target.value)} placeholder="All, or MC-TPCS-RM0011" maxLength={40} />
      </label>
      <Button type="submit" size="sm"><Search aria-hidden="true" />Show</Button>
      {(pick.product || pick.item) && (
        <Button type="button" variant="ghost" size="sm"
          onClick={() => { setProduct(''); setItem(''); navigate(mobPath({}), { replace: true }) }}>
          Clear filters
        </Button>
      )}
    </form>
  )
}

function Assumptions({ reply }: { reply: ThreadMakeOrBuy }) {
  return (
    <div role="note" aria-label="The buy option is an assumption" data-mob-assumptions=""
      className="flex flex-col gap-2 rounded-xl border border-warning/35 bg-warning-soft px-4 py-3 text-[13px] text-foreground max-[760px]:px-3.5">
      <span className="flex flex-wrap items-center gap-2 text-[15px] font-semibold text-heading">
        The buy option is assumed <AssumptionLabel text={reply.assumption_note} />
      </span>
      <span>No supplier has quoted these parts. The buy figures below come from these rules:</span>
      <ul className="m-0 flex list-disc flex-col gap-0.5 pl-5">
        {reply.assumptions.map((a) => (
          <li key={a.key}><span className="font-medium">{a.value}</span> - {a.statement}</li>
        ))}
      </ul>
    </div>
  )
}

function Capacity({ reply }: { reply: ThreadMakeOrBuy }) {
  const c = reply.capacity
  if (!c) return null
  return (
    <Panel id="insights-mob-capacity" icon={Gauge} title="CNC capacity"
      note={`Peak utilisation ${percent(c.peak_utilisation_pct)}${c.window?.from ? ` from ${c.window.from} to ${c.window.to ?? '-'}` : ''}.${c.note ? ` ${c.note}` : ''}`}
      aside={<BasisBadge basis="synthetic" />}>
      {c.work_centres.length ? (
        <RowsTable label="CNC work centres" rows={c.work_centres} rowKey={(w) => w.work_centre_code} limit={8}
          columns={[
            { head: 'Work centre', cell: (w) => w.work_centre_code },
            { head: 'Months', num: true, cell: (w) => num(w.months, 0) },
            { head: 'Planned average', num: true, cell: (w) => percent(w.avg_utilisation_pct) },
            { head: 'Planned peak', num: true, cell: (w) => percent(w.max_utilisation_pct) },
            { head: 'Actual average', num: true, cell: (w) => percent(w.avg_actual_utilisation_pct) },
            { head: 'Actual peak', num: true, cell: (w) => percent(w.max_actual_utilisation_pct) },
          ]} />
      ) : <Nothing>No capacity plan yet.</Nothing>}
    </Panel>
  )
}

function decisionTone(decision: string) {
  return decision.toLowerCase().startsWith('buy') ? 'text-info' : 'text-success'
}

/** One part: in house against buy, side by side, then the comparison and the recommendation with its reasons. */
function ItemDetail({ item }: { item: MobItem }) {
  const h = item.in_house
  const b = item.buy
  const c = item.comparison
  const rows: { name: string; make: string; buy: string }[] = [
    { name: 'Cost a good piece', make: inr(h.cost_per_piece_inr), buy: inr(b.total_per_piece_inr) },
    { name: 'of which material / quote', make: inr(h.material_per_piece_inr), buy: inr(b.quote_per_piece_inr) },
    { name: 'of which operations / freight + inspection', make: inr(h.operation_per_piece_inr),
      buy: `${inr(b.freight_per_piece_inr)} + ${inr(b.incoming_inspection_per_piece_inr)}` },
    { name: 'Lead time', make: `${days(h.lead_time_actual_days)} (route ${days(h.lead_time_route_days)})`, buy: days(b.lead_time_days) },
    { name: 'Quality', make: `${percent(h.scrap_pct)} scrap, ${percent(h.rework_pct)} rework`, buy: `${percent(b.incoming_rejection_pct)} rejected at receipt` },
    { name: 'Capacity', make: `${num(h.cnc_hours_per_month, 1)} CNC h a month (${percent(h.cnc_share_pct)} of CNC time)`, buy: 'Frees that CNC time' },
  ]
  return (
    <Panel id={`insights-mob-${item.item_code}`} icon={Cpu} title={`${item.item_code}${item.description ? ` - ${item.description}` : ''}`}
      note={`${item.role ?? 'Machined part'} · raw stock ${item.raw_item_code ?? '-'} · used in ${item.products.join(', ') || '-'} · `
        + `${num(item.good_qty, 0)} good of ${num(item.started_qty, 0)} started · about ${num(item.annual_good_qty, 0)} a year`}>
      <div className="flex flex-col gap-3" data-mob-item={item.item_code}>
        <table className="w-full border-collapse text-[12.5px]" aria-label={`Make or buy ${item.item_code}`}>
          <thead>
            <tr className="border-b border-border text-left">
              <th className="py-1.5 pr-3 font-semibold text-muted-foreground" scope="col">Compared</th>
              <th className="py-1.5 pr-3 font-semibold text-heading" scope="col">
                <span className="inline-flex flex-wrap items-center gap-1.5">Make in house <BasisBadge basis="synthetic" /></span>
              </th>
              <th className="py-1.5 font-semibold text-heading" scope="col">
                <span className="inline-flex flex-wrap items-center gap-1.5">Buy{b.supplier_name ? ` from ${b.supplier_name}` : ''} <AssumptionLabel text={b.label} /></span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name} className="border-b border-border/60 align-top">
                <th className="py-1.5 pr-3 text-left font-medium text-muted-foreground" scope="row">{r.name}</th>
                <td className="py-1.5 pr-3 text-foreground tabular-nums">{r.make}</td>
                <td className="py-1.5 text-foreground tabular-nums">{r.buy}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[12.5px]" aria-label="Comparison">
          <li>Cost, buy minus in house: <Signed value={c.cost_difference_per_piece_inr} places={2} /> INR a piece ({percent(c.cost_difference_pct, true)}), about {inr(c.annual_cost_difference_inr)} a year.</li>
          <li>Lead time, buy minus in house: <Signed value={c.lead_time_difference_days} places={1} /> days.</li>
          {c.quality && <li>Quality: {c.quality}</li>}
          {c.capacity && <li>Capacity: {c.capacity}</li>}
          {b.rejection_basis && <li className="text-muted-foreground">Rejection basis: {b.rejection_basis}</li>}
        </ul>
        <div className="flex flex-col gap-1.5 rounded-lg border border-border bg-muted/40 px-3 py-2.5" data-recommendation="">
          <span className="text-[12px] font-semibold tracking-[.06em] text-muted-foreground uppercase">Recommendation</span>
          <span className={cn('text-[14px] font-semibold', decisionTone(item.recommendation.decision))} data-decision="">
            {item.recommendation.decision}
          </span>
          <ul className="m-0 flex list-disc flex-col gap-0.5 pl-5 text-[12.5px] text-foreground" aria-label="Reasons">
            {item.recommendation.reasons.map((r) => <li key={r}>{r}</li>)}
          </ul>
          <AssumptionLabel text={b.label} />
        </div>
        {Object.keys(h.elements_per_piece ?? {}).length > 0 && (
          <p className={cn(NOTE, 'm-0')}>
            In-house cost a piece by element: {Object.entries(h.elements_per_piece).map(([k, v]) => `${nameOf(k)} ${inr(v)}`).join(' · ')}
          </p>
        )}
      </div>
    </Panel>
  )
}

function ItemsTable({ reply, pick }: { reply: ThreadMakeOrBuy; pick: MobPick }) {
  return (
    <Panel id="insights-mob-items" icon={Scale} title="Machined parts: make or buy"
      note={reply.truncated ? `The first ${num(reply.shown, 0)} of ${num(reply.total, 0)} parts.` : `${num(reply.total, 0)} parts. Open one for the full comparison.`}>
      <RowsTable label="Make or buy per part" rows={reply.items} rowKey={(i) => i.item_code} limit={15}
        rowProps={(i) => ({ 'data-mob-row': i.item_code })}
        columns={[
          { head: 'Part', cell: (i) => <Link to={mobPath({ product: pick.product, item: i.item_code })} className={LINK}>{i.item_code}</Link> },
          { head: 'Role', cell: (i) => i.role ?? '-' },
          { head: 'In house a piece', num: true, cell: (i) => inr(i.in_house.cost_per_piece_inr) },
          { head: 'Buy a piece (assumption)', num: true, cell: (i) => inr(i.buy.total_per_piece_inr) },
          { head: 'Difference', num: true, cell: (i) => percent(i.comparison.cost_difference_pct, true) },
          { head: 'Lead time in house / buy', num: true, cell: (i) => `${days(i.in_house.lead_time_actual_days)} / ${days(i.buy.lead_time_days)}` },
          { head: 'Recommendation', cell: (i) => <span className={cn('font-medium', decisionTone(i.recommendation.decision))}>{i.recommendation.decision}</span> },
        ]} />
    </Panel>
  )
}

function MakeOrBuyBody({ reply, pick }: { reply: ThreadMakeOrBuy; pick: MobPick }) {
  const chosen = pick.item ? reply.items.find((i) => i.item_code === pick.item) : null
  const details = chosen ? [chosen] : reply.items.length <= 2 ? reply.items : []
  const definitions = Object.entries(reply.definitions ?? {})
  return (
    <>
      <Assumptions reply={reply} />
      {!reply.items.length && <Nothing>No machined parts with production orders here.</Nothing>}
      {reply.items.length > 2 && <ItemsTable reply={reply} pick={pick} />}
      {details.map((item) => <ItemDetail key={item.item_code} item={item} />)}
      <Capacity reply={reply} />
      {definitions.length > 0 && (
        <details className="rounded-lg border border-border bg-card px-3 py-2 text-[12.5px]" data-mob-definitions="">
          <summary className="cursor-pointer font-medium text-primary select-none">How the comparison is worked out</summary>
          <div className="mt-2 flex flex-col gap-2">
            {definitions.map(([key, d]) => (
              <HowWorkedOut key={key} title={d.label} formula={d.formula} sourceTables={d.source_tables}
                refreshPoint={d.refresh_point} basis={d.real_or_synthetic} />
            ))}
          </div>
        </details>
      )}
    </>
  )
}

export function MakeOrBuyTab({ pick }: { pick: MobPick }) {
  const key = `mob|${pick.item}|${pick.product}`
  const state = useReply(() => insightsApi.makeOrBuy(pick.item, pick.product), key, "The make-or-buy comparison can't be read right now.")
  return (
    <>
      <Filters key={key} pick={pick} />
      <InsightsState state={state} label="the make-or-buy comparison" notReadyTitle="The production records are not generated yet">
        {(reply) => <MakeOrBuyBody reply={reply} pick={pick} />}
      </InsightsState>
    </>
  )
}
