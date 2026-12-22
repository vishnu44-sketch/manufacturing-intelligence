// 09-Dec: step 1 of the Cost Estimator - the part and its drawing. Either pick a part (cards with the SAP code, the
// description, the drawing number and revision, the material grade, "STEP file" / "no STEP", "Engineering confirmed"
// and the costing inputs it still misses; 18-Dec: no "Simulated" mark - owner rule), or upload a STEP file (for a chosen SAP item, when wanted):
// the server reads its geometry. When the STEP reader is not running (options.step_reader false, or the upload got a
// 503) the page says so and offers the geometry as typed fields. The chosen part's geometry shows under it.
// 10-Dec: a card also says which finished products use the part ("Used in 3 products · 2 families"); 22-Dec: the
// chosen part's products are a section of their own with tiles and a chart (costProductLink.tsx ProductUsage) - the
// item master line and the long product list are gone from here.
import { Box, Check, FileUp, PencilLine, Search } from 'lucide-react'
import { type FormEvent, useId, useMemo, useRef, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { cn } from '@/lib/utils'
import { MotionCard } from './MotionCard'
import { ApiError, AuthError, problemText } from '../api'
import { STEP_MAX_BYTES, costApi } from '../costApi'
import type { CostGeometry, CostMaterial, CostPart } from '../costTypes'
import { CAPTION, ErrorBox, LABEL, NOTE, SELECT, WARN_BOX, geometryLines } from './costShared'
import { UsedInLine, productLinkText } from './costProductLink'

/** What the estimate is for: a saved part, a STEP file read by the server, or geometry typed in. */
export type Subject =
  | { kind: 'part'; part: CostPart }
  | { kind: 'step'; geometry: CostGeometry; fileName: string; productCode: string; warnings: string[] }
  | { kind: 'typed'; geometry: CostGeometry; productCode: string }

/** The saved part a subject belongs to (its own, or the SAP item an upload was for). */
export function partOf(subject: Subject | null, parts: CostPart[]): CostPart | null {
  if (!subject) return null
  if (subject.kind === 'part') return subject.part
  return parts.find((p) => p.product_code === subject.productCode) ?? null
}

/** The subject's geometry (a part may have none yet). */
export function geometryOf(subject: Subject | null): CostGeometry | null {
  if (!subject) return null
  return subject.kind === 'part' ? subject.part.geometry : subject.geometry
}

// a part card is a button (the Knowledge graph's Browse look): the brand strip on its left when it is chosen
const PART_CARD = 'group flex h-full w-full min-w-0 cursor-pointer flex-col items-start gap-1.5 rounded-xl border border-border border-l-4 '
  + 'bg-card p-3.5 text-left text-card-foreground shadow-[0_6px_18px_-14px_rgba(17,16,16,.35)] transition-[box-shadow,transform] '
  + 'outline-none hover:-translate-y-px hover:shadow-[0_12px_26px_-16px_rgba(17,16,16,.45)] focus-visible:ring-3 '
  + 'focus-visible:ring-ring/40 dark:shadow-none dark:hover:bg-accent'
const PART_GRID = 'grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-3 max-[520px]:grid-cols-1'

function PartBadges({ part }: { part: CostPart }) {
  return (
    <span className="flex flex-wrap gap-1">
      {part.has_step
        ? <Badge variant="info" className="text-[11px]">STEP file</Badge>
        : <Badge variant="secondary" className="text-[11px]">no STEP</Badge>}
      {part.engineering_confirmed && <Badge variant="success" className="text-[11px]">Engineering confirmed</Badge>}
    </span>
  )
}

function PartCard({ part, chosen, onPick }: { part: CostPart; chosen: boolean; onPick: () => void }) {
  return (
    <button type="button" className={cn(PART_CARD, chosen ? 'border-l-primary bg-primary-soft/40' : 'border-l-border')}
      aria-pressed={chosen} data-part={part.product_code} onClick={onPick}>
      <span className="flex w-full items-start gap-2">
        <span className="min-w-0 flex-1">
          <span className="block text-[13.5px] font-semibold text-heading tabular-nums">{part.product_code}</span>
          <span className="line-clamp-2 text-[12.5px] leading-snug text-foreground [overflow-wrap:anywhere]">{part.description}</span>
        </span>
        {chosen && <Check aria-hidden="true" className="size-4 flex-none text-primary" />}
      </span>
      <span className="text-xs text-muted-foreground">
        {part.item_master?.item_group ? `${part.item_master.item_group} · ` : ''}
        Drawing {part.drawing_no || '-'}{part.revision ? ` rev ${part.revision}` : ''} · {part.material_grade || 'no material'}
      </span>
      <UsedInLine part={part} />
      <PartBadges part={part} />
      {part.missing.length > 0 && (
        <span className="text-xs text-warning" data-part-missing="">Missing: {part.missing.join(', ')}</span>
      )}
    </button>
  )
}

/** The geometry of the chosen part / file as small tiles. */
export function GeometryTiles({ geometry }: { geometry: CostGeometry | null }) {
  const lines = geometryLines(geometry)
  if (!lines.length) {
    return <div className="rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground">No geometry yet - upload its STEP file or type the geometry.</div>
  }
  return (
    <dl className="m-0 grid grid-cols-2 gap-2.5 @min-[640px]:grid-cols-3 @min-[900px]:grid-cols-5" aria-label="Geometry">
      {lines.map(([label, value]) => (
        <div key={label} className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3 py-2.5">
          <dt className={CAPTION}>{label}</dt>
          <dd className="m-0 text-[14px] font-semibold text-heading tabular-nums [overflow-wrap:anywhere]">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

// the typed geometry: [key, label, unit]
const TYPED_FIELDS: [keyof CostGeometry, string][] = [
  ['volume_mm3', 'Volume (mm³)'], ['surface_area_mm2', 'Surface area (mm²)'], ['length_mm', 'Length (mm)'],
  ['width_mm', 'Width (mm)'], ['height_mm', 'Height (mm)'], ['finished_weight_kg', 'Finished weight (kg)'],
  ['stock_weight_kg', 'Raw stock weight (kg)'],
]

/** A number from a field: null when empty, NaN when not a positive number. */
function fieldNumber(text: string): number | null {
  if (!text.trim()) return null
  const n = Number(text)
  return Number.isFinite(n) && n > 0 ? n : NaN
}

function TypedGeometry({ onUse }: { onUse: (geometry: CostGeometry) => void }) {
  const [values, setValues] = useState<Record<string, string>>({})
  const [problem, setProblem] = useState('')
  const id = useId()

  function use(event: FormEvent) {
    event.preventDefault()
    const geometry = {} as CostGeometry
    for (const [key, label] of TYPED_FIELDS) {
      const n = fieldNumber(values[key] ?? '')
      if (Number.isNaN(n)) {
        setProblem(`${label} must be a number above 0.`)
        return
      }
      geometry[key] = n
    }
    if (geometry.volume_mm3 == null && geometry.finished_weight_kg == null && geometry.stock_weight_kg == null) {
      setProblem('Type at least the volume or a weight.')
      return
    }
    setProblem('')
    onUse(geometry)
  }

  return (
    <form onSubmit={use} noValidate className="flex flex-col gap-3" aria-label="Typed geometry" data-typed-geometry="">
      <div className="grid grid-cols-1 gap-3 @min-[520px]:grid-cols-2 @min-[860px]:grid-cols-4">
        {TYPED_FIELDS.map(([key, label]) => (
          <label key={key} className={LABEL} htmlFor={`${id}-${key}`}>
            {label}
            <Input id={`${id}-${key}`} type="number" min="0" step="any" inputMode="decimal" value={values[key] ?? ''}
              onChange={(event) => setValues({ ...values, [key]: event.target.value })} />
          </label>
        ))}
      </div>
      {problem && <ErrorBox>{problem}</ErrorBox>}
      <Button type="submit" size="sm" className="self-start"><Check aria-hidden="true" />Use this geometry</Button>
    </form>
  )
}

interface PickerProps {
  parts: CostPart[]
  stepReader: boolean
  subject: Subject | null
  onSubject: (subject: Subject) => void
}

export default function CostPartPicker({ parts, stepReader, subject, onSubject }: PickerProps) {
  const [mode, setMode] = useState<'part' | 'step'>('part')
  const [q, setQ] = useState('')
  const [forCode, setForCode] = useState('') // the SAP item an upload / typed geometry is for ('' none)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [readerDown, setReaderDown] = useState(false) // the upload got a 503
  const [typing, setTyping] = useState(false)
  const fileBox = useRef<HTMLInputElement>(null)
  const id = useId()

  const shown = useMemo(() => {
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean)
    if (!words.length) return parts
    return parts.filter((p) => {
      const text = `${p.product_code} ${p.description} ${p.drawing_no} ${p.revision} ${p.material_grade} ${productLinkText(p)}`.toLowerCase()
      return words.every((w) => text.includes(w))
    })
  }, [parts, q])

  const readerOff = !stepReader || readerDown
  const chosenId = subject?.kind === 'part' ? subject.part.part_id : null

  async function upload(file: File) {
    setError('')
    if (!/\.(step|stp)$/i.test(file.name)) {
      setError('Choose a STEP file (.step or .stp).')
      return
    }
    if (file.size > STEP_MAX_BYTES) {
      setError('The file is bigger than 20 MB - the STEP reader takes files up to 20 MB.')
      return
    }
    setBusy(true)
    try {
      const reply = await costApi.step(file, forCode || undefined)
      // 16-Dec: no SAP item chosen and the file is named after a catalog part (RM0002_revA.step): the server matched it
      const code = forCode || reply.matched_product_code || ''
      onSubject({ kind: 'step', geometry: reply.geometry, fileName: file.name, productCode: code, warnings: reply.warnings ?? [] })
    } catch (err) {
      if (err instanceof AuthError) return
      if (err instanceof ApiError && err.status === 503) {
        setReaderDown(true)
        setTyping(true)
      } else {
        setError(problemText(err, 'The STEP file could not be read - please try again.'))
      }
    } finally {
      setBusy(false)
      if (fileBox.current) fileBox.current.value = '' // the same file can be chosen again
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Segmented aria-label="Part or STEP file" className="self-start">
        <SegmentedItem pressed={mode === 'part'} onClick={() => setMode('part')}><Box aria-hidden="true" />Pick a part</SegmentedItem>
        <SegmentedItem pressed={mode === 'step'} onClick={() => setMode('step')}><FileUp aria-hidden="true" />Upload a STEP file</SegmentedItem>
      </Segmented>

      {mode === 'part' ? (
        <div className="flex min-w-0 flex-col gap-3">
          <div className="relative max-w-[460px]">
            <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input type="search" value={q} maxLength={100} className="h-9 pl-9!" aria-label="Find a part"
              placeholder="SAP code, description, drawing, material or product" onChange={(event) => setQ(event.target.value)} />
          </div>
          {!parts.length ? (
            <div className="rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground">
              No parts are set up for costing yet - upload a STEP file instead.
            </div>
          ) : !shown.length ? (
            <div className="rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground" role="status">
              No part matches "{q.trim()}".
            </div>
          ) : (
            <ul className={cn(PART_GRID, 'm-0 list-none p-0')} aria-label="Parts">
              {shown.map((part, i) => (
                <li key={part.part_id} className="min-w-0">
                  <MotionCard colour="var(--color-primary)" index={i}>
                    <PartCard part={part} chosen={part.part_id === chosenId} onPick={() => onSubject({ kind: 'part', part })} />
                  </MotionCard>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        <div className="flex min-w-0 flex-col gap-3">
          <label className={cn(LABEL, 'max-w-[460px]')} htmlFor={`${id}-for`}>
            For SAP item (optional)
            <select id={`${id}-for`} className={SELECT} value={forCode} onChange={(event) => setForCode(event.target.value)}>
              <option value="">No SAP item - a new design</option>
              {parts.map((p) => <option key={p.part_id} value={p.product_code}>{p.product_code} · {p.description}</option>)}
            </select>
          </label>
          {readerOff ? (
            <div className={WARN_BOX} role="status" data-reader-off="">
              <PencilLine aria-hidden="true" className="mt-px size-4 flex-none text-warning" />
              <span>The STEP reader is not running right now, so a STEP file cannot be read. Type the part's geometry below instead.</span>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <input ref={fileBox} id={`${id}-file`} type="file" accept=".step,.stp" className="sr-only" data-testid="step-file"
                onChange={(event) => { const file = event.target.files?.[0]; if (file) void upload(file) }} />
              <Button type="button" size="sm" disabled={busy} onClick={() => fileBox.current?.click()} aria-busy={busy || undefined}>
                <FileUp aria-hidden="true" />{busy ? 'Reading the STEP file…' : 'Choose a STEP file'}
              </Button>
              <span className={NOTE}>.step or .stp, up to 20 MB</span>
              {!typing && (
                <Button type="button" variant="ghost" size="sm" onClick={() => setTyping(true)}>
                  <PencilLine aria-hidden="true" />Type the geometry instead
                </Button>
              )}
            </div>
          )}
          {error && <ErrorBox>{error}</ErrorBox>}
          {(readerOff || typing) && <TypedGeometry onUse={(geometry) => onSubject({ kind: 'typed', geometry, productCode: forCode })} />}
        </div>
      )}
    </div>
  )
}

/** 16-Dec: the geometry with its weights for the material chosen in step 2: the finished weight = volume x the
 * material's density (the recorded one when it is the part's own material and there is no volume), the raw stock
 * weight = the one entered in step 2 (else the recorded one). Unchanged without a chosen material. */
export function weighedGeometry(geometry: CostGeometry | null, material: CostMaterial | null | undefined,
  stockKg: number | null | undefined): CostGeometry | null {
  if (!geometry) return geometry
  const finished = material && geometry.volume_mm3 != null
    ? geometry.volume_mm3 / 1e6 * material.density_g_cm3 : geometry.finished_weight_kg
  return { ...geometry, finished_weight_kg: finished, stock_weight_kg: stockKg ?? geometry.stock_weight_kg }
}

/** The chosen part or file, above its geometry tiles. */
export function SubjectSummary({ subject, parts, material, stockKg }:
  { subject: Subject; parts: CostPart[]; material?: CostMaterial | null; stockKg?: number | null }) {
  const part = partOf(subject, parts)
  const title = subject.kind === 'part' ? `${subject.part.product_code} · ${subject.part.description}`
    : subject.kind === 'step' ? `STEP file ${subject.fileName}` : 'Typed geometry'
  return (
    <div className="flex min-w-0 flex-col gap-2.5 rounded-lg border border-border px-3.5 py-3" data-subject={subject.kind}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="min-w-0 text-[14px] font-semibold text-heading [overflow-wrap:anywhere]">{title}</span>
        {part?.item_master?.item_group && <Badge variant="secondary" className="text-[11px]">{part.item_master.item_group}</Badge>}
        {part && <PartBadges part={part} />}
      </div>
      {part && (
        <div className="text-[12.5px] text-muted-foreground">
          {subject.kind !== 'part' && <>For SAP item {part.product_code} · </>}
          Drawing {part.drawing_no || '-'}{part.revision ? ` rev ${part.revision}` : ''} · material {part.material_grade || '-'}
        </div>
      )}
      <GeometryTiles geometry={weighedGeometry(geometryOf(subject), material, stockKg)} />
      {material && (
        <span className={NOTE} data-weights-for={material.grade}>
          Weights for {material.grade} (density {material.density_g_cm3} g/cm³), the material chosen in step 2
        </span>
      )}
      {subject.kind === 'step' && subject.warnings.length > 0 && (
        <ul className="m-0 list-disc pl-5 text-[12.5px] text-warning" aria-label="STEP warnings">
          {subject.warnings.map((w) => <li key={w}>{w}</li>)}
        </ul>
      )}
    </div>
  )
}
