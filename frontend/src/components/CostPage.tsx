// 09-Dec: the Cost Estimator (/cost, every user) - CAD cost estimation, a proof of concept: what would it cost to make
// this part with this material, route and batch size? From top to bottom:
//   a banner - what the page does and that the costing rule can be adapted to the company's (18-Dec: no demo words);
//   1. Part and drawing - upload a STEP file (or type the geometry); its geometry (CostPartPicker.tsx);
//   2. Cost breakdown - material, route, batch size -> the estimate (CostEstimatePanel.tsx);
//   3. What-if - 2-3 batch sizes and / or a second material side by side (CostEstimatePanel.tsx);
//   4. Recent estimates.
// 23-Dec (owner): step 1 starts with two choices. "Whole pump" (the default): an assembly file or several part files open
// the pump's own pages (CostPumpPage.tsx), with "Your pumps" under it. "Single part": everything below, for one part;
// /cost?part=<code> opens it. A part recorded as bought (a bearing, a seal ...) shows its unit price x quantity
// (CostBoughtPart.tsx) and no operations, machining or ML estimate; an unknown file's operations are only suggested from
// its shape until the person says Make or Buy.
// 22-Dec redesign (owner: KPI tiles and charts for the IIT Palakkad presentation, no raw text dumps): a row of KPI
// tiles under the banner (materials, routes, the ML model's error) instead of the long model line; the chosen SAP
// item's "Where this part is used" is its own section (tiles + a chart, the product table only behind a toggle).
// 22-Dec (owner): the "Pick a part" cards are gone, and with them the "Parts set up for costing" tile; /cost?part=<code>
// (the Lifecycle RFQ cost estimate's link) opens the upload with that SAP item pre-selected.
// 22-Dec (owner): the chosen part's 2D drawing and its operations sit in step 1, and "Operations by part" (tiles, two
// charts, the top 3 parts and "Show N more") is its own section (costInsights.tsx, /api/cost/operations).
// It reads /api/cost/options, /api/cost/parts and /api/cost/history (costApi.ts); no AI call. Tailwind + shadcn/ui in
// the theme's colour names only, so it follows the light and the dark theme; the grids fold to one column on a phone.
import { Boxes, Calculator, History } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { costApi } from '../costApi'
import type { CostHistoryItem, CostOperationsReply, CostOptions, CostPart } from '../costTypes'
import { pumpPath, useRouter } from '../router'
import { usePageHelpContext } from '../pageHelp'
import type { PageHelpContext } from '../pageHelpApi'
import { runText } from './MlDashboard'
import CostEstimatePanel from './CostEstimatePanel'
import CostBoughtPart, { type BoughtInputs, boughtCost } from './CostBoughtPart'
import { PumpList } from './CostPumpPage'
import { MakeOrBuy, cameFrom, itemText } from './costPumpShared'
import CostPartPicker, { type CostMode, type Subject, SubjectSummary, partOf, recordedKind } from './CostPartPicker'
import { ProductUsage } from './costProductLink'
import { OperationsOverview, PartDrawing, PartOperations, operationsOf } from './costInsights'
import { ErrorBox, KpiTile, NUM, Section, TILE_GRID, num, paise, preloadCharts } from './costShared'

/** A key per subject: a new file or geometry starts the cost fields afresh. */
function subjectKey(subject: Subject): string {
  return `${subject.kind}-${subject.productCode}-${JSON.stringify(subject.geometry)}-${subject.kind === 'step' ? subject.fileName : ''}`
}

/** The banner: what the page does and that the costing rule can be adapted (18-Dec owner rule: no demo words). */
function Banner() {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-info/25 bg-info-soft px-4 py-3 text-[13px] leading-relaxed"
      role="note" aria-label="About this page" data-cost-banner="">
      <Calculator aria-hidden="true" className="mt-0.5 size-[18px] flex-none text-info" />
      <p className="m-0 min-w-0 text-foreground">
        Estimates manufacturing cost from a STEP file: material from the part's weight and an INR/kg rate, machining from
        each operation's setup and run time at its hourly rate. The costing rule and its inputs can be adapted to the
        company's own.
      </p>
    </div>
  )
}

