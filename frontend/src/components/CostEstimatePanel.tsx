// 09-Dec: steps 2 and 3 of the Cost Estimator. 2. Cost breakdown: confirm the material (its INR/kg), the route (its
// operations) and the batch size, then Estimate: the material cost (weight, where the weight came from, the rate), each
// operation (setup minutes shared over the batch + run minutes, at its hourly rate), machining, the total per part and
// for the batch, the assumptions, and - when a model is trained - the model's machining prediction next to the rule's,
// with its mean error. When an input is missing the server says which (ok false) and the page lists them.
// 3. What-if: the same part at 2-3 batch sizes and / or a second material, side by side (one estimate each), with a
// small bar per case. The costing rule (plan): material = raw stock kg x INR/kg; operation = (setup min / batch + run
// min) / 60 x INR/h; total = material + machining; batch total = total x batch size.
import { ArrowRightLeft, Calculator, Cpu, Info } from 'lucide-react'
import { type FormEvent, useEffect, useId, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { costApi } from '../costApi'
import type { CostEstimate, CostEstimateRequest, CostMaterial, CostOptions, CostPart, CostRoute } from '../costTypes'
import { CAPTION, ErrorBox, LABEL, MissingBox, NOTE, NUM, SELECT, Section, num, paise } from './costShared'
import { type Subject, geometryOf, partOf } from './CostPartPicker'
import { UsedInLine } from './costProductLink'

/** What the estimate is for, in the request's words (a saved part by its id, else the geometry and its SAP code). */
function subjectRequest(subject: Subject): Pick<CostEstimateRequest, 'part_id' | 'product_code' | 'geometry'> {
  if (subject.kind === 'part') return { part_id: subject.part.part_id }
  return { geometry: subject.geometry, ...(subject.productCode ? { product_code: subject.productCode } : {}) }
}

const materialText = (m: CostMaterial) => `${m.grade} · ${paise(m.inr_per_kg)}/kg${m.simulated ? ' (simulated)' : ''}`

/** A whole number of parts from a field (0 when not one). */
const batchNumber = (text: string) => (/^\s*\d+\s*$/.test(text) ? Number(text) : 0)

// ------------------------------------------------------------------------------------------------ the breakdown

function Tile({ label, value, sub, strong }: { label: string; value: string; sub?: string; strong?: boolean }) {
  return (
    <div className={cn('flex min-w-0 flex-col gap-0.5 rounded-lg border px-3.5 py-3',
      strong ? 'border-primary/30 bg-primary-soft' : 'border-border bg-muted')} data-tile={label}>
      <span className={CAPTION}>{label}</span>
      <span className="mt-1 text-[22px] leading-tight font-semibold text-heading tabular-nums">{value}</span>
      {sub && <span className="text-xs text-muted-foreground">{sub}</span>}
    </div>
  )
}

function RouteOperations({ route }: { route: CostRoute }) {
  return (
    <div className="flex flex-col gap-1.5" data-route-operations="">
    <span className={CAPTION}>Rule-Based Cost · the route's standard times{route.simulated ? ' (simulated)' : ''}</span>
    <div className="overflow-hidden rounded-lg border border-border">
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
  )
}

/** 16-Dec: the STEP-based model's machining estimate next to the rule's. */
function MlEstimate({ model, rule }: { model: NonNullable<CostEstimate['model']>; rule: number | null }) {
  const diff = model.machining_per_part != null && rule != null ? model.machining_per_part - rule : null
  return (
    <div className="flex items-start gap-2 rounded-lg border border-border bg-info-soft px-3.5 py-2.5 text-[13px]" data-model-line="">
      <Cpu aria-hidden="true" className="mt-0.5 size-4 flex-none text-info" />
      <div className="flex min-w-0 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-heading">{model.label || 'STEP-Based ML Estimate'}</span>
          <Badge variant="warning" className="text-[11px]">Simulated training data</Badge>
        </div>
        {model.machining_per_part != null ? (
          <div>
            Machining <b className="tabular-nums" data-ml-value="">{paise(model.machining_per_part)}</b> per part
            {rule != null && <> · Rule-Based Cost machining {paise(rule)}{diff != null && Math.abs(diff) >= 0.005
              ? ` (${diff > 0 ? '+' : '−'}${paise(Math.abs(diff))})` : ''}</>}
            {model.mae_inr_per_part != null && <> · held-out error ±{paise(model.mae_inr_per_part)} per part</>}
          </div>
        ) : null}
        {model.note && <div className={NOTE}>{model.note}</div>}
      </div>
    </div>
  )
}

export function Breakdown({ estimate }: { estimate: CostEstimate }) {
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
  return (
    <div className="flex min-w-0 flex-col gap-4" data-breakdown="">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="m-0 text-[14px] font-semibold text-heading">Estimate</h3>
        {estimate.simulated && <Badge variant="warning" className="text-[11px]">Simulated rates and times</Badge>}
      </div>
      <div className="grid grid-cols-1 gap-3 @min-[520px]:grid-cols-2 @min-[900px]:grid-cols-4">
        <Tile label="Material per part" value={paise(material?.cost_per_part)} sub={material ? `${material.grade}` : undefined} />
        <Tile label="Machining per part" value={paise(estimate.machining_per_part)}
          sub={`${estimate.operations.length} operation${estimate.operations.length === 1 ? '' : 's'}`} />
        <Tile label="Total per part" value={paise(estimate.total_per_part)} sub="material + machining" strong />
        <Tile label="Total for the batch" value={paise(estimate.batch_total)}
          sub={`${paise(estimate.total_per_part)} × ${num(estimate.batch_qty, 0)} parts`} strong />
      </div>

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
        <div className="overflow-hidden rounded-lg border border-border">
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

      {model && <MlEstimate model={model} rule={estimate.machining_per_part} />}

      {estimate.assumptions.length > 0 && (
        <div className="flex flex-col gap-1">
          <span className={CAPTION}>Assumptions</span>
          <ul className="m-0 list-disc pl-5 text-[12.5px] leading-relaxed text-muted-foreground" aria-label="Assumptions">
            {estimate.assumptions.map((a) => <li key={a}>{a}</li>)}
          </ul>
        </div>
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ what-if

interface Case { material: string; batch: number; estimate: CostEstimate }

function WhatIf({ base, material, batch, materials, onDone }: {
  base: Omit<CostEstimateRequest, 'material_grade' | 'batch_qty'>; material: string; batch: number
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
        costApi.estimate({ ...base, material_grade: grade, batch_qty: n })))
      setCases(wanted.map(({ grade, n }, i) => ({ material: grade, batch: n, estimate: replies[i] })))
      onDone()
    } catch (err) {
      if (!(err instanceof AuthError)) setError(problemText(err, 'The comparison could not be made - please try again.'))
    } finally {
      setBusy(false)
    }
  }

  const priced = (cases ?? []).filter((c) => c.estimate.ok && c.estimate.total_per_part != null)
  const top = Math.max(1, ...priced.map((c) => c.estimate.total_per_part as number))
  const first = priced[0]?.estimate.total_per_part ?? null
  const grades = [...new Set((cases ?? []).map((c) => c.material))]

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
              {materials.filter((m) => m.grade !== material).map((m) => <option key={m.grade} value={m.grade}>{materialText(m)}</option>)}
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
          {priced.length > 0 && (
            <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Total per part by case" data-whatif-bars="">
              {priced.map((c) => {
                const total = c.estimate.total_per_part as number
                return (
                  <li key={`${c.material}-${c.batch}`} className="grid grid-cols-[minmax(110px,150px)_1fr_auto] items-center gap-2.5 text-[12.5px]">
                    <span className="truncate text-muted-foreground">{c.material} · {num(c.batch, 0)} parts</span>
                    <span className="h-3.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                      <span className={cn('block h-full rounded-full', grades.indexOf(c.material) === 0 ? 'bg-primary' : 'bg-warning')}
                        style={{ width: `${Math.max(2, (total / top) * 100)}%` }} />
                    </span>
                    <span className="font-semibold text-heading tabular-nums">{paise(total)}</span>
                  </li>
                )
              })}
            </ul>
          )}
          <div className="overflow-hidden rounded-lg border border-border">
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

/** Steps 2 and 3 for one subject (the page gives it a new key for each subject, so the fields start afresh). */
export default function CostEstimatePanel({ subject, parts, options, onEstimated, onInputs }: PanelProps) {
  const part = partOf(subject, parts)
  const geometry = geometryOf(subject)
  const grades = options.materials.map((m) => m.grade)
  const partMaterial = defaultMaterial(part, grades)
  const partRoute = defaultRouteId(part, options.routes)
  const [material, setMaterial] = useState(partMaterial)
  const [routeId, setRouteId] = useState(partRoute)
  const [batch, setBatch] = useState('20')
  const [stock, setStock] = useState(() => (geometry?.stock_weight_kg != null ? String(geometry.stock_weight_kg) : ''))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [needs, setNeeds] = useState<string[]>([])
  const [done, setDone] = useState<{ estimate: CostEstimate; base: Omit<CostEstimateRequest, 'material_grade' | 'batch_qty'>; material: string; batch: number } | null>(null)
  const id = useId()

  const route = options.routes.find((r) => String(r.route_id) === routeId) ?? null
  useEffect(() => {
    const kg = stock.trim() ? Number(stock) : NaN
    onInputs?.({ material, stockKg: Number.isFinite(kg) && kg > 0 ? kg : null })
  }, [material, stock, onInputs])
  const chosenMaterial = options.materials.find((m) => m.grade === material) ?? null

  async function estimate(event: FormEvent) {
    event.preventDefault()
    const n = batchNumber(batch)
    const stockKg = stock.trim() ? Number(stock) : null
    const missing = [
      ...(material ? [] : ['a material']),
      ...(route ? [] : ['a route']),
      ...(n > 0 ? [] : ['a batch size (a whole number above 0)']),
      ...(stockKg === null || (Number.isFinite(stockKg) && stockKg > 0) ? [] : ['a raw stock weight above 0 (or leave it empty)']),
    ]
    setNeeds(missing)
    if (missing.length || !route) return
    const base = { ...subjectRequest(subject), route_id: route.route_id, ...(stockKg ? { stock_weight_kg: stockKg } : {}) }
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
        {part && part.used_in && part.used_in.status !== 'none' && (
          <p className="m-0 flex min-w-0 flex-wrap items-center gap-x-1.5 text-[12.5px] text-muted-foreground" data-estimate-part="">
            <span className="font-semibold text-heading">{part.product_code}</span>
            <span>{part.item_master?.description || part.description}{part.item_master?.item_group ? ` · ${part.item_master.item_group}` : ''} ·</span>
            <UsedInLine part={part} className="text-[12.5px]" />
          </p>
        )}
        {part && part.missing.length > 0 && (
          <MissingBox title={`${part.product_code} still misses some costing inputs`} missing={part.missing} />
        )}
        <form onSubmit={estimate} noValidate className="flex flex-col gap-3" aria-label="Cost inputs">
          <div className="grid grid-cols-1 gap-3 @min-[520px]:grid-cols-2 @min-[900px]:grid-cols-4">
            <label className={LABEL} htmlFor={`${id}-material`}>
              <span>Material{part && partMaterial && material && material !== partMaterial && <OverriddenBadge />}</span>
              <select id={`${id}-material`} className={SELECT} value={material} onChange={(event) => setMaterial(event.target.value)}>
                <option value="">Choose a material</option>
                {options.materials.map((m) => <option key={m.grade} value={m.grade}>{materialText(m)}</option>)}
              </select>
            </label>
            <label className={LABEL} htmlFor={`${id}-route`}>
              <span>Route{part && partRoute && routeId && routeId !== partRoute && <OverriddenBadge />}</span>
              <select id={`${id}-route`} className={SELECT} value={routeId} onChange={(event) => setRouteId(event.target.value)}>
                <option value="">Choose a route</option>
                {options.routes.map((r) => (
                  <option key={r.route_id} value={String(r.route_id)}>{r.name}{r.simulated ? ' (simulated)' : ''}</option>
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
          </div>
          {chosenMaterial && (
            <p className={cn(NOTE, 'm-0')} data-material-rate="">
              {chosenMaterial.grade}: density {num(chosenMaterial.density_g_cm3, 3)} g/cm³ · {paise(chosenMaterial.inr_per_kg)}/kg
              {chosenMaterial.rate_date ? ` as of ${chosenMaterial.rate_date}` : ''}{chosenMaterial.source ? ` · ${chosenMaterial.source}` : ''}
              {chosenMaterial.simulated ? ' · simulated rate' : ''}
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
        {done && <Breakdown estimate={done.estimate} />}
        {!options.model && done?.estimate.ok && (
          <p className={cn(NOTE, 'm-0 flex items-start gap-1.5')}>
            <Info aria-hidden="true" className="mt-0.5 size-3.5 flex-none" />
            No machining-cost model is trained yet - the estimate uses the costing rule only.
          </p>
        )}
      </Section>

      {done?.estimate.ok && (
        <Section id="whatif" step={3} icon={ArrowRightLeft} title="What-if comparison"
          note="The same part and route at other batch sizes, or in a second material - see how the cost per part changes">
          <WhatIf key={`${done.material}-${done.batch}-${JSON.stringify(done.base)}`} base={done.base} material={done.material}
            batch={done.batch} materials={options.materials} onDone={onEstimated} />
        </Section>
      )}
    </>
  )
}
