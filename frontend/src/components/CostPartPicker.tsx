// 09-Dec: step 1 of the Cost Estimator - the part and its drawing: upload a STEP file (for a chosen SAP item, when
// wanted) and the server reads its geometry. When the STEP reader is not running (options.step_reader false, or the
// upload got a 503) the page says so and offers the geometry as typed fields. The file's geometry shows under it.
// 22-Dec (owner): the STEP upload's "For SAP item" offers only the raw materials used to make our parts, each by its
// name ("RM0002 · Shaft FC200 type 2 · Grey cast iron · Round bar 35 mm x 256 mm"); an upload keeps its 2D drawing
// and operations (costInsights.tsx shows them).
// 23-Dec (owner): two choices on top - "Whole pump" (first, the default: one assembly file or several part files; the
// server keeps the pump and onPump opens its page) and "Single part" (one file, for an SAP item, or typed geometry). A
// file of the other kind is never shown as the wrong one: the page says so and offers the other choice with the file as
// it was read, not sent again.
// 22-Dec (owner): the "Pick a part" cards (search, badges, "Missing: ...", "Show N more") are gone - step 1 is only
// the STEP upload (and the typed geometry; its button opens and closes the form, 23-Dec). /cost?part=<code> pre-selects that SAP item.
import { Boxes, Check, FileUp, LoaderCircle, type LucideIcon, PencilLine, Shapes, TriangleAlert } from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { ApiError, AuthError, problemText } from '../api'
import { PUMP_MAX_BYTES, PUMP_MAX_FILES, STEP_MAX_BYTES, costApi } from '../costApi'
import type {
  CostDrawing, CostGeometry, CostMaterial, CostPart, CostPartOperation, CostPrice, CostPumpItem, CostPumpShort, CostStepReply,
} from '../costTypes'
import { askAbout } from '../pageHelpClick'
import { itemText } from './costPumpShared'
import { CAPTION, ErrorBox, LABEL, NOTE, SELECT, WARN_BOX, geometryLines, num } from './costShared'

/** What the estimate is for: a STEP file read by the server, or geometry typed in (each for an SAP item or none). */
export type Subject =
  | { kind: 'step'; geometry: CostGeometry; fileName: string; productCode: string; warnings: string[]
      drawing?: CostDrawing; operations?: CostStepReply['operations']; file?: File
      item?: CostPumpItem | null; makeOrBuy?: 'make' | 'buy' | ''; suggested?: CostPartOperation[]
      price?: CostPrice | null; polePrices?: CostStepReply['pole_prices'] }
  | { kind: 'typed'; geometry: CostGeometry; productCode: string }

/** The saved part of the SAP item an upload / typed geometry is for (null for a new design). */
export function partOf(subject: Subject | null, parts: CostPart[]): CostPart | null {
  if (!subject?.productCode) return null
  return parts.find((p) => p.product_code === subject.productCode) ?? null
}

/** 23-Dec: Make or Buy as the records say it: the file's item, else the SAP item it is for; '' = not a known item. */
export function recordedKind(subject: Subject): 'make' | 'buy' | '' {
  return (subject.kind === 'step' ? subject.makeOrBuy : undefined) ?? (subject.productCode ? 'make' : '')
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
        <div key={label} className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border bg-muted px-3 py-2.5" {...askAbout({ name: label, value })}>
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

export type CostMode = 'pump' | 'single'

const MODES: [CostMode, LucideIcon, string, string][] = [
  ['pump', Boxes, 'Whole pump', 'One assembly file, or all its part files'],
  ['single', Shapes, 'Single part', 'One part, from its file or its size'],
]

/** 23-Dec: what is being costed - two radio buttons drawn as one switch. */
function ModeSwitch({ mode, disabled, onMode }: { mode: CostMode; disabled: boolean; onMode: (mode: CostMode) => void }) {
  const id = useId()
  return (
    <fieldset className="m-0 grid min-w-0 grid-cols-1 gap-1 rounded-xl border! border-border bg-muted p-1 @min-[560px]:grid-cols-2" disabled={disabled} data-cost-mode={mode}>
      <legend className="sr-only">What do you want to cost?</legend>
      {MODES.map(([key, Icon, name, note]) => (
        <label key={key} className={cn('flex min-h-14 min-w-0 cursor-pointer items-center gap-3 rounded-lg border px-3.5 py-2 transition-colors',
          'has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-1 has-[:focus-visible]:outline-ring',
          mode === key ? 'border-primary bg-card shadow-xs' : 'border-transparent hover:bg-card/60', disabled && 'cursor-default opacity-70')}>
          <input type="radio" name={`${id}-mode`} value={key} checked={mode === key} onChange={() => onMode(key)} className="sr-only" />
          <Icon aria-hidden="true" className={cn('size-5 flex-none', mode === key ? 'text-primary' : 'text-muted-foreground')} />
          <span className="flex min-w-0 flex-col">
            <span className="text-[14px] leading-snug font-semibold text-heading">{name}</span>
            <span className={NOTE}>{note}</span>
          </span>
        </label>
      ))}
    </fieldset>
  )
}

/** The file is being read: a spinner, what to expect and the time so far. */
function Reading({ text, note }: { text: string; note: string }) {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const start = Date.now()
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - start) / 1000)), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <div className="flex items-center gap-3 rounded-lg border border-info/25 bg-info-soft px-3.5 py-3" data-reading="">
      <LoaderCircle aria-hidden="true" className="size-5 flex-none text-info motion-safe:animate-spin" />
      <span className="flex min-w-0 flex-1 flex-col" role="status">
        <span className="text-[13.5px] font-semibold text-heading">{text}</span>
        <span className={NOTE}>{note}</span>
      </span>
      <span role="timer" aria-label="Time so far" className="text-[15px] font-semibold text-heading tabular-nums">
        {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}
      </span>
    </div>
  )
}

