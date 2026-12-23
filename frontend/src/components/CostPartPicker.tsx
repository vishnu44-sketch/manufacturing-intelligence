// 09-Dec: step 1 of the Cost Estimator - the part and its drawing: upload a STEP file (for a chosen SAP item, when
// wanted) and the server reads its geometry. When the STEP reader is not running (options.step_reader false, or the
// upload got a 503) the page says so and offers the geometry as typed fields. The file's geometry shows under it.
// 22-Dec (owner): the STEP upload's "For SAP item" offers only the raw materials used to make our parts, each by its
// name ("RM0002 · Shaft FC200 type 2 · Grey cast iron · Round bar 35 mm x 256 mm"); an upload keeps its 2D drawing
// and operations (costInsights.tsx shows them).
// 23-Dec (owner): a file with many bodies, or several files chosen together, is a whole pump: the server keeps it and
// onPump opens its page.
// 22-Dec (owner): the "Pick a part" cards (search, badges, "Missing: ...", "Show N more") are gone - step 1 is only
// the STEP upload (and the typed geometry; its button opens and closes the form, 23-Dec). /cost?part=<code> pre-selects that SAP item.
import { Check, FileUp, PencilLine } from 'lucide-react'
import { type FormEvent, useId, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { ApiError, AuthError, problemText } from '../api'
import { PUMP_MAX_BYTES, PUMP_MAX_FILES, STEP_MAX_BYTES, costApi } from '../costApi'
import type { CostDrawing, CostGeometry, CostMaterial, CostPart, CostPumpShort, CostStepReply } from '../costTypes'
import { CAPTION, ErrorBox, LABEL, NOTE, SELECT, WARN_BOX, geometryLines } from './costShared'

/** What the estimate is for: a STEP file read by the server, or geometry typed in (each for an SAP item or none). */
export type Subject =
  | { kind: 'step'; geometry: CostGeometry; fileName: string; productCode: string; warnings: string[]
      drawing?: CostDrawing; operations?: CostStepReply['operations']; file?: File }
  | { kind: 'typed'; geometry: CostGeometry; productCode: string }

/** The saved part of the SAP item an upload / typed geometry is for (null for a new design). */
export function partOf(subject: Subject | null, parts: CostPart[]): CostPart | null {
  if (!subject?.productCode) return null
  return parts.find((p) => p.product_code === subject.productCode) ?? null
}

/** The subject's geometry. */
export function geometryOf(subject: Subject | null): CostGeometry | null {
  return subject?.geometry ?? null
}

/** 22-Dec: the raw materials used to make our parts (a part of an older server, without the field, counts as used);
 * every part when none is marked used, so the list is never empty. */
export function usableParts(parts: CostPart[]): CostPart[] {
  const used = parts.filter((p) => p.raw_material?.usable ?? true)
  return used.length ? used : parts
}

/** 22-Dec: "RM0002 · Shaft FC200 type 2 · Grey cast iron · Round bar 35 mm x 256 mm" (the code with its name). */
export function rawMaterialText(part: CostPart): string {
  return [part.product_code, part.description, part.raw_material?.name ?? ''].filter(Boolean).join(' · ')
}

/** The geometry of the uploaded file / typed geometry as small tiles. */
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

type TypedValues = Record<string, string>

/** The typed-geometry form; the picker keeps its values, so closing and reopening it loses nothing. */
function TypedGeometry({ formId, values, setValues, onUse }: {
  formId: string; values: TypedValues; setValues: (values: TypedValues) => void; onUse: (geometry: CostGeometry) => void
}) {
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
    <form id={formId} onSubmit={use} noValidate className="flex flex-col gap-3" aria-label="Typed geometry" data-typed-geometry="">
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
  onSubject: (subject: Subject) => void
  /** the upload was a whole pump */
  onPump?: (pump: CostPumpShort) => void
  /** an SAP item to pre-select (/cost?part=<code>, any case); ignored when it is not offered */
  initialFor?: string
}

export default function CostPartPicker({ parts, stepReader, onSubject, onPump, initialFor = '' }: PickerProps) {
  const offered = usableParts(parts)
  // the SAP item an upload / typed geometry is for ('' none)
  const [forCode, setForCode] = useState(() => {
    const asked = initialFor.trim().toUpperCase()
    return (asked && offered.find((p) => p.product_code.toUpperCase() === asked)?.product_code) || ''
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [readerDown, setReaderDown] = useState(false) // the upload got a 503
  const [typing, setTyping] = useState(!stepReader) // the typed-geometry form is open (at once when the reader is off)
  const [typed, setTyped] = useState<TypedValues>({})
  const fileBox = useRef<HTMLInputElement>(null)
  const id = useId()

  const readerOff = !stepReader || readerDown

  /** One file: a part (or a whole pump, when it holds many bodies); several files: the parts of one pump. */
  async function upload(files: File[]) {
    const [file] = files
    const several = files.length > 1
    setError('')
    const wrong = files.find((f) => !/\.(step|stp)$/i.test(f.name))
    const big = files.find((f) => f.size > STEP_MAX_BYTES)
    const refused = wrong ? (several ? `${wrong.name} is not a STEP file (.step or .stp).` : 'Choose a STEP file (.step or .stp).')
      : big ? `${several ? big.name : 'The file'} is bigger than 20 MB - the STEP reader takes files up to 20 MB.`
        : files.length > PUMP_MAX_FILES ? `Choose at most ${PUMP_MAX_FILES} STEP files at once.`
          : files.reduce((sum, f) => sum + f.size, 0) > PUMP_MAX_BYTES ? 'The files are bigger than 60 MB together.' : ''
    if (refused) {
      setError(refused)
      if (fileBox.current) fileBox.current.value = ''
      return
    }
    setBusy(true)
    try {
      if (several) {
        const { pump } = await costApi.uploadPump(files)
        onPump?.(pump)
        return
      }
      const reply = await costApi.step(file, forCode || undefined)
      if (reply.pump) {
        onPump?.(reply.pump)
        return
      }
      // 16-Dec: no SAP item chosen and the file is named after a catalog part (RM0002_revA.step): the server matched it
      const code = forCode || reply.matched_product_code || ''
      onSubject({ kind: 'step', geometry: reply.geometry, fileName: file.name, productCode: code, warnings: reply.warnings ?? [],
        drawing: reply.drawing, operations: reply.operations, file })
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
    <div className="flex min-w-0 flex-col gap-3" data-step-upload="">
      <label className={cn(LABEL, 'max-w-[460px]')} htmlFor={`${id}-for`}>
        For SAP item (optional)
        <select id={`${id}-for`} className={SELECT} value={forCode} onChange={(event) => setForCode(event.target.value)}>
          <option value="">No SAP item - a new design</option>
          {offered.map((p) => <option key={p.part_id} value={p.product_code}>{rawMaterialText(p)}</option>)}
        </select>
      </label>
      {/* 22-Dec (owner): the upload button is always there - when the STEP reader is off the note below says so */}
      <div className="flex flex-wrap items-center gap-2">
        <input ref={fileBox} id={`${id}-file`} type="file" multiple accept=".step,.stp" className="sr-only" data-testid="step-file"
          onChange={(event) => { const files = [...(event.target.files ?? [])]; if (files.length) void upload(files) }} />
        <Button type="button" size="sm" disabled={busy} onClick={() => fileBox.current?.click()} aria-busy={busy || undefined}>
          <FileUp aria-hidden="true" />{busy ? 'Reading the STEP file…' : 'Choose a STEP file'}
        </Button>
        <span className={NOTE} data-upload-note="">
          {busy ? 'A part takes a few seconds, a whole pump up to a minute.'
            : '.step or .stp, up to 20 MB each'}
        </span>
        <Button type="button" variant="ghost" size="sm" aria-expanded={typing} aria-controls={`${id}-typed`}
          onClick={() => setTyping(!typing)}>
          <PencilLine aria-hidden="true" />{typing ? 'Hide the geometry form' : 'Type the geometry instead'}
        </Button>
      </div>
      {readerOff && (
        <div className={WARN_BOX} role="status" data-reader-off="">
          <PencilLine aria-hidden="true" className="mt-px size-4 flex-none text-warning" />
          <span>The STEP reader is not running right now, so a STEP file cannot be read. Type the part's geometry {typing ? 'below ' : ''}instead.</span>
        </div>
      )}
      {error && <ErrorBox>{error}</ErrorBox>}
      {typing && (
        <TypedGeometry formId={`${id}-typed`} values={typed} setValues={setTyped}
          onUse={(geometry) => onSubject({ kind: 'typed', geometry, productCode: forCode })} />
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

/** The uploaded file or the typed geometry (and the SAP item it is for), above its geometry tiles. */
export function SubjectSummary({ subject, parts, material, stockKg }:
  { subject: Subject; parts: CostPart[]; material?: CostMaterial | null; stockKg?: number | null }) {
  const part = partOf(subject, parts)
  const title = subject.kind === 'step' ? `STEP file ${subject.fileName}` : 'Typed geometry'
  return (
    <div className="flex min-w-0 flex-col gap-2.5 rounded-lg border border-border px-3.5 py-3" data-subject={subject.kind}>
      <span className="min-w-0 text-[14px] font-semibold text-heading [overflow-wrap:anywhere]">{title}</span>
      {part && <div className="text-[12.5px] text-muted-foreground" data-subject-for="">For SAP item {rawMaterialText(part)}</div>}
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
