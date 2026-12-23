// 23-Dec (owner): the Product Lifecycle page follows ONE pump. The "Select product" button at the right end of the top
// bar opens a small list - the pump names and codes only, a tick on the one shown - and "All products" (the company-wide
// view) small at its end. A choice, Escape or a click outside closes it. The list comes from the server
// (portal/lifecycle_pumps.py), so it is kept in one place.
import { Check, ChevronDown } from 'lucide-react'
import { type KeyboardEvent, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/utils'
import type { LifecyclePump } from '../lifecycleTypes'

const ITEM = 'flex w-full min-w-0 items-center gap-2 rounded-md px-2 text-left transition-colors hover:bg-accent focus-visible:bg-accent focus-visible:outline-2 focus-visible:outline-ring'

export default function LifecycleProductPicker({ pumps, current, all, error, onRetry, onPick, onAll }: {
  pumps: LifecyclePump[] | null // null: not read yet
  current: string // the product shown ('' in the company-wide view)
  all: boolean // the company-wide view is shown
  error: string
  onRetry: () => void
  onPick: (code: string) => void
  onAll: () => void
}) {
  const [open, setOpen] = useState(false)
  const list = useRef<HTMLDivElement>(null)
  const choose = (go: () => void) => { setOpen(false); go() }
  const items = () => [...(list.current?.querySelectorAll<HTMLElement>('[role="menuitemradio"]') ?? [])]

  function onKeys(event: KeyboardEvent) {
    const all = items()
    if (!all.length) return
    const at = all.indexOf(document.activeElement as HTMLElement)
    const to = { ArrowDown: (at + 1) % all.length, ArrowUp: (at - 1 + all.length) % all.length, Home: 0, End: all.length - 1 }[event.key]
    if (to === undefined) return
    event.preventDefault()
    all[to].focus()
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild aria-haspopup="menu">
        <Button type="button" size="xs" className="h-7 flex-none" data-select-product="">
          Select product<ChevronDown aria-hidden="true" />
        </Button>
      </PopoverTrigger>
      <PopoverContent ref={list} role="menu" aria-label="Select product" align="end" sideOffset={6} collisionPadding={12} onKeyDown={onKeys}
        className="ui-scope flex max-h-[min(420px,80vh)] w-[min(390px,calc(100vw-1.5rem))] flex-col gap-0.5 overflow-y-auto p-1.5 motion-reduce:animate-none"
        onOpenAutoFocus={(e) => {
          e.preventDefault()
          const all = items();
          (all.find((i) => i.getAttribute('aria-checked') === 'true') ?? all[0] ?? list.current)?.focus()
        }}
        data-product-list="">
        {error && (
          <span className="flex items-center gap-2 px-2 py-1.5 text-[12px] text-destructive" role="alert">
            {error}<Button type="button" variant="outline" size="xs" onClick={onRetry}>Try again</Button>
          </span>
        )}
        {!pumps && !error && <span className="px-2 py-1.5 text-[12px] text-muted-foreground" role="status">Loading…</span>}
        {(pumps ?? []).map((p) => {
          const on = p.code === current
          return (
            <button key={p.code} type="button" role="menuitemradio" aria-checked={on} tabIndex={-1} className={cn(ITEM, 'py-1.5')}
              data-product={p.code} onClick={() => choose(() => onPick(p.code))}>
              <Check aria-hidden="true" className={cn('size-4 flex-none text-primary', !on && 'invisible')} />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className={cn('truncate text-[13px] text-heading', on ? 'font-semibold' : 'font-medium')} title={p.name}>{p.name}</span>
                <span className="text-[11px] text-muted-foreground">{p.code}</span>
              </span>
            </button>
          )
        })}
        <button type="button" role="menuitemradio" aria-checked={all} tabIndex={-1}
          className={cn(ITEM, 'mt-0.5 border-t border-border py-1.5 text-[11.5px] text-muted-foreground')} data-product="all" onClick={() => choose(onAll)}>
          <Check aria-hidden="true" className={cn('size-4 flex-none text-primary', !all && 'invisible')} />All products
        </button>
      </PopoverContent>
    </Popover>
  )
}