/** 22-Dec: the page's KPI row: the material rates, the routes and how good the machining model is. */
function OverviewTiles({ options }: { options: CostOptions }) {
  const m = options.model
  const ops = options.routes.reduce((s, r) => s + r.operations.length, 0)
  const rates = options.materials.map((x) => x.inr_per_kg).filter((x) => Number.isFinite(x))
  const mlValue = m && !m.retrain_needed
    ? (m.mae_pct != null ? `±${num(m.mae_pct, 1)} %` : m.mae_inr_per_part != null ? `±${paise(m.mae_inr_per_part)}` : undefined) : undefined
  const mlSub = m && !m.retrain_needed
    ? [`trained on ${num(m.cases, 0)} past jobs`, m.mae_inr_per_part != null ? `held-out designs MAE ${paise(m.mae_inr_per_part)} per part` : '']
      .filter(Boolean).join(' · ')
    : undefined
  return (
    <div className={TILE_GRID} aria-label="Cost Estimator at a glance" role="group" data-cost-overview="">
      <KpiTile label="Materials with a rate" value={num(options.materials.length, 0)}
        sub={rates.length ? `${paise(Math.min(...rates))} – ${paise(Math.max(...rates))} per kg` : undefined}
        missing={options.materials.length ? undefined : 'no material rate is recorded yet'} />
      <KpiTile label="Manufacturing routes" value={num(options.routes.length, 0)} sub={`${num(ops, 0)} operations in all`}
        missing={options.routes.length ? undefined : 'no route is recorded yet'} />
      <KpiTile label={m?.label || 'STEP-Based ML Estimate'} data-cost-model={m?.retrain_needed ? 'retrain' : m ? '' : 'none'}
        value={mlValue} sub={mlSub}
        missing={!m ? 'no machining-cost model is trained yet'
          : m.retrain_needed ? 'the saved model is of an older kind - an admin must retrain it'
            : mlValue ? undefined : 'the model has no held-out error'} />
    </div>
  )
}

