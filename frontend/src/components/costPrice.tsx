// 23-Dec (owner: "a price people can trust"): where a price of the Cost Estimator comes from. PriceLabel = the small label
// beside a price ("Market price", "Estimate, to be confirmed", "Your price" ...); for a researched price it opens on mouse
// over, keyboard focus or a tap and shows the range, the day it was read, the GST note and its sources as links.
// PriceNotes = what a person must see without opening it ("nearest size: 6206"). The prices are read by people on one day
// and kept in a file (portal/market_prices.json): the page says that day and never that they are current.
import { ExternalLink } from 'lucide-react'
import { type KeyboardEvent, type PointerEvent, useEffect, useId, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover'
import { cn } from '@/lib/utils'
import type { CostPrice, CostPriceKind, CostPricesUsed } from '../costTypes'
import { LABEL, num, paise } from './costShared'
import { dayOf } from './maintenanceData'

export const PRICE_TONE: Record<CostPriceKind, string> = {
  market: 'border-success/30 bg-success-soft text-success', estimate: 'border-warning/30 bg-warning-soft text-warning',
  ours: 'border-warning/30 bg-warning-soft text-warning', own: 'border-primary/30 bg-primary-soft text-primary',
  company: 'border-border bg-muted text-foreground', recorded: 'border-border bg-muted text-foreground',
}
export const PRICE_PILL = 'inline-flex w-fit items-center rounded-full border px-2 py-0.5 text-[11px] leading-snug font-medium whitespace-nowrap'

/** The company's own machine rates per hour: not researched, so always to be confirmed. */
export function OurRate() {
  return <span className={cn(PRICE_PILL, PRICE_TONE.ours)} data-price="ours">Our rate, to be confirmed</span>
}

const OPEN_MS = 120 // the mouse rests this long before the details open
const CLOSE_MS = 160 // time to move from the label onto the details

/** The label of a price. `what` names the price for a screen reader ("Ball bearing"). */
export function PriceLabel({ price, what }: { price: CostPrice; what: string }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const trigger = useRef<HTMLButtonElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const timer = useRef<number | undefined>(undefined)
  const pinned = useRef(false) // opened by a click: it stays until the next one
  const pressed = useRef(false) // the focus came from a press, not from the keyboard
  const quiet = useRef(false) // the focus goes back to the label: do not open again
  const now = (value: boolean) => { window.clearTimeout(timer.current); if (!value) pinned.current = false; setOpen(value) }
  const later = (value: boolean, ms: number) => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => { if (value || !pinned.current) setOpen(value) }, ms)
  }
  useEffect(() => () => window.clearTimeout(timer.current), [])

  if (!price.sources.length) return <span className={cn(PRICE_PILL, PRICE_TONE[price.kind])} data-price={price.kind}>{price.label}</span>

  const hover = {
    onPointerEnter: (e: PointerEvent) => { if (e.pointerType !== 'touch') later(true, OPEN_MS) },
    onPointerLeave: (e: PointerEvent) => { if (e.pointerType !== 'touch') later(false, CLOSE_MS) },
  }
  const left = (to: EventTarget | null) => {
    if (!box.current?.contains(to as Node | null) && to !== trigger.current) now(false)
  }
  const unit = price.unit?.replace('INR/', 'per ') ?? ''
  // above the link that covers a card; open, also above the other cards' labels
  return (
    <span className={cn('relative inline-flex', open ? 'z-30' : 'z-10')}>
    <Popover open={open} onOpenChange={(value) => {
      if (!value && box.current?.contains(document.activeElement)) { quiet.current = true; trigger.current?.focus() }
      now(value)
    }}>
      <PopoverAnchor asChild>
        <button ref={trigger} type="button" data-price={price.kind} aria-expanded={open} aria-controls={open ? id : undefined}
          aria-label={`${price.label}: ${what}, show the sources`}
          className={cn(PRICE_PILL, PRICE_TONE[price.kind], 'cursor-pointer underline decoration-dotted underline-offset-2',
            'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring')}
          {...hover} onPointerDown={() => { pressed.current = true }}
          onFocus={() => { if (!pressed.current && !quiet.current) now(true); quiet.current = false }}
          onBlur={(e) => { pressed.current = false; left(e.relatedTarget) }}
          onClick={() => { const pin = !(open && pinned.current); now(pin); pinned.current = pin }}>
          {price.label}
        </button>
      </PopoverAnchor>
      {/* in its place in the page (no portal), so Tab goes from the label into the links and on */}
      <PopoverContent ref={box} id={id} portal={false} side="top" collisionPadding={{ top: 68, bottom: 12, left: 12, right: 12 }} aria-label={`${price.label}: ${what}`} data-price-details=""
        className="ui-scope max-h-(--radix-popover-content-available-height) w-auto max-w-[min(21rem,calc(100vw-1.5rem))] overflow-y-auto px-3.5 py-3 text-left text-[12.5px] leading-relaxed motion-reduce:animate-none"
        onOpenAutoFocus={(e) => e.preventDefault()} onCloseAutoFocus={(e) => e.preventDefault()}
        onInteractOutside={(e) => { if (trigger.current?.contains(e.target as Node)) e.preventDefault() }}
        {...hover} onBlur={(e) => left(e.relatedTarget)}>
        <div className="flex flex-col gap-2" onKeyDown={(e: KeyboardEvent) => { if (e.key === 'Tab') e.stopPropagation() }}>
          <div>
            <div className="text-[13px] font-semibold text-heading">{price.name}</div>
            {price.specification && <div className="text-muted-foreground">{price.specification}</div>}
          </div>
          <div className="tabular-nums" data-price-range="">
            <div><b className="font-semibold text-heading">{paise(price.inr)}</b> {unit}</div>
            {price.low != null && price.high != null && <div>Range found: {paise(price.low)} to {paise(price.high)}</div>}
            <div className="text-muted-foreground">Read on {dayOf(price.read_on)} · {price.gst}</div>
          </div>
          {price.notes.length > 0 && <div className="text-warning">{price.notes.join('; ')}</div>}
          {price.basis && <div className="text-muted-foreground">{price.basis}</div>}
          <div>
            <div className="font-semibold text-heading">{price.sources.length === 1 ? 'Source' : 'Sources'}</div>
            <ul className="m-0 flex list-none flex-col gap-1 p-0">
              {price.sources.map((s) => (
                <li key={`${s.url}|${s.title}`}>
                  <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-primary! [overflow-wrap:anywhere] focus-visible:outline-2 focus-visible:outline-ring">
                    {s.title}<ExternalLink aria-hidden="true" className="ml-1 inline size-3 align-[-1px]" /><span className="sr-only"> (opens in a new tab)</span>
                  </a>
                  {s.price && <span className="block text-[11.5px] text-muted-foreground">{s.price}</span>}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </PopoverContent>
    </Popover>
    </span>
  )
}

/** What must be read beside the price: another size, an assumption. */
export function PriceNotes({ price, className }: { price: CostPrice; className?: string }) {
  if (!price.notes.length) return null
  return <span className={cn('text-xs leading-snug text-muted-foreground [overflow-wrap:anywhere]', className)} data-price-notes="">{price.notes.join('; ')}</span>
}

const AUTO_NAME: Record<CostPriceKind, string> = {
  market: 'market price', estimate: 'estimate', company: 'company rate', recorded: 'recorded price', ours: 'recorded rate', own: 'price',
}

/** The label and notes under a price field, and the way back from a typed price to the found one. */
export function PriceUnderField({ price, auto, what, disabled, onReset }: {
  price: CostPrice | null | undefined; auto?: CostPrice | null; what: string; disabled?: boolean; onReset: () => void
}) {
  const other = auto && (!price || price.kind !== auto.kind || price.inr !== auto.inr) ? auto : null
  if (!price && !other) return null
  return (
    <div className="flex min-w-0 flex-col items-start gap-1.5" data-price-line="">
      {price && <PriceLabel price={price} what={what} />}
      {price && <PriceNotes price={price} />}
      {other && (
        <Button type="button" variant="outline" size="xs" disabled={disabled} onClick={onReset} data-price-reset="">
          Use the {AUTO_NAME[other.kind]}, {paise(other.inr)}
        </Button>
      )}
    </div>
  )
}

/** The poles of a motor whose records do not say them: 4 is assumed (the price's note says so) until one is chosen. */
export function PoleChoice({ value, disabled, onChoose }: { value: 2 | 4 | null; disabled?: boolean; onChoose: (poles: 2 | 4) => void }) {
  return (
    <fieldset className="m-0 flex min-w-0 flex-col gap-1 border-0 p-0" data-pole-choice="">
      <legend className={cn(LABEL, 'mb-1 p-0')}>Motor poles</legend>
      <div className="flex flex-wrap gap-2">
        {([2, 4] as const).map((n) => (
          <Button key={n} type="button" variant={value === n ? 'default' : 'outline'} aria-pressed={value === n} disabled={disabled}
            onClick={() => { if (value !== n) onChoose(n) }}>{n}-pole</Button>
        ))}
      </div>
    </fieldset>
  )
}

/** "Prices read on 23-Dec-2026 · 9 market prices, 3 to be confirmed" - of the prices a pump uses; '' without any.
 *  trials = how many of them the person only tries (the server counts them as typed ones). */
export function pricesLine(used: CostPricesUsed | undefined, trials = 0): string {
  if (!used) return ''
  const n = (count: number, one: string, many = `${one}s`) => (count ? [`${num(count, 0)} ${count === 1 ? one : many}`] : [])
  const counts = [
    ...n(used.market, 'market price'), ...n(used.estimate + used.ours, 'to be confirmed', 'to be confirmed'),
    ...n(used.own - trials, 'your price', 'your prices'), ...n(trials, 'trial price'), ...n(used.company, 'company rate'), ...n(used.recorded, 'recorded price'),
  ].join(', ')
  if (!counts) return ''
  return `${used.read_on && used.market + used.estimate ? `Prices read on ${dayOf(used.read_on)} · ` : ''}${counts}`
}
