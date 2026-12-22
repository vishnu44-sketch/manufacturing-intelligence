// 22-Dec (owner decision): an order line's stage without records of its own shows its product's history for that stage
// (portal/lifecycle_fallback.py). This is the note line that says so - on the stage card (one line) and in the stage
// popup (with the line's own reason) - plus the order-line picker's progress mark ("Open - in progress").
import { History } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { LifecycleFallback, LifecycleLine } from '../lifecycleTypes'

export const OPEN_LINE_LABEL = 'Open - in progress'

export const PROGRESS_LABEL: Record<NonNullable<LifecycleLine['progress']>, string> = {
  full: 'Full lifecycle', open: OPEN_LINE_LABEL, canceled: 'Canceled',
}

/** The note line of a product-history stage; nothing when the stage shows the line's own records. */
export function FallbackNote({ fallback, compact = false, className }:
  { fallback: LifecycleFallback | null | undefined; compact?: boolean; className?: string }) {
  if (!fallback?.note) return null
  return (
    <span className={cn('flex min-w-0 items-start gap-1 text-[11px] leading-snug text-primary', className)}
      data-fallback-note={fallback.product} title={`${fallback.note} ${fallback.reason}`.trim()}>
      <History aria-hidden="true" className="mt-px size-3 flex-none" />
      <span className={cn('min-w-0', compact ? 'line-clamp-1' : '')}>
        {fallback.note}
        {!compact && fallback.reason && <span className="text-muted-foreground"> ({fallback.reason})</span>}
      </span>
    </span>
  )
}

/** The picker's mark of an order line: "Open - in progress" for an open one, else nothing (its status says the rest). */
export function progressMark(progress: LifecycleLine['progress']): string {
  return progress === 'open' ? PROGRESS_LABEL.open : ''
}
