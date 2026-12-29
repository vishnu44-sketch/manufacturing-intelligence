// 28-Dec: one price of the Part prices (PriceListPage.tsx) in a panel on the right: the price and a note to save; under
// them where the price came from, the earlier prices and the technical details. The row's status in the database is not shown (owner). A field the person did not touch
// follows the server, a typed one is kept - also when somebody else saved first (409). A change that is not saved is asked
// about before the panel closes. The price field shows what is saved; nothing is worked out here.
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import { ArrowRight, ExternalLink, X } from 'lucide-react'
import { type FormEvent, useEffect, useId, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { ApiError, AuthError, problemText } from '../api'
import { type PriceChange, type PriceListRow, type PriceSave, priceListApi } from '../priceListApi'
import { CAPTION, ErrorBox, LABEL, NOTE, num, paise } from './costShared'
import { dayOf, timeText } from './maintenanceData'

/** 'INR/piece' -> 'per piece' */
export const perUnit = (unit: string) => unit.replace('INR/', 'per ')

const SHOWN = 5 // earlier prices shown at first

/** "1,250.50" -> 1250.5; null when it is no price. */
export function priceOf(text: string): number | null {
  const plain = text.replace(/[,\s]/g, '')
  if (!/^\d+(\.\d{1,2})?$/.test(plain)) return null
  return Number(plain) > 0 ? Number(plain) : null
}

const repriced = (h: PriceChange) => h.old_price !== h.new_price

function Earlier({ history: every }: { history: PriceChange[] }) {
  const [all, setAll] = useState(false)
  const history = every.filter((h) => repriced(h) || h.note)
  if (!history.length) return <p className={cn(NOTE, 'm-0')}>Not changed yet.</p>
  return (
    <>
      <ul className="m-0 flex list-none flex-col gap-2.5 p-0" aria-label="Earlier prices">
        {(all ? history : history.slice(0, SHOWN)).map((h) => (
          <li key={h.id} className="flex flex-col gap-0.5 border-l-2 border-border pl-3 text-[13px]" data-change={h.id}>
            {repriced(h) && (
              <span className="flex flex-wrap items-center gap-1.5 tabular-nums">
                <span className="text-muted-foreground">{paise(h.old_price)}</span>
                <ArrowRight aria-hidden="true" className="size-3.5 text-faint" /><span className="sr-only">to</span>
                <b className="font-semibold text-heading">{paise(h.new_price)}</b>
              </span>
            )}
            {h.note && <span className="[overflow-wrap:anywhere]">{h.note}</span>}
            <span className="text-xs text-muted-foreground">{[h.by, timeText(h.changed_at)].filter(Boolean).join(' · ')}</span>
          </li>
        ))}
      </ul>
      {!all && history.length > SHOWN && (
        <Button type="button" variant="outline" size="xs" className="self-start" onClick={() => setAll(true)}>
          Show {num(history.length - SHOWN, 0)} more
        </Button>
      )}
    </>
  )
}

/** Who typed the price and when, or the reading from the web with its links; that reading stays under a typed price. */
function CameFrom({ row, history }: { row: PriceListRow; history: PriceChange[] | null }) {
  const read = row.group !== 'machine_rate' && row.price === row.market_price // the price in use is the one that was read
  const typed = read ? undefined : history?.find(repriced)
  return (
    <section className="flex flex-col gap-1.5 text-[13px] text-muted-foreground" aria-label="Where this price came from">
      <h3 className={cn(CAPTION, 'm-0')}>Where this price came from</h3>
      {typed && <div>Typed by {[typed.by, dayOf(typed.changed_at)].filter(Boolean).join(' on ')}</div>}
      {row.market_price != null ? (
        <>
          {!read && <div className="tabular-nums">Found on the web: {paise(row.market_price)} {perUnit(row.unit)}</div>}
          {row.low != null && row.high != null && <div className="tabular-nums">Range: {paise(row.low)} to {paise(row.high)}</div>}
          {row.read_on && <div>Read on {dayOf(row.read_on)}</div>}
        </>
      ) : history && !typed && <div>No source is recorded.</div>}
      {row.sources.length > 0 && (
        <ul className="m-0 mt-1 flex list-none flex-col gap-1.5 p-0" aria-label="Where the price was read">
          {row.sources.map((s) => (
            <li key={`${s.url}|${s.title}`}>
              <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-primary! [overflow-wrap:anywhere] focus-visible:outline-2 focus-visible:outline-ring">
                {s.title}<ExternalLink aria-hidden="true" className="ml-1 inline size-3 align-[-1px]" /><span className="sr-only"> (opens in a new tab)</span>
              </a>
              {s.price && <span className="block text-xs">{s.price}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default function PriceListPanel({ start, onRow, onClose }: {
  start: PriceListRow; onRow: (row: PriceListRow) => void; onClose: () => void
}) {
  const id = useId()
  const [row, setRow] = useState(start)
  const [history, setHistory] = useState<PriceChange[] | null>(null)
  const [readError, setReadError] = useState('')
  const [tries, setTries] = useState(0)
  // null = not touched: it shows what the server has
  const [text, setText] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [wrong, setWrong] = useState('')
  const [problem, setProblem] = useState('')
  const [saved, setSaved] = useState('')
  const [busy, setBusy] = useState(false)
  const [asking, setAsking] = useState(false) // "your change is not saved"

  useEffect(() => {
    let gone = false
    setReadError('')
    priceListApi.one(start)
      .then((reply) => { if (!gone) { setRow(reply.row); setHistory(reply.history); onRow(reply.row) } })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setReadError(problemText(err, 'This price could not be read.')) })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one panel is one row (its key)
  }, [tries])

  const typed = text === null ? row.price : priceOf(text)
  const newPrice = typed !== row.price
  const dirty = newPrice || !!note.trim()

  const edit = () => { setSaved(''); setProblem(''); setAsking(false) }
  const close = () => {
    if (busy) return
    if (dirty) setAsking(true)
    else onClose()
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    if (busy || !history || !dirty) return
    if (typed === null) { setWrong('Type a price above 0, with at most 2 decimals.'); return }
    const change: PriceSave = { updated_at: row.updated_at }
    if (newPrice) {
      change.price = typed
      if (row.status === 'confirmed') change.confirmed = true // without it the server takes the row's status away
    }
    if (note.trim()) change.note = note.trim()
    setBusy(true)
    setProblem('')
    setAsking(false)
    try {
      const reply = await priceListApi.save(row, change)
      setRow(reply.row)
      setHistory(reply.history)
      onRow(reply.row)
      setText(null)
      setNote('')
      // the prices of the last group are in no cost
      setSaved(row.group === 'material' ? 'Saved.' : `Saved. Every pump now uses ${paise(reply.row.price)}.`)
    } catch (err) {
      if (err instanceof AuthError) return
      if (err instanceof ApiError && err.status === 409) {
        try {
          const now = await priceListApi.one(row)
          setRow(now.row)
          setHistory(now.history)
          onRow(now.row)
          setProblem(`Somebody else changed this price. It is now ${paise(now.row.price)}. Check it, then save again if yours is right.`)
        } catch {
          setProblem(err.message)
        }
      } else setProblem(problemText(err, 'The price could not be saved - please try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AlertDialogPrimitive.Root open onOpenChange={(open) => { if (!open) close() }}>
      <AlertDialogPrimitive.Portal>
        <AlertDialogPrimitive.Overlay className="ui-scope fixed inset-0 z-[80] bg-overlay motion-safe:animate-in motion-safe:fade-in-0" />
        <AlertDialogPrimitive.Content role="dialog" aria-describedby={undefined} data-price-panel=""
          onClick={(e) => { if (e.target === e.currentTarget) close() }} className="ui-scope fixed inset-0 z-[81] flex justify-end">
          <div className="flex h-full w-[min(460px,100%)] flex-col border-l border-border bg-card text-card-foreground shadow-2xl motion-safe:animate-in motion-safe:slide-in-from-right-8">
            <div className="flex items-start gap-3 border-b border-border px-5 py-4">
              <div className="min-w-0 flex-1">
                <AlertDialogPrimitive.Title className="m-0 text-[16px] leading-tight font-semibold text-heading [overflow-wrap:anywhere]">{row.plain_name}</AlertDialogPrimitive.Title>
                {row.plain_note && <div className={cn(NOTE, 'mt-1')}>{row.plain_note}</div>}
              </div>
              <Button type="button" variant="outline" size="icon-sm" aria-label="Close" onClick={close}><X aria-hidden="true" /></Button>
            </div>

            <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-5 py-4">
              <form id={`${id}-form`} className="flex flex-col gap-4" onSubmit={(e) => void save(e)} noValidate>
                <div className="flex flex-col gap-1">
                  <label className={LABEL} htmlFor={`${id}-price`}>Price (INR {perUnit(row.unit)})</label>
                  <Input id={`${id}-price`} inputMode="decimal" autoComplete="off" value={text ?? String(row.price)} disabled={busy}
                    aria-invalid={!!wrong || undefined} aria-describedby={wrong ? `${id}-wrong` : undefined}
                    onChange={(e) => { edit(); setWrong(''); setText(e.target.value) }} />
                  {wrong && <span id={`${id}-wrong`} role="alert" className="text-xs text-destructive">{wrong}</span>}
                  {row.hint && <span className={NOTE}>{row.hint}</span>}
                </div>
                <div className="flex flex-col gap-1">
                  <label className={LABEL} htmlFor={`${id}-note`}>Note (optional)</label>
                  <Textarea id={`${id}-note`} rows={2} maxLength={300} value={note} disabled={busy}
                    onChange={(e) => { edit(); setNote(e.target.value) }} />
                </div>
              </form>

              <CameFrom row={row} history={history} />

              <section className="flex flex-col gap-2" aria-label="History">
                <h3 className={cn(CAPTION, 'm-0')}>Earlier prices</h3>
                {readError ? (
                  <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>}>{readError}</ErrorBox>
                ) : history ? <Earlier history={history} /> : <Skeleton className="h-12 w-full rounded-lg" />}
              </section>

              <section className="flex flex-col gap-1 text-[13px] text-muted-foreground [overflow-wrap:anywhere]" aria-label="Technical details">
                <h3 className={cn(CAPTION, 'm-0')}>Technical details</h3>
                <div>{row.name}</div>
                {row.specification && <div>{row.specification}</div>}
              </section>
            </div>

            <div className="flex flex-col gap-2.5 border-t border-border px-5 py-3.5">
              {problem && <ErrorBox>{problem}</ErrorBox>}
              <div role="status" className={saved ? 'text-[13px] font-medium text-success' : 'sr-only'}>{saved}</div>
              {asking ? (
                <div role="alert" className="flex flex-wrap items-center gap-2 text-[13px]" data-unsaved="">
                  <span className="mr-auto font-medium text-heading">Your change is not saved.</span>
                  <Button type="button" variant="outline" size="sm" onClick={onClose}>Discard</Button>
                  <Button type="button" size="sm" autoFocus onClick={() => setAsking(false)}>Keep editing</Button>
                </div>
              ) : (
                <div className="flex justify-end gap-2">
                  {/* Cancel is a clear answer: nothing is asked again */}
                  <Button type="button" variant="outline" disabled={busy} onClick={onClose}>{dirty ? 'Cancel' : 'Close'}</Button>
                  <Button type="submit" form={`${id}-form`} disabled={busy || !dirty || !history}>{busy ? 'Saving…' : 'Save'}</Button>
                </div>
              )}
            </div>
          </div>
        </AlertDialogPrimitive.Content>
      </AlertDialogPrimitive.Portal>
    </AlertDialogPrimitive.Root>
  )
}
