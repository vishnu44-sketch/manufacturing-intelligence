// 19-Dec: the scope controls of the Product Lifecycle page in ONE row at the top: find a product or a customer order
// (the old /api/lifecycle/search), the scope chips (product, customer order, production order / serial / lot - the x
// on a chip goes up a level), the date range (from / to), Reset, and on the right the basis legend and the data date.
// Everything is in the address (the page navigates), so a reload and Back keep it.
// 23-Dec (one pump at a time): the pump's name and the data date are the page's heading (LifecyclePage.tsx) and "Select
// product" sits at the right end; a chip shows only what that list cannot (another product, an order, a record), and
// taking the last one off goes back to the default pump.
import { RotateCcw, Search, X } from 'lucide-react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { Input } from '@/components/ui/input'
import { AuthError, problemText } from '../api'
import { lifecycleApi } from '../lifecycleApi'
import type { LifecycleBasis, LifecycleSearch } from '../lifecycleTypes'
import { progressMark } from './LifecycleFallback'
import { BasisLegend } from './LifecycleParts'
import { COVERAGE_LABEL, EMPTY_SCOPE, type LifecycleScope } from './lifecycleData'

const CHIP = 'inline-flex h-7 max-w-[220px] flex-none items-center gap-1 rounded-full border border-border bg-primary-soft pl-2.5 pr-1 text-[12px] font-medium text-heading'
const PICK = 'flex w-full min-w-0 flex-col rounded-md px-2 py-1 text-left text-[12.5px] transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring'

