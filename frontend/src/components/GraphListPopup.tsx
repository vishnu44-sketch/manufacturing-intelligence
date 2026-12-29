// 28-Dec (owner: "when I click RFQ, make a new popup with the list, then click any inside"): one group of a card's
// connections in a popup over the Knowledge graph - all its RFQs, its products, its customers ... The graph behind stays as
// it is. A search box (the server looks only in this list), under it the filters of a long list with their counts ("All 301",
// "Won 118" ...; products by category): one at a time, together with the search. One row per record with its short facts: the
// first 5 (a line above them says what they are: "Top 5 by amount"), "Show 10 more", "Show all 301"; the popup grows with them.
// All of them, and a search: 25 at a time (the next ones when scrolled near the end, or by "Show more"). A row (click, Enter): that record in the middle of
// the graph; the "i" of a row: its facts under it. X, Escape, a click outside and the browser's Back close it. What was done
// in it (the filter, the text, how many rows and pages, how far it was scrolled) is kept with its place (graphHistory.ts): coming back
// from a record opens it as it was. The movement: graphList.css.
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import { CircleAlert, Info, Search, X } from 'lucide-react'
import { type CSSProperties, type KeyboardEvent, type RefObject, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import { AuthError } from '../api'
import { wantsMotion } from '../charts/chartOption'
import type { GraphNode } from '../types'
import LookDot from './LookDot'
import {
  ACROSS_MOST, type AcrossCard, type AcrossList, LIST_FIRST, LIST_STEP, type ListPopup, acrossView, categoryNode, keptAcross, orderWords, rowWords,
} from './graphAcrossData'
import { lookOf } from './graphData'
import { failWords, readAcross } from './graphRead'
import './graphList.css'

const FIND_WAIT = 250 // ms after the last key before the search asks
const FIND_MOST = 100 // letters (knowledge_graph.MAX_SEARCH_CHARS)
const KEEP_WAIT = 250 // ms after the last scroll before its place is kept
const NEAR_END = 240 // px before the end of the list: the next rows are read
const YOUNG = 500 // ms after it opened: the rest of the double-click that opened it neither closes it nor picks a row
const HIGH = 720 // px: the popup at its full height ...
/** ... or with room for all rows of the list. */
const highOf = (list: AcrossList) => Math.min(HIGH, (list.filters.length ? 220 : 180) + list.count * 62)
const NOT_LISTED = 'The list could not be read - please try again.'

/** Where it grows out of, on the screen (the card that was clicked). */
export interface ListFrom { x: number; y: number }

interface GraphListPopupProps {
  card: GraphNode // the card in the middle
  view: string // ... and the cards it is seen for (viewKey): the list is narrowed the same way
  list: AcrossList | null // null: closed
  state: ListPopup | null
  from: ListFrom | null
  host: HTMLElement | null // full screen: the popup is drawn inside it
  opening: { id: string; error: string } | null // the record being read to go there
  onState: (state: ListPopup) => void
  onPick: (card: AcrossCard) => void
  onWhole: (category: GraphNode) => void // the category chosen as the filter: all of it in the middle
  onClose: () => void
  onClosed: () => void // the focus goes back
}

type Shown = { card: GraphNode; view: string; list: AcrossList; state: ListPopup; from: ListFrom | null }

/** The rows of the list (filter: one of its filters' keys, '' for all), page by page, as far as they are read. */
function rowsOf(card: GraphNode, view: string, list: AcrossList, filter: string, q: string, pages: number) {
  const rows: AcrossCard[] = []
  const seen = new Set<string>()
  let total: number | null = null
  let missing = -1 // the first page not read yet
  for (let page = 0; page < pages && missing < 0 && (total === null || page * ACROSS_MOST < total); page++) {
    const reply = keptAcross(view, { band: list.band, key: filter, q, offset: page * ACROSS_MOST })
    if (!reply) missing = page
    else {
      const group = acrossView(reply, card.id).find((one) => one.band === list.band)
      if (page === 0) total = group?.total ?? 0
      for (const one of group?.cards ?? []) {
        // (never a record of another list, whatever the server sends)
        const other = filter && one.own.category && one.own.category.toLowerCase() !== filter.toLowerCase()
        if (other || seen.has(one.own.id)) continue
        seen.add(one.own.id)
        rows.push(one)
      }
    }
  }
  return { rows, total, missing }
}

function Rows({ card, view, list, state, box, opening, onState, onPick, onWhole }: Omit<Shown, 'from'> & { box: RefObject<HTMLDivElement | null> }
  & Pick<GraphListPopupProps, 'opening' | 'onState' | 'onPick' | 'onWhole'>) {
  const [text, setText] = useState(state.q)
  const [asked, setAsked] = useState(state.q.trim())
  const [chosen, setChosen] = useState(state.key)
  const [pages, setPages] = useState(Math.max(1, state.pages))
  const [most, setMost] = useState(state.most ?? 0) // how many rows are shown (0: all, page by page)
  const [before, setBefore] = useState(state.before) // where the search goes back to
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
      if (!asked) setBefore({ pages, top: area.current?.scrollTop ?? 0 })
      else if (!q) setBefore(undefined)
      top.current = q ? 0 : before?.top ?? 0
      setError('')
      setAsked(q)
      setPages(q ? 1 : before?.pages ?? 1)
    }, FIND_WAIT)
    return () => window.clearTimeout(timer)
  }, [text, asked, pages, before])

  const filter = list.filters.find((one) => one.key === chosen) // (none: all)
  const key = filter?.key ?? ''
  const every = most === 0 || asked !== '' // nothing is held back
  const found = rowsOf(card, view, list, key, asked, every ? pages : Math.max(1, Math.ceil(most / ACROSS_MOST)))
  const now = every ? found : { ...found, rows: found.rows.slice(0, most) }
  const { missing } = now
  useEffect(() => {
    if (missing < 0) return
    let gone = false
    readAcross(view, { band: list.band, key, q: asked, offset: missing * ACROSS_MOST }).then(() => {
      if (!gone) setRead((n) => n + 1)
    }, (err) => { if (!gone && !(err instanceof AuthError)) setError(failWords(err, NOT_LISTED)) })
    return () => { gone = true }
  }, [view, list.band, key, asked, missing, tries])

  // while another text is looked for, the rows before it stay (paler): nothing blinks
  const last = useRef(now)
  if (now.total !== null) last.current = now
  const { rows, total } = now.total !== null || error ? now : last.current
  const stale = now.total === null && !error
  const more = every && total !== null && pages * ACROSS_MOST < total
  const left = every || total === null ? 0 : Math.max(0, total - (stale ? rows.length : most)) // held back
  const adding = !every && !stale && !error && missing > 0
  const next = () => { if (more && missing < 0) setPages((n) => n + 1) }
  const again = () => { setError(''); setTries((n) => n + 1) }
  const grown = useRef<number | null>(null) // how many rows there were when more were asked for
  const grow = (to: number) => {
    if (stale || adding) return
    if (error) again()
    grown.current = rows.length
    if (to === 0) setPages(Math.floor(rows.length / ACROSS_MOST) + 1)
    setMost(to)
  }

  const choose = (to: string) => {
    if (to === key) return
    top.current = 0
    setError('')
    setTold('')
    setPages(1)
    setMost(LIST_FIRST)
    setBefore(undefined)
    grown.current = null
    setChosen(to)
  }

  // the popup is as high as its rows (a search: its full height, so that it does not jump at every letter)
  const sized = useRef(false)
  useLayoutEffect(() => {
    const [el, at] = [area.current?.closest<HTMLElement>('[data-graph-list]'), area.current]
    const content = at?.firstElementChild as HTMLElement | null
    if (!el || !at || !content?.offsetHeight) return
    const rest = el.offsetHeight - at.clientHeight
    const high = asked ? highOf(list) : Math.min(HIGH, rest + content.offsetHeight + 13) // (13: the space around the rows)
    if (!sized.current) el.style.transition = 'none' // (as it opens it has its height at once)
    el.style.height = `${high}px`
    if (!sized.current) {
      void el.offsetHeight
      el.style.transition = ''
      sized.current = true
    }
    // more rows: the first new one is brought into sight, and gets the focus when the button is gone
    if (grown.current === null || rows.length <= grown.current) return
    const row = at.querySelectorAll<HTMLElement>('[data-list-row]')[grown.current]?.closest('li')
    if (!row) return
    const room = Math.min(high, parseFloat(getComputedStyle(el).maxHeight) || high) - rest
    const y = row.getBoundingClientRect().top - at.getBoundingClientRect().top + at.scrollTop
    if (y + row.offsetHeight > at.scrollTop + room) at.scrollTo({ top: y - row.offsetHeight, behavior: wantsMotion() ? 'smooth' : 'auto' })
  })
  useLayoutEffect(() => {
    if (grown.current === null || rows.length <= grown.current) return
    const focused = document.activeElement
    if (!focused || focused === box.current || !box.current?.contains(focused)) {
      area.current?.querySelectorAll<HTMLElement>('[data-list-row]')[grown.current]?.focus({ preventScroll: true })
    }
    grown.current = null
  })
  useEffect(() => { // (its words stand after the rows)
    if (error && !every && area.current) area.current.scrollTop = area.current.scrollHeight
  }, [error, every])

  useLayoutEffect(() => {
    if (top.current === null || missing >= 0 || !area.current) return
    area.current.scrollTop = top.current
    top.current = null
  }, [missing, asked, key, rows.length])

  // what was done is kept with the place
  const keep = () => {
    const at = { pages, top: area.current?.scrollTop ?? 0 }
    onState({ ...state, key, q: text, ...at, most, before: asked ? before : text.trim() ? at : undefined })
  }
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
  }, [text, pages, key, most, before])
  useEffect(() => () => window.clearTimeout(waiting.current), [])

  const leave = (go: () => void) => {
    if (opening && !opening.error) return
    window.clearTimeout(waiting.current)
    keep()
    // it fades where it stands now, while that record comes into the middle of the graph
    for (const name of ['--list-x', '--list-y', '--list-s']) box.current?.style.removeProperty(name)
    go()
  }
  const pick = (row: AcrossCard) => leave(() => onPick(row))
  const category = list.products && filter ? categoryNode(filter.key) : null
  const size = filter?.count ?? list.count
  /** The arrow keys: from the search box into the rows, and from row to row. */
  const keys = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === 'Enter' && event.repeat) event.preventDefault() // (held on "Show all": not a pick of the first new row)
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
  const order = total === null ? '' : orderWords(list.type, rows, total, every || rows.length >= total)
  return (
    <div className="grid h-full min-h-0 grid-cols-[minmax(0,1fr)] grid-rows-[auto_auto_minmax(0,1fr)_auto]" onKeyDown={keys}>
      <header className="flex items-start gap-3 px-5 pt-4 pb-3 max-[640px]:px-4">
        <LookDot look={list.look} className="mt-1" />
        <div className="min-w-0 flex-1">
          <AlertDialogPrimitive.Title className="m-0 text-[16px] leading-snug font-semibold text-heading [overflow-wrap:anywhere]">{list.title}</AlertDialogPrimitive.Title>
          <div className="mt-0.5 flex min-h-5 items-center gap-1.5 text-[12.5px] text-muted-foreground tabular-nums" role="status">
            {stale && <Spinner className="size-3" />}
            {stale && asked ? 'Searching…' : asked && total !== null ? `${count(total)} of ${count(size)} found` : filter ? `${count(size)} of ${count(list.count)}` : `${count(total ?? size)} in all`}
          </div>
        </div>
        {category && (
          <Button type="button" variant="outline" size="xs" className="flex-none" aria-label={`Show connections of ${category.label}`}
            aria-busy={(opening?.id === category.id && !opening.error) || undefined} title={`All of ${category.label}, for everyone`}
            onClick={(event) => { if (event.detail < 2 && (!event.detail || Date.now() - born > YOUNG)) leave(() => onWhole(category)) }}>
            {opening?.id === category.id && !opening.error && <Spinner className="size-3" />}Show connections
          </Button>
        )}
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
        {list.filters.length > 0 && (
          <div role="group" aria-label="Show only" data-list-filters=""
            className="mt-2.5 -mb-0.5 flex max-h-[104px] flex-wrap gap-1.5 overflow-y-auto p-0.5 max-[640px]:flex-nowrap max-[640px]:overflow-x-auto max-[640px]:pb-1.5">
            {[{ key: '', label: 'All', count: list.count }, ...list.filters].map((one) => (
              <button key={one.key} type="button" aria-pressed={one.key === key} onClick={() => choose(one.key)}
                className={cn('inline-flex h-7 flex-none cursor-pointer items-center gap-1.5 rounded-full border border-border bg-card px-3 text-[12.5px] font-medium text-foreground transition-colors outline-none hover:bg-accent focus-visible:ring-3 focus-visible:ring-ring/40',
                  one.key === key && 'border-primary bg-primary text-primary-foreground hover:bg-primary')}>
                {one.label}{' '}<span className="tabular-nums opacity-75">{count(one.count)}</span>
              </button>
            ))}
          </div>
        )}
        {opening?.error && (
          <div className="mt-2 flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3 py-2 text-[12.5px] text-destructive" role="alert">
            <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />{opening.error}
          </div>
        )}
        {order && <div data-list-order="" className="mt-2.5 -mb-1 text-[12px] font-medium text-muted-foreground tabular-nums">{order}</div>}
      </div>
      <div ref={area} data-list-rows="" className="min-h-0 overflow-y-auto overscroll-contain border-t border-border px-2 py-1.5"
        onScroll={(event) => {
          const el = event.currentTarget
          keepSoon()
          if (every && !error && el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_END) next()
        }}>
        <div className="flow-root">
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
            {Array.from({ length: Math.min(LIST_FIRST, size) || 1 }, (_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}
          </div>
        ) : total === 0 && !stale ? (
          <div className="m-2 rounded-lg border border-dashed border-input px-4 py-6 text-center text-[13px] text-muted-foreground">
            {asked ? `Nothing found for "${asked}" in this list.` : 'This list is empty.'}
          </div>
        ) : more || (every && missing > 0) ? (
          <div className="flex justify-center py-2.5">
            <Button type="button" variant="outline" size="sm" onClick={next} aria-busy={missing > 0 || undefined}>
              {missing > 0 && <Spinner />}{missing > 0 ? 'Loading more…' : 'Show more'}
            </Button>
          </div>
        ) : null}
        </div>
      </div>
      {(left > 0 || adding) && (
        <footer data-list-more="" className="flex flex-wrap items-center justify-center gap-2 border-t border-border px-5 py-2.5">
          {(left > LIST_STEP || adding) && (
            <Button type="button" variant="outline" size="sm" aria-busy={adding || undefined} onClick={() => grow(most + LIST_STEP)}>
              {adding && <Spinner />}{adding ? 'Loading more…' : `Show ${LIST_STEP} more`}
            </Button>
          )}
          {left > 0 && <Button type="button" variant="outline" size="sm" onClick={() => grow(0)}>Show all {count(total ?? size)}</Button>}
        </footer>
      )}
    </div>
  )
}

