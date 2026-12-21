// 21-Dec: the search box in the top bar (an idea borrowed from a dashboard template, in our own look): one box for
// products, customer orders and the trace ids (pump serials, material lots, suppliers, work centres, production
// orders, warranty claims, service tickets, nonconformances). It only reads EXISTING endpoints, never anything new:
//   /api/lifecycle/search?q=   products and customer order lines (the Product Lifecycle's own picker)
//   /api/graph/trace/find?q=   the ids that start with the text (the Knowledge graph trace search)
// 250 ms after the last key (at least 2 characters); a newer text drops the older replies. The results come in groups
// (Products, Customer orders, Trace ids) and open the right page:
//   a product        -> /lifecycle?product=<code>
//   a customer order -> /lifecycle?line=<sales order line id> (as the Lifecycle picker opens it)
//   a trace id       -> /graph?trace=<type:key>&dir=<that type's own first direction> (traceAddressPath)
// Keys: Ctrl+K (Cmd+K) or "/" (when not typing in a field) puts the cursor in the box; arrow keys move through the
// results, Enter opens the lit one (or the first), Esc closes the list (a second Esc leaves the box). An ARIA combobox:
// the box says which result is lit, the list is a listbox with a group per kind.
import { Loader2, Search } from 'lucide-react'
import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { AuthError } from '../api'
import { lifecycleApi } from '../lifecycleApi'
import type { LifecycleSearch } from '../lifecycleTypes'
import { useRouter } from '../router'
import { traceApi } from '../traceApi'
import type { TraceNode } from '../traceTypes'
import { lifecyclePath } from './lifecycleData'
import { NO_TRACE, canTrace, traceAddressPath } from './traceData'

export const SEARCH_WAIT = 250 // ms after the last key
export const SEARCH_MIN = 2 // characters before anything is read
export const SEARCH_PLACEHOLDER = 'Search products, orders, serials, lots...'
// what each endpoint accepts (else it answers 400): the Lifecycle picker - letters, digits, spaces and - . _ /; the
// trace find - an id that starts with a letter or digit, no _ (a LIKE wildcard)
const LIFECYCLE_TEXT = /^[A-Za-z0-9 ._/-]{1,40}$/
const TRACE_TEXT = /^[A-Za-z0-9][A-Za-z0-9 .\-/]{1,39}$/
const MOST = { products: 6, orders: 5, traces: 8 }

export interface SearchItem {
  id: string
  group: 'products' | 'orders' | 'traces'
  label: string
  sub: string
  to: string
}

const GROUP_NAMES: Record<SearchItem['group'], string> = { products: 'Products', orders: 'Customer orders', traces: 'Trace ids' }

/** The results of both endpoints as one list, group by group, each with the address it opens. */
export function searchItems(life: LifecycleSearch | null, traces: TraceNode[] | null): SearchItem[] {
  const items: SearchItem[] = []
  for (const p of (life?.products ?? []).slice(0, MOST.products)) {
    items.push({ id: `product:${p.code}`, group: 'products', label: p.code, sub: p.description || 'Product', to: lifecyclePath({ product: p.code }) })
  }
  for (const o of (life?.orders ?? []).slice(0, MOST.orders)) {
    items.push({
      id: `line:${o.line_id}`, group: 'orders', label: `SO ${o.so_number}${o.fy ? ` · FY ${o.fy}` : ''} · line ${o.line_id}`,
      sub: [o.customer_name, o.product_code, o.order_date, o.status].filter(Boolean).join(' · '),
      to: lifecyclePath({ line: String(o.line_id) }),
    })
  }
  for (const node of (traces ?? []).filter((n) => canTrace(n.type)).slice(0, MOST.traces)) {
    items.push({
      id: `trace:${node.id}`, group: 'traces', label: node.key, sub: [node.type_name, node.label !== node.key ? node.label : '', node.sub].filter(Boolean).join(' · '),
      to: traceAddressPath({ ...NO_TRACE, start: node.id }),
    })
  }
  return items
}

/** True when the key press happened while typing in a field (then "/" is just a character). */
function typing(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  if (!el || !el.tagName) return false
  return el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)
}

