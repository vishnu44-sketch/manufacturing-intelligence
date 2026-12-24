// 23-Dec (owner: "an icon with an arrow ... when I click it, it should show that spare"): the full pump's 3D model with its
// parts. "Show parts" at the right edge opens the list beside the model (below it on a narrow screen). A part clicked in
// the list or on the pump is picked: it stays in full colour, the others turn see-through, an arrow with its name points at
// it, and the box under the picture gives its quantity, Make / Buy, cost, price label and "Open part". The same part
// again, "Show all" or Escape shows the whole pump again. "Separate parts" moves the parts apart along the pump's main axis
// and "Put together" brings them back (not for a pump of separate files, whose parts lie side by side already).
// "Download image" saves the model as it is shown (picked part, parts apart), without the arrow. The drawing itself is
// charts/MeshViewer.tsx.
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp, FoldHorizontal, UnfoldHorizontal, X } from 'lucide-react'
import { type KeyboardEvent, Suspense, useCallback, useId, useMemo, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { PumpLayout } from '../charts/pumpLayout'
import type { CostPump, CostPumpPart } from '../costTypes'
import { offerAsk } from '../pageHelpClick'
import { Link, pumpPath } from '../router'
import { DesignToolbar, MeshViewer, TARGET, ViewName, useDesignViews } from './CostDesignView'
import { KindBadge, PATH_LINK, cameFrom, partAsk, partColour } from './costPumpShared'
import { PriceLabel, PriceNotes } from './costPrice'
import { NOTE, num, paise } from './costShared'

const Dot = ({ seq }: { seq: number }) => <span aria-hidden="true" className="size-3 flex-none rounded-full" style={{ background: partColour(seq) }} />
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
function PickedPart({ pump, part, onClear }: { pump: CostPump; part: CostPumpPart | null; onClear: () => void }) {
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
        <Dot seq={part.seq} />
        <span className="min-w-0 text-[14px] font-semibold text-heading [overflow-wrap:anywhere]">{part.name}</span>
        <KindBadge part={part} />
      </span>
      <span className="text-muted-foreground tabular-nums">{num(part.quantity, 0)} in one pump</span>
      {part.unit_cost == null ? <span className="font-medium text-warning">Not costed yet</span> : (
        <span className="tabular-nums">
          <span className="text-muted-foreground">{paise(part.unit_cost)} each · </span>
          <b className="font-semibold text-heading">{paise(part.line_cost)}</b> in one pump
        </span>
      )}
      {part.price && (
        <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
          {part.make_or_buy === 'make' && <span className="text-xs text-muted-foreground tabular-nums">Material {paise(part.price.inr)}/kg</span>}
          <PriceLabel price={part.price} what={part.name} />
          <PriceNotes price={part.price} />
        </span>
      )}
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

export function PumpStage({ pump, layout, onError }: { pump: CostPump; layout: PumpLayout; onError: (reason: string) => void }) {
  const views = useDesignViews(pump.name)
  const [open, setOpen] = useState(false)
  const [seq, setSeq] = useState<number | null>(null)
  const [apart, setApart] = useState(false)
  const [said, setSaid] = useState('')
  const listId = useId()
  const part = pump.parts.find((p) => p.seq === seq) ?? null

  const clear = () => setSeq(null)
  const pick = useCallback((next: number) => {
    setSeq((now) => (now === next ? null : next))
    const one = next === seq ? null : pump.parts.find((p) => p.seq === next)
    if (one) offerAsk({ item: pump.name, ...partAsk(one) }) // the page assistant's text box
  }, [seq, pump])
  // what a screen reader hears: the picked part, or that all are back
  const [last, setLast] = useState<number | null>(null)
  if (last !== seq) {
    setLast(seq)
    setSaid(part ? `${part.name} selected, ${num(part.quantity, 0)} in one pump` : 'The whole pump is shown')
  }
  const separate = () => {
    setApart(!apart)
    setSaid(apart ? 'The parts are put together' : 'The parts are separated')
  }
  const escape = (event: KeyboardEvent) => {
    if (event.key !== 'Escape' || event.defaultPrevented || seq == null) return // an open price box closes first
    event.preventDefault()
    clear()
  }
  const name = part ? `${part.name}${times(part)}` : ''
  const viewed = useMemo(() => ({ layout, colourOf: partColour, selected: seq, name, apart, onPick: pick }), [layout, seq, name, apart, pick])

  return (
    <div className="flex min-w-0 flex-col gap-3" onKeyDown={escape} data-pump-stage={apart ? 'apart' : 'together'}>
      <DesignToolbar views={views}>
        {pump.source !== 'files' && (
          <Button type="button" variant="outline" className={cn(TARGET, 'gap-1.5')} onClick={separate} data-separate={apart ? 'together' : 'apart'}>
            {apart ? <FoldHorizontal aria-hidden="true" className="size-4" /> : <UnfoldHorizontal aria-hidden="true" className="size-4" />}
            {apart ? 'Put together' : 'Separate parts'}
          </Button>
        )}
      </DesignToolbar>
      <div className={cn('grid min-w-0 grid-cols-1 gap-3', open && '@min-[760px]:grid-cols-[minmax(0,1fr)_280px]')}>
        <div className="relative h-[min(60vh,520px)] min-w-0 overflow-hidden rounded-xl border border-border bg-muted has-[canvas:focus-visible]:outline-2 has-[canvas:focus-visible]:outline-offset-2 has-[canvas:focus-visible]:outline-ring">
          <Suspense fallback={<Skeleton className="size-full rounded-none" />}>
            <MeshViewer pump={viewed} label={pump.name} handle={views.viewer} onError={onError} onFree={views.free} />
          </Suspense>
          <ViewName view={views.view} />
          <Button type="button" variant="outline" aria-expanded={open} aria-controls={open ? listId : undefined} onClick={() => setOpen(!open)}
            data-parts-toggle="" className="absolute top-2 right-0 h-11 gap-1 rounded-r-none border-r-0 bg-card px-3 shadow-sm">
            {open ? <ChevronRight aria-hidden="true" className="hidden size-4 @min-[760px]:block" /> : <ChevronLeft aria-hidden="true" className="hidden size-4 @min-[760px]:block" />}
            {open ? <ChevronUp aria-hidden="true" className="size-4 @min-[760px]:hidden" /> : <ChevronDown aria-hidden="true" className="size-4 @min-[760px]:hidden" />}
            {open ? 'Hide parts' : 'Show parts'}
          </Button>
        </div>
        {open && (
          // beside the picture it is as high as the picture and scrolls; on a narrow screen it stands below the picked part
          <div className="relative order-3 min-w-0 @min-[760px]:order-none">
            <ul id={listId} aria-label="Parts on the pump"
              className="m-0 flex list-none flex-col gap-0.5 rounded-xl border border-border bg-card p-1.5 @min-[760px]:absolute @min-[760px]:inset-0 @min-[760px]:overflow-y-auto">
              {pump.parts.map((p) => (
                <li key={p.seq}>
                  <button type="button" aria-pressed={p.seq === seq} onClick={() => pick(p.seq)} data-pick={p.seq}
                    className={cn('flex min-h-10 w-full cursor-pointer items-center gap-2.5 rounded-lg border border-transparent bg-transparent px-2.5 py-1.5 text-left text-[13px] text-foreground',
                      'hover:bg-accent focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring',
                      p.seq === seq && 'border-primary/40 bg-primary-soft font-semibold text-heading hover:bg-primary-soft')}>
                    <Dot seq={p.seq} />
                    <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{p.name}</span>
                    <span className="flex-none text-muted-foreground tabular-nums">× {num(p.quantity, 0)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div className="order-2 min-w-0 @min-[760px]:order-none @min-[760px]:col-span-full">
          <PickedPart pump={pump} part={part} onClear={clear} />
        </div>
      </div>
      <span className="sr-only" role="status" data-pump-said="">{said}</span>
    </div>
  )
}
