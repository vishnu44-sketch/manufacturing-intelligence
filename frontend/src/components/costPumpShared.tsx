// 23-Dec: small pieces of the Cost Estimator's whole pump (CostPumpPage.tsx, CostPumpPart.tsx): the Back button with the
// clickable path, a colour per part, the pump's 3D model put together from its bodies, a number that saves when it is
// left (or on Enter), the Make / Buy badge and the "not complete" note. Theme colour names only.
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Fragment, useId, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { ColourRun } from '../charts/MeshViewer'
import type { CostMesh, CostPump, CostPumpItem, CostPumpModel, CostPumpPart } from '../costTypes'
import { Link, pumpPath, useRouter } from '../router'
import { LABEL, WARN_BOX, num } from './costShared'

// ------------------------------------------------------------------------------------------------ Back and the path

export interface Crumb { label: string; to?: string }

/** The page a step was opened from goes along with its address, so Back is the browser's Back when it leads there. */
export const cameFrom = () => ({ pumpFrom: window.location.pathname })

export const PATH_LINK = 'rounded-sm text-primary! no-underline! hover:underline! focus-visible:outline-2 focus-visible:outline-ring'

export function PumpBar({ crumbs, parent }: { crumbs: Crumb[]; parent: string }) {
  const { navigate, state } = useRouter()
  const back = () => {
    if ((state as { pumpFrom?: unknown } | null)?.pumpFrom === parent) window.history.back()
    else navigate(parent, { state: cameFrom() })
  }
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2" data-pump-bar="">
      <Button type="button" variant="outline" size="sm" onClick={back} data-back={parent}>
        <ChevronLeft aria-hidden="true" />Back
      </Button>
      <nav aria-label="Cost Estimator path" className="flex min-w-0 flex-1 flex-wrap items-center gap-1 text-[13px]">
        {crumbs.map((c, i) => (
          <Fragment key={`${i}|${c.label}`}>
            {i > 0 && <ChevronRight aria-hidden="true" className="size-3.5 text-faint" />}
            {c.to ? <Link to={c.to} state={cameFrom()} className={PATH_LINK}>{c.label}</Link>
              : <span aria-current="page" className="font-medium text-heading [overflow-wrap:anywhere]">{c.label}</span>}
          </Fragment>
        ))}
      </nav>
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the 3D model

// muted, told apart in the light and the dark theme; a pump with more parts starts again
const COLOURS = ['#7C93B8', '#C98F6B', '#7FA98A', '#9A8BC0', '#C2A95E', '#6FA6AE', '#B57F8E', '#8FA35F', '#A88F78', '#C08BB4',
  '#7E8C99', '#B9766A']

/** The colour of a pump's part (by its number, 1 first). */
export const partColour = (seq: number) => COLOURS[(seq - 1) % COLOURS.length]

/** The pump as one mesh - every body at its place - with a colour per body; null when there is nothing to draw. */
export function pumpMesh(model: CostPumpModel | null): { mesh: CostMesh; runs: ColourRun[] } | null {
  if (!model || model.status !== 'ok' || !model.placements.length) return null
  const vertices: number[] = []
  const indices: number[] = []
  const runs: ColourRun[] = []
  const min: [number, number, number] = [Infinity, Infinity, Infinity]
  const max: [number, number, number] = [-Infinity, -Infinity, -Infinity]
  for (const { part, mesh, matrix: m } of model.placements) {
    const body = model.meshes[mesh]
    const first = vertices.length / 3
    for (let i = 0; i < body.vertices.length; i += 3) {
      const [x, y, z] = [body.vertices[i], body.vertices[i + 1], body.vertices[i + 2]]
      for (let row = 0; row < 3; row += 1) {
        const v = m[row * 4] * x + m[row * 4 + 1] * y + m[row * 4 + 2] * z + m[row * 4 + 3]
        vertices.push(v)
        if (v < min[row]) min[row] = v
        if (v > max[row]) max[row] = v
      }
    }
    runs.push({ start: indices.length, count: body.indices.length, colour: partColour(part) })
    for (const i of body.indices) indices.push(first + i)
  }
  const size: [number, number, number] = [max[0] - min[0], max[1] - min[1], max[2] - min[2]]
  return { mesh: { vertices, indices, triangles: indices.length / 3, bbox: { min, max, size } } as CostMesh, runs }
}

// ------------------------------------------------------------------------------------------------ a number that saves

/** A number field that saves when it is left or on Enter; empty saves null (when it may be empty). */
export function NumberField({ label, value, hint, whole, least = 0, onSave }: {
  label: string; value: number | null; hint?: string; whole?: boolean; least?: number; onSave: (value: number | null) => void
}) {
  const id = useId()
  const shown = value == null ? '' : String(value)
  const [text, setText] = useState(shown)
  const [last, setLast] = useState(shown)
  const [wrong, setWrong] = useState('')
  if (last !== shown) { // another value came from the server
    setLast(shown)
    setText(shown)
  }
  const save = () => {
    const n = text.trim() ? Number(text) : null
    const bad = n == null ? !!whole : !Number.isFinite(n) || n < least || (whole && !Number.isInteger(n))
    setWrong(bad ? (whole ? `A whole number from ${num(least, 0)}` : `A number from ${num(least, 0)}`) : '')
    if (!bad && n !== value) onSave(n)
  }
  return (
    <label className={LABEL} htmlFor={id}>
      {label}
      <Input id={id} type="number" min={least} step={whole ? 1 : 'any'} inputMode={whole ? 'numeric' : 'decimal'} value={text}
        aria-invalid={!!wrong || undefined} aria-describedby={wrong || hint ? `${id}-hint` : undefined}
        onChange={(event) => setText(event.target.value)} onBlur={save}
        onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); save() } }} />
      {(wrong || hint) && (
        <span id={`${id}-hint`} className={wrong ? 'text-xs font-normal text-destructive' : 'text-xs font-normal text-muted-foreground'}>
          {wrong || hint}
        </span>
      )}
    </label>
  )
}