function Finder({ onPick }: { onPick: (scope: Partial<LifecycleScope>) => void }) {
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [reply, setReply] = useState<LifecycleSearch | null>(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const wait = window.setTimeout(() => setQ(text.trim()), 300)
    return () => window.clearTimeout(wait)
  }, [text])
  useEffect(() => {
    if (!q) { setReply(null); setError(''); return }
    let gone = false
    lifecycleApi.search(q)
      .then((r) => { if (!gone) { setReply(r); setError(''); setOpen(true) } })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "Products and orders can't be searched right now.")) })
    return () => { gone = true }
  }, [q])
  useEffect(() => {
    if (!open) return
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [open])
  const products = reply?.products ?? []
  const orders = reply?.orders ?? []
  const pick = (scope: Partial<LifecycleScope>) => { setOpen(false); setText(''); setQ(''); onPick(scope) }
  return (
    <div ref={box} className="relative w-[190px] flex-none max-[640px]:w-full" onKeyDown={(e) => { if (e.key === 'Escape' && open) { e.stopPropagation(); setOpen(false) } }}>
      <form role="search" aria-label="Find a product or a customer order" onSubmit={(e) => { e.preventDefault(); setQ(text.trim()); setOpen(true) }}>
        <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
        <Input type="search" aria-label="Search products and customer orders" placeholder="Product or SO no."
          className="pl-7!" value={text} maxLength={40} onChange={(e) => setText(e.target.value)} onFocus={() => reply && setOpen(true)} />
      </form>
      {error && <p className="absolute top-full left-0 z-30 m-0 mt-1 rounded-md bg-card px-2 py-1 text-[12px] text-destructive shadow" role="alert">{error}</p>}
      {open && q && reply && (
        <div className="absolute top-full left-0 z-30 mt-1 flex max-h-[320px] w-[360px] max-w-[90vw] flex-col gap-1 overflow-y-auto rounded-lg border border-border bg-card p-1.5 shadow-[0_18px_40px_-18px_color-mix(in_srgb,var(--shadow-c)_55%,transparent)]"
          data-lifecycle-results="">
          {!products.length && !orders.length && <p className="m-0 px-2 py-1 text-[12.5px] text-muted-foreground" data-no-match="">Nothing matches "{q}".</p>}
          {!!products.length && (
            <ul aria-label="Products" className="m-0 flex list-none flex-col p-0">
              {products.map((p) => (
                <li key={p.code}>
                  <button type="button" className={PICK} data-pick={`product:${p.code}`} onClick={() => pick({ product: p.code })}>
                    <span className="flex items-center gap-2"><b className="font-semibold text-heading">{p.code}</b>
                      <span className="text-[11px] text-muted-foreground">{COVERAGE_LABEL[p.coverage] ?? p.coverage}</span></span>
                    <span className="truncate text-muted-foreground">{p.description}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {!!orders.length && (
            <ul aria-label="Customer orders" className="m-0 flex list-none flex-col border-t border-border p-0 pt-1">
              {orders.map((o) => (
                <li key={o.line_id}>
                  <button type="button" className={PICK} data-pick={`line:${o.line_id}`} onClick={() => pick({ line: String(o.line_id) })}>
                    <span className="flex items-center gap-2">
                      <b className="font-semibold text-heading">SO {o.so_number}{o.fy ? ` · FY ${o.fy}` : ''} · line {o.line_id}</b>
                      {progressMark(o.progress) && (
                        <span className="text-[11px] text-muted-foreground" data-line-progress={o.progress}>{progressMark(o.progress)}</span>
                      )}
                    </span>
                    <span className="truncate text-muted-foreground">{o.product_code} · {o.order_date ?? '-'} · {o.status ?? '-'}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}

function Chip({ label, name, onRemove }: { label: string; name: string; onRemove: () => void }) {
  return (
    <span className={CHIP} data-scope-chip={name}>
      <span className="min-w-0 truncate" title={label}>{label}</span>
      <button type="button" aria-label={`Remove ${label}`} onClick={onRemove}
        className="inline-flex size-5 flex-none items-center justify-center rounded-full text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
        <X aria-hidden="true" className="size-3" />
      </button>
    </span>
  )
}

export default function LifecycleScopeBar({ scope, listed, labels, onScope, end }: {
  scope: LifecycleScope
  listed: boolean // the product is one of the "Select product" list (no chip)
  labels?: Partial<Record<LifecycleBasis, string>>
  onScope: (scope: LifecycleScope, replace?: boolean) => void
  end?: ReactNode // the main screen's "Show details" toggle and "Select product" at the row's end
}) {
  const [dateError, setDateError] = useState('')
  const dates = { from: scope.from, to: scope.to }
  const order = { product: scope.product, line: scope.line, so: scope.so, fy: scope.fy }
  const set = (next: Partial<LifecycleScope>, replace = false) => onScope({ ...EMPTY_SCOPE, ...next }, replace)
  function setDate(key: 'from' | 'to', value: string) {
    const next = { ...dates, [key]: value }
    if (next.from && next.to && next.from > next.to) { setDateError('"From" is after "To".'); return }
    setDateError('')
    onScope({ ...scope, ...next }, true)
  }
  const chip = !!scope.product && (!listed || !!scope.line || !!scope.so)
  const any = chip || !!(dates.from || dates.to || scope.line || scope.so || scope.order_no || scope.serial || scope.lot)
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-2" data-lifecycle-scope="">
      <Finder onPick={(picked) => set({ ...picked, ...dates })} />
      <div className="flex min-w-0 flex-wrap items-center gap-1.5" aria-label="Scope" role="group">
        {chip && <Chip name="product" label={`Product ${scope.product}`} onRemove={() => set(dates)} />}
        {(scope.line || scope.so) && (
          <Chip name="order" label={scope.line ? `Order line ${scope.line}` : `SO ${scope.so}${scope.fy ? ` · FY ${scope.fy}` : ''}`}
            onRemove={() => set({ product: scope.product, ...dates })} />
        )}
        {scope.order_no && <Chip name="order_no" label={`Production order ${scope.order_no}`} onRemove={() => set({ ...order, ...dates })} />}
        {scope.serial && <Chip name="serial" label={`Serial ${scope.serial}`} onRemove={() => set({ ...order, order_no: scope.order_no, ...dates })} />}
        {scope.lot && <Chip name="lot" label={`Lot ${scope.lot}`} onRemove={() => set({ ...order, order_no: scope.order_no, serial: scope.serial, ...dates })} />}
      </div>
      <label className="inline-flex flex-none items-center gap-1 text-[12px] text-muted-foreground">
        From
        <Input type="date" aria-label="From date" className="h-7! w-[132px]! py-0!" value={scope.from} max={scope.to || undefined}
          onChange={(e) => setDate('from', e.target.value)} />
      </label>
      <label className="inline-flex flex-none items-center gap-1 text-[12px] text-muted-foreground">
        To
        <Input type="date" aria-label="To date" className="h-7! w-[132px]! py-0!" value={scope.to} min={scope.from || undefined}
          onChange={(e) => setDate('to', e.target.value)} />
      </label>
      {dateError && <span className="text-[12px] text-destructive" role="alert">{dateError}</span>}
      {any && (
        <button type="button" onClick={() => onScope({ ...EMPTY_SCOPE })}
          className="inline-flex h-7 flex-none items-center gap-1 rounded-md px-2 text-[12px] font-medium text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
          <RotateCcw aria-hidden="true" className="size-3.5" />Reset
        </button>
      )}
      <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-2" data-scope-end="">
        <BasisLegend labels={labels} />
        {end}
      </div>
    </div>
  )
}
