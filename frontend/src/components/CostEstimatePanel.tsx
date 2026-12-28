// 09-Dec: steps 2 and 3 of the Cost Estimator. 2. Cost breakdown: confirm the material (its INR/kg), the route (its
// operations) and the batch size, then Estimate: the material cost (weight, where the weight came from, the rate), each
// operation (setup minutes shared over the batch + run minutes, at its hourly rate), machining, the total per part and
// for the batch, the assumptions, and - when a model is trained - the model's machining prediction next to the rule's,
// with its mean error. When an input is missing the server says which (ok false) and the page lists them.
// 3. What-if: the same part at 2-3 batch sizes and / or a second material, side by side (one estimate each), with a
// small bar per case. The costing rule (plan): material = raw stock kg x INR/kg; operation = (setup min / batch + run
// min) / 60 x INR/h; total = material + machining; batch total = total x batch size.
// 22-Dec redesign (owner: KPI tiles and charts, not walls of text): the estimate is 5 tiles (total per part, batch
// total, material and machining with their share, the STEP-based ML estimate with its range) and 2 charts (the cost
// heads donut, machining minutes per operation); the calculation (material line, operation table, model line,
// assumptions) and the route's operations sit behind "Show ..." toggles. The what-if draws its cases as a stacked bar
// chart (material + machining per part) above the table. Every number still comes from /api/cost/estimate.
// 22-Dec (owner): a material is offered by its code AND name ("FC200 · Grey cast iron · INR 95.00/kg"), and only the
// materials our parts' raw materials are made of (usableMaterials; the part's own grade always stays).
import { ArrowRightLeft, Calculator, Cpu } from 'lucide-react'
import { type FormEvent, useEffect, useId, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { costApi } from '../costApi'
import type { CostEstimate, CostEstimateRequest, CostMaterial, CostOptions, CostPart, CostPrice, CostRoute } from '../costTypes'
import {
  CAPTION, type CostChartSpec, ChartCard, ErrorBox, FoldButton, KpiTile, LABEL, MissingBox, NOTE, NUM, SELECT, Section, num, paise,
} from './costShared'
import { OurRate, PriceLabel, PriceNotes, PriceUnderField } from './costPrice'
import { type Subject, geometryOf, partOf, usableParts } from './CostPartPicker'
import { cleanText } from './lifecycleData'

/** What the estimate is for, in the request's words (the geometry and its SAP code, when it has one). */
function subjectRequest(subject: Subject): Pick<CostEstimateRequest, 'product_code' | 'geometry'> {
  return { geometry: subject.geometry, ...(subject.productCode ? { product_code: subject.productCode } : {}) }
}

/** 23-Dec: a grade costs another price per kg as a bar, a plate or a casting: `form` = the part's stock form. */
export const materialPrice = (m: CostMaterial, form = '') => m.prices?.[form]?.inr ?? m.inr_per_kg
export const materialText = (m: CostMaterial, form = '') =>
  [m.grade, cleanText(m.description ?? ''), `${paise(materialPrice(m, form))}/kg`].filter(Boolean).join(' · ')

/** 22-Dec: the materials our parts' raw materials are made of (+ the part's own grade); all of them when no part
 * says its raw material (an older server) or none matches, so the list is never empty. */
export function usableMaterials(materials: CostMaterial[], parts: CostPart[], part: CostPart | null): CostMaterial[] {
  if (!parts.some((p) => p.raw_material)) return materials
  const grades = new Set(usableParts(parts).map((p) => (p.raw_material?.grade || p.material_grade || '').toUpperCase()))
  if (part?.material_grade) grades.add(part.material_grade.toUpperCase())
  const used = materials.filter((m) => grades.has(m.grade.toUpperCase()))
  return used.length ? used : materials
}

/** A whole number of parts from a field (0 when not one). */
const batchNumber = (text: string) => (/^\s*\d+\s*$/.test(text) ? Number(text) : 0)

// ------------------------------------------------------------------------------------------------ the breakdown

/** The route's operations (its standard times) - folded away until asked for. */
function RouteOperations({ route }: { route: CostRoute }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  return (
    <div className="flex flex-col gap-2" data-route-operations="">
      <FoldButton open={open} controls={`${id}-ops`} onToggle={() => setOpen(!open)}
        what={`the route's ${route.operations.length} operation${route.operations.length === 1 ? '' : 's'}`} />
      {open && (
        <div id={`${id}-ops`} className="flex flex-col gap-1.5">
          <span className={CAPTION}>Rule-Based Cost · the route's standard times</span>
          <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">Rate per hour <OurRate /></span>
          <div className="overflow-x-auto rounded-lg border border-border">
            <Table aria-label={`Operations of ${route.name}`} className="text-[12.5px]">
              <TableHeader>
                <TableRow>
                  <TableHead>#</TableHead>
                  <TableHead>Operation</TableHead>
                  <TableHead>Work centre</TableHead>
                  <TableHead className="text-right">Setup min / batch</TableHead>
                  <TableHead className="text-right">Run min / part</TableHead>
                  <TableHead className="text-right">Rate / hour</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {route.operations.map((op) => (
                  <TableRow key={op.seq}>
                    <TableCell className="tabular-nums">{op.seq}</TableCell>
                    <TableCell className="font-medium text-heading">{op.operation}</TableCell>
                    <TableCell>{op.work_centre}</TableCell>
                    <TableCell className={NUM}>{num(op.setup_min_per_batch)}</TableCell>
                    <TableCell className={NUM}>{num(op.run_min_per_part)}</TableCell>
                    <TableCell className={NUM}>{paise(op.hourly_rate_inr)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </div>
      )}
    </div>
  )
}

/** A share of the cost per part: "42.5 % of the cost" ('' when it can't be said). */
function shareText(part: number | null | undefined, total: number | null | undefined): string {
  if (part == null || total == null || !Number.isFinite(part) || !Number.isFinite(total) || total <= 0) return ''
  return `${num((part / total) * 100, 1)} % of the cost`
}

/** 22-Dec: the cost heads of one part as a donut: the material, then each operation (the estimate's own amounts). */
export function costHeadsChart(estimate: CostEstimate): CostChartSpec | null {
  const slices = [
    ...(estimate.material && Number.isFinite(estimate.material.cost_per_part)
      ? [{ label: `Material (${estimate.material.grade})`, value: estimate.material.cost_per_part, basis: 'estimated' as const }] : []),
    ...estimate.operations.filter((op) => Number.isFinite(op.cost_per_part))
      .map((op) => ({ label: op.operation, value: op.cost_per_part, basis: 'estimated' as const })),
  ].filter((x) => x.value > 0)
  if (!slices.length) return null
  return { key: 'cost-heads', type: 'donut', title: 'Cost per part by head', unit: 'inr', basis: 'estimated', slices, total: estimate.total_per_part }
}

/** 22-Dec: the machining minutes per part of each operation: its setup shared over the batch + its run time. */
export function operationTimeChart(estimate: CostEstimate): CostChartSpec | null {
  const ops = estimate.operations
  if (!ops.length) return null
  const n = estimate.batch_qty > 0 ? estimate.batch_qty : 1
  const round = (v: number) => Math.round(v * 100) / 100
  return {
    key: 'operation-time', type: 'bars', title: 'Machining minutes per part by operation', unit: 'min', basis: 'estimated',
    horizontal: true, stacked: true, categories: ops.map((op) => op.operation), keys: ops.map((op) => String(op.seq)),
    series: [
      { name: `Setup (shared over ${num(n, 0)} parts)`, basis: 'estimated', values: ops.map((op) => round(op.setup_min_per_batch / n)) },
      { name: 'Run', basis: 'estimated', values: ops.map((op) => round(op.run_min_per_part)) },
    ],
  }
}

/** The ML tile's line: its range (± its held-out error) and the difference to the rule's machining. */
function mlSub(model: NonNullable<CostEstimate['model']>, rule: number | null): string {
  const value = model.machining_per_part as number
  const bits: string[] = []
  if (model.mae_inr_per_part != null) {
    bits.push(`range ${paise(Math.max(0, value - model.mae_inr_per_part))} – ${paise(value + model.mae_inr_per_part)}`)
  }
  if (rule != null) {
    const diff = value - rule
    bits.push(Math.abs(diff) < 0.005 ? 'same as the rule' : `${diff > 0 ? '+' : '−'}${paise(Math.abs(diff))} vs the rule`)
  }
  return bits.join(' · ')
}

/** The calculation behind the tiles (folded away): the material line, each operation, the model, the assumptions. */
function Calculation({ estimate }: { estimate: CostEstimate }) {
  const material = estimate.material
  const model = estimate.model
  const rule = estimate.machining_per_part
  const diff = model?.machining_per_part != null && rule != null ? model.machining_per_part - rule : null
  return (
    <div className="flex min-w-0 flex-col gap-4" data-calculation="">
      {material && (
        <p className="m-0 text-[13px] text-foreground" data-material-line="">
          <span className="font-semibold text-heading">Material:</span>{' '}
          {num(material.weight_kg, 6)} kg ({material.weight_from}) × {paise(material.inr_per_kg)}/kg ={' '}
          <b className="tabular-nums">{paise(material.cost_per_part)}</b> per part
        </p>
      )}

      {estimate.operations.length > 0 && (
        <div className="flex flex-col gap-1.5" data-rule-based="">
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span className="text-[13px] font-semibold text-heading">Rule-Based Cost</span>
            <span className={NOTE} data-rule-formula="">per operation: (Setup / Batch + Run) × Hourly Rate ÷ 60 · machining = the sum of the operations</span>
          </div>
          <div className="overflow-x-auto rounded-lg border border-border">
            <Table aria-label="Machining by operation" className="text-[12.5px]">
              <TableHeader>
                <TableRow>
                  <TableHead>#</TableHead>
                  <TableHead>Operation</TableHead>
                  <TableHead className="text-right">Setup min / batch</TableHead>
                  <TableHead className="text-right">Setup / part</TableHead>
                  <TableHead className="text-right">Run min / part</TableHead>
                  <TableHead className="text-right">Rate / hour</TableHead>
                  <TableHead className="text-right">Cost / part</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {estimate.operations.map((op) => (
                  <TableRow key={op.seq} data-operation={op.seq}>
                    <TableCell className="tabular-nums">{op.seq}</TableCell>
                    <TableCell className="min-w-[150px]">
                      <div className="font-medium text-heading">{op.operation}</div>
                      <div className="text-[11px] text-muted-foreground">{op.work_centre}</div>
                    </TableCell>
                    <TableCell className={NUM}>{num(op.setup_min_per_batch)}</TableCell>
                    <TableCell className={NUM} title="The setup cost shared over the batch">{paise(op.setup_share_per_part)}</TableCell>
                    <TableCell className={NUM}>{num(op.run_min_per_part)}</TableCell>
                    <TableCell className={NUM}>{paise(op.hourly_rate_inr)}</TableCell>
                    <TableCell className={cn(NUM, 'font-semibold text-heading')}>{paise(op.cost_per_part)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
              <tfoot>
                <TableRow>
                  <TableCell colSpan={6} className="font-semibold text-heading">Machining per part</TableCell>
                  <TableCell className={cn(NUM, 'font-semibold text-heading')}>{paise(estimate.machining_per_part)}</TableCell>
                </TableRow>
              </tfoot>
            </Table>
          </div>
        </div>
      )}

      {model && (
        <div className="flex items-start gap-2 rounded-lg border border-border bg-info-soft px-3.5 py-2.5 text-[13px]" data-model-line="">
          <Cpu aria-hidden="true" className="mt-0.5 size-4 flex-none text-info" />
          <div className="flex min-w-0 flex-col gap-1">
            <span className="font-semibold text-heading">{model.label || 'STEP-Based ML Estimate'}</span>
            {model.machining_per_part != null && (
              <div>
                Machining <b className="tabular-nums" data-ml-value="">{paise(model.machining_per_part)}</b> per part
                {rule != null && <> · Rule-Based Cost machining {paise(rule)}{diff != null && Math.abs(diff) >= 0.005
                  ? ` (${diff > 0 ? '+' : '−'}${paise(Math.abs(diff))})` : ''}</>}
                {model.mae_inr_per_part != null && <> · held-out error ±{paise(model.mae_inr_per_part)} per part</>}
              </div>
            )}
            {cleanText(model.note) && <div className={NOTE}>{cleanText(model.note)}</div>}
          </div>
        </div>
      )}

      {estimate.assumptions.length > 0 && (
        <div className="flex flex-col gap-1">
          <span className={CAPTION}>Assumptions</span>
          <ul className="m-0 list-disc pl-5 text-[12.5px] leading-relaxed text-muted-foreground" aria-label="Assumptions">
            {estimate.assumptions.map(cleanText).filter(Boolean).map((a) => <li key={a}>{a}</li>)}
          </ul>
        </div>
      )}
    </div>
  )
}

/** 22-Dec: the estimate as KPI tiles and two charts; the calculation itself behind "Show how it was calculated". */
export function Breakdown({ estimate, modelTrained = true, title = 'Estimate' }: { estimate: CostEstimate; modelTrained?: boolean; title?: string }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  if (!estimate.ok) {
    return (
      <MissingBox title="An estimate needs more inputs" missing={estimate.missing}>
        <p className="m-0 mt-1.5 text-[12.5px] text-muted-foreground">
          Add them to the part (an approved drawing, the material and its rate, a route), or choose them above.
        </p>
      </MissingBox>
    )
  }
  const material = estimate.material
  const model = estimate.model
  const total = estimate.total_per_part
  const ops = estimate.operations.length
  const mlMissing = !model
    ? (modelTrained ? 'the model gave no estimate for this part' : 'no machining-cost model is trained yet')
    : model.machining_per_part == null ? (cleanText(model.note) || 'the model gave no estimate for this part') : undefined
  return (
    <div className="flex min-w-0 flex-col gap-4" data-breakdown="">
      <h3 className="m-0 text-[14px] font-semibold text-heading">{title}</h3>
      <div className="grid grid-cols-1 gap-3 @min-[520px]:grid-cols-2 @min-[900px]:grid-cols-3 @min-[1200px]:grid-cols-5">
        <KpiTile label="Total per part" value={paise(total)} sub="material + machining" strong
          missing={total == null ? 'the server gave no total' : undefined} />
        <KpiTile label="Total for the batch" value={paise(estimate.batch_total)}
          sub={`${paise(total)} × ${num(estimate.batch_qty, 0)} parts`} strong
          missing={estimate.batch_total == null ? 'the server gave no batch total' : undefined} />
        <KpiTile label="Material per part" value={paise(material?.cost_per_part)}
          sub={material ? [material.grade, shareText(material.cost_per_part, total)].filter(Boolean).join(' · ') : undefined}
          missing={material ? undefined : 'the estimate has no material cost'} />
        <KpiTile label="Machining per part" value={paise(estimate.machining_per_part)}
          sub={[`${ops} operation${ops === 1 ? '' : 's'}`, shareText(estimate.machining_per_part, total)].filter(Boolean).join(' · ')}
          missing={estimate.machining_per_part == null ? 'the estimate has no machining cost' : undefined} />
        <KpiTile label={model?.label || 'STEP-Based ML Estimate'} data-ml-tile=""
          value={model?.machining_per_part != null ? paise(model.machining_per_part) : undefined}
          sub={model?.machining_per_part != null ? `machining per part · ${mlSub(model, estimate.machining_per_part)}` : undefined}
          missing={mlMissing} />
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[12.5px] text-muted-foreground" data-estimate-prices="">
        {material?.price && (
          <span className="flex flex-wrap items-center gap-1.5">
            {material.grade} {paise(material.inr_per_kg)}/kg <PriceLabel price={material.price} what={material.grade} /><PriceNotes price={material.price} />
          </span>
        )}
        {ops > 0 && <span className="flex flex-wrap items-center gap-1.5">Machine rates per hour <OurRate /></span>}
      </div>
      <div className="grid grid-cols-1 gap-3 @min-[900px]:grid-cols-2">
        <ChartCard title="Cost per part by head" chart={costHeadsChart(estimate)} missing="the estimate has no cost heads" />
        <ChartCard title="Machining minutes per part by operation" chart={operationTimeChart(estimate)}
          missing="the route has no operations" height={Math.max(160, ops * 34 + 50)} />
      </div>
      <FoldButton open={open} what="how it was calculated" controls={`${id}-calc`} onToggle={() => setOpen(!open)} />
      {open && <div id={`${id}-calc`}><Calculation estimate={estimate} /></div>}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ what-if

type Base = Omit<CostEstimateRequest, 'material_grade' | 'batch_qty'>
interface Case { material: string; batch: number; estimate: CostEstimate }

/** 22-Dec: the what-if cases as stacked bars: material + machining per part, one bar per material and batch size. */
export function whatIfChart(priced: Case[]): CostChartSpec | null {
  if (!priced.length) return null
  return {
    key: 'whatif', type: 'bars', title: 'Cost per part by case', unit: 'inr', basis: 'estimated', horizontal: false, stacked: true,
    categories: priced.map((c) => `${c.material} · ${num(c.batch, 0)} parts`), keys: priced.map((c) => `${c.material}-${c.batch}`),
    series: [
      { name: 'Material', basis: 'estimated', values: priced.map((c) => c.estimate.material?.cost_per_part ?? null) },
      { name: 'Machining', basis: 'estimated', values: priced.map((c) => c.estimate.machining_per_part ?? null) },
    ],
  }
}

function WhatIf({ base, material, batch, materials, form, onDone }: {
  base: Base; material: string; batch: number; form: string
  materials: CostMaterial[]; onDone: () => void
}) {
  const [sizes, setSizes] = useState<string[]>([String(batch), String(batch === 100 ? 20 : 100), ''])
  const [second, setSecond] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [cases, setCases] = useState<Case[] | null>(null)
  const id = useId()

  async function compare(event: FormEvent) {
    event.preventDefault()
    const batches = [...new Set(sizes.map(batchNumber).filter((n) => n > 0))]
    if (sizes.some((s) => s.trim() && !batchNumber(s))) {
      setError('A batch size must be a whole number of parts above 0.')
      return
    }
    if (!batches.length) {
      setError('Type at least one batch size.')
      return
    }
    const grades = second && second !== material ? [material, second] : [material]
    setBusy(true)
    setError('')
    try {
      const wanted = grades.flatMap((grade) => batches.map((n) => ({ grade, n })))
      const replies = await Promise.all(wanted.map(({ grade, n }) =>
        // a typed price per kg is the first material's only
        costApi.estimate({ ...base, ...(grade === material ? {} : { inr_per_kg: undefined }), material_grade: grade, batch_qty: n })))
      setCases(wanted.map(({ grade, n }, i) => ({ material: grade, batch: n, estimate: replies[i] })))
      onDone()
    } catch (err) {
      if (!(err instanceof AuthError)) setError(problemText(err, 'The comparison could not be made - please try again.'))
    } finally {
      setBusy(false)
    }
  }

  const priced = (cases ?? []).filter((c) => c.estimate.ok && c.estimate.total_per_part != null)
  const first = priced[0]?.estimate.total_per_part ?? null

  return (
    <div className="flex min-w-0 flex-col gap-4" data-whatif="">
      <form onSubmit={compare} noValidate className="flex flex-col gap-3" aria-label="What-if">
        <div className="grid grid-cols-1 gap-3 @min-[520px]:grid-cols-2 @min-[860px]:grid-cols-4">
          {sizes.map((size, i) => (
            <label key={i} className={LABEL} htmlFor={`${id}-size-${i}`}>
              {i === 2 ? 'Batch size 3 (optional)' : `Batch size ${i + 1}`}
              <Input id={`${id}-size-${i}`} type="number" min="1" step="1" inputMode="numeric" value={size}
                onChange={(event) => setSizes(sizes.map((s, j) => (j === i ? event.target.value : s)))} />
            </label>
          ))}
          <label className={LABEL} htmlFor={`${id}-second`}>
            Second material (optional)
            <select id={`${id}-second`} className={SELECT} value={second} onChange={(event) => setSecond(event.target.value)}>
              <option value="">Only {material}</option>
              {materials.filter((m) => m.grade !== material).map((m) => <option key={m.grade} value={m.grade}>{materialText(m, form)}</option>)}
            </select>
          </label>
        </div>
        {error && <ErrorBox>{error}</ErrorBox>}
        <Button type="submit" size="sm" variant="outline" className="self-start" disabled={busy} aria-busy={busy || undefined}>
          <ArrowRightLeft aria-hidden="true" />{busy ? 'Comparing…' : 'Compare'}
        </Button>
      </form>

      {cases && (
        <>
          <ChartCard title="Cost per part by case" chart={whatIfChart(priced)} missing="no case could be estimated"
            height={Math.max(200, priced.length * 20 + 160)} />
          <div className="overflow-x-auto rounded-lg border border-border">
            <Table aria-label="What-if comparison" className="text-[12.5px]">
              <TableHeader>
                <TableRow>
                  <TableHead>Material</TableHead>
                  <TableHead className="text-right">Batch</TableHead>
                  <TableHead className="text-right">Material / part</TableHead>
                  <TableHead className="text-right">Machining / part</TableHead>
                  <TableHead className="text-right">Total / part</TableHead>
                  <TableHead className="text-right">vs first</TableHead>
                  <TableHead className="text-right">Batch total</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {cases.map((c) => {
                  const e = c.estimate
                  const diff = e.ok && e.total_per_part != null && first != null ? e.total_per_part - first : null
                  return (
                    <TableRow key={`${c.material}-${c.batch}`} data-case={`${c.material}-${c.batch}`}>
                      <TableCell className="font-medium text-heading">{c.material}</TableCell>
                      <TableCell className={NUM}>{num(c.batch, 0)}</TableCell>
                      {e.ok ? (
                        <>
                          <TableCell className={NUM}>{paise(e.material?.cost_per_part)}</TableCell>
                          <TableCell className={NUM}>{paise(e.machining_per_part)}</TableCell>
                          <TableCell className={cn(NUM, 'font-semibold text-heading')}>{paise(e.total_per_part)}</TableCell>
                          <TableCell className={cn(NUM, diff != null && diff < 0 && 'text-success', diff != null && diff > 0 && 'text-destructive')}>
                            {diff == null || Math.abs(diff) < 0.005 ? '-' : `${diff > 0 ? '+' : '−'}${paise(Math.abs(diff))}`}
                          </TableCell>
                          <TableCell className={NUM}>{paise(e.batch_total)}</TableCell>
                        </>
                      ) : (
                        <TableCell colSpan={5} className="text-warning">Missing: {e.missing.join(', ') || 'inputs'}</TableCell>
                      )}
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        </>
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the panel

interface PanelProps {
  subject: Subject
  parts: CostPart[]
  options: CostOptions
  onEstimated: () => void // an estimate was saved: read the recent estimates again
  /** 16-Dec: the chosen material and the typed raw stock weight, as they change - step 1 shows the weights with them */
  onInputs?: (inputs: { material: string; stockKg: number | null }) => void
}

/** 16-Dec: a catalog part's default route: its own, else the route of its part type (shaft / rotor, cover plate /
 * casing - from the part's description, never from its material). */
export function defaultRouteId(part: CostPart | null, routes: CostRoute[]): string {
  if (!part) return ''
  if (part.route_id != null && routes.some((r) => r.route_id === part.route_id)) return String(part.route_id)
  const text = part.description.toLowerCase()
  const family = /shaft/.test(text) ? 'shaft' : /casing|housing/.test(text) ? 'casing' : /rotor|cover|plate/.test(text) ? 'rotor' : ''
  const route = family ? routes.find((r) => (r.part_family ?? '').toLowerCase().startsWith(family)) : undefined
  return route ? String(route.route_id) : ''
}

/** 16-Dec: a catalog part's default material: its own grade, else the grade named in its description (FC200 in
 * "Shaft FC200 type 2"). */
export function defaultMaterial(part: CostPart | null, grades: string[]): string {
  if (!part) return ''
  if (grades.includes(part.material_grade)) return part.material_grade
  return grades.find((g) => new RegExp(`\\b${g}\\b`, 'i').test(part.description)) ?? ''
}

function OverriddenBadge() {
  return <Badge variant="secondary" className="ml-1.5 text-[10.5px] font-normal" data-overridden="">Overridden from part default</Badge>
}

/** A price typed on the page, not saved yet. */
export const OWN_PRICE = (inr: number): CostPrice => ({ kind: 'own', label: 'Your price', inr, notes: [], sources: [] })

/** Steps 2 and 3 for one subject (the page gives it a new key for each subject, so the fields start afresh). */
export default function CostEstimatePanel({ subject, parts, options, onEstimated, onInputs }: PanelProps) {
  const part = partOf(subject, parts)
  const geometry = geometryOf(subject)
  const grades = options.materials.map((m) => m.grade)
  const partMaterial = defaultMaterial(part, grades)
  const partRoute = defaultRouteId(part, options.routes)
  const offered = usableMaterials(options.materials, parts, part)
  const [material, setMaterial] = useState(partMaterial)
  const [routeId, setRouteId] = useState(partRoute)
  const [batch, setBatch] = useState('20')
  const [stock, setStock] = useState(() => (geometry?.stock_weight_kg != null ? String(geometry.stock_weight_kg) : ''))
  const [ownPrice, setOwnPrice] = useState('') // 23-Dec: the person's own INR/kg, for this estimate only
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [needs, setNeeds] = useState<string[]>([])
  const [done, setDone] = useState<{ estimate: CostEstimate; base: Base; material: string; batch: number } | null>(null)
  const id = useId()

  const route = options.routes.find((r) => String(r.route_id) === routeId) ?? null
  useEffect(() => {
    const kg = stock.trim() ? Number(stock) : NaN
    onInputs?.({ material, stockKg: Number.isFinite(kg) && kg > 0 ? kg : null })
  }, [material, stock, onInputs])
  const chosenMaterial = options.materials.find((m) => m.grade === material) ?? null
  const form = part?.raw_material?.form ?? ''
  const found = chosenMaterial?.prices?.[form] ?? null // null: a material without prices, or an older server
  const own = ownPrice.trim() ? Number(ownPrice) : null

  async function estimate(event: FormEvent) {
    event.preventDefault()
    const n = batchNumber(batch)
    const stockKg = stock.trim() ? Number(stock) : null
    const missing = [
      ...(material ? [] : ['a material']),
      ...(route ? [] : ['a route']),
      ...(n > 0 ? [] : ['a batch size (a whole number above 0)']),
      ...(own === null || (Number.isFinite(own) && own > 0) ? [] : ['a material price above 0 (or leave it empty)']),
      ...(stockKg === null || (Number.isFinite(stockKg) && stockKg > 0) ? [] : ['a raw stock weight above 0 (or leave it empty)']),
    ]
    setNeeds(missing)
    if (missing.length || !route) return
    const base = { ...subjectRequest(subject), route_id: route.route_id, ...(stockKg ? { stock_weight_kg: stockKg } : {}), ...(own ? { inr_per_kg: own } : {}) }
    setBusy(true)
    setError('')
    try {
      const reply = await costApi.estimate({ ...base, material_grade: material, batch_qty: n })
      setDone({ estimate: reply, base, material, batch: n })
      onEstimated()
    } catch (err) {
      if (!(err instanceof AuthError)) setError(problemText(err, 'The estimate could not be made - please try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Section id="breakdown" step={2} icon={Calculator} title="Cost breakdown"
        note="Confirm the material, the manufacturing route and the batch size - the estimate is in INR, per part and for the batch">
        <form onSubmit={estimate} noValidate className="flex flex-col gap-3" aria-label="Cost inputs">
          <div className="grid grid-cols-1 items-start gap-3 @min-[520px]:grid-cols-2 @min-[900px]:grid-cols-3">
            <label className={LABEL} htmlFor={`${id}-material`}>
              <span>Material{part && partMaterial && material && material !== partMaterial && <OverriddenBadge />}</span>
              <select id={`${id}-material`} className={SELECT} value={material}
                onChange={(event) => { setMaterial(event.target.value); setOwnPrice('') }}>
                <option value="">Choose a material</option>
                {offered.map((m) => <option key={m.grade} value={m.grade}>{materialText(m, form)}</option>)}
              </select>
            </label>
            <label className={LABEL} htmlFor={`${id}-route`}>
              <span>Route{part && partRoute && routeId && routeId !== partRoute && <OverriddenBadge />}</span>
              <select id={`${id}-route`} className={SELECT} value={routeId} onChange={(event) => setRouteId(event.target.value)}>
                <option value="">Choose a route</option>
                {options.routes.map((r) => (
                  <option key={r.route_id} value={String(r.route_id)}>{r.name}</option>
                ))}
              </select>
            </label>
            <label className={LABEL} htmlFor={`${id}-batch`}>
              Batch size (parts)
              <Input id={`${id}-batch`} type="number" min="1" step="1" inputMode="numeric" value={batch}
                onChange={(event) => setBatch(event.target.value)} />
            </label>
            <label className={LABEL} htmlFor={`${id}-stock`}>
              Raw stock weight per part (kg, optional)
              <Input id={`${id}-stock`} type="number" min="0" step="any" inputMode="decimal" value={stock}
                placeholder="from the part" onChange={(event) => setStock(event.target.value)} />
            </label>
            {found && (
              <div className="flex min-w-0 flex-col gap-1.5" data-material-price="">
                <label className={LABEL} htmlFor={`${id}-price`}>
                  Your material price (INR/kg, optional)
                  <Input id={`${id}-price`} type="number" min="0" step="any" inputMode="decimal" value={ownPrice}
                    placeholder={String(found.inr)} aria-describedby={`${id}-price-hint`} onChange={(event) => setOwnPrice(event.target.value)} />
                  <span id={`${id}-price-hint`} className="text-xs font-normal text-muted-foreground">Used for this estimate only</span>
                </label>
                <PriceUnderField price={own ? OWN_PRICE(own) : found} auto={found} what={material} onReset={() => setOwnPrice('')} />
              </div>
            )}
          </div>
          {chosenMaterial && (
            <p className={cn(NOTE, 'm-0')} data-material-rate="">
              {chosenMaterial.grade}: {paise(materialPrice(chosenMaterial, form))}/kg{chosenMaterial.rate_date && !found ? ` as of ${chosenMaterial.rate_date}` : ''}
              {' '}· density {num(chosenMaterial.density_g_cm3, 3)} g/cm³
            </p>
          )}
          {route && (route.operations.length ? <RouteOperations route={route} /> : (
            <p className={cn(NOTE, 'm-0')}>This route has no operations yet.</p>
          ))}
          {needs.length > 0 && <MissingBox title="Before estimating, choose" missing={needs} />}
          {error && <ErrorBox>{error}</ErrorBox>}
          <Button type="submit" className="self-start" disabled={busy} aria-busy={busy || undefined}>
            <Calculator aria-hidden="true" />{busy ? 'Estimating…' : 'Estimate'}
          </Button>
        </form>
        {done && <Breakdown estimate={done.estimate} modelTrained={!!options.model} />}
      </Section>

      {done?.estimate.ok && (
        <Section id="whatif" step={3} icon={ArrowRightLeft} title="What-if comparison"
          note="The same part and route at other batch sizes, or in a second material - see how the cost per part changes">
          <WhatIf key={`${done.material}-${done.batch}-${JSON.stringify(done.base)}`} base={done.base} material={done.material}
            batch={done.batch} form={form} materials={offered} onDone={onEstimated} />
        </Section>
      )}
    </>
  )
}