// ------------------------------------------------------------------------------------------------ words

/** An item by its own code and name only. */
export const itemText = (item: Pick<CostPumpItem, 'code' | 'name'>) => [item.code, item.name].filter(Boolean).join(' · ')

export const kindOf = (part: CostPumpPart) => (part.make_or_buy === 'make' ? 'Make' : part.make_or_buy === 'buy' ? 'Buy' : 'Make or Buy?')

export function KindBadge({ part }: { part: CostPumpPart }) {
  return <Badge variant={part.make_or_buy === 'make' ? 'info' : part.make_or_buy === 'buy' ? 'secondary' : 'warning'}>{kindOf(part)}</Badge>
}

/** "Not complete": which parts have no cost yet and what each still needs, each a link to its page. */
export function NotComplete({ pump }: { pump: CostPump }) {
  const { missing, costed, parts } = pump.totals
  if (!missing.length) return null
  return (
    <div className={WARN_BOX} role="status" data-pump-incomplete={missing.length}>
      <div className="min-w-0 flex-1">
        <div className="font-semibold text-heading">
          {costed ? 'The total is not complete' : 'No total yet'} - {num(missing.length, 0)} of {num(parts, 0)} parts have no cost yet
        </div>
        <ul className="m-0 mt-1.5 flex list-none flex-wrap gap-x-4 gap-y-1 p-0" aria-label="Parts without a cost">
          {missing.map((m) => (
            <li key={m.seq}>
              <Link to={pumpPath(pump.id, m.seq)} state={cameFrom()} className={PATH_LINK}>{m.name}</Link>
              <span className="text-muted-foreground"> - {m.needs.map((need) => need.replace(/ \(.*\)$/, '')).join(', ')}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
