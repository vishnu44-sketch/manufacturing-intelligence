// 23-Dec (owner: "an icon with an arrow ... when I click it, it should show that spare"): the full pump's 3D model with its
// parts. "Show parts" at the right edge opens the list beside the model (below it on a narrow screen). A part clicked in
// the list or on the pump is picked: it stays in full colour, the others turn see-through, an arrow with its name points at
// it, and the box under the picture gives its quantity, Make / Buy, cost and "Open part". The same part
// again, "Show all" or Escape shows the whole pump again. "Separate parts" moves the parts apart along the pump's main axis
// and "Put together" brings them back (not for a pump of separate files, whose parts lie side by side already).
// "Download image" saves the model as it is shown (picked part, parts apart, sizes, numbers, cut), without the arrow. The
// drawing itself is charts/MeshViewer.tsx.
// 28-Dec: three more buttons, all off at first: "Show sizes" (the pump's length, width and height in mm; not while the parts
// are apart and not for a pump of separate files, where they would not be the pump's), "Show numbers" (a circle for every
// part with its number in the parts list, a click picks it) and "Cut view" (the pump cut open; how deep and from which side
// under the picture). "Reset view" also puts the cut back to where it started, but leaves it on. A picked part that the cut
// has taken away has no arrow; its box says so.
// 28-Dec (owner: "in 3D can we add the price also"): "Show prices", off at first: every circle becomes number and price (what
// the part costs in one pump). It shows the numbers too; hiding the numbers hides both.
// 28-Dec (owner: "add a full screen button"): the button beside "Download image" opens all of this full screen (buttons,
// parts list, picked part; FullScreenFrame.tsx) around the same canvas, so its turn, pick and cut stay. Escape leaves the
// full screen first; the next one shows the whole pump.
// 28-Dec (owner: "see the estimated price without going to another page"): in full screen the pump's total stands under the
// parts list, in the picture's corner while the list is hidden (the labels keep off it), on a phone as a line above the
// picked part (FullTotal, CostTrial.tsx). A click on a price label opens "Try a price" for its part; Escape closes that first.
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp, FoldHorizontal, IndianRupee, ListOrdered, UnfoldHorizontal, X } from 'lucide-react'
import { type KeyboardEvent, type Ref, Suspense, useCallback, useId, useLayoutEffect, useMemo, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { cutMiddles, isCutAway, pumpCut } from '../charts/cutState'
import { inkOn } from '../charts/ink'
import { sizeLabels, sizesInWords } from '../charts/modelSizes'
import type { ModelFaultKind } from '../charts/MeshViewer'
import type { PumpLayout } from '../charts/pumpLayout'
import type { Rect } from '../charts/pumpScene'
import type { CostPump, CostPumpPart } from '../costTypes'
import { offerAsk } from '../pageHelpClick'
import { Link, pumpPath } from '../router'
import { DesignMarks, DesignToolbar, FULL_COLUMN, FULL_UNDER, MeshViewer, SizesButton, TARGET, ViewName, useDesignViews } from './CostDesignView'
import { CutButton, CutControl } from './CutControl'
import { FullScreenFrame } from './FullScreenFrame'
import { sizeFrom } from './costDims'
import { KindBadge, PATH_LINK, cameFrom, partAsk, partColour } from './costPumpShared'
import { PriceLine } from './costPrice'
import { FullTotal, TryPrice, canTry, perPump, trialSub } from './CostTrial'
import { NOTE, num, paise } from './costShared'
import { useTrials } from './useTrialPrices'

const Dot = ({ seq }: { seq: number }) => <span aria-hidden="true" className="size-3 flex-none rounded-full" style={{ background: partColour(seq) }} />
/** The dot with the part's number, the same as the model's circles. */
const NumberDot = ({ seq }: { seq: number }) => (
  <span aria-hidden="true" data-dot={seq} style={{ background: partColour(seq), color: inkOn(partColour(seq)) }}
    className={cn('flex size-[22px] flex-none items-center justify-center rounded-full leading-none font-semibold tabular-nums', seq > 99 ? 'text-[9px]' : 'text-[11px]')}>
    {seq}
  </span>
)
const times = (part: CostPumpPart) => (part.quantity > 1 ? ` × ${num(part.quantity, 0)}` : '')

/** The names as links to the parts' pages, for when there is no 3D model to pick them on. */
export function PartLinks({ pump }: { pump: CostPump }) {
  return (
    <ul className="m-0 flex list-none flex-wrap gap-2 p-0" aria-label="The parts by colour">
      {pump.parts.map((p) => (
        <li key={p.seq}>
          <Link to={pumpPath(pump.id, p.seq)} state={cameFrom()} data-legend={p.seq}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1 text-[12.5px] text-foreground! no-underline! hover:border-primary focus-visible:outline-2 focus-visible:outline-ring">
            <Dot seq={p.seq} />{p.name}{p.quantity > 1 && <span className="text-muted-foreground tabular-nums">× {num(p.quantity, 0)}</span>}
          </Link>
        </li>
      ))}
    </ul>
  )
}

/** The picked part in short, with the way to its own page; without one, how to pick. */
function PickedPart({ pump, part, cutAway, asked, onAsk, fieldClass, fieldRef, onClear }: {
  pump: CostPump; part: CostPumpPart | null; cutAway: boolean; asked: number; onAsk: (open: boolean) => void
  fieldClass?: string; fieldRef: Ref<HTMLFormElement>; onClear: () => void
}) {
  if (!part) {
    return (
      <p className={cn(NOTE, 'm-0 flex min-h-[62px] items-center rounded-lg border border-dashed border-border px-3.5 py-2.5')} data-picked-part="">
        Click a part on the pump or in the parts list to see it on its own. Drag to turn, scroll to zoom.
      </p>
    )
  }
  return (
    <div role="group" aria-label={`Selected part: ${part.name}`} data-picked-part={part.seq}
      className="flex min-h-[62px] flex-wrap items-center gap-x-5 gap-y-2 rounded-lg border border-border bg-card px-3.5 py-2.5 text-[13px]">
      <span className="flex min-w-0 items-center gap-2">
        <NumberDot seq={part.seq} />
        <span className="min-w-0 text-[14px] font-semibold text-heading [overflow-wrap:anywhere]">{part.name}</span>
        <KindBadge part={part} />
      </span>
      <span className="text-muted-foreground tabular-nums">{num(part.quantity, 0)} in one pump</span>
      {cutAway && <span className="font-medium text-warning" data-cut-away="">Cut away in the picture: change the cut to see it</span>}
      {part.unit_cost == null ? <span className="font-medium text-warning">Not costed yet</span> : (
        <span className="tabular-nums">
          <span className="text-muted-foreground">{paise(part.unit_cost)} each · </span>
          <b className="font-semibold text-heading">{paise(part.line_cost)}</b> in one pump
          {part.trial && <span className="block text-xs text-muted-foreground" data-trial-line="">{trialSub(part.line_cost, part.saved_line_cost)}</span>}
        </span>
      )}
      <PriceLine part={part} />
      <TryPrice key={part.seq} part={part} asked={asked} onAsk={onAsk} fieldClass={fieldClass} fieldRef={fieldRef} />
      <span className="ml-auto flex items-center gap-3">
        <Link to={pumpPath(pump.id, part.seq)} state={cameFrom()} data-open-part={part.seq}
          className={cn(PATH_LINK, 'inline-flex min-h-9 items-center gap-0.5 font-semibold')}>
          Open part<ChevronRight aria-hidden="true" className="size-4" />
        </Link>
        <Button type="button" variant="outline" size="sm" onClick={onClear} data-show-all=""><X aria-hidden="true" />Show all</Button>
      </span>
    </div>
  )
}

const totalSaid = (pump: CostPump) => {
  const { before, now, difference } = perPump(pump)
  return before ? `${now.label} ${now.value ?? ''}, ${difference}` : ''
}

/** Where it scrolls it stays clear of the page assistant's round button: above it on a phone, left of it in a low window. */
const OFF_HELP = 'max-sm:h-[calc(100%-68px)] max-sm:pb-0 sm:[@media(max-height:680px)]:pr-[72px]'
const NOTHING: Rect[] = []
/** In full screen the field lies over the picture's lower edge, right of the axis sign: the picture keeps its size. */
const OVER = '@min-[680px]:absolute @min-[680px]:bottom-full @min-[680px]:left-[76px] @min-[680px]:z-20 @min-[680px]:mb-5 @min-[680px]:w-[300px] '
  + '@min-[680px]:rounded-lg @min-[680px]:border @min-[680px]:border-border @min-[680px]:bg-card @min-[680px]:p-3 @min-[680px]:shadow-md'

/** What of these lies over the picture, in the picture's own pixels; the same list while nothing moves. */
function useTaken(picture: HTMLElement | null, over: (HTMLElement | null)[], when: unknown): Rect[] {
  const [taken, setTaken] = useState(NOTHING)
  const [one, two] = over
  useLayoutEffect(() => {
    if (!picture) return
    const all = [one, two].filter((el) => el != null)
    const measure = () => {
      const own = picture.getBoundingClientRect()
      const next = all.map((el) => el.getBoundingClientRect())
        .filter((r) => r.width > 0 && r.left < own.right && r.right > own.left && r.top < own.bottom && r.bottom > own.top)
        .map((r) => ({ left: Math.round(r.left - own.left), top: Math.round(r.top - own.top), right: Math.round(r.right - own.left), bottom: Math.round(r.bottom - own.top) }))
      setTaken((now) => (JSON.stringify(now) === JSON.stringify(next) ? now : next.length ? next : NOTHING))
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const watch = new ResizeObserver(measure)
    for (const el of [picture, ...all]) watch.observe(el)
    return () => watch.disconnect()
  }, [picture, one, two, when])
  return taken
}

export function PumpStage({ pump, layout, onError }: { pump: CostPump; layout: PumpLayout; onError: (fault: ModelFaultKind) => void }) {
  const views = useDesignViews(pump.name)
  const [open, setOpen] = useState(false)
  const [seq, setSeq] = useState<number | null>(null)
  const [apart, setApart] = useState(false)
  const [said, setSaid] = useState('')
  const [sizesOn, setSizesOn] = useState(false)
  const [numbers, setNumbers] = useState(false)
  const [pricesOn, setPricesOn] = useState(false)
  const [cut, setCut] = useState(() => pumpCut(layout))
  const [full, setFull] = useState(false)
  const [asked, setAsked] = useState(0) // "Try a price" of the picked part: 0 = closed, a new number = the cursor in it
  const [picture, setPicture] = useState<HTMLElement | null>(null)
  const [total, setTotal] = useState<HTMLElement | null>(null)
  const [field, setField] = useState<HTMLElement | null>(null)
  const taken = useTaken(picture, [total, field], `${full}|${open}`)
  const trying = useTrials() != null
  const listId = useId()
  const whole = pump.source !== 'files' // the parts of separate files lie side by side: no sizes of a pump, nothing to separate
  const labels = useMemo(() => (whole ? sizeLabels(layout.size, { known: sizeFrom(pump.size_mm), places: 0 }) : null), [whole, layout, pump.size_mm])
  const middles = useMemo(() => cutMiddles(layout, apart), [layout, apart])
  const part = pump.parts.find((p) => p.seq === seq) ?? null

  const clear = () => { setSeq(null); setAsked(0) }
  const pick = useCallback((next: number) => {
    setSeq((now) => (now === next ? null : next))
    setAsked(0)
    const one = next === seq ? null : pump.parts.find((p) => p.seq === next)
    if (one) offerAsk({ item: pump.name, ...partAsk(one) }) // the page assistant's text box
  }, [seq, pump])
  const pickPrice = useCallback((next: number) => { // a price label: the field too; a picked part stays picked
    const one = pump.parts.find((p) => p.seq === next)
    const can = trying && !!one && canTry(one)
    if (next !== seq || !can) pick(next)
    if (can) setAsked((n) => n + 1)
  }, [seq, pump, pick, trying])
  // what a screen reader hears: the picked part, or that all are back
  const [last, setLast] = useState<number | null>(null)
  if (last !== seq) {
    setLast(seq)
    setSaid(part ? `${part.name} selected, ${num(part.quantity, 0)} in one pump` : 'The whole pump is shown')
  }
  const separate = () => {
    setApart(!apart)
    setCut((now) => ({ ...now, position: cutMiddles(layout, !apart)[now.direction] })) // the pump is longer now: through its middle again
    setSaid(apart ? 'The parts are put together' : 'The parts are separated')
  }
  const showSizes = () => {
    setSizesOn(!sizesOn)
    setSaid(sizesOn || !labels ? 'The sizes are hidden' : sizesInWords(labels))
  }
  const numbered = numbers || pricesOn
  const showNumbers = () => {
    setNumbers(!numbered)
    setPricesOn(false)
    setSaid(numbered ? 'The part numbers are hidden' : 'The parts have their numbers from the parts list')
  }
  const showPrices = () => {
    setPricesOn(!pricesOn)
    setSaid(pricesOn ? 'The prices are hidden' : 'The parts have their numbers and what each costs in one pump')
  }
  const prices = useMemo(() => (pricesOn ? new Map(pump.parts.map((p) => [p.seq, { cost: p.line_cost, trial: !!p.trial }])) : null), [pricesOn, pump.parts])
  const closeField = () => { setAsked(0); return asked > 0 }
  const escape = (event: KeyboardEvent) => {
    if (event.key !== 'Escape' || event.defaultPrevented || seq == null) return // "Try a price" closes first
    event.preventDefault()
    if (!closeField()) clear()
  }
  const name = part ? `${part.name}${times(part)}` : ''
  const nameOf = useCallback((n: number) => pump.parts.find((p) => p.seq === n)?.name ?? `Part ${n}`, [pump])
  const viewed = useMemo(() => ({ layout, colourOf: partColour, selected: seq, name, apart, numbers, prices, nameOf, onPick: pick, onPrice: pickPrice, taken }),
    [layout, seq, name, apart, numbers, prices, nameOf, pick, pickPrice, taken])

  return (
    <div className="min-w-0" onKeyDown={escape} data-pump-stage={apart ? 'apart' : 'together'}>
      <FullScreenFrame open={full} title={`3D model · ${pump.name}`} onClose={() => setFull(false)} onEscape={closeField}>
        <div className={cn('flex min-w-0 flex-col gap-3', full && FULL_COLUMN, full && OFF_HELP)}>
          <DesignToolbar views={views} full={full} onFull={() => setFull(true)} onReset={() => setCut((now) => ({ ...pumpCut(layout, apart), on: now.on }))}>
            {whole && (
              <Button type="button" variant="outline" className={cn(TARGET, 'w-[154px] gap-1.5')} onClick={separate} data-separate={apart ? 'together' : 'apart'}>
                {apart ? <FoldHorizontal aria-hidden="true" className="size-4" /> : <UnfoldHorizontal aria-hidden="true" className="size-4" />}
                {apart ? 'Put together' : 'Separate parts'}
              </Button>
            )}
            <DesignMarks>
              {labels && <SizesButton on={sizesOn && !apart} disabled={apart} onClick={showSizes} />}
              <Button type="button" variant={numbered ? 'secondary' : 'outline'} className={cn(TARGET, 'w-[152px] gap-1.5')} onClick={showNumbers}
                data-numbers-toggle={numbered ? 'on' : 'off'}>
                <ListOrdered aria-hidden="true" className="size-4" />{numbered ? 'Hide numbers' : 'Show numbers'}
              </Button>
              <Button type="button" variant={pricesOn ? 'secondary' : 'outline'} className={cn(TARGET, 'w-[132px] gap-1.5')} aria-pressed={pricesOn}
                onClick={showPrices} data-prices-toggle={pricesOn ? 'on' : 'off'}>
                <IndianRupee aria-hidden="true" className="size-4" />{pricesOn ? 'Hide prices' : 'Show prices'}
              </Button>
              <CutButton cut={cut} onChange={setCut} />
            </DesignMarks>
          </DesignToolbar>
          <div className={cn('grid min-w-0 grid-cols-1 gap-3', full && 'flex-[1_0_auto] content-start @min-[680px]:grid-rows-[1fr] @min-[680px]:content-stretch', open && '@min-[680px]:grid-cols-[minmax(0,1fr)_240px]')}>
            <div ref={setPicture} className={cn('relative min-w-0 overflow-hidden rounded-xl border border-border bg-muted has-[canvas:focus-visible]:outline-2 has-[canvas:focus-visible]:-outline-offset-2 has-[canvas:focus-visible]:outline-ring',
              full ? 'h-[max(260px,42dvh)] @min-[680px]:h-auto @min-[680px]:min-h-[260px]' : 'h-[min(60vh,520px)]',
              full && !open && '@min-[680px]:col-start-1 @min-[680px]:row-start-1')}>
              <div className="absolute inset-0">
                <Suspense fallback={<Skeleton className="size-full rounded-none" />}>
                  <MeshViewer pump={viewed} label={pump.name} handle={views.viewer} sizes={sizesOn && !apart ? labels : null} cut={cut} onError={onError}
                    onFree={views.free} />
                </Suspense>
              </div>
              <ViewName view={views.view} />
              <Button type="button" variant="outline" aria-expanded={open} aria-controls={open ? listId : undefined} onClick={() => setOpen(!open)}
                data-parts-toggle="" className="absolute top-2 right-0 h-11 gap-1 rounded-r-none border-r-0 bg-card px-3 shadow-sm">
                {open ? <ChevronRight aria-hidden="true" className="hidden size-4 @min-[680px]:block" /> : <ChevronLeft aria-hidden="true" className="hidden size-4 @min-[680px]:block" />}
                {open ? <ChevronUp aria-hidden="true" className="size-4 @min-[680px]:hidden" /> : <ChevronDown aria-hidden="true" className="size-4 @min-[680px]:hidden" />}
                {open ? 'Hide parts' : 'Show parts'}
              </Button>
            </div>
            {(open || full) && (
              // beside the picture the list and the total are as high as the picture, and the list scrolls; on a narrow
              // screen the list stands below the picked part. The list hidden: the total in the picture's corner
              <div className={cn('order-3 min-w-0 @min-[680px]:order-none @min-[680px]:flex @min-[680px]:flex-col @min-[680px]:gap-3',
                !open && 'hidden @min-[680px]:z-10 @min-[680px]:col-start-1 @min-[680px]:row-start-1 @min-[680px]:m-2 @min-[680px]:w-[224px] @min-[680px]:self-end @min-[680px]:justify-self-end')}>
                {open && (
                  <div className={cn('relative min-w-0 @min-[680px]:flex-1', full && '@min-[680px]:min-h-[132px]')}>
                    <ul id={listId} aria-label="Parts on the pump"
                      className="m-0 flex list-none flex-col gap-0.5 rounded-xl border border-border bg-card p-1.5 @min-[680px]:absolute @min-[680px]:inset-0 @min-[680px]:overflow-y-auto">
                      {pump.parts.map((p) => (
                        <li key={p.seq}>
                          <button type="button" aria-pressed={p.seq === seq} onClick={() => pick(p.seq)} data-pick={p.seq}
                            className={cn('flex min-h-10 w-full cursor-pointer items-center gap-2.5 rounded-lg border border-transparent bg-transparent px-2.5 py-1.5 text-left text-[13px] text-foreground',
                              'hover:bg-accent focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring',
                              p.seq === seq && 'border-primary/40 bg-primary-soft font-semibold text-heading hover:bg-primary-soft')}>
                            <NumberDot seq={p.seq} />
                            <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{p.name}</span>
                            <span className="flex-none text-muted-foreground tabular-nums">× {num(p.quantity, 0)}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {full && <FullTotal ref={setTotal} pump={pump} onSay={setSaid} className={cn('hidden flex-none @min-[680px]:block', !open && 'rounded-lg bg-card shadow-md')} />}
              </div>
            )}
            <div className={cn('order-2 min-w-0 @min-[680px]:order-none @min-[680px]:col-span-full', full && FULL_UNDER, full && 'relative')}>
              <CutControl cut={cut} onChange={setCut} middles={middles} className="mb-3" />
              {full && <FullTotal line pump={pump} onSay={setSaid} className="mb-3 @min-[680px]:hidden" />}
              <PickedPart pump={pump} part={part} cutAway={seq != null && isCutAway(layout, cut, seq, apart)} asked={asked} fieldRef={setField}
                onAsk={(next) => setAsked(next ? 1 : 0)} fieldClass={full ? OVER : undefined} onClear={clear} />
            </div>
          </div>
          <span className="sr-only" role="status" data-pump-said="">{said}</span>
          {full && <span className="sr-only" role="status" data-total-said="">{totalSaid(pump)}</span>}
        </div>
      </FullScreenFrame>
    </div>
  )
}
