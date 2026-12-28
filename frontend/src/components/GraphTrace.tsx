// The Knowledge graph's TRACE search, 19-Dec (the owner's traceability plan, step 3): type a serial number, lot,
// supplier, work centre, production order, warranty claim, service ticket or nonconformance and see where it came
// from (Backward) or where it went (Forward) - GET /api/graph/trace (portal/graph_trace.py, docs_design/graph_trace.md).
//  - The search box suggests the ids that start with what is typed (GET /api/graph/trace/find) and checks the id's
//    form before asking (SN-…, LOT-…, CLM-…); the server's own 400 / 404 words are shown as they are.
//  - Direction: a claim, serial, ticket, NC or order starts Backward, a lot, supplier or work centre Forward (the
//    claim's "same lot -> other pumps -> customers" chain is its Forward trace); a supplier / work centre has a period.
//  - The path bar: every hop in order with its count (Warranty claim CLM-00683 › Material lot LOT-… › Supplier … ›
//    84 pumps › 24 shipments › 19 customers); a click selects that hop.
//  - The drawing (charts/TraceChart, traceData.traceLayout): a big result is ONE card ("84 pumps"); a click opens it
//    (its first page, "+N more" / Show more read the next one); never more than VISIBLE_CAP cards. One click = details
//    in the panel, a double-click on a record (or "Trace from here ›") traces from it.
//  - The ranking (no start): the suppliers / work centres / lots / defect codes / items linked to the most NCs or
//    claims in a period, as bars; a click on a supplier / work centre / lot starts its trace.
//  - The address keeps it all (traceData.traceAddressPath): reload and Back. A slow trace shows its progress with
//    Cancel and never blocks the page; starting another trace stops the one still running (AbortController).
//  - The page assistant reads the trace on the screen (traceData.traceHelpContext). Full screen like the graph's picture.
// 0 AI tokens: it only reads the data. No demo / simulated / synthetic words (18-Dec owner decision).
import { ChevronRight, CircleAlert, LayoutGrid, ListOrdered, MousePointerClick, Search } from 'lucide-react'
import { type KeyboardEvent, Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { usePageHelpContext, usePageHelpHost } from '../pageHelp'
import { askAbout, offerAsk, small } from '../pageHelpClick'
import { traceApi } from '../traceApi'
import type { TraceDirection, TraceExpand, TraceNode, TraceRankItem, TraceRankReply, TraceReply } from '../traceTypes'
import { Loading } from './common'
import { ShareBar } from './MotionCard'
import {
  AUTO_OPEN, BAD_KEY, DAY_PATTERN, DIRECTION_WORDS, MEASURE_NAMES, NO_TRACE, RANK_KINDS, RANK_NAMES, START_NAMES, TRACE_HINT,
  TRACE_PLACEHOLDER, type TraceAddress, type TraceLayout, type TraceSelection, VISIBLE_CAP, canTrace, cardOfSelection,
  colourOf, dayText, defaultDirection, directionOf, factsOf, guessStart, hopItems, isOpen, pathLine, pathSteps, plain,
  selectionOf, startType, traceHelpContext, traceKey, traceLayout, usesPeriod,
} from './traceData'

const TraceChart = lazy(() => import('../charts/TraceChart'))

const LABEL = 'block h-4 text-[11px] leading-4 font-semibold tracking-[.06em] uppercase text-muted-foreground'
const HINT = 'flex min-h-4 items-center gap-1.5 text-[11.5px] leading-4 text-muted-foreground'
const CAPTION = 'text-[10.5px] font-semibold tracking-[.07em] uppercase text-muted-foreground'
const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3.5 py-2.5 text-[13px] leading-snug text-destructive'
const PILL = 'inline-flex cursor-pointer items-center gap-1 rounded-md px-2.5 py-1 text-[12.5px] font-semibold outline-none transition-colors '
  + 'focus-visible:ring-3 focus-visible:ring-ring/40 aria-pressed:bg-primary aria-pressed:text-primary-foreground'
const CHIP = 'inline-flex max-w-full cursor-pointer items-center gap-1.5 rounded-md border px-2 py-0.5 text-left text-[12.5px] '
  + 'font-medium outline-none transition-colors [overflow-wrap:anywhere] hover:bg-accent focus-visible:ring-3 focus-visible:ring-ring/40'
const SEARCH_WAIT = 250 // ms after the last key before the suggestions are asked
const SLOW_AFTER = 2500 // ms: then the loading card says a big trace can take a while
const CLICK_WAIT = 250 // ms: a list row's mouse click waits for a 2nd click (a double-click traces from it)
const FULL_ROOM = 190 // px of the screen above and under the drawing in full screen
const KEEP = 30 // traces kept in this tab (Back asks nothing again)

// the replies read and the pages Show more read, per trace (traceData.traceKey)
type Pages = Record<string, { items: TraceNode[]; expand: TraceExpand }>
const traceReplies = new Map<string, TraceReply>()
const tracePages = new Map<string, Pages>()
function keep<T>(store: Map<string, T>, key: string, value: T) {
  store.delete(key)
  store.set(key, value)
  while (store.size > KEEP) store.delete(store.keys().next().value as string)
}
/** Forget the traces kept (the tests). */
export function clearTraceCache() {
  traceReplies.clear()
  tracePages.clear()
}

const capital = (text: string) => (text ? text[0].toUpperCase() + text.slice(1) : text)
const ID_CHARS = /^[A-Za-z0-9][A-Za-z0-9 .\-/]*$/

/** A coloured dot and a type's name, the panel's head. */
function TypeChip({ type, name }: { type: string; name: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted px-2.5 py-1 text-[10.5px] leading-none font-semibold tracking-[.07em] uppercase text-muted-foreground">
      <span aria-hidden="true" className="inline-block size-2 rounded-full" style={{ background: colourOf(type) }} />
      {plain(name)}
    </span>
  )
}

/** A record's facts as KPI tiles (18-Dec owner: tiles, not a table). */
/** 24-Dec: a record's kind and name, for a question to the page assistant (pageHelpClick.tsx). */
const recordName = (node: TraceNode) => `${small(plain(node.type_name))} ${plain(node.label)}`

function Facts({ node }: { node: TraceNode | null }) {
  const facts = factsOf(node)
  if (!facts.length) return null
  return (
    <section aria-label="Facts" className="mt-3.5" data-ask-item={recordName(node!)}>
      <div className={cn(CAPTION, 'mb-1.5')}>Facts</div>
      <ul className="m-0 grid list-none grid-cols-2 gap-2 p-0">
        {facts.map((fact) => (
          <li key={fact.label} {...askAbout({ name: fact.label, value: String(fact.value) })}
            className="flex min-w-0 flex-col items-start gap-0.5 rounded-lg border border-border bg-muted px-3 py-2">
            <span className={CAPTION}>{fact.label}</span>
            <b className="text-[13px] leading-snug font-semibold text-heading tabular-nums [overflow-wrap:anywhere]">{fact.value}</b>
          </li>
        ))}
      </ul>
    </section>
  )
}

// ---------------------------------------------------------------- the search box
/** The id box with its suggestions (arrow keys + Enter, or a click; no AI call). Enter with no suggestion picked
 *  traces the id typed (its type read from its head, traceData.guessStart); an empty box re-runs the trace shown
 *  (a new period). */
function TraceSearch({ onPick, onEmpty }: { onPick: (start: string) => void; onEmpty: () => void }) {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<TraceNode[]>([])
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const lookup = useRef<{ timer: number; control: AbortController } | null>(null) // the suggestions still being asked
  const stopLookup = () => {
    if (!lookup.current) return
    window.clearTimeout(lookup.current.timer)
    lookup.current.control.abort()
    lookup.current = null
    setBusy(false)
  }

  useEffect(() => {
    const text = q.trim()
    setError('')
    setNote('')
    if (text.length < 2) {
      setHits([])
      setBusy(false)
      return
    }
    const id = text.includes(':') ? text.slice(text.indexOf(':') + 1).trim() : text
    if (id && !ID_CHARS.test(id)) {
      setHits([])
      setError(BAD_KEY)
      return
    }
    const control = new AbortController()
    const timer = window.setTimeout(() => {
      setBusy(true)
      traceApi.find(text, control.signal)
        .then((reply) => {
          if (control.signal.aborted) return
          setHits(reply.results)
          setActive(reply.results.length ? 0 : -1)
          setNote(reply.results.length ? '' : `Nothing starts with "${text}".`)
        })
        .catch((err) => {
          if (control.signal.aborted || err instanceof AuthError) return
          setHits([])
          setError(problemText(err, 'The search did not work - please try again.'))
        })
        .finally(() => { if (!control.signal.aborted) setBusy(false) })
    }, SEARCH_WAIT)
    lookup.current = { timer, control }
    return () => {
      window.clearTimeout(timer)
      control.abort()
    }
  }, [q])

  const pick = (start: string) => {
    setQ('')
    setHits([])
    setOpen(false)
    setError('')
    onPick(start)
  }
  const submit = () => {
    stopLookup() // Enter / Trace: no late suggestion overwrites what happens now
    const text = q.trim()
    if (!text) {
      onEmpty()
      return
    }
    if (open && active >= 0 && hits[active]) {
      pick(hits[active].id)
      return
    }
    const id = (text.includes(':') ? text.slice(text.indexOf(':') + 1) : text).trim().toUpperCase()
    const exact = hits.find((hit) => hit.key.toUpperCase() === id)
    if (exact) {
      pick(exact.id)
      return
    }
    const guess = guessStart(text)
    if ('error' in guess) setError(guess.error)
    else pick(guess.start)
  }
  const keys = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' && hits.length) {
      event.preventDefault()
      setOpen(true)
      setActive((i) => (i + 1) % hits.length)
    } else if (event.key === 'ArrowUp' && hits.length) {
      event.preventDefault()
      setActive((i) => (i - 1 + hits.length) % hits.length)
    } else if (event.key === 'Enter') {
      event.preventDefault()
      submit()
    } else if (event.key === 'Escape') {
      setOpen(false)
      setActive(-1)
    }
  }
  const showing = open && hits.length > 0
  return (
    <div className="flex min-w-0 flex-[1_1_360px] flex-col gap-1.5">
      <label className={LABEL} htmlFor="trace-q">Trace an id</label>
      <div className="flex gap-2">
        <div className="relative min-w-0 flex-1">
          <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input id="trace-q" type="text" role="combobox" autoComplete="off" value={q} maxLength={60} className="h-9 pl-9!"
            placeholder={TRACE_PLACEHOLDER} aria-autocomplete="list" aria-expanded={showing} aria-controls="trace-hits"
            aria-activedescendant={showing && active >= 0 ? `trace-hit-${active}` : undefined}
            onChange={(event) => { setQ(event.target.value); setOpen(true) }}
            onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onKeyDown={keys} />
          {showing && (
            <ul id="trace-hits" role="listbox" aria-label="Matching ids"
              className="absolute inset-x-0 top-full z-30 m-0 mt-1.5 max-h-[340px] list-none overflow-y-auto rounded-xl border border-border bg-popover p-1 text-popover-foreground shadow-[0_16px_36px_-12px_rgba(17,16,16,.22)] dark:shadow-[0_16px_36px_-12px_rgba(0,0,0,.6)]">
              {hits.map((hit, i) => (
                <li key={hit.id} id={`trace-hit-${i}`} role="option" aria-selected={i === active}
                  className="flex cursor-pointer flex-wrap items-center gap-x-2.5 gap-y-0.5 rounded-lg px-2.5 py-1.5 transition-colors hover:bg-accent aria-selected:bg-accent"
                  onMouseDown={(event) => event.preventDefault()} onClick={() => pick(hit.id)}>
                  <span aria-hidden="true" className="inline-block size-2.5 flex-none rounded-full" style={{ background: colourOf(hit.type) }} />
                  <span className="min-w-0 text-[13px] font-semibold text-foreground [overflow-wrap:anywhere]">{plain(hit.label)}</span>
                  <span className="ml-auto text-[11.5px] text-muted-foreground [overflow-wrap:anywhere]">
                    {plain(hit.type_name)}{hit.sub ? ` · ${plain(hit.sub)}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <Button type="button" className="h-9" onClick={submit}>Trace</Button>
      </div>
      <div className={cn(HINT, error && 'text-destructive')} role="status">
        {busy && <Spinner className="size-3" />}
        {busy ? 'Looking for ids…' : error || note || TRACE_HINT}
      </div>
    </div>
  )
}

/** Backward / Forward (value '' = not picked yet: each id begins with its own). */
function DirectionToggle({ value, onChange }: { value: TraceDirection | ''; onChange: (direction: TraceDirection) => void }) {
  return (
    <div role="group" aria-label="Direction" className="inline-flex h-9 items-center gap-0.5 rounded-md border border-input bg-card p-0.5">
      {(['backward', 'forward'] as const).map((direction) => (
        <button key={direction} type="button" aria-pressed={value === direction} onClick={() => onChange(direction)}
          title={`${DIRECTION_WORDS[direction].name}: ${DIRECTION_WORDS[direction].hint}`}
          className={cn(PILL, 'h-full text-muted-foreground hover:bg-accent')}>
          {direction === 'backward' ? '‹ ' : ''}{DIRECTION_WORDS[direction].name}{direction === 'forward' ? ' ›' : ''}
        </button>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- the ranking (the trace start page)
const EXAMPLES: { start: string; dir: TraceDirection; from?: string; to?: string; words: string }[] = [
  { start: 'claim:CLM-00683', dir: 'forward', words: 'Claim CLM-00683 › same lot › other pumps › customers' },
  { start: 'serial:SN-TP-1442-005', dir: 'backward', words: 'Pump SN-TP-1442-005 › its lots, orders, suppliers' },
  { start: 'lot:LOT-PP-BRG-L-001', dir: 'forward', words: 'Lot LOT-PP-BRG-L-001 › pumps › customers' },
  { start: 'work_centre:CNC-MC01', dir: 'forward', from: '2026-10', to: '2026-10', words: 'Work centre CNC-MC01 in Oct 2026' },
]

function TraceRanking({ address, onAddress, onTrace }: { address: TraceAddress;
  onAddress: (next: TraceAddress, replace?: boolean) => void;
  onTrace: (start: string, direction?: TraceDirection, period?: { from: string; to: string }) => void }) {
  const { rank: kind, measure, from, to } = address
  const key = [kind, measure, from, to].join('|')
  const [shown, setShown] = useState<{ key: string; reply: TraceRankReply; items: TraceRankItem[] } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [moreBusy, setMoreBusy] = useState(false)
  const turn = useRef<AbortController | null>(null)

  useEffect(() => {
    const control = new AbortController()
    turn.current?.abort()
    turn.current = control
    setError('')
    setMoreBusy(false)
    traceApi.rank({ kind, measure, from: from || undefined, to: to || undefined }, control.signal)
      .then((reply) => { if (!control.signal.aborted) setShown({ key, reply, items: reply.items }) })
      .catch((err) => {
        if (control.signal.aborted || err instanceof AuthError) return
        setError(problemText(err, 'The ranking could not be read - please try again.'))
      })
    return () => control.abort()
  }, [key, kind, measure, from, to, tries])

  const fresh = shown?.key === key ? shown : null
  const showMore = () => {
    if (!fresh || moreBusy) return
    const control = new AbortController()
    turn.current = control
    setMoreBusy(true)
    traceApi.rank({ kind, measure, from: from || undefined, to: to || undefined, offset: fresh.items.length }, control.signal)
      .then((reply) => {
        if (control.signal.aborted) return
        const seen = new Set(fresh.items.map((item) => item.node.id))
        setShown({ key, reply, items: [...fresh.items, ...reply.items.filter((item) => !seen.has(item.node.id))] })
      })
      .catch((err) => { if (!control.signal.aborted && !(err instanceof AuthError)) setError(problemText(err, 'More could not be read - please try again.')) })
      .finally(() => { if (!control.signal.aborted) setMoreBusy(false) })
  }

  const reply = fresh?.reply ?? null
  const items = fresh?.items ?? []
  const top = items.reduce((most, item) => Math.max(most, item.count), 0)
  const what = MEASURE_NAMES[measure].toLowerCase()
  const period = reply?.period.from || reply?.period.to
    ? `${dayText(reply?.period.from) || 'the start'} to ${dayText(reply?.period.to) || 'now'}` : 'all the records'
  const linkWord = kind === 'work_centre' ? 'a work centre' : kind === 'defect' ? (measure === 'claim' ? 'a failure mode' : 'a defect code')
    : kind === 'item' ? 'an item' : kind === 'lot' ? 'a lot' : 'a supplier'
  usePageHelpContext('graph', {
    title: 'Knowledge graph - trace ranking',
    selection: { ranking: `${RANK_NAMES[kind]} by ${what}`, period, ...(reply ? { records: reply.measured, without_link: reply.unlinked } : {}) },
    summary: items.slice(0, 12).map((item) => `#${item.rank} ${plain(item.node.label)}: ${item.count.toLocaleString('en-IN')} ${what} (${item.share}%)`),
  })

  return (
    <Card className="ui-scope gap-0 px-5 py-5 max-[760px]:px-3.5" role="region" aria-label="Ranking">
      <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1">
          <h2 className="m-0 text-base font-semibold text-heading">Where do the problems come from?</h2>
          <p className="m-0 mt-1 max-w-[760px] text-[13px] leading-relaxed text-muted-foreground">
            The suppliers, work centres, lots, defect codes and items linked to the most nonconformances or warranty
            claims in the period. Click a supplier, work centre or lot to trace where its material went. This page only
            reads the data and never asks the AI.
          </p>
        </div>
      </div>
      <div className="mt-3.5 flex flex-wrap items-center gap-x-4 gap-y-2">
        <div role="group" aria-label="Rank" className="inline-flex flex-wrap gap-0.5 rounded-md border border-input bg-card p-0.5">
          {RANK_KINDS.map((one) => (
            <button key={one} type="button" aria-pressed={kind === one} className={cn(PILL, 'text-muted-foreground hover:bg-accent')}
              onClick={() => onAddress({ ...address, rank: one }, true)}>{RANK_NAMES[one]}</button>
          ))}
        </div>
        <div role="group" aria-label="Measure" className="inline-flex gap-0.5 rounded-md border border-input bg-card p-0.5">
          {(['nc', 'claim'] as const).map((one) => (
            <button key={one} type="button" aria-pressed={measure === one} className={cn(PILL, 'text-muted-foreground hover:bg-accent')}
              onClick={() => onAddress({ ...address, measure: one }, true)}>by {MEASURE_NAMES[one].toLowerCase()}</button>
          ))}
        </div>
      </div>
      <div className="mt-2.5 text-[12.5px] text-muted-foreground" role="status">
        {!reply && !error ? 'Reading the ranking…' : reply
          ? `${RANK_NAMES[kind]} by ${what} · ${period} · ${reply.measured.toLocaleString('en-IN')} ${what} in the period${reply.unlinked ? `, ${reply.unlinked.toLocaleString('en-IN')} without ${linkWord}` : ''}`
          : ''}
      </div>
      {error && (
        <div className={cn(ERROR_BOX, 'mt-3')} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
          <span className="flex-1">{error}</span>
          <Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>
        </div>
      )}
      {reply && !items.length && !error && (
        <div className="mt-3 rounded-lg border border-dashed border-input px-4 py-5 text-center text-[13px] text-muted-foreground">
          Data unavailable: no {what} linked to {linkWord} in this period - try another period.
        </div>
      )}
      {items.length > 0 && (
        // 18-Dec owner: KPI-style bars, not a table - the bar is the count against the top one; the share is of the period
        <ol aria-label={`${RANK_NAMES[kind]} by ${what}`} className={cn('m-0 mt-3 grid list-none gap-2 p-0', !fresh && 'opacity-60')}>
          {items.map((item) => {
            const traceable = canTrace(item.node.type)
            const body = (
              <>
                <span className="flex-none rounded-full bg-muted px-1.5 py-0.5 text-[10.5px] font-semibold text-muted-foreground tabular-nums">#{item.rank}</span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-baseline gap-x-2">
                    <span className="text-[13.5px] font-semibold text-heading [overflow-wrap:anywhere]">{plain(item.node.label)}</span>
                    {item.node.sub && <span className="text-xs text-muted-foreground [overflow-wrap:anywhere]">{plain(item.node.sub)}</span>}
                    <span className="ml-auto text-[13px] font-semibold text-foreground tabular-nums">
                      {item.count.toLocaleString('en-IN')}<span className="font-normal text-muted-foreground"> · {item.share}%</span>
                    </span>
                  </span>
                  <ShareBar pct={top ? (item.count / top) * 100 : 0} colour={colourOf(item.node.item_kind || item.node.type)}
                    label={`${item.count.toLocaleString('en-IN')} ${what} - ${item.share}% of the period's ${what}`} />
                </span>
                {traceable && <ChevronRight aria-hidden="true" className="mt-0.5 size-4 flex-none text-faint" />}
              </>
            )
            const box = 'flex w-full min-w-0 items-start gap-3 rounded-lg border border-border bg-card px-3 py-2.5 text-left'
            return (
              <li key={item.node.id} className="min-w-0">
                {traceable ? (
                  <button type="button" className={cn(box, 'cursor-pointer outline-none transition-colors hover:bg-accent focus-visible:ring-3 focus-visible:ring-ring/40')}
                    title={`Trace ${plain(item.node.label)} forward: where its material went`}
                    onClick={() => onTrace(item.node.id, 'forward', usesPeriod(item.node.type) ? { from, to } : { from: '', to: '' })}>
                    {body}
                  </button>
                ) : (
                  <div className={box} title={`A ${kind === 'defect' ? 'defect code' : 'item'} is not a trace start - trace a lot or supplier of it`}>{body}</div>
                )}
              </li>
            )
          })}
        </ol>
      )}
      {reply?.has_more && fresh && (
        <div className="mt-3 flex justify-center">
          <Button type="button" variant="outline" onClick={showMore} disabled={moreBusy}>
            {moreBusy && <Spinner />}{moreBusy ? 'Loading more…' : 'Show more'}
          </Button>
        </div>
      )}
      <div className="mt-4 border-t border-border pt-3">
        <div className={cn(CAPTION, 'mb-1.5')}>Or try a trace</div>
        <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
          {EXAMPLES.map((one) => (
            <li key={one.start}>
              <button type="button" className={cn(CHIP, 'border-border bg-card text-foreground')}
                onClick={() => onTrace(one.start, one.dir, { from: one.from ?? '', to: one.to ?? '' })}>
                <span aria-hidden="true" className="inline-block size-2 flex-none rounded-full" style={{ background: colourOf(startType(one.start) ?? '') }} />
                {one.words}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  )
}

// ---------------------------------------------------------------- the trace
/** A record of a hop's list in the panel: one click (or Space) shows its details, a double-click (or Enter) traces
 *  from it (a record the trace cannot start from: details only). */
function HopRow({ node, active, onPick, onTrace }: { node: TraceNode; active: boolean; onPick: () => void; onTrace: (() => void) | null }) {
  const timer = useRef(0)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  return (
    <li data-selected={active || undefined}
      className={cn('flex items-baseline justify-between gap-2.5 px-3 py-1.5 text-[12.5px] transition-colors hover:bg-muted max-[700px]:flex-wrap',
        active && 'bg-primary-soft hover:bg-primary-soft')}>
      <button type="button" aria-current={active ? 'true' : undefined}
        title={onTrace ? `${node.label}: click for its details · double-click to trace from it` : `${node.label}: click for its details`}
        onClick={(event) => {
          window.clearTimeout(timer.current)
          if (event.detail >= 2) return
          if (event.detail === 0) onPick()
          else timer.current = window.setTimeout(onPick, CLICK_WAIT)
        }}
        onDoubleClick={() => { window.clearTimeout(timer.current); onTrace?.() }}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && onTrace) {
            event.preventDefault()
            onTrace()
          } else if (event.key === ' ') {
            event.preventDefault()
            onPick()
          }
        }}
        className={cn('min-w-0 cursor-pointer rounded-sm text-left font-medium text-foreground [overflow-wrap:anywhere] outline-none underline-offset-2 hover:text-primary hover:underline focus-visible:ring-3 focus-visible:ring-ring/40',
          active && 'text-primary')}>
        {plain(node.label)}
      </button>
      <span className="text-right text-xs text-muted-foreground [overflow-wrap:anywhere]">{plain(node.sub)}</span>
    </li>
  )
}

interface PanelProps {
  reply: TraceReply
  layout: TraceLayout
  selection: TraceSelection
  pages: Pages
  open: string[]
  moreBusy: string
  moreError: { hop: string; text: string } | null
  onSelect: (selection: TraceSelection) => void
  onTrace: (start: string, direction?: TraceDirection) => void
  onToggle: (hop: string, open: boolean) => void
  onMore: (hop: string) => void
}

/** The details panel: the start (its facts, the direction, the period, the notes), a hop (its group: how many, the
 *  records read with Show more, open / fold) or a record (its facts, "Trace from here ›"). */
function TracePanel({ reply, layout, selection, pages, open, moreBusy, moreError, onSelect, onTrace, onToggle, onMore }: PanelProps) {
  const hop = selection.kind === 'start' ? null : reply.hops.find((one) => one.hop === selection.hop) ?? null
  const items = hop ? hopItems(hop, pages[hop.hop]?.items) : []
  const node = selection.kind === 'start' ? reply.start : selection.kind === 'item' ? items.find((one) => one.id === selection.id) ?? null : null
  const other: TraceDirection = reply.direction === 'backward' ? 'forward' : 'backward'
  if (selection.kind === 'start' || !hop) {
    const start = reply.start
    return (
      <section aria-label="Trace start details">
        <TypeChip type={start.type} name={start.type_name} />
        <div className="mt-2.5 text-base leading-snug font-semibold text-heading [overflow-wrap:anywhere]">{plain(start.label)}</div>
        {start.sub && <div className="mt-0.5 text-[12.5px] text-muted-foreground [overflow-wrap:anywhere]">{plain(start.sub)}</div>}
        <div className="mt-1.5 text-[12.5px] text-muted-foreground">
          {DIRECTION_WORDS[reply.direction].name} trace: {DIRECTION_WORDS[reply.direction].hint} · {reply.hops.length} steps
        </div>
        {reply.period && (
          <div className="mt-1 text-[12.5px] text-muted-foreground">
            Period: {dayText(reply.period.from)} to {dayText(reply.period.to)}{reply.period.default ? ' (the 30 days up to its newest record)' : ''}
          </div>
        )}
        <div className="mt-2">
          <Button type="button" variant="outline" size="xs" onClick={() => onTrace(start.id, other)}>
            Trace {other} instead{other === 'forward' ? ' ›' : ''}
          </Button>
        </div>
        <Facts node={start} />
        {reply.notes.map((note) => <div key={note} className="mt-2 text-xs leading-relaxed text-muted-foreground">{plain(note)}</div>)}
        {reply.as_of && <div className="mt-2 text-xs text-muted-foreground">Records up to {dayText(reply.as_of)}.</div>}
      </section>
    )
  }
  // (a mix, e.g. assembly and machined part orders: the group's own words)
  const typeName = (new Set(items.map((one) => one.type_name)).size === 1 ? items[0].type_name : '') || hop.group.label.replace(/^[\d,]+\s+/, '')
  const drawnOpen = isOpen(hop, open)
  const next = (pages[hop.hop]?.expand ?? hop.expand).offset
  const small = hop.count <= AUTO_OPEN
  const record = selection.kind === 'item' ? node : null
  return (
    <>
      {record ? (
        <section aria-label="Card details">
          <TypeChip type={record.type} name={record.type_name} />
          <div className="mt-2.5 text-base leading-snug font-semibold text-heading [overflow-wrap:anywhere]">{plain(record.label)}</div>
          {record.sub && <div className="mt-0.5 text-[12.5px] text-muted-foreground [overflow-wrap:anywhere]">{plain(record.sub)}</div>}
          <div className="mt-1 text-[12.5px] text-muted-foreground">Step {hop.step} · {plain(hop.title)}</div>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
            {canTrace(record.type) && record.id !== reply.start.id && (
              <Button type="button" size="xs" onClick={() => onTrace(record.id)}
                title={`Trace ${record.label} (or double-click it)`}>Trace from here ›</Button>
            )}
            <Button type="button" variant="link" size="xs" className="h-4 px-0 text-[11.5px] font-semibold" onClick={() => onSelect({ kind: 'start' })}>
              Back to {plain(reply.start.label)}
            </Button>
          </div>
          <Facts node={record} />
        </section>
      ) : (
        <section aria-label="Step details">
          <TypeChip type={hop.to} name={typeName} />
          <div className="mt-2.5 text-base leading-snug font-semibold text-heading">{plain(hop.group.label)}</div>
          <div className="mt-0.5 text-[12.5px] text-muted-foreground">{capital(plain(hop.title))}</div>
          {hop.filter && <div className="mt-0.5 text-[12.5px] text-muted-foreground">{capital(plain(hop.filter))}</div>}
          <div className="mt-1 text-[12.5px] text-muted-foreground">Step {hop.step} of {reply.hops.length}</div>
          {hop.count === 0 ? (
            <div className="mt-3 rounded-lg border border-dashed border-border px-3 py-2 text-[12.5px] text-muted-foreground">
              None found on this step: no {plain(hop.title)} in the records.
            </div>
          ) : !small && (
            <div className="mt-2">
              <Button type="button" variant="outline" size="xs" onClick={() => onToggle(hop.hop, !drawnOpen)}>
                {drawnOpen ? 'Fold into one card' : 'Open in the graph'}
              </Button>
            </div>
          )}
        </section>
      )}
      {items.length > 0 && (
        <section aria-label={`The records of ${plain(hop.group.label)}`} className="mt-4">
          <div className={cn(CAPTION, 'mb-0.5')}>{plain(hop.group.label)} · {capital(plain(hop.title))}</div>
          <div className="mb-1.5 flex items-center gap-1 text-[11.5px] text-muted-foreground" role="status">
            <MousePointerClick aria-hidden="true" className="size-3 flex-none" />
            Showing {items.length.toLocaleString('en-IN')} of {hop.count.toLocaleString('en-IN')} · double-click to trace from one
          </div>
          {layout.capped[hop.hop] && (
            <div className="mb-1.5 text-[11.5px] text-muted-foreground">
              At most {VISIBLE_CAP} cards are drawn: the rest of this list stays in its group - fold another group to draw more.
            </div>
          )}
          <ul className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border p-0">
            {items.map((one) => (
              <HopRow key={one.id} node={one} active={selection.kind === 'item' && selection.id === one.id}
                onPick={() => { onSelect({ kind: 'item', hop: hop.hop, id: one.id }); offerAsk({ item: '', card: `the ${recordName(one)}` }) }}
                onTrace={canTrace(one.type) && one.id !== reply.start.id ? () => onTrace(one.id) : null} />
            ))}
          </ul>
          {moreError?.hop === hop.hop && <div className="mt-1.5 text-[12px] text-destructive" role="alert">{moreError.text}</div>}
          {next !== null && (
            <div className="mt-2 flex justify-center">
              <Button type="button" variant="outline" size="sm" onClick={() => onMore(hop.hop)} disabled={moreBusy !== ''}>
                {moreBusy === hop.hop && <Spinner />}{moreBusy === hop.hop ? 'Loading more…' : 'Show more'}
              </Button>
            </div>
          )}
        </section>
      )}
    </>
  )
}

/** One trace: read it (with Cancel), its path bar, its drawing and the details panel. Keyed by its traceKey, so a new
 *  trace starts afresh and the one still being read is stopped. */
function TraceView({ address, onAddress, onTrace }: { address: TraceAddress;
  onAddress: (next: TraceAddress, replace?: boolean) => void; onTrace: (start: string, direction?: TraceDirection) => void }) {
  const key = traceKey(address)
  const direction = directionOf(address)
  const type = startType(address.start) ?? ''
  const [reply, setReply] = useState<TraceReply | null>(() => traceReplies.get(key) ?? null)
  const [failure, setFailure] = useState('')
  const [stopped, setStopped] = useState(false)
  const [slow, setSlow] = useState(false)
  const [tries, setTries] = useState(0)
  const running = useRef<AbortController | null>(null)
  const [pages, setPages] = useState<Pages>(() => tracePages.get(key) ?? {})
  const [moreBusy, setMoreBusy] = useState('')
  const [moreError, setMoreError] = useState<{ hop: string; text: string } | null>(null)
  const moreTurn = useRef<AbortController | null>(null)
  const [selection, setSelection] = useState<TraceSelection>({ kind: 'start' })
  const [full, setFull] = useState(false)
  const [screenHeight, setScreenHeight] = useState(() => window.innerHeight)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (traceReplies.has(key)) return
    const control = new AbortController()
    running.current = control
    setFailure('')
    setStopped(false)
    setSlow(false)
    const timer = window.setTimeout(() => setSlow(true), SLOW_AFTER)
    traceApi.trace({ start: address.start, direction, ...(usesPeriod(type) ? { from: address.from || undefined, to: address.to || undefined } : {}) },
      control.signal)
      .then((answer) => {
        if (control.signal.aborted) return
        keep(traceReplies, key, answer)
        setReply(answer)
      })
      .catch((err) => {
        if (control.signal.aborted || err instanceof AuthError) return
        setFailure(problemText(err, 'This trace could not be read - please try again.'))
      })
      .finally(() => window.clearTimeout(timer))
    return () => {
      window.clearTimeout(timer)
      control.abort()
    }
  }, [tries]) // eslint-disable-line react-hooks/exhaustive-deps -- one trace per view (keyed by its traceKey)
  useEffect(() => () => moreTurn.current?.abort(), [])

  const cancel = () => {
    running.current?.abort()
    setStopped(true)
  }
  const openKey = address.open.join(',')
  const extra = useMemo(() => Object.fromEntries(Object.entries(pages).map(([hop, page]) => [hop, page.items])), [pages])
  // eslint-disable-next-line react-hooks/exhaustive-deps -- openKey stands for address.open
  const layout = useMemo(() => (reply ? traceLayout(reply, address.open, extra) : null), [reply, openKey, extra])
  const selectedCard = reply && layout ? cardOfSelection(selection, layout, reply) : null
  const selectedNode = useMemo(() => {
    if (!reply || selection.kind === 'hop') return null
    if (selection.kind === 'start') return reply.start
    const hop = reply.hops.find((one) => one.hop === selection.hop)
    return hop ? hopItems(hop, pages[hop.hop]?.items).find((one) => one.id === selection.id) ?? null : null
  }, [reply, selection, pages])
  usePageHelpContext('graph', traceHelpContext(reply, layout, selection, selectedNode))
  usePageHelpHost(box, full)

  const toggle = (hop: string, open: boolean) => {
    const rest = address.open.filter((one) => one !== hop)
    onAddress({ ...address, open: open ? [...rest, hop] : rest }, true) // a group opened: the same history entry
  }
  const readMore = (name: string) => {
    if (!reply || moreBusy) return
    const hop = reply.hops.find((one) => one.hop === name)
    const last = pages[name]?.expand ?? hop?.expand
    if (!hop || !last || last.offset === null) return
    const control = new AbortController()
    moreTurn.current = control
    setMoreBusy(name)
    setMoreError(null)
    traceApi.page(last, control.signal)
      .then((answer) => {
        if (control.signal.aborted) return
        const got = answer.hops.find((one) => one.hop === name) ?? answer.hops[0]
        if (!got) return
        setPages((old) => {
          const next = { ...old, [name]: { items: [...(old[name]?.items ?? []), ...got.items], expand: got.expand } }
          keep(tracePages, key, next)
          return next
        })
        if (!isOpen(hop, address.open)) toggle(name, true)
      })
      .catch((err) => { if (!control.signal.aborted && !(err instanceof AuthError)) setMoreError({ hop: name, text: problemText(err, 'More could not be read - please try again.') }) })
      .finally(() => { if (!control.signal.aborted) setMoreBusy('') })
  }

  /** One click on a card: its details; a group opens too, "+N more" reads more (or, held back by the cap, lists them). */
  const clickCard = (id: string) => {
    const card = layout?.cards.find((one) => one.id === id)
    const hop = card ? reply?.hops.find((one) => one.hop === card.hop) : undefined
    if (!card) return
    setSelection(selectionOf(card))
    if (card.kind !== 'more') offerAsk({ item: '', card: `the ${card.node ? recordName(card.node) : `step ${plain(card.label)}`}` })
    if (card.kind === 'group' && hop && !card.open && hop.count > 0) toggle(card.hop, true)
    if (card.kind === 'more' && layout && !layout.capped[card.hop]) readMore(card.hop)
  }
  /** A double-click on a record: trace from it. */
  const openCard = (id: string) => {
    const card = layout?.cards.find((one) => one.id === id)
    const node = card?.node
    if (card && node && card.kind !== 'start' && canTrace(node.type) && node.id !== reply?.start.id) onTrace(node.id)
  }

  const enterFull = () => {
    setFull(true)
    setScreenHeight(window.innerHeight)
    box.current?.requestFullscreen?.()?.catch(() => {})
  }
  const exitFull = useCallback(() => {
    setFull(false)
    if (document.fullscreenElement) document.exitFullscreen?.()?.catch(() => {})
  }, [])
  useEffect(() => {
    if (!full) return
    const keys = (event: globalThis.KeyboardEvent) => { if (event.key === 'Escape') exitFull() }
    const changed = () => {
      if (!document.fullscreenElement) setFull(false)
      setScreenHeight(window.innerHeight)
    }
    const resized = () => setScreenHeight(window.innerHeight)
    window.addEventListener('keydown', keys)
    document.addEventListener('fullscreenchange', changed)
    window.addEventListener('resize', resized)
    return () => {
      window.removeEventListener('keydown', keys)
      document.removeEventListener('fullscreenchange', changed)
      window.removeEventListener('resize', resized)
    }
  }, [full, exitFull])
  useEffect(() => () => {
    if (document.fullscreenElement) document.exitFullscreen?.()?.catch(() => {})
  }, [])

  const words = `${START_NAMES[type as keyof typeof START_NAMES] ?? 'Record'} ${address.start.slice(address.start.indexOf(':') + 1)}`
  if (!reply) {
    if (failure) {
      return (
        <div className={cn('ui-scope', ERROR_BOX)} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
          <span className="flex-1">{failure}</span>
          <span className="flex flex-none flex-wrap gap-2">
            <Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>
            <Button type="button" variant="outline" size="xs" onClick={() => onAddress({ ...address, start: '', open: [] })}>Rankings</Button>
          </span>
        </div>
      )
    }
    return (
      <Card className="ui-scope flex flex-row flex-wrap items-center gap-3 px-5 py-4" role="status" aria-label="Reading the trace">
        {stopped ? (
          <>
            <span className="flex-1 text-[13px] text-muted-foreground">Stopped: the trace of {words} was not read. Type another id, or try it again.</span>
            <Button type="button" variant="outline" size="sm" onClick={() => setTries((n) => n + 1)}>Try again</Button>
          </>
        ) : (
          <>
            <Spinner />
            <span className="min-w-0 flex-1 text-[13px] text-foreground">
              Tracing {words} {direction}…
              {slow && <span className="block text-xs text-muted-foreground">A busy work centre or a long period can take up to 20 seconds. The page stays usable - type another id to trace it instead.</span>}
            </span>
            <Button type="button" variant="outline" size="sm" onClick={cancel}>Cancel</Button>
          </>
        )}
      </Card>
    )
  }

  const chips = pathSteps(reply)
  const title = `${plain(reply.start.type_name)} ${plain(reply.start.label)} · ${DIRECTION_WORDS[reply.direction].name} trace`
  const chipOf = (hop: string) => (selection.kind !== 'start' && selection.hop === hop)
  return (
    <div ref={box}
      className={cn('graph-layout ui-scope grid items-start gap-3.5 grid-cols-[minmax(0,1fr)_340px] max-[1100px]:grid-cols-[minmax(0,1fr)]',
        full && 'full fixed inset-0 z-[1000] m-0 overflow-auto bg-background px-4 py-3.5')}
      role={full ? 'dialog' : undefined} aria-label={full ? 'Trace, full screen' : undefined}>
      <div className="min-w-0">
        <div className="mb-2.5 flex flex-wrap items-start gap-x-2.5 gap-y-1.5">
          <nav aria-label="Trace path" className="min-w-0 flex-1">
            <ol className="m-0 flex list-none flex-wrap items-center gap-1 p-0">
              <li className="flex items-center">
                <button type="button" aria-current={selection.kind === 'start' ? 'step' : undefined} onClick={() => setSelection({ kind: 'start' })}
                  className={cn(CHIP, 'font-semibold text-heading', selection.kind === 'start' ? 'border-primary bg-primary-soft' : 'border-border bg-card')}>
                  <span aria-hidden="true" className="inline-block size-2 flex-none rounded-full" style={{ background: colourOf(reply.start.type) }} />
                  {plain(reply.start.type_name)} {plain(reply.start.label)}
                </button>
              </li>
              {chips.map((chip) => (
                <li key={chip.hop} className="flex min-w-0 items-center gap-1" data-count={chip.count}>
                  <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-faint" />
                  <button type="button" aria-current={chipOf(chip.hop) ? 'step' : undefined} title={`Step ${chip.step}: ${chip.title} - ${chip.count.toLocaleString('en-IN')}`}
                    onClick={() => {
                      const hop = reply.hops.find((one) => one.hop === chip.hop)
                      setSelection(chip.single && hop?.items[0] ? { kind: 'item', hop: chip.hop, id: hop.items[0].id } : { kind: 'hop', hop: chip.hop })
                    }}
                    className={cn(CHIP, chip.count === 0 ? 'border-dashed border-border text-muted-foreground' : 'border-border bg-card text-foreground',
                      chipOf(chip.hop) && 'border-primary bg-primary-soft')}>
                    <span aria-hidden="true" className="inline-block size-2 flex-none rounded-full" style={{ background: colourOf(chip.type) }} />
                    {chip.label}
                  </button>
                </li>
              ))}
            </ol>
          </nav>
          <Button type="button" variant={full ? 'default' : 'outline'} size="sm" onClick={full ? exitFull : enterFull}>
            {full ? 'Exit full screen' : '⛶ Full screen'}
          </Button>
          <span className="flex basis-full items-center gap-1.5 text-xs text-muted-foreground">
            <MousePointerClick aria-hidden="true" className="size-3.5 flex-none" />
            Click a step in the path or a card for its details · a group opens on a click · double-click a record to trace from it
            {reply.as_of ? ` · records up to ${dayText(reply.as_of)}` : ''}
          </span>
        </div>
        <Suspense fallback={<Loading>Drawing the trace…</Loading>}>
          {layout && (
            <TraceChart layout={layout} selected={selectedCard} title={title} label={`Trace: ${pathLine(reply)}`}
              onSelect={clickCard} onOpen={openCard} height={full ? Math.max(360, screenHeight - FULL_ROOM) : undefined} />
          )}
        </Suspense>
      </div>
      {layout && (
        <aside aria-label="Trace details"
          className={cn('min-w-0 overflow-y-auto rounded-xl border border-border bg-card p-4 text-card-foreground shadow-[0_10px_26px_-24px_rgba(17,16,16,.35)] dark:shadow-none',
            full ? 'max-h-[calc(100vh-28px)]' : 'max-h-[700px] max-[1100px]:max-h-none')}>
          <TracePanel reply={reply} layout={layout} selection={selection} pages={pages} open={address.open} moreBusy={moreBusy}
            moreError={moreError} onSelect={setSelection} onTrace={onTrace} onToggle={toggle} onMore={readMore} />
        </aside>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- the page part
interface GraphTraceProps {
  address: TraceAddress
  onAddress: (next: TraceAddress, replace?: boolean) => void // a new address (replace: the same history entry)
  onExplore: () => void // back to Browse / the last place
}

export default function GraphTrace({ address, onAddress, onExplore }: GraphTraceProps) {
  const type = startType(address.start) ?? ''
  const [chosen, setChosen] = useState<TraceDirection | ''>('') // the direction picked before any id
  const [from, setFrom] = useState(address.from)
  const [to, setTo] = useState(address.to)
  const [periodError, setPeriodError] = useState('')
  useEffect(() => {
    setFrom(address.from)
    setTo(address.to)
  }, [address.from, address.to])

  const startTrace = (start: string, direction?: TraceDirection, period?: { from: string; to: string }) => {
    const kind = startType(start) ?? ''
    const dates = period ?? { from, to }
    onAddress({
      ...NO_TRACE, rank: address.rank, measure: address.measure, start, dir: direction || chosen || defaultDirection(kind),
      from: usesPeriod(kind) ? dates.from : '', to: usesPeriod(kind) ? dates.to : '',
    })
    setChosen('')
  }
  const applyPeriod = () => {
    if ([from, to].some((day) => day && !DAY_PATTERN.test(day))) {
      setPeriodError('A day is YYYY, YYYY-MM or YYYY-MM-DD (e.g. 2026-10).')
      return
    }
    setPeriodError('')
    if (type) onAddress({ ...address, from, to, open: [] })
    else onAddress({ ...address, from, to }, true)
  }
  const showPeriod = !type || usesPeriod(type)
  const periodKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault()
      applyPeriod()
    }
  }

  return (
    <>
      <Card className="ui-scope relative z-20 flex flex-wrap items-start gap-x-4 gap-y-3 px-5 py-4 max-[760px]:px-3.5" role="search" aria-label="Trace">
        <TraceSearch onPick={(start) => startTrace(start)} onEmpty={applyPeriod} />
        <div className="flex flex-none flex-col gap-1.5">
          <span className={LABEL}>Direction</span>
          <DirectionToggle value={type ? directionOf(address) : chosen}
            onChange={(direction) => (type ? onAddress({ ...address, dir: direction, open: [] }) : setChosen(direction))} />
          <div className={HINT}>
            {type ? `${DIRECTION_WORDS[directionOf(address)].hint}` : chosen ? DIRECTION_WORDS[chosen].hint : 'Each id begins with its own'}
          </div>
        </div>
        {showPeriod && (
          <div className="flex flex-none flex-col gap-1.5">
            <span className={LABEL}>Period</span>
            <div className="flex items-center gap-1.5">
              <Input aria-label="From" value={from} maxLength={10} placeholder="From YYYY-MM" className="h-9 w-[118px]"
                onChange={(event) => setFrom(event.target.value.trim())} onKeyDown={periodKey} />
              <span className="text-muted-foreground">–</span>
              <Input aria-label="To" value={to} maxLength={10} placeholder="To YYYY-MM" className="h-9 w-[118px]"
                onChange={(event) => setTo(event.target.value.trim())} onKeyDown={periodKey} />
              <Button type="button" variant="outline" className="h-9" onClick={applyPeriod}>Apply</Button>
            </div>
            <div className={cn(HINT, periodError && 'text-destructive')} role={periodError ? 'alert' : undefined}>
              {periodError || (type ? `Of the ${START_NAMES[type as keyof typeof START_NAMES].toLowerCase()}'s records (none: its last 30 days)` : 'Of the ranking (none: all the records)')}
            </div>
          </div>
        )}
        <div className="flex flex-none gap-2 pt-[22px]">
          <Button type="button" variant={type ? 'outline' : 'secondary'} className="h-9" aria-pressed={!type}
            onClick={() => onAddress({ ...address, start: '', open: [] })} title="The ranking of suppliers, work centres, lots ... by NCs or claims">
            <ListOrdered aria-hidden="true" />Rankings
          </Button>
          <Button type="button" variant="outline" className="h-9" onClick={onExplore} title="Back to Browse and the last picture">
            <LayoutGrid aria-hidden="true" />Browse
          </Button>
        </div>
      </Card>
      {type ? (
        <TraceView key={traceKey(address)} address={address} onAddress={onAddress} onTrace={(start, direction) => startTrace(start, direction)} />
      ) : (
        <TraceRanking address={address} onAddress={onAddress} onTrace={startTrace} />
      )}
    </>
  )
}