export default function GlobalSearch() {
  const { navigate } = useRouter()
  const listId = useId()
  const input = useRef<HTMLInputElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const [busy, setBusy] = useState(false)
  const [found, setFound] = useState<{ q: string; items: SearchItem[]; failed: boolean } | null>(null)

  // Ctrl+K / Cmd+K anywhere, "/" when not typing: the cursor goes into the box
  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      const ctrlK = (event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 'k'
      const slash = event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey && !typing(event.target)
      if (!ctrlK && !slash) return
      event.preventDefault()
      input.current?.focus()
      input.current?.select()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // a click outside closes the list
  useEffect(() => {
    if (!open) return
    const away = (event: MouseEvent) => { if (box.current && !box.current.contains(event.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [open])

  // the search itself: debounced, both endpoints at once, a newer text drops the older replies
  const q = text.trim()
  useEffect(() => {
    if (q.length < SEARCH_MIN) {
      setFound(null)
      setBusy(false)
      return
    }
    const control = new AbortController()
    const timer = window.setTimeout(() => {
      setBusy(true)
      const life = LIFECYCLE_TEXT.test(q) ? lifecycleApi.search(q) : Promise.resolve(null)
      const trace = TRACE_TEXT.test(q) ? traceApi.find(q, control.signal).then((reply) => reply.results) : Promise.resolve(null)
      Promise.allSettled([life, trace]).then(([a, b]) => {
        if (control.signal.aborted) return
        const lifeReply = a.status === 'fulfilled' ? a.value : null
        const traceReply = b.status === 'fulfilled' ? b.value : null
        const signedOut = [a, b].some((r) => r.status === 'rejected' && r.reason instanceof AuthError)
        if (signedOut) return // the Login page comes back on its own
        const failed = a.status === 'rejected' && b.status === 'rejected'
        const items = searchItems(lifeReply, traceReply)
        setFound({ q, items, failed })
        setActive(items.length ? 0 : -1)
        setBusy(false)
      })
    }, SEARCH_WAIT)
    return () => {
      window.clearTimeout(timer)
      control.abort()
    }
  }, [q])

  const items = useMemo(() => (found && found.q === q ? found.items : []), [found, q])
  const groups = useMemo(() => (['products', 'orders', 'traces'] as const)
    .map((group) => ({ group, items: items.filter((item) => item.group === group) }))
    .filter((g) => g.items.length), [items])
  const showList = open && q.length >= SEARCH_MIN && (busy || Boolean(found))

  const go = (item: SearchItem | undefined) => {
    if (!item) return
    setText('')
    setFound(null)
    setOpen(false)
    setActive(-1)
    input.current?.blur()
    navigate(item.to)
  }

  const keys = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setOpen(true)
      if (items.length) setActive((i) => (i + 1) % items.length)
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setOpen(true)
      if (items.length) setActive((i) => (i <= 0 ? items.length - 1 : i - 1))
    } else if (event.key === 'Enter') {
      event.preventDefault()
      go(items[active >= 0 ? active : 0])
    } else if (event.key === 'Escape') {
      event.preventDefault()
      event.stopPropagation()
      if (showList) setOpen(false)
      else input.current?.blur()
    }
  }

  const optionId = (i: number) => `${listId}-option-${i}`
  let index = -1
  return (
    <div ref={box} className="mi-search relative min-w-0 flex-1" data-global-search="">
      <div role="search" aria-label="Search the app" className="relative">
        <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
        <input ref={input} type="search" role="combobox" aria-label="Search products, orders and trace ids"
          aria-expanded={showList} aria-controls={listId} aria-autocomplete="list"
          aria-activedescendant={showList && active >= 0 && items[active] ? optionId(active) : undefined}
          placeholder={SEARCH_PLACEHOLDER} value={text} maxLength={40} autoComplete="off" spellCheck={false}
          onChange={(event) => { setText(event.target.value); setOpen(true) }}
          onFocus={() => setOpen(true)} onKeyDown={keys}
          className="h-9 w-full min-w-0 appearance-none rounded-full border border-border bg-muted pr-16 pl-9 [&::-webkit-search-cancel-button]:appearance-none text-[13.5px] text-foreground outline-none transition-colors placeholder:text-muted-foreground hover:border-input focus:border-primary/50 focus:bg-card focus-visible:ring-3 focus-visible:ring-ring/25 max-[639.98px]:pr-3" />
        <span aria-hidden="true" className="pointer-events-none absolute top-1/2 right-2.5 flex -translate-y-1/2 items-center gap-1 max-[639.98px]:hidden">
          {busy
            ? <Loader2 className="size-3.5 animate-spin text-muted-foreground" />
            : <kbd className="rounded-md border border-border bg-card px-1.5 py-px font-sans text-[10.5px] font-semibold text-muted-foreground">Ctrl K</kbd>}
        </span>
      </div>

      {showList && (
        <div id={listId} role="listbox" aria-label="Search results"
          className="absolute top-full left-0 z-50 mt-1.5 flex max-h-[min(440px,70vh)] w-full min-w-[min(420px,calc(100vw-24px))] flex-col gap-1 overflow-y-auto rounded-xl border border-border bg-popover p-1.5 text-popover-foreground shadow-[0_18px_40px_-18px_color-mix(in_srgb,var(--shadow-c)_55%,transparent)]">
          {groups.map(({ group, items: rows }) => (
            <div key={group} role="group" aria-labelledby={`${listId}-${group}`} data-search-group={group} className="flex flex-col">
              <div id={`${listId}-${group}`} className="px-2.5 pt-1.5 pb-1 text-[10.5px] font-semibold tracking-[.08em] text-muted-foreground uppercase">
                {GROUP_NAMES[group]}
              </div>
              {rows.map((item) => {
                index += 1
                const i = index
                const on = i === active
                return (
                  <div key={item.id} id={optionId(i)} role="option" aria-selected={on} data-search-item={item.id}
                    onMouseDown={(event) => event.preventDefault()} onMouseEnter={() => setActive(i)} onClick={() => go(item)}
                    className={cn('flex cursor-pointer flex-col gap-0.5 rounded-lg px-2.5 py-1.5 text-[13px]', on ? 'bg-primary-soft' : 'hover:bg-accent')}>
                    <span className={cn('truncate font-semibold', on ? 'text-primary' : 'text-heading')}>{item.label}</span>
                    {item.sub && <span className="truncate text-[11.5px] text-muted-foreground">{item.sub}</span>}
                  </div>
                )
              })}
            </div>
          ))}
          <p aria-live="polite" className="m-0 px-2.5 py-1 text-[12px] text-muted-foreground empty:hidden" data-search-status="">
            {busy && !items.length ? 'Searching…'
              : found?.failed ? "The search can't reach the server right now - please try again."
                : found && !items.length ? `Nothing matches "${q}".` : ''}
          </p>
        </div>
      )}
    </div>
  )
}
