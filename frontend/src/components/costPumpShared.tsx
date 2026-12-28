// 23-Dec: small pieces of the Cost Estimator's whole pump (CostPumpPage.tsx, CostPumpPart.tsx): the Back button with the
// clickable path, a colour per part, a number that saves when it is left (or on Enter), the Make / Buy badge and the "not complete" note. Theme colour names only.
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Fragment, type MouseEvent, useId, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { CostPump, CostPumpItem, CostPumpPart } from '../costTypes'
import { small } from '../pageHelpClick'
import { Link, pumpPath, useRouter } from '../router'
import { cn } from '@/lib/utils'
import { LABEL, WARN_BOX, num, paise } from './costShared'

// ------------------------------------------------------------------------------------------------ Back and the path

export interface Crumb { label: string; to?: string }

/** 28-Dec: the pages of the pump that lie behind this one in the browser's history, the last one just before it. They go
 *  along with every address (cameFrom), so Back is always the browser's Back, and a refresh keeps them. */
export const pagesBehind = (state: unknown = window.history.state): string[] => {
  const behind = (state as { pumpBehind?: unknown } | null)?.pumpBehind
  return Array.isArray(behind) ? behind.filter((page) => typeof page === 'string') : []
}
export const cameFrom = () => ({ pumpBehind: [...pagesBehind(), window.location.pathname] })

export const PATH_LINK = 'rounded-sm text-primary! no-underline! hover:underline! focus-visible:outline-2 focus-visible:outline-ring'

/** Back = the browser's Back when a page of the pump lies behind this one; on an address opened directly it is the page
 *  above, in the place of this one (so the browser's Back does not come down here again). A click on the path goes back
 *  to that page when it lies behind; else it is a plain link. */
export function PumpBar({ crumbs, parent }: { crumbs: Crumb[]; parent: string }) {
  const { navigate, state } = useRouter()
  const behind = pagesBehind(state)
  const back = () => {
    if (behind.length) window.history.back()
    else navigate(parent, { replace: true })
  }
  const up = (event: MouseEvent, to: string) => {
    const at = behind.lastIndexOf(to)
    if (at < 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    window.history.go(at - behind.length)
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
            {c.to ? <Link to={c.to} state={cameFrom()} onClick={(event) => up(event, c.to!)} className={PATH_LINK}>{c.label}</Link>
              : <span aria-current="page" className="font-medium text-heading [overflow-wrap:anywhere]">{c.label}</span>}
          </Fragment>
        ))}
      </nav>
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the big cards

/** A card that opens the next page, and the picture in it (the paper is white in both themes). */
export const BIG_BUTTON = 'group flex min-h-[190px] min-w-0 flex-col gap-2 rounded-xl border border-border bg-card p-4 text-foreground! no-underline! '
  + 'transition-colors hover:border-primary hover:bg-primary-soft/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'
export const PICTURE = 'block w-full rounded-lg border border-border bg-white object-contain p-2'

// ------------------------------------------------------------------------------------------------ a part's colour

// muted, told apart in the light and the dark theme; a pump with more parts starts again
const COLOURS = ['#7C93B8', '#C98F6B', '#7FA98A', '#9A8BC0', '#C2A95E', '#6FA6AE', '#B57F8E', '#8FA35F', '#A88F78', '#C08BB4',
  '#7E8C99', '#B9766A']

/** The colour of a pump's part (by its number, 1 first). */
export const partColour = (seq: number) => COLOURS[(seq - 1) % COLOURS.length]

// ------------------------------------------------------------------------------------------------ a number that saves

/** A number field that saves when it is left or on Enter; empty saves null (when it may be empty). `found`: the value is
 *  a found price, which an empty field brings back. */
export function NumberField({ label, value, hint, whole, found, least = 0, onSave }: {
  label: string; value: number | null; hint?: string; whole?: boolean; found?: boolean; least?: number; onSave: (value: number | null) => void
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
    if (n == null && found) setText(shown)
  }
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <label className={LABEL} htmlFor={id}>{label}</label>
      <Input id={id} type="number" min={least} step={whole ? 1 : 'any'} inputMode={whole ? 'numeric' : 'decimal'} value={text}
        aria-invalid={!!wrong || undefined} aria-describedby={wrong || hint ? `${id}-hint` : undefined}
        onChange={(event) => setText(event.target.value)} onBlur={save}
        onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); save() } }} />
      {(wrong || hint) && (
        <span id={`${id}-hint`} className={wrong ? 'text-xs font-normal text-destructive' : 'text-xs font-normal text-muted-foreground'}>
          {wrong || hint}
        </span>
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ words

/** An item by its own code and name only. */
export const itemText = (item: Pick<CostPumpItem, 'code' | 'name'>) => [item.code, item.name].filter(Boolean).join(' · ')

export const kindOf = (part: CostPumpPart) => (part.make_or_buy === 'make' ? 'Make' : part.make_or_buy === 'buy' ? 'Buy' : 'Make or Buy?')

/** 24-Dec: a part's card, and its pick on the 3D model, for a question to the page assistant (pageHelpClick.tsx). Always the
 *  saved cost: a trial price stays in this tab, and a question is kept with the chat. */
export const partAsk = (part: CostPumpPart) => ({
  card: `the part ${part.name}`,
  value: `${num(part.quantity, 0)} in one pump, ${small(kindOf(part))}, ${costText(part.trial ? part.saved_line_cost : part.line_cost)}`,
})
const costText = (cost: number | null | undefined) => (cost == null ? 'not costed yet' : paise(cost))

export function KindBadge({ part }: { part: CostPumpPart }) {
  return <Badge variant={part.make_or_buy === 'make' ? 'info' : part.make_or_buy === 'buy' ? 'secondary' : 'warning'}>{kindOf(part)}</Badge>
}

/** The two-button Make / Buy choice ('' = not decided yet). */
export function MakeOrBuy({ value, hint, onChoose }: {
  value: 'make' | 'buy' | ''; hint?: string; onChoose: (value: 'make' | 'buy') => void
}) {
  return (
    <fieldset className="m-0 flex min-w-0 flex-col gap-1 border-0 p-0">
      <legend className={cn(LABEL, 'mb-1 p-0')}>Make or Buy</legend>
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Make or Buy">
        {([['make', 'Make'], ['buy', 'Buy']] as const).map(([key, name]) => (
          <Button key={key} type="button" className="min-w-[84px]" variant={value === key ? 'default' : 'outline'}
            aria-pressed={value === key} onClick={() => { if (value !== key) onChoose(key) }} data-choose={key}>{name}</Button>
        ))}
        {hint && <span className="text-xs text-muted-foreground" data-make-or-buy-hint="">{hint}</span>}
      </div>
    </fieldset>
  )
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