/** The file belongs to the other choice: the reason and one button that goes on with it. */
function WrongKind({ kind, button, onUse, children }: { kind: 'one-part' | 'whole-pump'; button: string; onUse: () => void; children: ReactNode }) {
  return (
    <div className={cn(WARN_BOX, 'flex-wrap items-center')} role="alert" data-wrong-kind={kind}>
      <TriangleAlert aria-hidden="true" className="size-4 flex-none text-warning" />
      <span className="min-w-[200px] flex-1">{children}</span>
      <Button type="button" size="sm" onClick={onUse}>{button}</Button>
    </div>
  )
}

interface PickerProps {
  parts: CostPart[]
  stepReader: boolean
  mode: CostMode
  onMode: (mode: CostMode) => void
  /** the single part to cost; null = the file chosen last is not one */
  onSubject: (subject: Subject | null) => void
  /** a whole pump was read: open its page */
  onPump: (pump: CostPumpShort) => void
  /** an SAP item to pre-select (/cost?part=<code>, any case); ignored when it is not offered */
  initialFor?: string
}

export default function CostPartPicker({ parts, stepReader, mode, onMode, onSubject, onPump, initialFor = '' }: PickerProps) {
  const offered = usableParts(parts)
  // the SAP item an upload / typed geometry is for ('' none)
  const [forCode, setForCode] = useState(() => {
    const asked = initialFor.trim().toUpperCase()
    return (asked && offered.find((p) => p.product_code.toUpperCase() === asked)?.product_code) || ''
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [onePart, setOnePart] = useState<Subject | null>(null) // Whole pump: the file read holds a single part
  const [wholePump, setWholePump] = useState<CostPumpShort | null>(null) // Single part: the file read is a pump
  const [readerDown, setReaderDown] = useState(false) // the upload got a 503
  const [typing, setTyping] = useState(!stepReader) // the typed-geometry form is open (at once when the reader is off)
  const [typed, setTyped] = useState<TypedValues>({})
  const fileBox = useRef<HTMLInputElement>(null)
  const top = useRef<HTMLDivElement>(null)
  const here = useRef(true) // the page was not left while a file was being read
  const id = useId()
  useEffect(() => { here.current = true; return () => { here.current = false } }, [])

  const pumps = mode === 'pump'
  const readerOff = !stepReader || readerDown

  function change(next: CostMode) {
    setError('')
    setOnePart(null)
    setWholePump(null)
    onMode(next)
  }

  /** Whole pump: one assembly file, or several files = the parts of one pump. Single part: one file. */
  async function upload(files: File[]) {
    const [file] = files
    const several = files.length > 1
    setError('')
    setOnePart(null)
    setWholePump(null)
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
        if (here.current) onPump(pump)
        return
      }
      const reply = await costApi.step(file, (!pumps && forCode) || undefined)
      if (!here.current) return
      if (reply.pump) {
        if (pumps) onPump(reply.pump)
        else {
          onSubject(null) // the part shown before is not this file
          setWholePump(reply.pump)
        }
        return
      }
      // 16-Dec: no SAP item chosen and the file is named after a catalog part (RM0002_revA.step): the server matched it
      const code = reply.make_or_buy === 'buy' ? '' : (!pumps && forCode) || reply.matched_product_code || ''
      const subject: Subject = {
        kind: 'step', geometry: reply.geometry, fileName: file.name, productCode: code, warnings: reply.warnings ?? [],
        drawing: reply.drawing, operations: reply.operations, file, item: reply.item, makeOrBuy: reply.make_or_buy,
        suggested: reply.suggested, price: reply.price, polePrices: reply.pole_prices,
      }
      if (pumps) setOnePart(subject)
      else onSubject(subject)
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
    <div ref={top} className="flex min-w-0 flex-col gap-3" data-step-upload="">
      <ModeSwitch mode={mode} disabled={busy} onMode={change} />
      {!pumps && (
        <label className={cn(LABEL, 'max-w-[460px]')} htmlFor={`${id}-for`}>
          For SAP item (optional)
          <select id={`${id}-for`} className={SELECT} value={forCode} disabled={busy} onChange={(event) => setForCode(event.target.value)}>
            <option value="">No SAP item - a new design</option>
            {offered.map((p) => <option key={p.part_id} value={p.product_code}>{rawMaterialText(p)}</option>)}
          </select>
        </label>
      )}
      {/* 22-Dec (owner): the upload button is always there - when the STEP reader is off the note below says so */}
      <div className="flex flex-wrap items-center gap-2">
        <input ref={fileBox} id={`${id}-file`} type="file" multiple={pumps} accept=".step,.stp" className="sr-only" tabIndex={-1}
          aria-label="STEP file" data-testid="step-file"
          onChange={(event) => { const files = [...(event.target.files ?? [])]; if (files.length) void upload(files) }} />
        <Button type="button" size="sm" disabled={busy} onClick={() => fileBox.current?.click()} aria-busy={busy || undefined}>
          <FileUp aria-hidden="true" />{pumps ? "Choose the pump's STEP file" : 'Choose a STEP file'}
        </Button>
        <span className={NOTE} data-upload-note="">
          {pumps ? 'Or select all its part files together · .step or .stp, up to 20 MB each' : '.step or .stp, up to 20 MB'}
        </span>
        {!pumps && (
          <Button type="button" variant="ghost" size="sm" disabled={busy} aria-expanded={typing} aria-controls={`${id}-typed`}
            onClick={() => setTyping(!typing)}>
            <PencilLine aria-hidden="true" />{typing ? 'Hide the geometry form' : 'Type the geometry instead'}
          </Button>
        )}
      </div>
      {busy && (
        <Reading text={pumps ? 'Reading the pump…' : 'Reading the STEP file…'}
          note={pumps ? 'A whole pump takes about 45 seconds. Its page opens by itself.' : 'One part takes a few seconds.'} />
      )}
      {onePart && (
        <WrongKind kind="one-part" button="Cost it as a single part" onUse={() => {
          change('single')
          onSubject(onePart)
          top.current?.querySelector<HTMLInputElement>('input[value="single"]')?.focus() // its own button goes away
        }}>
          This file has only one part. Choose the whole pump file, or select all its part files together.
        </WrongKind>
      )}
      {wholePump && (
        <WrongKind kind="whole-pump" button="Open as a whole pump" onUse={() => onPump(wholePump)}>
          This file is a whole pump: {num(wholePump.bodies, 0)} pieces, {num(wholePump.parts, 0)} different parts.
        </WrongKind>
      )}
      {readerOff && (
        <div className={WARN_BOX} role="status" data-reader-off="">
          <PencilLine aria-hidden="true" className="mt-px size-4 flex-none text-warning" />
          {pumps ? <span>The STEP reader is not running right now, so a pump cannot be read. One part can still be costed under Single part.</span>
            : <span>The STEP reader is not running right now, so a STEP file cannot be read. Type the part's geometry {typing ? 'below ' : ''}instead.</span>}
        </div>
      )}
      {error && <ErrorBox>{error}</ErrorBox>}
      {typing && !pumps && (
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
  const item = !part && subject.kind === 'step' ? subject.item : null
  const title = subject.kind === 'step' ? `STEP file ${subject.fileName}` : 'Typed geometry'
  return (
    <div className="flex min-w-0 flex-col gap-2.5 rounded-lg border border-border px-3.5 py-3" data-subject={subject.kind}>
      <span className="min-w-0 text-[14px] font-semibold text-heading [overflow-wrap:anywhere]">{title}</span>
      {part && <div className="text-[12.5px] text-muted-foreground" data-subject-for="">For SAP item {rawMaterialText(part)}</div>}
      {item && <div className="text-[12.5px] text-muted-foreground" data-subject-item={item.code}>Item {itemText(item)}</div>}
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
