// 28-Dec: the buttons of the 3D model's cut view. CutButton ("Cut view" on / off) stands with the picture's other buttons;
// CutControl stands under the picture while the cut is on: how deep it goes, from which side one looks at it, and the
// other half. So the picture does not move when the cut is switched on. The state is the parent's (charts/cutState.ts:
// pumpCut / partCut); charts/cutView.ts draws it. Needs its own @source line in tailwind.css.
//   <CutButton cut={cut} onChange={setCut} />   <CutControl cut={cut} onChange={setCut} middles={cutMiddles(layout, apart)} />
import { FlipHorizontal2, Scissors } from 'lucide-react'
import { useId } from 'react'
import { Button } from '@/components/ui/button'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { cn } from '@/lib/utils'
import type { CutDirection, CutMiddles, CutState } from '../charts/cutState'

const DIRECTIONS: [CutDirection, string][] = [['side', 'Side'], ['front', 'Front'], ['top', 'Top']]
const TARGET = 'h-11 min-w-11' // easy to hit with a finger

export function CutButton({ cut, onChange }: { cut: CutState; onChange: (next: CutState) => void }) {
  return (
    <Button type="button" variant={cut.on ? 'secondary' : 'outline'} className={cn(TARGET, 'gap-1.5')} aria-pressed={cut.on}
      onClick={() => onChange({ ...cut, on: !cut.on })} data-cut-toggle="">
      <Scissors aria-hidden="true" className="size-4" />Cut view
    </Button>
  )
}

/** Nothing while the cut is off. */
export function CutControl({ cut, onChange, middles, className }: {
  cut: CutState
  onChange: (next: CutState) => void
  /** Where the slider goes when another direction is chosen (50 without it). */
  middles?: CutMiddles
  className?: string
}) {
  const id = useId()
  if (!cut.on) return null
  const position = Math.round(cut.position)
  return (
    <div role="group" aria-label="Cut" data-cut={cut.direction} className={cn('flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2', className)}>
      <div className="flex min-w-[min(100%,220px)] flex-1 items-center gap-3">
        <label htmlFor={id} className="flex-none text-[13px] font-medium text-foreground">Cut depth</label>
        <input id={id} type="range" min={0} max={100} step={1} value={position}
          onChange={(e) => onChange({ ...cut, position: Number(e.target.value) })} aria-valuetext={`${position} percent`}
          className="h-11 min-w-0 flex-1 cursor-pointer accent-primary" />
        <span aria-hidden="true" className="w-10 flex-none text-right text-[13px] text-muted-foreground tabular-nums">{position}%</span>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span aria-hidden="true" className="flex-none text-[13px] font-medium text-foreground">Cut from</span>
        <Segmented aria-label="Cut from" className="h-11">
          {DIRECTIONS.map(([key, name]) => (
            <SegmentedItem key={key} pressed={cut.direction === key} aria-label={`${name} cut`} className="h-10 min-w-11 text-[13px]"
              onClick={() => { if (key !== cut.direction) onChange({ ...cut, direction: key, position: middles?.[key] ?? 50 }) }}
              data-cut-direction={key}>{name}</SegmentedItem>
          ))}
        </Segmented>
        <Button type="button" variant={cut.flip ? 'secondary' : 'outline'} className={cn(TARGET, 'gap-1.5')} aria-pressed={cut.flip}
          onClick={() => onChange({ ...cut, flip: !cut.flip })} data-cut-flip="">
          <FlipHorizontal2 aria-hidden="true" className="size-4" />Other side
        </Button>
      </div>
    </div>
  )
}
