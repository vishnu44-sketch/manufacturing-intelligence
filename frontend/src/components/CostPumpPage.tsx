// 23-Dec (owner: "we manufacture the whole pump, so the collection of STEP files is the pump"): a whole pump on the Cost
// Estimator, one page per step, each with its own address, a Back button and the path:
//   /cost/pump/<id>             the pump: two big buttons, "Full pump" and "Parts"
//   /cost/pump/<id>/full        28-Dec: the choice "2D drawing" / "3D model" (CostPumpViews.tsx)
//   /cost/pump/<id>/full/2d     front, top, side and 3D views with their sizes; the cost beside them
//   /cost/pump/<id>/full/3d     the 3D model with its parts list (CostPumpStage.tsx); the cost beside it
//   /cost/pump/<id>/parts       a card per different part: picture, name, how often, Make / Buy, unit and line cost
//   /cost/pump/<id>/parts/<n>[/2d|/3d]   one part: the same choice and the same two pages (CostPumpPart.tsx)
// A pump is the person's own (GET /api/cost/pumps/<id>); the total is the sum of the parts' cost x quantity and says so
// when it is not complete. PumpList is the Cost Estimator page's "Your pumps". No AI call.
import { Box, Boxes, Calculator, Component, IndianRupee, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { ApiError, AuthError, problemText } from '../api'
import { costApi } from '../costApi'
import type { CostDrawing, CostPump, CostPumpModel, CostPumpPart, CostPumpPartReply, CostPumpShort } from '../costTypes'
import { pumpLayout } from '../charts/pumpLayout'
import { usePageHelpContext } from '../pageHelp'
import type { PageHelpContext } from '../pageHelpApi'
import { askAbout } from '../pageHelpClick'
import { Link, type PumpDraw, pumpPath, useRouter } from '../router'
import { runText } from './MlDashboard'
import CostPumpPartPage from './CostPumpPart'
import type { ModelFaultKind } from '../charts/MeshViewer'
import { ModelFault } from './CostDesignView'
import { PartLinks, PumpStage } from './CostPumpStage'
import { ASIDE, CostBox, CostLines, Fold, PictureAndCost, ViewChoice, ViewSwitch, drawName } from './CostPumpViews'
import { sizeFrom } from './costDims'
import { DrawingBox } from './costInsights'
import {
  BIG_BUTTON, type Crumb, KindBadge, NotComplete, NumberField, PATH_LINK, PICTURE, PumpBar, cameFrom, itemText, kindOf, pagesBehind, partAsk,
} from './costPumpShared'
import { PriceLabel, PriceNotes, pricesLine } from './costPrice'
import { TrialBar, TrialMark, newlyCosted, trialDifference, trialSub } from './CostTrial'
import { CAPTION, ErrorBox, KpiTile, NOTE, Section, TILE_GRID, num, paise, svgSource } from './costShared'
import { TrialContext, useTrialPrices } from './useTrialPrices'

const plural = (n: number, one: string, many = `${one}s`) => `${num(n, 0)} ${n === 1 ? one : many}`

/** What the page assistant knows of the pump on screen: its totals, what is missing and its parts. */
export function pumpHelpContext(pump: CostPump | null, view: string, part: CostPumpPart | null, trials = 0): PageHelpContext {
  if (!pump) return { title: 'Cost Estimator', selection: {}, summary: [] }
  const t = pump.totals
  const selection: Record<string, unknown> = { pump: pump.name, page: view, pumps_in_batch: pump.batch_qty }
  if (part) selection.part = part.name
  const summary = [
    ...(trials ? [`The page also shows trial prices on ${plural(trials, 'part')}; the numbers here are the saved estimate without them`] : []),
    `${plural(pump.bodies, 'piece')} of ${plural(t.parts, 'different part')}`,
    `Cost of one pump: ${paise(t.per_pump)}${t.complete ? '' : ` - not complete, ${t.costed} of ${t.parts} parts costed`}`,
    `Made parts: material ${paise(t.material)}, machining ${paise(t.machining)}; bought parts ${paise(t.bought)}`,
    ...(pricesLine(t.prices) ? [pricesLine(t.prices)] : []),
    ...(t.missing.length ? [`Not costed yet: ${t.missing.map((m) => `${m.name} (${m.needs.join(', ')})`).join('; ')}`] : []),
    ...(part ? [part, ...pump.parts.filter((p) => p !== part)] : pump.parts).slice(0, 15).map((p) =>
      `${p.name} x${p.quantity}: ${kindOf(p)}${p.item ? `, item ${itemText(p.item)}` : ''}, unit ${paise(p.unit_cost)}, line ${paise(p.line_cost)}`
      + `${p.price ? `, ${p.make_or_buy === 'make' ? `material ${paise(p.price.inr)}/kg` : 'price'}: ${[p.price.label, ...p.price.notes].join(', ')}` : ''}`),
  ]
  return { title: 'Cost Estimator', selection, summary }
}

// ------------------------------------------------------------------------------------------------ the pump's numbers

function WeightTile({ pump }: { pump: CostPump }) {
  const t = pump.totals
  return (
    <KpiTile label="Weight" value={t.weight_kg == null ? undefined : `${num(t.weight_kg, 2)} kg`}
      sub={t.weight_known < t.parts ? `of ${num(t.weight_known, 0)} of ${num(t.parts, 0)} parts` : 'all parts'}
      missing={t.weight_kg == null ? 'no part has a material yet' : undefined} />
  )
}

/** The tiles the pump's page and its parts page start with: pieces, weight, the cost of one pump and of the batch. */
function PumpTiles({ pump }: { pump: CostPump }) {
  const t = pump.totals
  const made = t.material + t.machining
  const trial = pump.trial
  const more = newlyCosted(pump)
  const partly = t.complete ? '' : `not complete: ${num(t.costed, 0)} of ${num(t.parts, 0)} parts costed`
  return (
    <div className={TILE_GRID} role="group" aria-label="The pump at a glance" data-pump-tiles="">
      <KpiTile label="Parts" value={num(pump.bodies, 0)} sub={`${num(t.parts, 0)} different`} />
      <WeightTile pump={pump} />
      <KpiTile label={`${trial ? 'Your trial' : 'Estimated cost'} per pump${t.complete ? '' : ' so far'}`} strong data-pump-total={t.complete ? 'complete' : 'incomplete'}
        value={t.per_pump == null ? undefined : paise(t.per_pump)}
        sub={trial ? <TrialSub text={trialSub(t.per_pump, trial.saved_per_pump, more)} partly={partly} /> : partly || `made ${paise(made)} · bought ${paise(t.bought)}`}
        missing={t.per_pump == null ? 'no part has a cost yet' : undefined} />
      <KpiTile label={`${trial ? 'Your trial' : 'Estimated cost'} for ${plural(pump.batch_qty, 'pump')}${t.complete ? '' : ' so far'}`} strong
        value={t.batch_total == null ? undefined : paise(t.batch_total)}
        sub={trial ? trialSub(t.batch_total, trial.saved_batch_total, more) : partly || 'one batch'}
        missing={t.batch_total == null ? 'no part has a cost yet' : undefined} />
    </div>
  )
}

const TrialSub = ({ text, partly }: { text: string; partly: string }) => <>{text}{partly && <span className="block">{partly}</span>}</>

/** "Prices read on 23-Dec-2026 · 9 market prices, 3 to be confirmed". */
function PricesLine({ pump }: { pump: CostPump }) {
  const line = pricesLine(pump.totals.prices, pump.trial?.seqs.length)
  return line ? <p className={cn(NOTE, 'm-0')} data-prices-line="">{line}</p> : null
}

const Warnings = ({ pump }: { pump: CostPump }) => pump.warnings.map((w) => <p key={w} className={cn(NOTE, 'm-0')}>{w}</p>)

interface StepProps { pump: CostPump; onPump: (pump: CostPump) => void }

/** The number of pumps made together, and "Use the market price" for the bought parts of an older pump. */
function PumpInputs({ pump, onPump, prices }: StepProps & { prices?: boolean }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = async (call: Promise<CostPump>) => {
    setBusy(true)
    setError('')
    try {
      onPump(await call)
    } catch (err) {
      if (!(err instanceof AuthError)) setError(problemText(err, 'That could not be saved - please try again.'))
    } finally {
      setBusy(false)
    }
  }
  const n = pump.totals.prices?.offered ?? 0
  return (
    <div className="flex flex-col gap-3" aria-busy={busy || undefined}>
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-[190px]">
          <NumberField label="Pumps made together" value={pump.batch_qty} whole least={1}
            onSave={(value) => { if (value) void run(costApi.setPumps(pump.id, value)) }} />
        </div>
        {prices && n > 0 && (
          <Button type="button" variant="outline" disabled={busy} onClick={() => void run(costApi.pumpPrices(pump.id))} data-use-prices="">
            <IndianRupee aria-hidden="true" />Use the market price for {plural(n, 'bought part')}
          </Button>
        )}
      </div>
      {error && <ErrorBox>{error}</ErrorBox>}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the pump: two buttons

function PumpHome({ pump, drawing, pictures }: { pump: CostPump; drawing: CostDrawing | null; pictures: Record<string, string> | null }) {
  const picture = drawing?.views.find((v) => v.key === 'iso') ?? drawing?.views[0]
  const some = pump.parts.filter((p) => pictures?.[p.seq]).slice(0, 6)
  return (
    <div className="grid grid-cols-1 gap-4 @min-[720px]:grid-cols-2">
      <Link to={pumpPath(pump.id, 'full')} state={cameFrom()} className={BIG_BUTTON} data-pump-go="full">
        <span className="flex items-center gap-2 text-[17px] font-semibold text-heading"><Box aria-hidden="true" className="size-5 text-primary" />Full pump</span>
        <span className={NOTE}>Front, top and side views, the 3D model, weight and total cost</span>
        {picture ? <img src={svgSource(picture.svg)} alt="" className={cn(PICTURE, 'h-[240px]')} />
          : drawing ? null : <Skeleton className="h-[240px] w-full rounded-lg" />}
      </Link>
      <Link to={pumpPath(pump.id, 'parts')} state={cameFrom()} className={BIG_BUTTON} data-pump-go="parts">
        <span className="flex items-center gap-2 text-[17px] font-semibold text-heading"><Component aria-hidden="true" className="size-5 text-primary" />Parts</span>
        <span className={NOTE}>{plural(pump.totals.parts, 'different part')} - each with its picture, its 3D model and its cost</span>
        {some.length ? (
          <span className="grid h-[240px] grid-cols-3 gap-2">
            {some.map((p) => <img key={p.seq} src={svgSource(pictures?.[p.seq] ?? '')} alt="" className={cn(PICTURE, 'h-[116px]')} />)}
          </span>
        ) : pictures ? null : <Skeleton className="h-[240px] w-full rounded-lg" />}
      </Link>
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the full pump

/** The cost beside the drawing and the model: one pump, made and bought parts, and the batch with its size. */
function PumpCostBox({ pump, saved, onPump }: StepProps & { saved: CostPump }) {
  const t = pump.totals
  const soFar = t.complete ? '' : ' so far'
  const { trial } = pump
  const more = newlyCosted(pump)
  return (
    <CostBox>
      {trial && (
        <KpiTile label={`Estimated cost per pump${t.complete && !more ? '' : ' so far'}`} value={trial.saved_per_pump == null ? undefined : paise(trial.saved_per_pump)}
          missing={trial.saved_per_pump == null ? 'no part has a cost yet' : undefined} />
      )}
      <KpiTile label={`${trial ? 'Your trial' : 'Estimated cost'} per pump${soFar}`} strong value={t.per_pump == null ? undefined : paise(t.per_pump)}
        sub={trial ? trialDifference(t.per_pump, trial.saved_per_pump, more) : undefined}
        missing={t.per_pump == null ? 'no part has a cost yet' : undefined} />
      <CostLines lines={[['Made parts', paise(t.material + t.machining)], ['Bought parts', paise(t.bought)]]} />
      {!t.complete && (
        <p className="m-0 text-[13px] text-warning" data-cost-incomplete="">
          Not complete: {num(t.costed, 0)} of {num(t.parts, 0)} parts costed.{' '}
          <Link to={pumpPath(pump.id, 'parts')} state={cameFrom()} className={PATH_LINK}>See the parts</Link>
        </p>
      )}
      <PumpInputs pump={saved} onPump={onPump} />
      <KpiTile label={`${trial ? 'Your trial' : 'Estimated cost'} for ${plural(pump.batch_qty, 'pump')}${soFar}`} value={t.batch_total == null ? undefined : paise(t.batch_total)}
        sub={trial ? trialSub(t.batch_total, trial.saved_batch_total, more) : undefined}
        missing={t.batch_total == null ? 'no part has a cost yet' : undefined} />
    </CostBox>
  )
}

/** Closed under the drawing and the model: the cost by kind, the prices' day, what is missing and the reader's notes. */
function PumpCostDetails({ pump }: { pump: CostPump }) {
  const t = pump.totals
  return (
    <Fold id="cost-details" icon={Calculator} title="Cost details" note="Material, machining and bought parts of one pump, and when the prices were read">
      {pump.trial && <span className={cn(NOTE, 'flex flex-wrap items-center gap-2')}><TrialMark />These costs are worked out with your trial prices</span>}
      <div className={TILE_GRID}>
        <KpiTile label="Material" value={paise(t.material)} sub="of the made parts" />
        <KpiTile label="Machining" value={paise(t.machining)} sub="of the made parts" />
        <KpiTile label="Bought parts" value={paise(t.bought)} />
        <WeightTile pump={pump} />
      </div>
      <PricesLine pump={pump} />
      <NotComplete pump={pump} />
      <Warnings pump={pump} />
      <Link to={pumpPath(pump.id, 'parts')} state={cameFrom()} className={cn(PATH_LINK, 'self-start text-[13px] font-medium')}>See the price of every part</Link>
    </Fold>
  )
}

function FullModel({ pump, model, onModel }: { pump: CostPump; model: CostPumpModel | null; onModel: (model: CostPumpModel) => void }) {
  const [reason, setReason] = useState(model?.reason ?? '')
  const [fault, setFault] = useState<ModelFaultKind | null>(null)
  const known = model != null
  useEffect(() => {
    if (known) return
    let gone = false
    costApi.pumpModel(pump.id)
      .then((reply) => { if (!gone) { onModel(reply); setReason(reply.reason) } })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setReason(problemText(err, 'the 3D model can\'t be read right now')) })
    return () => { gone = true }
  }, [pump.id, known, onModel])
  const built = useMemo(() => pumpLayout(model), [model])
  return (
    <div className="flex min-w-0 flex-col gap-3" data-pump-model={built && !reason && !fault ? 'ok' : reason || fault ? 'unavailable' : 'loading'}>
      {reason ? (
        <div className="rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground" role="status">
          3D model unavailable - {reason.replace(/\.$/, '').replace(/^./, (c) => c.toLowerCase())}
        </div>
      ) : fault ? <ModelFault fault={fault} onRetry={() => setFault(null)} />
        : built ? <PumpStage pump={pump} layout={built} onError={setFault} />
        : <Skeleton className="h-[min(60vh,520px)] w-full rounded-xl" />}
      {(reason || fault) && <PartLinks pump={pump} />}
      {pump.source === 'files' && (
        <p className={cn(NOTE, 'm-0')} data-side-by-side="">The parts lie side by side: separate part files do not say where each part sits in the pump.</p>
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the parts

/** The whole card opens the part (the name's link covers it); the price's label lies above that link. */
function PartCard({ pump, part, picture, reading }: { pump: CostPump; part: CostPumpPart; picture?: string; reading: boolean }) {
  return (
    <li className={cn(BIG_BUTTON, 'relative h-full p-3 has-[a[data-pump-part]:focus-visible]:outline-2 has-[a[data-pump-part]:focus-visible]:outline-ring')}>
      {picture ? <img src={svgSource(picture)} alt="" className={cn(PICTURE, 'h-[130px]')} />
        : reading ? <Skeleton className="h-[130px] w-full rounded-lg" />
          : <span className="flex h-[130px] items-center justify-center rounded-lg border border-dashed border-border text-xs text-muted-foreground">No picture</span>}
      <span className="flex items-start gap-2">
        <Link to={pumpPath(pump.id, part.seq)} state={cameFrom()} data-pump-part={part.seq} data-costed={part.unit_cost != null ? '' : undefined}
          {...askAbout(partAsk(part))}
          className="min-w-0 flex-1 text-[14px] leading-snug font-semibold text-heading! no-underline! outline-none [overflow-wrap:anywhere] after:absolute after:inset-0 after:rounded-xl">
          {part.name}
        </Link>
        <span className="flex-none text-[13px] font-semibold text-heading tabular-nums" aria-label={`${part.quantity} per pump`}>× {num(part.quantity, 0)}</span>
      </span>
      <span className="min-h-[18px] text-xs text-muted-foreground [overflow-wrap:anywhere]">{part.item ? itemText(part.item) : 'No item chosen'}</span>
      <span className="mt-auto flex items-end justify-between gap-2">
        <KindBadge part={part} />
        {part.unit_cost != null ? (
          <span className="flex flex-col items-end tabular-nums">
            <span className="text-xs text-muted-foreground">{paise(part.unit_cost)} each</span>
            <span className="text-[14px] font-semibold text-heading">{paise(part.line_cost)}</span>
          </span>
        ) : <span className="text-right text-xs font-medium text-warning">Not costed yet</span>}
      </span>
      {part.price && (
        <div className="flex flex-col gap-1 border-t border-border pt-2" data-card-price="">
          <span className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs text-muted-foreground">
            {part.make_or_buy === 'make' && <span className="tabular-nums">Material {paise(part.price.inr)}/kg</span>}
            <PriceLabel price={part.price} what={part.name} />
          </span>
          <PriceNotes price={part.price} />
        </div>
      )}
    </li>
  )
}

function PartList({ pump, pictures }: { pump: CostPump; pictures: Record<string, string> | null }) {
  return (
    <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 @min-[480px]:grid-cols-2 @min-[780px]:grid-cols-3 @min-[1080px]:grid-cols-4" aria-label="Parts of the pump">
      {pump.parts.map((p) => <PartCard key={p.seq} pump={pump} part={p} picture={pictures?.[p.seq]} reading={!pictures} />)}
    </ul>
  )
}

// ------------------------------------------------------------------------------------------------ the page

export default function CostPumpPage({ id, user, view, seq, draw }: {
  id: number; user: string; view: 'home' | 'full' | 'parts' | 'part'; seq: number; draw?: PumpDraw
}) {
  const [saved, setPump] = useState<CostPump | null>(null) // as the server has it
  const [error, setError] = useState<{ text: string; gone: boolean } | null>(null)
  const [tries, setTries] = useState(0)
  const [drawing, setDrawing] = useState<CostDrawing | null>(null)
  const [drawingError, setDrawingError] = useState('')
  const [model, setModel] = useState<CostPumpModel | null>(null) // kept while 2D and 3D are changed
  const [pictures, setPictures] = useState<Record<string, string> | null>(null)

  useEffect(() => {
    let gone = false
    setError(null)
    costApi.pump(id)
      .then((reply) => { if (!gone) setPump(reply) })
      .catch((err) => {
        if (gone || err instanceof AuthError) return
        const missing = err instanceof ApiError && err.status === 404
        setError({ text: missing ? 'This pump is not here any more - upload it again.' : problemText(err, 'The pump can\'t be read right now.'), gone: missing })
      })
    return () => { gone = true }
  }, [id, tries])
  // the pictures are read once, when a page needs them first
  const needsDrawing = view === 'home' || (view === 'full' && draw !== '3d')
  const needsPictures = view === 'home' || view === 'parts'
  const known = saved != null
  useEffect(() => {
    if (!known || !needsDrawing || drawing) return
    let gone = false
    costApi.pumpDrawing(id).then((reply) => { if (!gone) setDrawing(reply) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setDrawingError(problemText(err, 'the drawing can\'t be read right now')) })
    return () => { gone = true }
  }, [id, known, needsDrawing, drawing])
  useEffect(() => {
    if (!known || !needsPictures || pictures) return
    let gone = false
    costApi.pumpPictures(id).then((reply) => { if (!gone) setPictures(reply.pictures) })
      .catch(() => { if (!gone) setPictures({}) }) // the cards say "No picture"
    return () => { gone = true }
  }, [id, known, needsPictures, pictures])

  // 28-Dec: the pump to show: the saved one, or worked out with the prices the person tries in this tab
  const trials = useTrialPrices(user, id, saved, view === 'part' ? seq : undefined)
  const pump = trials.pump
  const onReply = useCallback((reply: CostPumpPartReply) => setPump(reply.pump), [])
  const part = view === 'part' ? pump?.parts.find((p) => p.seq === seq) ?? null : null
  const where = view === 'home' ? 'pump' : view === 'full' ? 'full pump' : view
  // the page assistant hears the saved costs only: a trial price stays in this tab, its chats are kept
  usePageHelpContext('cost', pumpHelpContext(saved, draw ? `${where}, ${drawName(draw)}` : where, saved?.parts.find((p) => p.seq === part?.seq) ?? null, trials.count))

  const home = pumpPath(id)
  const full = pumpPath(id, 'full')
  const own = view === 'part' ? pumpPath(id, seq) : full // the page with the choice
  // a part opened from the full pump has it in its path (and Back goes there); from anywhere else, the parts
  const behind = pagesBehind(useRouter().state)
  const opener = view === 'part' ? (draw ? behind[behind.lastIndexOf(own) - 1] : behind.at(-1)) : undefined
  const fromDraw = (['2d', '3d'] as const).find((d) => opener === pumpPath(id, 'full', d))
  const name = pump?.name ?? 'Pump'
  const steps: Crumb[] = [
    { label: 'Cost Estimator', to: '/cost' }, { label: name, to: home },
    ...(view === 'full' || fromDraw ? [{ label: 'Full pump', to: full }] : []),
    ...(fromDraw ? [{ label: drawName(fromDraw), to: opener }] : []),
    ...(view === 'parts' || (view === 'part' && !fromDraw) ? [{ label: 'Parts', to: pumpPath(id, 'parts') }] : []),
    ...(view === 'part' ? [{ label: part?.name ?? `Part ${seq}`, to: own }] : []),
    ...(draw ? [{ label: drawName(draw) }] : []),
  ]
  const crumbs = steps.map((c, i) => (i < steps.length - 1 ? c : { label: c.label }))
  const parent = steps[steps.length - 2]?.to ?? '/cost'
  const size = pump?.size_mm.length ? ` · ${pump.size_mm.map((v) => num(v, 0)).join(' × ')} mm` : ''
  return (
    <TrialContext value={trials}>
    <section aria-label="Cost Estimator" className="ui-scope @container flex min-w-0 flex-col gap-4" data-pump-page={view} data-pump-draw={draw}>
      <PumpBar crumbs={crumbs} parent={parent} />
      {saved && !error && <TrialBar />}
      {error ? (
        <ErrorBox action={error.gone ? undefined
          : <Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>}>
          {error.text}
        </ErrorBox>
      ) : !pump || !saved ? (
        <>
          <span className="sr-only" role="status">Loading…</span>
          <Skeleton className="h-24 w-full rounded-xl" />
          <Skeleton className="h-72 w-full rounded-xl" />
        </>
      ) : view === 'part' ? (
        part ? <CostPumpPartPage key={seq} pump={pump} part={part} draw={draw} onReply={onReply} />
          : <ErrorBox>This pump has no part {num(seq, 0)}.</ErrorBox>
      ) : view === 'full' ? (
        <>
          <Section id="pump-full" icon={Box} title="Full pump" note={`${pump.name}${size}`}
            aside={draw && <span className={ASIDE}><ViewSwitch draw={draw} to={(d) => pumpPath(id, 'full', d)} /></span>}>
            {!draw ? <ViewChoice views={drawing?.views ?? (drawingError ? [] : null)} to={(d) => pumpPath(id, 'full', d)} /> : (
              <PictureAndCost roomy={draw === '3d'} cost={<PumpCostBox pump={pump} saved={saved} onPump={setPump} />}>
                {draw === '2d'
                  ? <DrawingBox views={drawing?.views ?? []} code={pump.name} loading={!drawing && !drawingError} reason={drawingError || drawing?.reason || ''}
                    size={sizeFrom(pump.size_mm)} whole large />
                  : <FullModel pump={pump} model={model} onModel={setModel} />}
              </PictureAndCost>
            )}
          </Section>
          {draw && <PumpCostDetails pump={pump} />}
        </>
      ) : (
        <Section id={`pump-${view}`} icon={view === 'parts' ? Component : Box}
          title={view === 'home' ? pump.name : 'Parts'}
          note={view === 'home' ? pump.files.slice(0, 3).join(', ') + (pump.files.length > 3 ? ` and ${num(pump.files.length - 3, 0)} more` : '')
            : 'Click a part to see its drawing, its 3D model and its cost'}>
          <PumpTiles pump={pump} />
          <PricesLine pump={pump} />
          {view === 'home' ? <PumpHome pump={pump} drawing={drawing ?? (drawingError ? NO_DRAWING : null)} pictures={pictures} /> : (
            <>
              <PumpInputs pump={saved} onPump={setPump} prices />
              <NotComplete pump={pump} />
              <PartList pump={pump} pictures={pictures} />
            </>
          )}
          <Warnings pump={pump} />
        </Section>
      )}
    </section>
    </TrialContext>
  )
}

const NO_DRAWING: CostDrawing = { status: 'unavailable', from: null, reason: '', views: [] }

// ------------------------------------------------------------------------------------------------ "Your pumps" (/cost, by the Whole pump choice)

/** The person's own pumps on the Cost Estimator page: open one again or delete it; nothing when there are none. */
export function PumpList() {
  const [list, setList] = useState<{ pumps: CostPumpShort[]; kept: number } | null>(null)
  const [asking, setAsking] = useState(0) // the pump whose deletion is asked again
  const [error, setError] = useState('')
  const read = useCallback(() => {
    costApi.pumps().then((reply) => setList({ pumps: reply.pumps ?? [], kept: reply.kept })).catch(() => setList(null)) // an older server has none
  }, [])
  useEffect(read, [read])
  const remove = async (id: number) => {
    setAsking(0)
    setError('')
    try {
      await costApi.deletePump(id)
      read()
    } catch (err) {
      if (!(err instanceof AuthError)) setError(problemText(err, 'The pump could not be deleted - please try again.'))
    }
  }
  if (!list?.pumps.length) return null
  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3.5 py-3" data-your-pumps="">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <h3 className="m-0 flex items-center gap-2 text-[13px] font-semibold text-heading"><Boxes aria-hidden="true" className="size-4 text-primary" />Your pumps</h3>
        <span className={NOTE}>Only you see them; the newest {num(list.kept, 0)} are kept</span>
      </div>
      {error && <ErrorBox>{error}</ErrorBox>}
      <ul className="m-0 grid list-none grid-cols-1 gap-2 p-0" aria-label="Your pumps">
        {list.pumps.map((p) => (
          <li key={p.id} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-lg border border-border px-3 py-2" data-pump={p.id}>
            <Link to={pumpPath(p.id)} state={cameFrom()} className="min-w-[160px] flex-1 text-[13.5px] font-semibold text-heading! no-underline! [overflow-wrap:anywhere] hover:underline!">{p.name}</Link>
            <span className={CAPTION}>{plural(p.parts, 'part')}</span>
            {p.created_at && <span className="text-xs text-muted-foreground">{runText(p.created_at)}</span>}
            {asking === p.id ? (
              <span className="flex items-center gap-1.5">
                <Button type="button" variant="destructive" size="xs" autoFocus onClick={() => void remove(p.id)}>Delete this pump</Button>
                <Button type="button" variant="outline" size="xs" onClick={() => setAsking(0)}>Keep it</Button>
              </span>
            ) : (
              <Button type="button" variant="ghost" size="xs" aria-label={`Delete ${p.name}`} onClick={() => setAsking(p.id)}>
                <Trash2 aria-hidden="true" />
              </Button>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}
