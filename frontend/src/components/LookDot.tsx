// 23-Dec: the small mark of what a card is, the same in the Knowledge graph's legend, chips, lists and search: a disc in its
// colour with its white icon (graphData.lookOf), so the colour is never the only sign. A name always stands beside it.
import { cn } from '@/lib/utils'
import { ICON_BOX, LOOK_ICONS } from '../charts/graphLook'
import { type GraphLook, LOOK_COLOURS } from './graphData'

export default function LookDot({ look, className }: { look: GraphLook; className?: string }) {
  return (
    <span aria-hidden="true" data-look={look} style={{ background: LOOK_COLOURS[look] }}
      className={cn('inline-flex size-4 flex-none items-center justify-center rounded-full text-white', className)}>
      <svg viewBox={`0 0 ${ICON_BOX} ${ICON_BOX}`} className="size-[64%]"><path d={LOOK_ICONS[look]} fill="currentColor" /></svg>
    </span>
  )
}