/** 23-Dec (owner): the SAP item and the material show their name next to the code. */
function RecentEstimates({ items, data, error, onRetry }: {
  items: CostHistoryItem[] | null
  data: { options: CostOptions; parts: CostPart[] } | null
  error: string
  onRetry: () => void
}) {
  const itemName = (code: string) => data?.parts.find((p) => p.product_code === code)?.description ?? ''
  const gradeName = (grade: string) => data?.options.materials.find((m) => m.grade === grade)?.description ?? ''
  return (
    <Section id="history" icon={History} title="Recent estimates" note="The latest estimates made on this page">
      {error ? (
        <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={onRetry}>Try again</Button>}>{error}</ErrorBox>
      ) : !items ? (
        <Skeleton className="h-24 w-full rounded-lg" />
      ) : !items.length ? (
        <div className="rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground">No estimates yet.</div>
      ) : (
        <div className="max-h-[420px] overflow-auto rounded-lg border border-border">
          <Table aria-label="Recent estimates" className="text-[12.5px]">
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>SAP item</TableHead>
                <TableHead>Material</TableHead>
                <TableHead className="text-right">Batch</TableHead>
                <TableHead className="text-right">Per part</TableHead>
                <TableHead className="text-right">Batch total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((e) => (
                <TableRow key={e.id} data-history={e.id}>
                  <TableCell className="whitespace-nowrap">{runText(e.created_at)}</TableCell>
                  <TableCell>
                    <span className="font-medium text-heading">{e.product_code || 'New design'}</span>
                    {itemName(e.product_code) && <span className="text-muted-foreground"> {itemName(e.product_code)}</span>}
                  </TableCell>
                  <TableCell>{[e.material_grade, gradeName(e.material_grade)].filter(Boolean).join(' · ')}</TableCell>
                  <TableCell className={NUM}>{num(e.batch_qty, 0)}</TableCell>
                  <TableCell className={NUM}>{paise(e.total_per_part)}</TableCell>
                  <TableCell className={NUM}>{paise(e.batch_total)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </Section>
  )
}

/** 18-Dec: what this page shows, for the page assistant (pageHelp.tsx): the STEP file or typed geometry, the material
 *  and weight typed, the materials / routes on offer, the model line and the latest estimates. */
export function costHelpContext(data: { options: CostOptions; parts: CostPart[] } | null, subject: Subject | null,
  inputs: { material: string; stockKg: number | null }, history: CostHistoryItem[] | null,
  operations: CostOperationsReply | null = null, bought: BoughtInputs | null = null): PageHelpContext {
  const title = 'Cost Estimator'
  const selection: Record<string, unknown> = {}
  if (subject) Object.assign(selection, { part: subject.productCode || 'new design', from: subject.kind === 'step' ? 'STEP file' : 'typed geometry' })
  if (bought) {
    const cost = boughtCost(bought)
    if (subject?.kind === 'step' && subject.item) selection.part = itemText(subject.item)
    Object.assign(selection, { make_or_buy: 'buy', unit_price_inr: cost.unit, quantity: cost.quantity, total_inr: cost.total })
  }
  if (inputs.material && !bought) selection.material = inputs.material
  if (inputs.stockKg != null && !bought) selection.stock_kg = inputs.stockKg
  const summary: string[] = []
  if (data) {
    summary.push(`Materials ${data.options.materials.length}; routes ${data.options.routes.length}`)
    summary.push(`STEP reader: ${data.options.step_reader ? 'running' : 'not running (type the geometry)'}`)
    const m = data.options.model
    if (m) {
      summary.push(`${m.label || 'Machining model'}: ${m.retrain_needed ? 'needs retraining' : `${num(m.cases, 0)} cases`}`
        + `${m.mae_inr_per_part != null ? `, held-out error ${paise(m.mae_inr_per_part)} per part` : ''}${m.mae_pct != null ? ` (${num(m.mae_pct, 1)} %)` : ''}`)
    }
    const ops = bought ? [] : operationsOf(subject, data.parts, operations)
    if (ops.length) summary.push(`Operations of the chosen part: ${ops.map((op) => `${op.name} (${op.machine})`).join(', ')}`)
  }
  if (operations) {
    summary.push(`Parts per operation: ${operations.summary.by_operation.map((x) => `${x.name} ${x.parts}`).join(', ')}`)
  }
  for (const e of (history ?? []).slice(0, 5)) {
    summary.push(`Estimate ${runText(e.created_at)}: ${e.product_code || 'New design'}, ${e.material_grade}, batch ${num(e.batch_qty, 0)}, per part ${paise(e.total_per_part)}, batch total ${paise(e.batch_total)}`)
  }
  return { title, selection, summary }
}

export default function CostPage() {
  const { navigate } = useRouter()
  const [data, setData] = useState<{ options: CostOptions; parts: CostPart[] } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [subject, setSubject] = useState<Subject | null>(null)
  // 16-Dec: step 2's material and typed stock weight - step 1's weights follow them
  const [inputs, setInputs] = useState<{ material: string; stockKg: number | null }>({ material: '', stockKg: null })
  const [kind, setKind] = useState<'make' | 'buy' | ''>('') // 23-Dec: Make or Buy: the records' first, then the person's
  const [bought, setBought] = useState<BoughtInputs>({ price: '', quantity: '1', poles: null })
  const chooseSubject = useCallback((next: Subject | null) => {
    setInputs({ material: '', stockKg: null })
    setKind(next ? recordedKind(next) : '')
    setBought({ price: String((next?.kind === 'step' ? next.price?.inr ?? next.item?.price : null) ?? ''), quantity: '1', poles: null })
    setSubject(next)
  }, [])
  const [history, setHistory] = useState<CostHistoryItem[] | null>(null)
  const [historyError, setHistoryError] = useState('')
  const [operations, setOperations] = useState<CostOperationsReply | null>(null) // 22-Dec: every part's operations
  const [operationsError, setOperationsError] = useState('')
  const [operationsTries, setOperationsTries] = useState(0)

  useEffect(preloadCharts, []) // 22-Dec: the chart code loads while the page reads its data
  useEffect(() => {
    let gone = false
    setError('')
    Promise.all([costApi.options(), costApi.parts()])
      .then(([options, reply]) => { if (!gone) setData({ options, parts: reply.parts ?? [] }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The cost estimator's data can't be read right now.")) })
    return () => { gone = true }
  }, [tries])

  // 22-Dec: /cost?part=RM0008 (the Lifecycle page's RFQ cost estimate links here) pre-selects that SAP item for the upload
  const [asked] = useState(() => (new URLSearchParams(window.location.search).get('part') ?? '').trim())
  const [mode, setMode] = useState<CostMode>(asked ? 'single' : 'pump')

  const readHistory = useCallback(() => {
    setHistoryError('')
    costApi.history()
      .then((reply) => setHistory(reply.estimates ?? []))
      .catch((err) => { if (!(err instanceof AuthError)) setHistoryError(problemText(err, "The recent estimates can't be read right now.")) })
  }, [])
  useEffect(readHistory, [readHistory])
  useEffect(() => {
    let gone = false
    setOperationsError('')
    costApi.operations()
      .then((reply) => { if (!gone) setOperations(reply) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setOperationsError(problemText(err, "The parts' operations can't be read right now.")) })
    return () => { gone = true }
  }, [operationsTries])
  const shown = mode === 'single' ? subject : null // the single part on screen
  const isBought = !!shown && kind === 'buy'
  usePageHelpContext('cost', costHelpContext(data, shown, inputs, history, operations, isBought ? bought : null)) // 18-Dec: the page assistant

  const chosenPart = data ? partOf(shown, data.parts) : null
  const chosenOps = data && !isBought ? operationsOf(shown, data.parts, operations) : []
  return (
    <section aria-label="Cost Estimator" className="ui-scope @container flex min-w-0 flex-col gap-4" data-cost-page="">
      <Banner />
      {error ? (
        <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>}>
          {error}
        </ErrorBox>
      ) : !data ? (
        <>
          <span className="sr-only" role="status">Loading…</span>
          <Card className="flex flex-col gap-3 px-5 py-5" aria-hidden="true">
            <Skeleton className="h-6 w-48" />
            <div className="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-3">
              {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-28 rounded-xl" />)}
            </div>
          </Card>
        </>
      ) : (
        <>
          <OverviewTiles options={data.options} />
          <Section id="part" step={1} icon={Boxes} title="Part and drawing"
            note="Choose what you want to cost, then its STEP file">
            <CostPartPicker parts={data.parts} stepReader={data.options.step_reader} onSubject={chooseSubject} initialFor={asked}
              mode={mode} onMode={setMode} onPump={(pump) => navigate(pumpPath(pump.id), { state: cameFrom() })} />
            {mode === 'pump' && <PumpList />}
            {shown && (
              <SubjectSummary subject={shown} parts={data.parts} stockKg={inputs.stockKg}
                material={isBought ? null : data.options.materials.find((m) => m.grade === inputs.material) ?? null} />
            )}
            {shown && (
              <MakeOrBuy value={kind} onChoose={setKind} hint={kind ? undefined : 'Not a recorded item - choose whether you make or buy it'} />
            )}
            {shown && (
              <div className={cn('grid min-w-0 grid-cols-1 gap-3', !isBought && '@min-[1100px]:grid-cols-2')}>
                <PartDrawing key={subjectKey(shown)} subject={shown} parts={data.parts} />
                {!isBought && <PartOperations operations={chosenOps} />}
              </div>
            )}
          </Section>
          {isBought && (
            <CostBoughtPart item={shown.kind === 'step' ? shown.item ?? null : null} price={shown.kind === 'step' ? shown.price : null}
              polePrices={shown.kind === 'step' ? shown.polePrices : null} inputs={bought} onInputs={setBought} />
          )}
          {shown && !isBought && (
            <CostEstimatePanel key={subjectKey(shown)} subject={shown} parts={data.parts} options={data.options}
              onEstimated={readHistory} onInputs={setInputs} />
          )}
          {chosenPart && <ProductUsage key={chosenPart.part_id} part={chosenPart} />}
          <OperationsOverview data={operations} error={operationsError} chosen={chosenPart?.product_code ?? null}
            onRetry={() => setOperationsTries((n) => n + 1)} />
        </>
      )}
      {!data && error && <PumpList />}
      <RecentEstimates items={history} data={data} error={historyError} onRetry={readHistory} />
    </section>
  )
}
