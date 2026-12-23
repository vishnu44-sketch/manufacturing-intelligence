// 22-Dec (owner's "numbers, not text" request): the Product Lifecycle page shows KPI tiles, numbers and charts first; every
// sentence (the We have / We see / Next action blocks, the ML headlines, sub lines, captions, notes, record ids) sits
// behind a "Show details" toggle that starts hidden. One choice for all the popups of a page visit (the stage popup,
// Next / Previous stage, the RFQ cost, customer, machine and quality popups): DetailsProvider holds it (LifecyclePage);
// without a provider a view keeps its own choice.
import { ChevronDown, ChevronUp } from 'lucide-react'
import { type ReactNode, createContext, useContext, useState } from 'react'
import { cn } from '@/lib/utils'

interface DetailsState { shown: boolean; setShown: (shown: boolean) => void }

const DetailsContext = createContext<DetailsState | null>(null)

export function DetailsProvider({ value, children }: { value: DetailsState; children: ReactNode }) {
  return <DetailsContext.Provider value={value}>{children}</DetailsContext.Provider>
}

/** The details choice of the views inside the page (the provider's, or this view's own). A popup that may be drawn
 *  without the page (the tests) wraps its content in <DetailsProvider value={useDetails()}> so its parts share it. */
export function useDetails(): DetailsState {
  const own = useState(false)
  const shared = useContext(DetailsContext)
  return shared ?? { shown: own[0], setShown: own[1] }
}

/** "Show details" / "Hide details". */
export function DetailsToggle({ shown, onToggle, controls, className }:
  { shown: boolean; onToggle: () => void; controls?: string; className?: string }) {
  const Icon = shown ? ChevronUp : ChevronDown
  return (
    <button type="button" aria-expanded={shown} aria-controls={controls} onClick={onToggle} data-details-toggle={shown ? 'shown' : 'hidden'}
      className={cn('inline-flex h-7 flex-none items-center gap-1 rounded-md border border-border bg-card px-2 text-[12px] font-medium text-foreground transition-colors',
        'hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring', className)}>
      <Icon aria-hidden="true" className="size-3.5" />{shown ? 'Hide details' : 'Show details'}
    </button>
  )
}

/** The shared toggle of the popups. */
export function PopupDetailsToggle({ className }: { className?: string }) {
  const { shown, setShown } = useDetails()
  return <DetailsToggle shown={shown} onToggle={() => setShown(!shown)} className={className} />
}

/** Its children only while the details are shown. */
export function Details({ children }: { children: ReactNode }) {
  return useDetails().shown ? <>{children}</> : null
}
