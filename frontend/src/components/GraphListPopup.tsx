// 28-Dec (owner: "when I click RFQ, make a new popup with the list, then click any inside"): one list of a card's
// connections in a popup over the Knowledge graph - its won RFQs, its Procon pumps, all its customers ... The graph behind
// stays as it is. A search box (the server looks only in this list), one row per record with its short facts, 25 at a time
// (the next ones when scrolled near the end, or by "Show more"). A row (click, Enter): that record in the middle of the
// graph; the "i" of a row: its facts under it. X, Escape, a click outside and the browser's Back close it.
// What was done in it (the text, how many pages, how far it was scrolled) is kept with its place (graphHistory.ts): coming
// back from a record opens it as it was. The movement: graphList.css.
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import { CircleAlert, Info, Search, X } from 'lucide-react'
import { type KeyboardEvent, type RefObject, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import { AuthError } from '../api'
import type { GraphNode } from '../types'
import LookDot from './LookDot'
import { ACROSS_MOST, type AcrossCard, type AcrossList, type ListPopup, acrossView, keptAcross, rowWords } from './graphAcrossData'
import { lookOf } from './graphData'
import { failWords, readAcross } from './graphRead'
import './graphList.css'

const FIND_WAIT = 250 // ms after the last key before the search asks
const FIND_MOST = 100 // letters (knowledge_graph.MAX_SEARCH_CHARS)
const KEEP_WAIT = 250 // ms after the last scroll before its place is kept
const NEAR_END = 240 // px before the end of the list: the next rows are read
const YOUNG = 500 // ms after it opened: the rest of the double-click that opened it neither closes it nor picks a row
const NOT_LISTED = 'The list could not be read - please try again.'

/** Where it grows out of, on the screen (the card that was clicked). */
export interface ListFrom { x: number; y: number }

interface GraphListPopupProps {
  card: GraphNode // the card in the middle
  list: AcrossList | null // null: closed
  state: ListPopup | null
  from: ListFrom | null
  host: HTMLElement | null // full screen: the popup is drawn inside it
  opening: { id: string; error: string } | null // the record being read to go there
  onState: (state: ListPopup) => void
  onPick: (card: AcrossCard) => void
  onClose: () => void
  onClosed: () => void // the focus goes back
}

type Shown = { card: GraphNode; list: AcrossList; state: ListPopup; from: ListFrom | null }

/** The rows of the list, page by page, as far as they are read. */
function rowsOf(card: GraphNode, list: AcrossList, q: string, pages: number) {
  const rows: AcrossCard[] = []
  const seen = new Set<string>()
  let total: number | null = null
  let missing = -1 // the first page not read yet
  for (let page = 0; page < pages && missing < 0 && (total === null || page * ACROSS_MOST < total); page++) {
    const reply = keptAcross(card.id, { band: list.band, key: list.key, q, offset: page * ACROSS_MOST })
    if (!reply) missing = page
    else {
      const group = acrossView(reply, card.id).groups.find((one) => one.band === list.band)
      if (page === 0) total = group?.total ?? 0
      for (const one of group?.cards ?? []) {
        // (never a record of another list, whatever the server sends)
        const other = list.key && one.own.category && one.own.category.toLowerCase() !== list.key.toLowerCase()
        if (other || seen.has(one.own.id)) continue
        seen.add(one.own.id)
        rows.push(one)
      }
    }
  }
  return { rows, total, missing }
}

function Rows({ card, list, state, box, opening, onState, onPick }: Omit<Shown, 'from'> & { box: RefObject<HTMLDivElement | null> }
  & Pick<GraphListPopupProps, 'opening' | 'onState' | 'onPick'>) {
  const [text, setText] = useState(state.q)
  const [asked, setAsked] = useState(state.q.trim())
  const [pages, setPages] = useState(Math.max(1, state.pages))
  const [, setRead] = useState(0)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [told, setTold] = useState('') // the row whose facts are shown
  const [born] = useState(() => Date.now())
  const area = useRef<HTMLDivElement>(null)
  const top = useRef<number | null>(state.top || null) // where the list goes to once its rows are there

  useEffect(() => {
    const q = text.trim()
    if (q === asked) return
    const timer = window.setTimeout(() => {
      top.current = 0
      setError('')
      setAsked(q)
      setPages(1)
    }, FIND_WAIT)
    return () => window.clearTimeout(timer)
  }, [text, asked])

  const now = rowsOf(card, list, asked, pages)
  const { missing } = now
  useEffect(() => {
    if (missing < 0) return
    let gone = false
    readAcross(card.id, { band: list.band, key: list.key, q: asked, offset: missing * ACROSS_MOST }).then(() => {
      if (!gone) setRead((n) => n + 1)
    }, (err) => { if (!gone && !(err instanceof AuthError)) setError(failWords(err, NOT_LISTED)) })
    return () => { gone = true }
  }, [card.id, list.band, list.key, asked, missing, tries])

  // while another text is looked for, the rows before it stay (paler): nothing blinks
  const last = useRef(now)
  if (now.total !== null) last.current = now
  const { rows, total } = now.total !== null || error ? now : last.current
  const stale = now.total === null && !error
  const more = total !== null && pages * ACROSS_MOST < total
  const next = () => { if (more && missing < 0) setPages((n) => n + 1) }
  const again = () => { setError(''); setTries((n) => n + 1) }

  useLayoutEffect(() => {
    if (top.current === null || missing >= 0 || !area.current) return
    area.current.scrollTop = top.current
    top.current = null
  }, [missing, asked, rows.length])

  // what was done is kept with the place
  const keep = () => onState({ ...state, q: text, pages, top: area.current?.scrollTop ?? 0 })
  const latest = useRef(keep)
  latest.current = keep
  const waiting = useRef(0)
  const keepSoon = () => {
    window.clearTimeout(waiting.current)
    waiting.current = window.setTimeout(() => latest.current(), KEEP_WAIT)
  }
  const first = useRef(true)
  useEffect(() => {
    if (first.current) first.current = false
    else keepSoon()
  }, [text, pages])
  useEffect(() => () => window.clearTimeout(waiting.current), [])

  const pick = (row: AcrossCard) => {
    if (opening && !opening.error) return
    window.clearTimeout(waiting.current)
    keep()
    // it fades where it stands now, while that record comes into the middle of the graph
    for (const name of ['--list-x', '--list-y', '--list-s']) box.current?.style.removeProperty(name)
    onPick(row)
  }
  /** The arrow keys: from the search box into the rows, and from row to row. */
  const keys = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    const all = [...(area.current?.querySelectorAll<HTMLElement>('[data-list-row]') ?? [])]
    const at = all.indexOf(document.activeElement as HTMLElement)
    const inBox = document.activeElement === box.current?.querySelector('input')
    if (at < 0 && !inBox) return
    event.preventDefault()
    const to = at + (event.key === 'ArrowDown' ? 1 : -1)
    if (to < 0) box.current?.querySelector('input')?.focus()
    else all[to]?.focus()
  }
  const count = (n: number) => n.toLocaleString('en-IN')
  return (
    <div className="grid h-full min-h-0 grid-rows-[auto_auto_minmax(0,1fr)]" onKeyDown={keys}>
      <header className="flex items-start gap-3 px-5 pt-4 pb-3 max-[640px]:px-4">
        <LookDot look={list.look} className="mt-1" />
        <div className="min-w-0 flex-1">
          <AlertDialogPrimitive.Title className="m-0 text-[16px] leading-snug font-semibold text-heading [overflow-wrap:anywhere]">{list.title}</AlertDialogPrimitive.Title>
          <div className="mt-0.5 flex min-h-5 items-center gap-1.5 text-[12.5px] text-muted-foreground tabular-nums" role="status">
            {stale && <Spinner className="size-3" />}
            {stale && asked ? 'Searching…' : asked && total !== null ? `${count(total)} of ${count(list.count)} found` : `${count(total ?? list.count)} in all`}
          </div>
        </div>
        <AlertDialogPrimitive.Cancel asChild>
          <button type="button" aria-label="Close" title="Close (Esc)"
            className="inline-flex size-8 flex-none items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
            <X aria-hidden="true" className="size-4" />
          </button>
        </AlertDialogPrimitive.Cancel>
      </header>
      <div className="relative px-5 pb-3 max-[640px]:px-4">
        <Search aria-hidden="true" className="pointer-events-none absolute top-[10px] left-8 size-4 text-muted-foreground max-[640px]:left-7" />
        <input type="search" data-list-search="" value={text} maxLength={FIND_MOST} autoComplete="off" aria-label={`Find in ${list.title}`}
          placeholder="Find by name or number…" onChange={(event) => setText(event.target.value)}
          className="h-9 w-full rounded-md border border-input bg-card pr-2.5 pl-9 text-[13px] text-foreground outline-none focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15" />
        {opening?.error && (
          <div className="mt-2 flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3 py-2 text-[12.5px] text-destructive" role="alert">
            <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />{opening.error}
          </div>
        )}
      </div>
      <div ref={area} data-list-rows="" className="min-h-0 overflow-y-auto overscroll-contain border-t border-border px-2 py-1.5"
        onScroll={(event) => {
          const el = event.currentTarget
          keepSoon()
          if (!error && el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_END) next()
        }}>
        {rows.length > 0 && (
          <ul aria-label={list.title} className={cn('m-0 list-none p-0 transition-opacity', stale && 'opacity-60')}>
            {rows.map((row, i) => {
              const words = rowWords(row)
              const facts = row.own.facts ?? []
              const busy = opening?.id === row.own.id && !opening.error
              return (
                <li key={row.own.id} className="graph-list-row border-b border-border last:border-b-0" style={{ animationDelay: `${Math.min(i % ACROSS_MOST, 10) * 15}ms` }}>
                  <div className="flex items-center gap-1">
                    <button type="button" data-list-row={row.own.id} aria-busy={busy || undefined} title={`${row.own.label}: click to see its connections`}
                      onClick={(event) => { if (!event.detail || (event.detail < 2 && Date.now() - born > YOUNG)) pick(row) }}
                      className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 rounded-lg px-3 py-2.5 text-left outline-none transition-colors hover:bg-accent focus-visible:bg-accent focus-visible:ring-3 focus-visible:ring-ring/40 max-[640px]:px-2">
                      {busy ? <Spinner className="size-4 flex-none" /> : <LookDot look={lookOf(row.own)} />}
                      <span className="min-w-0 flex-1">
                        <span className="block text-[13.5px] leading-snug font-semibold text-heading [overflow-wrap:anywhere]">{row.own.label}</span>
                        {words.line && <span className="mt-0.5 block text-[12px] leading-snug text-muted-foreground [overflow-wrap:anywhere]">{words.line}</span>}
                      </span>
                      {words.side && <span className="flex-none text-right text-[12.5px] font-medium text-foreground tabular-nums">{words.side}</span>}
                    </button>
                    {facts.length > 0 && (
                      <Button type="button" variant="ghost" size="icon-sm" aria-expanded={told === row.own.id} aria-label={`Details of ${row.own.label}`} title="Details"
                        onClick={() => setTold(told === row.own.id ? '' : row.own.id)}><Info aria-hidden="true" /></Button>
                    )}
                  </div>
                  {told === row.own.id && (
                    <dl aria-label={`Facts of ${row.own.label}`} className="m-0 grid grid-cols-2 gap-x-4 gap-y-1.5 px-3 pt-1 pb-3 text-[12px] max-[640px]:grid-cols-1">
                      {facts.map((fact) => (
                        <div key={fact.label} className="flex min-w-0 justify-between gap-2">
                          <dt className="text-muted-foreground">{fact.label}</dt>
                          <dd className="m-0 text-right font-medium text-foreground [overflow-wrap:anywhere]">{fact.value}</dd>
                        </div>
                      ))}
                    </dl>
                  )}
                </li>
              )
            })}
          </ul>
        )}
        {error ? (
          <div className="m-2 flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3 py-2.5 text-[13px] text-destructive" role="alert">
            <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" /><span className="flex-1">{error}</span>
            <Button type="button" variant="outline" size="xs" onClick={again}>Try again</Button>
          </div>
        ) : total === null ? (
          <div className="flex flex-col gap-2 p-2" aria-hidden="true" data-list-loading="">
            {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}
          </div>
        ) : total === 0 && !stale ? (
          <div className="m-2 rounded-lg border border-dashed border-input px-4 py-6 text-center text-[13px] text-muted-foreground">
            {asked ? `Nothing found for "${asked}" in this list.` : 'This list is empty.'}
          </div>
        ) : more || missing > 0 ? (
          <div className="flex justify-center py-2.5">
            <Button type="button" variant="outline" size="sm" onClick={next} aria-busy={missing > 0 || undefined}>
              {missing > 0 && <Spinner />}{missing > 0 ? 'Loading more…' : 'Show more'}
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  )
}

export default function GraphListPopup({ card, list, state, from, host, opening, onState, onPick, onClose, onClosed }: GraphListPopupProps) {
  const box = useRef<HTMLDivElement | null>(null)
  const openedAt = useRef(0)
  // while it goes away it still shows what it had
  const last = useRef<Shown | null>(null)
  if (list && state) last.current = { card, list, state, from }
  // it grows out of the card clicked: how far that is from its own middle (set as it is put on the page, before it is painted)
  const place = useCallback((el: HTMLDivElement | null) => {
    box.current = el
    const at = last.current?.from
    if (!el || !at) return
    el.style.setProperty('--list-x', `${Math.round(at.x - el.offsetLeft - el.offsetWidth / 2)}px`)
    el.style.setProperty('--list-y', `${Math.round(at.y - el.offsetTop - el.offsetHeight / 2)}px`)
    el.style.setProperty('--list-s', '.2')
  }, [])
  const shown = last.current
  const open = Boolean(list && state)
  if (!shown) return null
  const height = Math.max(320, 150 + shown.list.count * 62)
  return (
    <AlertDialogPrimitive.Root open={open} onOpenChange={(next) => { if (!next) onClose() }}>
      <AlertDialogPrimitive.Portal container={host ?? undefined}>
        <AlertDialogPrimitive.Overlay data-list-shade="" className="graph-list-shade ui-scope fixed inset-0 z-[1001] bg-overlay"
          onClick={() => { if (Date.now() - openedAt.current > YOUNG) onClose() }} />
        <AlertDialogPrimitive.Content ref={place} role="dialog" aria-describedby={undefined} data-graph-list={`${shown.list.base}|${shown.list.key}`}
          onOpenAutoFocus={(event) => {
            event.preventDefault()
            openedAt.current = Date.now()
            box.current?.querySelector('input')?.focus()
          }}
          onCloseAutoFocus={(event) => { event.preventDefault(); onClosed() }}
          style={{ height: `min(${height}px, 720px, 100dvh - 48px)` }}
          className={cn('graph-list ui-scope fixed inset-0 z-[1002] m-auto w-[min(640px,calc(100vw-32px))] overflow-hidden rounded-2xl border border-border bg-card text-card-foreground outline-none',
            'shadow-[0_30px_70px_-30px_color-mix(in_srgb,var(--shadow-c)_60%,transparent)]',
            'max-[640px]:top-auto max-[640px]:bottom-0 max-[640px]:m-0 max-[640px]:w-full max-[640px]:rounded-b-none')}>
          <Rows key={`${shown.card.id}|${shown.list.base}|${shown.list.key}`} card={shown.card} list={shown.list} state={shown.state} box={box} opening={opening} onState={onState} onPick={onPick} />
        </AlertDialogPrimitive.Content>
      </AlertDialogPrimitive.Portal>
    </AlertDialogPrimitive.Root>
  )
}