export default function GraphListPopup({ card, view, list, state, from, host, opening, onState, onPick, onWhole, onClose, onClosed }: GraphListPopupProps) {
  const box = useRef<HTMLDivElement | null>(null)
  const openedAt = useRef(0)
  // while it goes away it still shows what it had
  const last = useRef<Shown | null>(null)
  if (list && state) last.current = { card, view, list, state, from }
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
  const high = highOf(shown.list)
  return (
    <AlertDialogPrimitive.Root open={open} onOpenChange={(next) => { if (!next) onClose() }}>
      <AlertDialogPrimitive.Portal container={host ?? undefined}>
        <AlertDialogPrimitive.Overlay data-list-shade="" className="graph-list-shade ui-scope fixed inset-0 z-[1001] bg-overlay"
          onClick={() => { if (Date.now() - openedAt.current > YOUNG) onClose() }} />
        <AlertDialogPrimitive.Content ref={place} role="dialog" aria-describedby={undefined} data-graph-list={shown.list.base}
          onOpenAutoFocus={(event) => {
            event.preventDefault()
            openedAt.current = Date.now()
            box.current?.querySelector('input')?.focus()
          }}
          onCloseAutoFocus={(event) => { event.preventDefault(); onClosed() }}
          style={{ height: high, '--list-top': `max(24px, calc((100dvh - ${high}px) / 2))` } as CSSProperties}
          className={cn('graph-list ui-scope fixed inset-x-0 z-[1002] mx-auto w-[min(640px,calc(100vw-32px))] overflow-hidden rounded-2xl border border-border bg-card text-card-foreground outline-none',
            'shadow-[0_30px_70px_-30px_color-mix(in_srgb,var(--shadow-c)_60%,transparent)]',
            'max-[640px]:mx-0 max-[640px]:w-full max-[640px]:rounded-b-none')}>
          <Rows key={`${shown.view}|${shown.list.base}`} card={shown.card} view={shown.view} list={shown.list} state={shown.state} box={box} opening={opening} onState={onState} onPick={onPick} onWhole={onWhole} />
        </AlertDialogPrimitive.Content>
      </AlertDialogPrimitive.Portal>
    </AlertDialogPrimitive.Root>
  )
}
