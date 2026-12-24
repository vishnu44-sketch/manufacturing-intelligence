// 23-Dec: one part of a whole pump (/cost/pump/<id>/parts/<n>): its views and 3D model, its geometry, what it is (the
// item), Make or Buy with the material, route and raw stock or the price, its operations and its cost. A choice is saved
// at once (a number when it is left) and the server works the cost out again: POST /api/cost/pumps/<id>/parts/<n>.
// The batch of a made part = the pumps made together x how often it is in the pump.
import { Box, Calculator, Shapes, SlidersHorizontal } from 'lucide-react'
import { useCallback, useEffect, useId, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { costApi } from '../costApi'
import type { CostOptions, CostPump, CostPumpChoice, CostPumpPart, CostPumpPartReply } from '../costTypes'
import { DesignPopup } from './CostDesignView'
import { Breakdown, materialText } from './CostEstimatePanel'
import { GeometryTiles } from './CostPartPicker'
import { sizeOf } from './costDims'
import { DrawingBox, PartOperations } from './costInsights'
import { KindBadge, MakeOrBuy, NumberField, itemText } from './costPumpShared'
import { PoleChoice, PriceUnderField } from './costPrice'
import { ErrorBox, KpiTile, LABEL, MissingBox, NOTE, SELECT, Section, TILE_GRID, num, paise } from './costShared'

const PRICE_HINT = 'Type your own price over it; it is kept for this part of this pump'

export default function CostPumpPartPage({ pump, part, onReply }: {
  pump: CostPump; part: CostPumpPart; onReply: (reply: CostPumpPartReply) => void
}) {
  const [reply, setReply] = useState<CostPumpPartReply | null>(null)
  const [options, setOptions] = useState<CostOptions | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('') // a choice that could not be saved
  const [design, setDesign] = useState(false)
  const id = useId()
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
  const row = reply.part
  const estimate = reply.estimate
  const made = row.make_or_buy === 'make'
  const bought = row.make_or_buy === 'buy'
  const rate = options.materials.find((m) => m.grade === row.material_grade)
  const own = (mine: unknown, chosen: unknown) => (mine && mine === chosen ? "The item's own" : undefined)
  const ownRoute = options.routes.find((r) => r.route_id === row.own_route_id)
  return (
    <>
      <Section id="pump-part" icon={Shapes} title={row.name} note={row.item ? itemText(row.item) : 'No item chosen'}
        aside={<span className="flex items-center gap-2"><KindBadge part={row} />
          <span className="text-[13px] font-semibold text-heading tabular-nums">× {num(row.quantity, 0)} per pump</span></span>}>
        <DrawingBox views={reply.drawing.views} code={row.name} loading={false} reason={reply.drawing.reason} size={sizeOf(row.geometry)}>
          <Button type="button" variant="outline" className="h-11 gap-2 self-start" onClick={() => setDesign(true)} data-design-open="">
            <Box aria-hidden="true" className="size-4" />View in 3D
          </Button>
        </DrawingBox>
        {design && (
          <DesignPopup code={row.name} load={() => costApi.pumpPartMesh(pumpId, seq)} views={reply.drawing.views}
            size={sizeOf(row.geometry)} onClose={() => setDesign(false)} />
        )}
        <GeometryTiles geometry={row.geometry} />
      </Section>

      <Section id="pump-choices" icon={SlidersHorizontal} title="What it is and how it is made"
        note="Your choices are saved as you make them">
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
      </Section>

      <Section id="pump-part-cost" icon={Calculator} title={bought ? 'Bought part' : 'Estimated cost'}
        note={`${num(reply.pump.batch_qty, 0)} pumps × ${num(row.quantity, 0)} per pump = a batch of ${num(row.batch, 0)}`}>
        {row.unit_cost == null && !made ? (
          <MissingBox title="Not costed yet - this part still needs" missing={row.needs} />
        ) : (
          <>
            {row.unit_cost != null && (bought || row.quantity > 1) && (
              <div className={TILE_GRID} data-part-line="">
                <KpiTile label="Cost per piece" value={paise(row.unit_cost)} sub={made ? 'material + machining' : 'bought'} />
                <KpiTile label="In one pump" strong value={paise(row.line_cost)} sub={`${paise(row.unit_cost)} × ${num(row.quantity, 0)}`} />
              </div>
            )}
            {made && estimate && <Breakdown key={JSON.stringify(estimate.inputs)} estimate={estimate} modelTrained={!!options.model} />}
          </>
        )}
        {!bought && <PartOperations operations={reply.operations} />}
        {made && <p className={cn(NOTE, 'm-0')}>The operations above are what the shape and the item need; the cost uses the chosen route.</p>}
      </Section>
    </>
  )
}
