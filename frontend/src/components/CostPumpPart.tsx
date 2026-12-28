// 23-Dec: one part of a whole pump (/cost/pump/<id>/parts/<n>). 28-Dec: it opens with the choice "2D drawing" / "3D model";
// each is a page of its own (/2d, /3d) with the part's cost beside the picture and, closed under it, "Cost details" (the
// breakdown, its operations, size and weight). "Change material or price" is on all three: what it is (the item), Make or
// Buy with the material, route and raw stock or the price; open from the start for a part without a cost. A choice is
// saved at once (a number when it is left) and the server works the cost out again: POST /api/cost/pumps/<id>/parts/<n>.
// The batch of a made part = the pumps made together x how often it is in the pump.
import { Calculator, Shapes, SlidersHorizontal } from 'lucide-react'
import { useCallback, useEffect, useId, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { costApi } from '../costApi'
import type { CostEstimate, CostOptions, CostPump, CostMeshReply, CostPumpChoice, CostPumpPart, CostPumpPartReply, CostView } from '../costTypes'
import { type PumpDraw, pumpPath } from '../router'
import type { ModelFaultKind } from '../charts/MeshViewer'
import { DesignStage, ModelFault } from './CostDesignView'
import { Breakdown, materialText } from './CostEstimatePanel'
import { GeometryTiles } from './CostPartPicker'
import { sizeOf } from './costDims'
import { DrawingBox, PartOperations } from './costInsights'
import { ASIDE, CostBox, CostLines, Fold, PictureAndCost, ViewChoice, ViewSwitch } from './CostPumpViews'
import { KindBadge, MakeOrBuy, NumberField, itemText } from './costPumpShared'
import { PoleChoice, PriceLabel, PriceNotes, PriceUnderField } from './costPrice'
import { TrialMark, TryPrice, lessOrMore, trialSub } from './CostTrial'
import { DetailsToggle, ErrorBox, KpiTile, LABEL, MissingBox, NOTE, SELECT, Section, num, paise } from './costShared'
import { useTrials } from './useTrialPrices'

const PRICE_HINT = 'Type your own price over it; it is kept for this part of this pump'

/** The part's cost in short, beside its drawing and its model: a piece, all of them in one pump, and what it is made of. */
function PartCostBox({ row, estimate, pumps }: { row: CostPumpPart; estimate: CostEstimate | null; pumps: number }) {
  const made = row.make_or_buy === 'make'
  return (
    <CostBox>
      {row.unit_cost == null ? <MissingBox title="Not costed yet - this part still needs" missing={row.needs} /> : (
        <>
          {row.trial && (
            <KpiTile label="Estimated cost per piece" value={row.saved_unit_cost == null ? undefined : paise(row.saved_unit_cost)}
              missing={row.saved_unit_cost == null ? 'it had no price' : undefined} />
          )}
          <KpiTile label={row.trial ? 'Your trial per piece' : 'Estimated cost per piece'} strong value={paise(row.unit_cost)}
            sub={(row.trial && lessOrMore(row.unit_cost, row.saved_unit_cost)) || (made ? 'material + machining' : 'bought')} />
          {made && estimate?.ok && (
            <CostLines lines={[['Material', paise(estimate.material?.cost_per_part)], ['Machining', paise(estimate.machining_per_part)]]} />
          )}
          {row.quantity > 1 && <KpiTile label="In one pump" value={paise(row.line_cost)}
            sub={row.trial ? trialSub(row.line_cost, row.saved_line_cost) : `${paise(row.unit_cost)} × ${num(row.quantity, 0)}`} />}
        </>
      )}
      {row.price && (
        <div className="flex flex-col gap-1" data-box-price="">
          <span className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs text-muted-foreground">
            {made && <span className="tabular-nums">Material {paise(row.price.inr)}/kg</span>}
            <PriceLabel price={row.price} what={row.name} />
          </span>
          <PriceNotes price={row.price} />
        </div>
      )}
      <TryPrice part={row} />
      <span className={NOTE}>{num(pumps, 0)} pumps × {num(row.quantity, 0)} per pump = a batch of {num(row.batch, 0)}</span>
    </CostBox>
  )
}

/** The part's 3D model in the page; without one, the reason (the drawing is one click away at the top). */
function PartModel({ pumpId, part, drawing, reply, onReply }: {
  pumpId: number; part: CostPumpPart; drawing: CostView[]; reply: CostMeshReply | null; onReply: (reply: CostMeshReply) => void
}) {
  const [failed, setFailed] = useState('')
  const [fault, setFault] = useState<ModelFaultKind | null>(null)
  const known = reply != null
  useEffect(() => {
    if (known) return
    let gone = false
    costApi.pumpPartMesh(pumpId, part.seq).then((found) => { if (!gone) onReply(found) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setFailed(problemText(err, 'the 3D model can\'t be read right now')) })
    return () => { gone = true }
  }, [pumpId, part.seq, known, onReply])
  const mesh = reply?.status === 'ok' ? reply.mesh : null
  const reason = failed || (reply && !mesh ? reply.reason || 'this part has none' : '')
  if (reason) {
    return (
      <div className="rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground" role="status" data-part-model="unavailable">
        3D model unavailable - {reason.replace(/\.$/, '').replace(/^./, (c) => c.toLowerCase())}. Open the 2D drawing above.
      </div>
    )
  }
  if (fault) return <ModelFault fault={fault} onRetry={() => setFault(null)} />
  if (!mesh) return <Skeleton className="h-[min(60vh,520px)] w-full rounded-xl" data-part-model="loading" />
  const faces = reply?.faces
  return (
    <>
      <DesignStage mesh={mesh} code={part.name} drawing={drawing} size={sizeOf(part.geometry)} onError={setFault}
        className="h-[min(60vh,520px)]" />
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5" data-part-model="ok">
        <span className="text-[13px] font-medium text-heading tabular-nums">{mesh.bbox.size.map((v) => num(v, 1)).join(' × ')} mm</span>
        <span className={NOTE}>Drag to turn, scroll to zoom</span>
        <DetailsToggle what="the 3D model"
          text={`Right-drag or two fingers to pan. Built from the STEP file: ${faces ? `${num(faces.total, 0)} faces, ${num(faces.planar, 0)} flat and ${num(faces.cylindrical, 0)} round` : 'the face counts are not known'}; ${num(mesh.triangles, 0)} triangles.`} />
      </div>
    </>
  )
}

export default function CostPumpPartPage({ pump, part, draw, onReply }: {
  pump: CostPump; part: CostPumpPart; draw?: PumpDraw; onReply: (reply: CostPumpPartReply) => void
}) {
  const [reply, setReply] = useState<CostPumpPartReply | null>(null)
  const [options, setOptions] = useState<CostOptions | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('') // a choice that could not be saved
  const [mesh, setMesh] = useState<CostMeshReply | null>(null) // kept while 2D and 3D are changed
  const id = useId()
  const trials = useTrials()
  const [pumpId, seq] = [pump.id, part.seq]

  useEffect(() => {
    let gone = false
    setError('')
    Promise.all([costApi.pumpPart(pumpId, seq), costApi.options()])
      .then(([found, all]) => { if (!gone) { setReply(found); setOptions(all) } })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The part can\'t be read right now.')) })
    return () => { gone = true }
  }, [pumpId, seq, tries])

  const choose = useCallback(async (choice: CostPumpChoice) => {
    setBusy(true)
    setProblem('')
    try {
      const found = await costApi.choosePart(pumpId, seq, choice)
      setReply(found)
      onReply(found)
    } catch (err) {
      if (!(err instanceof AuthError)) setProblem(problemText(err, 'That could not be saved - please try again.'))
    } finally {
      setBusy(false)
    }
  }, [pumpId, seq, onReply])

  if (error) {
    return <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>}>{error}</ErrorBox>
  }
  if (!reply || !options) {
    return (
      <>
        <span className="sr-only" role="status">Loading…</span>
        <Skeleton className="h-64 w-full rounded-xl" />
        <Skeleton className="h-48 w-full rounded-xl" />
      </>
    )
  }
  const row = reply.part // as saved: what "Change material or price" shows
  // with a trial price: the row on screen has its costs; its estimate comes with the part's own trial reply
  const shown = part.trial ? part : row
  const shownEstimate = part.trial ? trials?.part?.estimate ?? null : reply.estimate
  const to = (d: PumpDraw) => pumpPath(pumpId, seq, d)
  const estimate = reply.estimate
  const made = row.make_or_buy === 'make'
  const bought = row.make_or_buy === 'buy'
  const rate = options.materials.find((m) => m.grade === row.material_grade)
  const own = (mine: unknown, chosen: unknown) => (mine && mine === chosen ? "The item's own" : undefined)
  const ownRoute = options.routes.find((r) => r.route_id === row.own_route_id)
  return (
    <>
      <Section id="pump-part" icon={Shapes} title={row.name} note={row.item ? itemText(row.item) : 'No item chosen'}
        aside={<span className={ASIDE}><KindBadge part={row} />
          <span className="text-[13px] font-semibold text-heading tabular-nums">× {num(row.quantity, 0)} per pump</span>
          {draw && <ViewSwitch draw={draw} to={to} />}</span>}>
        {!draw ? (
          <>
            <ViewChoice views={reply.drawing.views} to={to} />
            {shown.unit_cost == null ? <MissingBox title="Not costed yet - this part still needs" missing={shown.needs} /> : shown.trial ? (
              <p className="m-0 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground" data-part-cost-line="">
                <TrialMark />
                <span>Your trial <b className="font-semibold text-heading tabular-nums">{paise(shown.unit_cost)}</b> each{shown.quantity > 1 && <>, <b className="font-semibold text-heading tabular-nums">{paise(shown.line_cost)}</b> in one pump</>}</span>
                <span>{trialSub(shown.unit_cost, shown.saved_unit_cost)}{shown.quantity > 1 && shown.saved_unit_cost != null && ' each'}</span>
              </p>
            ) : (
              <p className="m-0 text-[13px] text-muted-foreground" data-part-cost-line="">
                Estimated cost <b className="font-semibold text-heading tabular-nums">{paise(row.unit_cost)}</b> each{row.quantity > 1 && <>, <b className="font-semibold text-heading tabular-nums">{paise(row.line_cost)}</b> in one pump</>}
              </p>
            )}
            <TryPrice part={shown} />
          </>
        ) : (
          <PictureAndCost cost={<PartCostBox row={shown} estimate={shownEstimate} pumps={(part.trial ? pump : reply.pump).batch_qty} />}>
            {draw === '2d'
              ? <DrawingBox views={reply.drawing.views} code={row.name} loading={false} reason={reply.drawing.reason} size={sizeOf(row.geometry)} large />
              : <PartModel pumpId={pumpId} part={row} drawing={reply.drawing.views} reply={mesh} onReply={setMesh} />}
          </PictureAndCost>
        )}
      </Section>

      {draw && (
        <Fold key="details" id="cost-details" icon={Calculator} title="Cost details"
          note={bought ? 'The size and the weight' : 'How the cost is made up, the operations, the size and the weight'}>
          {shown.trial && <span className={cn(NOTE, 'flex flex-wrap items-center gap-2')}><TrialMark />{made ? 'This cost is worked out with your trial price' : `Your trial ${paise(shown.unit_cost)} each`}</span>}
          {made && shownEstimate?.ok && <Breakdown key={JSON.stringify(shownEstimate.inputs)} estimate={shownEstimate} modelTrained={!!options.model} title={shown.trial ? 'Your trial' : undefined} />}
          {!bought && <PartOperations operations={reply.operations} />}
          {made && <p className={cn(NOTE, 'm-0')}>The operations above are what the shape and the item need; the cost uses the chosen route.</p>}
          <GeometryTiles geometry={row.geometry} />
        </Fold>
      )}

      <Fold key="choices" id="choices" icon={SlidersHorizontal} title="Change material or price" startOpen={row.unit_cost == null}
        note="The item, Make or Buy, the material and the price. Your choices are saved as you make them">
        <div className="flex flex-col gap-4" aria-busy={busy || undefined}>
          <div className="grid grid-cols-1 items-start gap-3 @min-[620px]:grid-cols-2 @min-[1000px]:grid-cols-4">
            <label className={cn(LABEL, '@min-[1000px]:col-span-2')} htmlFor={`${id}-item`}>
              Item
              <select id={`${id}-item`} className={SELECT} value={row.item?.code ?? ''} onChange={(event) => void choose({ item_code: event.target.value })}>
                <option value="">No item</option>
                {row.item && !reply.pump.items.some((item) => item.code === row.item?.code) && <option value={row.item.code}>{itemText(row.item)}</option>}
                {reply.pump.items.map((item) => <option key={item.code} value={item.code}>{itemText(item)}</option>)}
              </select>
            </label>
            <MakeOrBuy value={row.make_or_buy} onChoose={(make_or_buy) => void choose({ make_or_buy })} />
            {reply.pump.source === 'files' && (
              <NumberField label="Quantity per pump" value={row.quantity} whole least={1}
                onSave={(value) => { if (value) void choose({ quantity: value }) }} />
            )}
          </div>
          {made && (
            <div className="grid grid-cols-1 items-start gap-3 @min-[620px]:grid-cols-2 @min-[1000px]:grid-cols-4" data-made-inputs="">
              <label className={LABEL} htmlFor={`${id}-material`}>
                Material
                <select id={`${id}-material`} className={SELECT} value={row.material_grade}
                  onChange={(event) => void choose({ material_grade: event.target.value })}>
                  {!row.own_material && <option value="">Choose a material</option>}
                  {row.material_grade && !rate && <option value={row.material_grade}>{row.material_grade} · no rate recorded</option>}
                  {options.materials.map((m) => <option key={m.grade} value={m.grade}>{materialText(m, row.form)}</option>)}
                </select>
                {own(row.own_material, row.material_grade) && <span className="text-xs font-normal text-muted-foreground">The item's own</span>}
              </label>
              <label className={LABEL} htmlFor={`${id}-route`}>
                Route
                <select id={`${id}-route`} className={SELECT} value={row.route_id == null ? '' : String(row.route_id)}
                  onChange={(event) => void choose({ route_id: event.target.value ? Number(event.target.value) : null })}>
                  {!ownRoute && <option value="">Choose a route</option>}
                  {options.routes.map((r) => <option key={r.route_id} value={String(r.route_id)}>{r.name}</option>)}
                </select>
                {own(row.own_route_id, row.route_id) && <span className="text-xs font-normal text-muted-foreground">The item's own</span>}
              </label>
              <NumberField label="Raw stock per part (kg, optional)" value={row.stock_weight_kg}
                hint={estimate?.material ? `Used now: ${num(estimate.material.weight_kg, 3)} kg (${estimate.material.weight_from})` : undefined}
                onSave={(value) => void choose({ stock_weight_kg: value })} />
              {row.price && (
                <div className="flex min-w-0 flex-col gap-1.5">
                  <NumberField label="Material price (INR/kg)" value={row.price.inr} found hint={PRICE_HINT}
                    onSave={(value) => void choose({ own_rate_inr_kg: value })} />
                  <PriceUnderField price={row.price} auto={row.auto_price} what={row.material_grade} disabled={busy}
                    onReset={() => void choose({ own_rate_inr_kg: null })} />
                </div>
              )}
            </div>
          )}
          {bought && (
            <div className="flex flex-wrap items-start gap-3" data-bought-inputs="">
              <div className="flex w-[230px] flex-col gap-1.5">
                <NumberField label="Unit price (INR)" value={row.unit_price} found hint={row.price ? PRICE_HINT : 'No price is known: type yours'}
                  onSave={(value) => void choose({ unit_price: value })} />
                <PriceUnderField price={row.price} auto={row.auto_price} what={row.name} disabled={busy}
                  onReset={() => void choose({ unit_price: null })} />
              </div>
              {row.pole_choice && !row.own_price && (
                <PoleChoice value={row.motor_poles ?? null} disabled={busy} onChoose={(motor_poles) => void choose({ motor_poles })} />
              )}
              <div className="w-[220px]">
                <NumberField label="Weight per piece (kg, optional)" value={row.unit_weight_kg} onSave={(value) => void choose({ unit_weight_kg: value })} />
              </div>
            </div>
          )}
          {problem && <ErrorBox>{problem}</ErrorBox>}
        </div>
      </Fold>
    </>
  )
}
