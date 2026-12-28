// The Knowledge graph's one picture, 28-Dec (owner: "we don't want to control the user, they can go any place"): a card in
// the middle and everything linked to it around it, in groups (GET /api/graph/node?connections=1; the groups:
// graphAcrossData.ts, the panel's list: GraphAcross.tsx) - the same for every kind of card, in 2D (GraphChart) and 3D
// (Graph3D across). It replaces the guided chain (one next stage under the top card).
//  - One click on a card (Space in the panel's list): its details in the panel; the picture stays.
//  - A double-click (Enter), or Show connections at the card and in its details: that card in the middle, with ITS
//    connections. They are read first: the picture stays, with the words "opening ...", until they are here; not read: the
//    error with Try again, the picture still there.
//  - A list card (Trochoid pumps, Won, In transit ...) opens in place: its cards, 5 at a time, "+5 more", "All lists".
//  - A double-click on the middle card and Back go ONE place back (GraphPage), to that place as it was left (its picks:
//    graphHistory.ts); on the first place the double-click does nothing and Back opens Browse.
//  - The path at the top: where the user has been; a click on a name goes there. A long one is shortened in the middle.
// 24-Dec: a read with no answer for a long time, a 3D picture that stops, a drawing that fails: a short message with Try
// again and the way back in its place, never an empty box. 0 AI tokens: it only reads the data.
import { ArrowLeftRight, ChevronRight, CircleAlert, Info, MousePointerClick } from 'lucide-react'
import { Component, type ReactNode, Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import { AuthError, api, problemText } from '../api'
import type { GraphLifecycleFact, GraphNode, GraphNodeReply } from '../types'
import { usePageHelpContext, usePageHelpHost } from '../pageHelp'
import type { PageHelpContext } from '../pageHelpApi'
import { askAbout, offerAsk, small } from '../pageHelpClick'
import { cleanText } from '@/lib/cleanText'
import { Loading } from './common'
import GraphAcross from './GraphAcross'
import {
  ACROSS_MOST, ACROSS_STEP, type AcrossCard, type AcrossGroup, type AcrossPicks, NO_PICKS, acrossCardId, acrossKey, acrossView, backWords,
  byCategory, canDrillAcross, categoryKey, drawnIds, isCategoryCard, keepAcross, keptAcross, listBase, shownAcross, withFound,
  withFoundCategories,
} from './graphAcrossData'
import { TYPE_COLOURS, bandName, guidedSourceTag, isSimulatedType, kindLine, lookOf, nameOf, planVsActual, splitId, subOf } from './graphData'
import { type GraphPlace, keepPicks } from './graphHistory'
import LookDot from './LookDot'

const GraphChart = lazy(() => import('../charts/GraphChart'))
const Graph3D = lazy(() => import('../charts/Graph3D'))

const CAPTION = 'text-[10.5px] font-semibold tracking-[.07em] uppercase text-muted-foreground'
const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3.5 py-2.5 text-[13px] leading-snug text-destructive'
const PATH_LINK = 'max-w-[220px] cursor-pointer truncate rounded-md px-1.5 py-0.5 text-left font-medium text-muted-foreground underline-offset-2 '
  + 'transition-colors outline-none hover:bg-accent hover:text-primary hover:underline focus-visible:ring-3 focus-visible:ring-ring/40'
const QUIET = 500 // ms: the rest of a double-click after the place changed does nothing (never two places)
const OPEN_WAIT = 400 // ms: the hidden details panel opens this long after a click (not when it was a double-click)
const FULL_ROOM = 150 // px of the screen above and under the graph in full screen (path, title, note)
const PANEL_ROOM = 354 // px the details panel takes beside the graph (its 340 px and the gap) ...
const PANEL_BESIDE = 1100 // ... in a window wider than this (else it stands under the graph)
export const READ_LIMIT = 60_000 // ms: a read with no answer for this long ends in the error box (Try again), never an endless wait
const SLOW_READ = 'This is taking too long - please try again.'
const NOT_READ = 'The connections of this card could not be read - please try again.'
const PANEL_KEY = 'mi.graphPanel' // 'hidden' when the user hid the details panel (kept in this browser)
const PATH_MOST = 5 // steps before the middle card the path shows whole; more: the first one, "…" and the last three

/** Did the user hide the details panel in this browser? (No storage: shown.) */
function readPanelHidden(): boolean {
  try {
    return window.localStorage.getItem(PANEL_KEY) === 'hidden'
  } catch {
    return false
  }
}

/** The 2D / 3D choice of this browser (GraphPage's). */
export interface GraphViewChoice {
  start: () => { three: boolean; missing: boolean }
  keep: (is3d: boolean) => void
  webgl: () => boolean
  missing: string // the words when there is no WebGL
}

interface GraphConnectionsProps {
  id: string // the card in the middle ('customer:14')
  at: string // its history entry (graphHistory.ts)
  trail: GraphPlace[] // the places before it, the first one first
  picks?: AcrossPicks // what was done here before (Back, a refresh)
  onOpen: (place: { id: string; label: string }) => void // another card in the middle (a new history entry)
  onBack: (index: number) => void // to that place of the trail
  onBrowse: () => void
  view: GraphViewChoice
}

/** 24-Dec (owner: "sometimes it is going stuck, blank coming"): what stands in the drawing's place when it cannot be
 *  shown - the 3D picture stopped (the browser took its WebGL context away) or the drawing failed: a short message,
 *  Try again (the drawing is made anew) and the way back. Never an empty box. */
function DrawingFallback({ lost, onRetry, back }: { lost: boolean; onRetry: () => void; back: ReactNode }) {
  return (
    <Card role="alert" data-graph-fallback={lost ? 'lost' : 'error'}
      className="items-start gap-0 border-dashed px-5 py-6 shadow-none max-[760px]:px-3.5">
      <div className="flex items-start gap-3">
        <CircleAlert aria-hidden="true" className="mt-0.5 size-5 flex-none text-destructive" />
        <div className="min-w-0">
          <h3 className="m-0 text-[15px] font-semibold text-heading">{lost ? 'The 3D picture stopped' : 'The picture could not be drawn'}</h3>
          <p className="m-0 mt-1 max-w-[680px] text-[13px] leading-relaxed text-muted-foreground">
            {lost ? 'The browser stopped the 3D drawing. Nothing is lost - press Try again to draw it again.'
              : 'Something went wrong while drawing this page. Press Try again, or go back.'}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button type="button" size="sm" onClick={onRetry}>Try again</Button>
            {back}
          </div>
        </div>
      </div>
    </Card>
  )
}

/** Catches an error thrown while the drawing (2D or 3D, or its code being fetched) is made: the fallback above is shown
 *  in its place - without it React would take the whole page away (a blank screen). Another card (resetKey) or Try
 *  again draws anew. GraphPage puts one around the whole page part too (its path, panel and lists). */
export class DrawingGuard extends Component<{ resetKey: string; back: ReactNode; onRetry: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidUpdate(before: { resetKey: string }) {
    if (this.state.failed && before.resetKey !== this.props.resetKey) this.setState({ failed: false })
  }

  render() {
    if (!this.state.failed) return this.props.children
    return <DrawingFallback lost={false} back={this.props.back} onRetry={() => { this.setState({ failed: false }); this.props.onRetry() }} />
  }
}

interface Fact { label: string; value: string; source?: GraphLifecycleFact['source'] }

/** The key numbers a card carries when the reply sent no facts for it - as KPI tiles. */
function cardKeyFacts(node: GraphNode): Fact[] {
  const tiles: Fact[] = []
  const add = (label: string, value: string | number | undefined | null) => {
    const text = typeof value === 'number' ? value.toLocaleString('en-IN') : value
    if (text && text.trim() && text.trim() !== '0') tiles.push({ label, value: text })
  }
  if (node.amount !== null && node.amount !== undefined) add('Amount', node.amount_text || node.amount)
  add('Quantity', node.quantity_text || node.quantity)
  add('Invoices', node.invoices_text || node.invoices)
  if (!node.bom_facts?.length) add('Item type', node.item_type && nameOf(node)) // (else its BOM facts say it)
  add('Visit type', node.visit_type)
  add('Last invoice', node.last_invoice)
  return tiles
}

/** 23-Dec: the key numbers of a card around the middle one: its link to it (what this customer bought of this product),
 *  then its own total under its own name - the two are never mixed. A card whose link has no sales: its own numbers. */
function acrossFacts({ own, edge }: AcrossCard): Fact[] {
  if (isSimulatedType(own.type) || own.amount === null || own.amount === undefined) return cardKeyFacts(own)
  const total = { label: 'Total net sales', value: own.amount_text || own.amount.toLocaleString('en-IN') }
  if (typeof edge?.amount !== 'number') return [total]
  return [{ label: 'Net sales of this link', value: edge.amount_text || edge.amount.toLocaleString('en-IN') },
    ...(edge.quantity ? [{ label: 'Quantity', value: edge.quantity_text || String(edge.quantity) }] : []),
    ...(edge.invoices ? [{ label: 'Invoices', value: edge.invoices_text || String(edge.invoices) }] : []), total]
}

/** The facts of the card in the middle: its own record or totals, and how many of each group it has. */
export function middleFacts(reply: GraphNodeReply): Fact[] {
  const { node } = reply
  const record = node.lifecycle_facts?.length ? node.lifecycle_facts : node.facts ?? []
  if (isSimulatedType(node.type)) return record.length ? record : cardKeyFacts(node)
  const own = cardKeyFacts(node).map((fact) => (fact.label === 'Amount' ? { ...fact, label: 'Net sales' } : fact))
  return [...own, ...(reply.groups ?? []).filter((group) => group.total > 0)
    .map((group) => ({ label: group.title || bandName(group.band ?? group.type), value: group.total.toLocaleString('en-IN') }))]
}

const cardFacts = (card: AcrossCard): Fact[] => {
  const { own } = card
  return own.lifecycle_facts?.length ? own.lifecycle_facts : own.facts?.length ? own.facts : acrossFacts(card)
}

/** 24-Dec: a card for a question to the page assistant (pageHelpClick.tsx): its kind and name, its second line. */
const cardAsk = (node: GraphNode) => ({ item: '', card: `the ${small(nameOf(node))} ${node.label}`, value: subOf(node) })

/** What the page shows, for the page assistant (pageHelp.tsx): the path, the card whose details are shown with its
 *  facts, the card in the middle and its groups. */
export function graphHelpContext(reply: GraphNodeReply | null, trail: GraphPlace[], picked: AcrossCard | null, groups: AcrossGroup[]): PageHelpContext {
  const title = 'Knowledge graph'
  if (!reply) return { title }
  const lines = (facts: Fact[]) => facts.map((f) => cleanText(`${f.label}: ${f.value}`)).filter(Boolean)
  const middle = reply.node
  const selected = picked?.own ?? middle
  return {
    title,
    selection: {
      path: [...trail.map((place) => cleanText(place.label)), cleanText(middle.label)],
      selected_card: { type: nameOf(selected), name: cleanText(selected.label), sub: cleanText(selected.sub),
        facts: lines(picked ? cardFacts(picked) : middleFacts(reply)).slice(0, 12) },
    },
    summary: [
      `Card in the middle: ${cleanText(middle.label)} (${nameOf(middle)}), its connections around it`,
      ...lines(middleFacts(reply)).slice(0, 8),
      ...groups.slice(0, 12).map((group) => cleanText(`${group.title}: ${(group.all ?? group.total).toLocaleString('en-IN')}`)),
    ],
  }
}

/** The side panel: the details of the card clicked (else of the one in the middle), then the connections as lists. */
function CardPanel({ node, facts, notes, middle, action, onMiddle, extra }: { node: GraphNode; facts: Fact[]; notes: string[];
  middle: GraphNode | null; // the card in the middle, when another one's details are shown
  action: ReactNode; onMiddle: () => void; extra: ReactNode }) {
  const plan = node.type === 'plan' ? planVsActual(node) : []
  // (a record's reply has its facts under both names: said once)
  const bom = (node.bom_facts ?? []).filter((one) => !facts.some((fact) => fact.label === one.label && fact.value === one.value))
  const empty = middle && !facts.length && !plan.length && !bom.length && !node.text && !node.sub
  return (
    <>
      <section aria-label={middle ? 'Card details' : 'Middle card details'} data-ask-item={`${small(nameOf(node))} ${node.label}`}>
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted px-2.5 py-1 text-[10.5px] leading-none font-semibold tracking-[.07em] uppercase text-muted-foreground">
            <LookDot look={lookOf(node)} />
            {nameOf(node)}
          </span>
          {action && <span className="ml-auto flex">{action}</span>}
        </div>
        <div className="mt-2.5 text-base leading-snug font-semibold text-heading [overflow-wrap:anywhere]">{node.label}</div>
        {subOf(node) && <div className="mt-0.5 text-[12.5px] text-muted-foreground [overflow-wrap:anywhere]">{subOf(node)}</div>}
        {kindLine(node) && <div data-kind-line="" className="mt-1 text-[12.5px] text-body [overflow-wrap:anywhere]">{kindLine(node)}</div>}
        {middle && (
          <Button type="button" variant="link" size="xs" className="mt-1.5 h-4 px-0 text-[11.5px] font-semibold" onClick={onMiddle}>
            Details of {middle.label}
          </Button>
        )}
        {facts.length > 0 && (
          <section aria-label="Facts" className="mt-3.5">
            <div className={cn(CAPTION, 'mb-1.5')}>Facts</div>
            {/* 18-Dec owner: KPI tiles, not a table */}
            <ul className="m-0 grid list-none grid-cols-2 gap-2 p-0">
              {facts.map((fact) => (
                <li key={fact.label} {...askAbout({ name: fact.label, value: fact.value })}
                  className="flex min-w-0 flex-col items-start gap-0.5 rounded-lg border border-border bg-muted px-3 py-2">
                  <span className={CAPTION}>{fact.label}</span>
                  <b className="text-[13px] leading-snug font-semibold text-heading tabular-nums [overflow-wrap:anywhere]">{fact.value}</b>
                  {/* (18-Dec / 21-Dec owner: only a planned value is tagged - never where the data comes from) */}
                  {fact.source !== undefined && guidedSourceTag(fact.source) && (
                    <span className="flex-none rounded-full border border-info/30 px-1.5 py-px text-[10px] leading-4 font-semibold tracking-[.04em] text-info uppercase">
                      {guidedSourceTag(fact.source)}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
        {empty && (
          <div className="mt-3.5 rounded-lg border border-dashed border-border px-3 py-2 text-[12.5px] text-muted-foreground">
            Data unavailable: no facts were recorded for this card beyond its name.
          </div>
        )}
        {plan.length > 0 && (
          <section aria-label="Planned vs actual" className="mt-3.5">
            <div className={cn(CAPTION, 'mb-1.5')}>Planned vs actual</div>
            <table className="w-full border-separate border-spacing-0 overflow-hidden rounded-lg border border-border text-[12.5px]">
              <thead>
                <tr className="bg-muted">
                  <th scope="col" className={cn(CAPTION, 'px-3 py-1.5 text-left')}><span className="sr-only">What</span></th>
                  <th scope="col" className={cn(CAPTION, 'px-3 py-1.5 text-right')}>Planned</th>
                  <th scope="col" className={cn(CAPTION, 'px-3 py-1.5 text-right')}>Actual</th>
                </tr>
              </thead>
              <tbody>
                {plan.map((row) => (
                  <tr key={row.label} {...askAbout({ name: row.label, value: `${row.actual} against a plan of ${row.planned}` })}>
                    <th scope="row" className="border-t border-border px-3 py-1.5 text-left font-medium text-muted-foreground">{row.label}</th>
                    <td className="border-t border-border px-3 py-1.5 text-right font-semibold text-heading tabular-nums">{row.planned}</td>
                    <td className="border-t border-border px-3 py-1.5 text-right font-semibold text-heading tabular-nums">{row.actual}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
        {bom.length ? (
          <section aria-label="Bill of materials" className="mt-3.5">
            <div className={cn(CAPTION, 'mb-1.5')}>Bill of materials</div>
            <dl className="m-0 grid grid-cols-2 gap-2">
              {bom.map((fact) => (
                <div key={fact.label} {...askAbout({ name: fact.label, value: fact.value })}
                  className="min-w-0 rounded-lg border border-border bg-muted px-3 py-2">
                  <dt className={CAPTION}>{fact.label}</dt>
                  <dd className="m-0 mt-0.5 text-[13px] font-semibold text-heading [overflow-wrap:anywhere]">{fact.value}</dd>
                </div>
              ))}
            </dl>
          </section>
        ) : null}
        {node.text && (
          <blockquote className="mx-0 mt-3 mb-0 rounded-r-lg border-l-[3px] bg-muted px-3 py-2 text-xs leading-relaxed text-body"
            style={{ borderLeftColor: TYPE_COLOURS.document }}>
            {node.text}…
          </blockquote>
        )}
        {notes.map((note) => <div key={note} className="mt-2 text-xs leading-relaxed text-muted-foreground">{note}</div>)}
      </section>
      {extra}
    </>
  )
}

/** The path: where the user has been, each name a way back there; a long one shortened in the middle ("…" shows all). */
function Path({ trail, middle, onBack, onBrowse }: { trail: GraphPlace[]; middle: ReactNode; onBack: (index: number) => void; onBrowse: () => void }) {
  const [whole, setWhole] = useState(false)
  const hidden = whole || trail.length <= PATH_MOST ? 0 : trail.length - 4 // the first and the last three stay
  const between = <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-faint" />
  return (
    <ol className="m-0 flex min-w-0 list-none flex-wrap items-center gap-1 p-0 text-[13px]">
      <li className="flex items-center"><button type="button" onClick={onBrowse} className={PATH_LINK}>Browse</button></li>
      {trail.map((place, i) => (hidden && i > 0 && i <= hidden ? (i > 1 ? null : (
        <li key="more" className="flex items-center gap-1">
          {between}
          <button type="button" onClick={() => setWhole(true)} className={PATH_LINK} aria-label={`Show ${hidden} more steps of the path`}
            title={trail.slice(1, hidden + 1).map((one) => one.label).join(' > ')}>…</button>
        </li>
      )) : (
        <li key={i} className="flex min-w-0 items-center gap-1">
          {between}
          <button type="button" onClick={() => onBack(i)} className={PATH_LINK} title={place.label}>{place.label || splitId(place.id)[1]}</button>
        </li>
      )))}
      <li className="flex min-w-0 items-center gap-1">{between}{middle}</li>
    </ol>
  )
}

/** Reads a card's connections (or one list of a group) and keeps them; READ_LIMIT without an answer: an error (a late
 *  answer is still kept: Try again then has it at once). The same read asked twice (a double-click on a list): one request. */
const reading = new Map<string, Promise<GraphNodeReply>>()
function read(id: string, list?: { band: string; key: string }): Promise<GraphNodeReply> {
  const kept = keptAcross(id, list)
  if (kept) return Promise.resolve(kept)
  const name = JSON.stringify([id, list])
  const now = reading.get(name)
  if (now) return now
  const [type, key] = splitId(id)
  const asked = new Promise<GraphNodeReply>((resolve, reject) => {
    const slow = window.setTimeout(() => reject(new Error(SLOW_READ)), READ_LIMIT)
    api.graphConnections(type, key, ACROSS_MOST, list ? { band: list.band, category: list.key } : {})
      .then((answer) => {
        keepAcross(id, answer, list)
        resolve(answer)
      }, reject)
      .finally(() => window.clearTimeout(slow))
  }).finally(() => reading.delete(name))
  reading.set(name, asked)
  return asked
}

const failWords = (err: unknown) => (err instanceof Error && err.message === SLOW_READ ? SLOW_READ : problemText(err, NOT_READ))

export default function GraphConnections({ id, at, trail, picks: before, onOpen, onBack, onBrowse, view }: GraphConnectionsProps) {
  const [failure, setFailure] = useState<{ id: string; text: string } | null>(null)
  const [tries, setTries] = useState(0)
  const [, setRead] = useState(0) // a reply kept since: drawn now
  const [startView] = useState(view.start)
  const [three, setThree] = useState(startView.three)
  const [noWebGL, setNoWebGL] = useState(startView.missing)
  const [panelHidden, setPanelHidden] = useState(readPanelHidden)
  const [full, setFull] = useState(false)
  const [screenHeight, setScreenHeight] = useState(() => window.innerHeight)
  const layout = useRef<HTMLDivElement>(null)
  const recent = useRef({ id: '', at: 0 }) // the last change of place: the rest of its double-click is ignored
  // the card whose connections are read to go there (the picture stays meanwhile), and the list being read
  const [opening, setOpening] = useState<{ at: string; card: GraphNode; error: string } | null>(null)
  const openTurn = useRef(0)
  const [listing, setListing] = useState<{ at: string; label: string; error: string } | null>(null)
  const listTurn = useRef(0)
  const [lost, setLost] = useState('') // the 3D picture stopped on this card; how often the drawing was made anew
  const [redraw, setRedraw] = useState(0)

  // what was done on this place: from its history entry at first, then kept there at every change
  const [done, setDone] = useState<{ at: string; picks: AcrossPicks } | null>(null)
  const start = useMemo(() => before ?? NO_PICKS, [at]) // eslint-disable-line react-hooks/exhaustive-deps -- as the entry was opened
  const picksHere = done?.at === at ? done.picks : start
  const latest = useRef({ at, picks: picksHere })
  if (latest.current.at !== at) latest.current = { at, picks: picksHere }
  const change = useCallback((next: (picks: AcrossPicks) => AcrossPicks) => {
    if (latest.current.at !== at || !keptAcross(id)) return // (the picture still shown is of the place before)
    latest.current = { at, picks: next(latest.current.picks) }
    keepPicks(at, latest.current.picks) // (at once: a double-click leaves this place right after)
    setDone(latest.current)
  }, [at, id])

  const fresh = keptAcross(id) ?? null
  const failed = !fresh && failure?.id === id ? failure.text : ''
  useEffect(() => {
    if (keptAcross(id)) return
    let gone = false
    read(id).then(() => {
      if (gone) return
      setFailure(null)
      setRead((n) => n + 1)
    }, (err) => { if (!gone && !(err instanceof AuthError)) setFailure({ id, text: failWords(err) }) })
    return () => { gone = true }
  }, [id, tries])
  // while a place is read (Browse's or the search's pick, Back after a refresh) the picture before it stays; clicks wait
  const held = useRef<{ id: string; reply: GraphNodeReply; picks: AcrossPicks } | null>(null)
  useEffect(() => { if (fresh) held.current = { id, reply: fresh, picks: picksHere } }, [id, fresh, picksHere])
  const loading = !fresh && !failed
  const drawn = fresh ? { id, reply: fresh, picks: picksHere } : loading ? held.current : null
  const reply = drawn?.reply ?? null
  const picks = drawn?.picks ?? NO_PICKS
  const anchor = drawn?.id ?? id
  const middle = useMemo(() => (reply ? { ...reply.node, id: anchor } : null), [reply, anchor])

  // another place: what was still being read for the one before is given up
  useEffect(() => {
    recent.current = { id, at: Date.now() }
    setLost('')
    return () => {
      openTurn.current++
      listTurn.current++
      setOpening(null)
      setListing(null)
    }
  }, [id, at])

  /** Every card there is of each group (open: the lists opened). */
  const listOf = useCallback((list: { band: string; key: string }) => keptAcross(anchor, list), [anchor])
  const viewWith = useCallback((open: Record<string, string>) =>
    (reply ? byCategory(acrossView(reply, anchor), reply, anchor, open, listOf) : null), [reply, anchor, listOf])
  // (a list open here before a refresh: read again, its list card until then)
  const missing = Object.entries(picks.open).map(([base, key]) => ({ band: viewWith({})?.groups.find((one) => one.within?.base === base)?.within?.band ?? '', key }))
    .filter((list) => list.band && !listOf(list))
  const missingKey = JSON.stringify(missing)
  useEffect(() => {
    let gone = false
    for (const list of JSON.parse(missingKey) as typeof missing) {
      read(anchor, list).then(() => { if (!gone) setRead((n) => n + 1) }, () => {}) // (not read: the list card is there to try again)
    }
    return () => { gone = true }
  }, [anchor, missingKey])
  const all = useMemo(() => viewWith(picks.open), [viewWith, picks.open, missingKey]) // eslint-disable-line react-hooks/exhaustive-deps -- missingKey: a list read since
  const info = useMemo(() => (all ? shownAcross(all, picks.more, picks.found, picks.out) : null), [all, picks.more, picks.found, picks.out])
  const groups = useMemo(() => info?.groups.filter((group) => group.cards.length > 0) ?? [], [info])
  const cards = useMemo(() => groups.flatMap((group) => group.cards), [groups])
  const picked = picks.selected && picks.selected !== anchor ? cards.find((card) => card.node.id === picks.selected) ?? null : null
  const selected = picked?.own ?? middle
  const selectedId = selected?.id ?? null

  // the drawing: the middle card, its groups' cards (one in two groups: a copy) and their links
  const picture = useMemo(() => {
    if (!middle) return null
    const ids = drawnIds(groups)
    const nodes = groups.flatMap((group, g) => group.cards.map((card, i) => ({ ...card.node, id: ids[g][i] })))
    const edges = groups.flatMap((group, g) => group.cards.map(({ node, drawn: link }, i) => (ids[g][i] === node.id ? link
      : { ...link, source: link.source === anchor ? anchor : ids[g][i], target: link.target === anchor ? anchor : ids[g][i] })))
    // each group with its heading: 'Customers · 5 of 14', 'RFQs · 900' over Won, Lost and Open
    const bands = groups.map((group, g) => ({ key: group.key, title: group.title, total: group.total, all: group.all, more: group.more, left: group.left,
      look: group.looks.length === 1 ? group.looks[0] : 'item', back: group.within?.open ? backWords(group) : undefined, ids: ids[g] }))
    return { data: { nodes: [middle, ...nodes], edges }, across: nodes.length ? { anchor, ids: nodes.map((one) => one.id), groups: bands } : null }
  }, [middle, groups, anchor])

  const aside = useRef<HTMLElement>(null)
  useEffect(() => {
    if (aside.current && aside.current.scrollTop > 0) aside.current.scrollTop = 0 // another card's details: from their top
  }, [selectedId])
  const openPanel = useRef(0)
  useEffect(() => () => window.clearTimeout(openPanel.current), [])
  const cancelOpen = () => window.clearTimeout(openPanel.current)
  const openingNow = opening?.at === at ? opening : null
  const listingNow = listing?.at === at ? listing : null

  /** That card in the middle with its connections: read first (the picture stays), then a new place. */
  const goTo = (card: GraphNode) => {
    cancelOpen()
    offerAsk(cardAsk(card)) // 24-Dec: also when a double-click / Enter goes straight there
    if (card.id === anchor || !canDrillAcross(card)) {
      change((now) => ({ ...now, selected: card.id }))
      return
    }
    if (openingNow && !openingNow.error) return // one read at a time: more double-clicks wait
    change((now) => ({ ...now, selected: card.id }))
    const to = `${card.type}:${acrossKey(card)}`
    const mine = ++openTurn.current
    const open = () => {
      setOpening(null)
      onOpen({ id: to, label: card.label })
    }
    if (keptAcross(to)) {
      open()
      return
    }
    setOpening({ at, card, error: '' })
    read(to).then(() => { if (mine === openTurn.current) open() }, (err) => {
      if (mine === openTurn.current && !(err instanceof AuthError)) setOpening({ at, card, error: failWords(err) })
    })
  }

  /** Opens one list of a group in its place (found: a card the search found, shown in it). */
  const openList = (base: string, key: string, found?: AcrossCard) => {
    const within = viewWith({})?.groups.find((one) => one.within?.base === base)?.within
    const list = within?.categories.find((one) => one.key === key)
    if (!within || !list) return
    const mine = ++listTurn.current
    const show = () => {
      setListing(null)
      change((now) => {
        const open = { ...now.open, [base]: key }
        const next = { ...now, open }
        const whole = found && viewWith(open)
        return whole ? withFound(next, whole, categoryKey(base, key), found, now.selected || null) : next
      })
    }
    if (keptAcross(anchor, { band: within.band, key })) {
      show()
      return
    }
    setListing({ at, label: list.label, error: '' })
    read(anchor, { band: within.band, key }).then(() => { if (mine === listTurn.current) show() }, (err) => {
      if (mine === listTurn.current && !(err instanceof AuthError)) setListing({ at, label: list.label, error: failWords(err) })
    })
  }
  const closeList = (group: string) => {
    listTurn.current++
    setListing(null)
    const base = all?.groups.find((one) => one.key === group)?.within?.base
    if (base) change((now) => ({ ...now, open: Object.fromEntries(Object.entries(now.open).filter(([one]) => one !== base)) }))
  }
  const showMore = (group: string) => {
    if (info?.groups.some((one) => one.key === group && one.more > 0)) {
      change((now) => ({ ...now, more: { ...now.more, [group]: (now.more[group] ?? 0) + ACROSS_STEP } }))
    }
  }
  /** The connections whose name or code holds q, of every group - also those not shown yet. */
  const find = useCallback((q: string) => {
    const whole = viewWith({})
    if (!whole) return Promise.resolve([])
    const [type, key] = splitId(anchor)
    return api.graphConnections(type, key, ACROSS_MOST, { q })
      .then((answer) => withFoundCategories(acrossView(answer, anchor).groups, whole, anchor, q))
  }, [anchor, viewWith])
  const pickFound = (group: string, card: AcrossCard) => {
    const one = card.node.id
    const whole = viewWith({})
    if (isCategoryCard(one)) {
      if (whole) openList(listBase(one, whole.groups), card.node.key)
      return
    }
    offerAsk(cardAsk(card.node))
    const before = picks.selected || null // (a full group gives up its smallest card, never the one selected until now)
    change((now) => ({ ...now, selected: one }))
    const within = whole?.groups.find((each) => each.within?.base === group)?.within
    if (within && !cards.some((each) => each.node.id === one)) openList(group, card.own.category ?? '', card)
    else if (all) change((now) => withFound(now, all, group, card, before))
  }

  /** One click (a card of the drawing or the list, Space): its details; a list card opens in place. The picture stays. */
  const clickCard = (drawnId: string) => {
    const one = acrossCardId(drawnId)
    if (!fresh || !middle || (one === recent.current.id && Date.now() - recent.current.at < QUIET)) return
    if (isCategoryCard(one)) {
      const card = cards.find((each) => each.node.id === one)
      if (card) openList(listBase(one, groups), card.node.key)
      return
    }
    const node = one === anchor ? middle : cards.find((each) => each.node.id === one)?.node
    if (!node) return
    offerAsk(cardAsk(node)) // 24-Dec: a question about it for the page assistant's text box
    change((now) => ({ ...now, selected: one === anchor ? '' : one }))
    if (panelHidden) {
      cancelOpen()
      openPanel.current = window.setTimeout(() => setPanelHidden(false), OPEN_WAIT)
    }
  }
  /** A double-click (Enter): that card's connections; on the middle card one place back (the first place: nothing). */
  const openCard = (drawnId: string, keyboard = false) => {
    const one = acrossCardId(drawnId)
    if (isCategoryCard(one)) {
      clickCard(one)
      return
    }
    if (!fresh || (!keyboard && Date.now() - recent.current.at < QUIET)) return
    if (one === anchor) {
      if (!trail.length) return
      cancelOpen()
      recent.current = { id: one, at: Date.now() }
      onBack(trail.length - 1)
    } else {
      const card = cards.find((each) => each.node.id === one)
      if (card) goTo(card.own)
    }
  }

  /** Full screen: the picture on the whole page, and the browser's own full screen when it allows it. */
  const enterFull = () => {
    setFull(true)
    setScreenHeight(window.innerHeight)
    layout.current?.requestFullscreen?.()?.catch(() => {}) // not allowed: the page-wide view is enough
  }
  const exitFull = useCallback(() => {
    setFull(false)
    if (document.fullscreenElement) document.exitFullscreen?.()?.catch(() => {})
  }, [])
  // in full screen: Esc comes back (the browser's own Esc too), and the graph follows the screen's height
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
  // leaving the page in full screen: the browser leaves it too
  useEffect(() => () => {
    if (document.fullscreenElement) document.exitFullscreen?.()?.catch(() => {})
  }, [])

  const togglePanel = () => {
    cancelOpen()
    const next = !panelHidden
    setPanelHidden(next)
    try {
      if (next) window.localStorage.setItem(PANEL_KEY, 'hidden')
      else window.localStorage.removeItem(PANEL_KEY)
    } catch {
      // storage blocked: hidden until the page is loaded again
    }
  }
  const toggleView = () => {
    if (!three && !view.webgl()) {
      setNoWebGL(true)
      view.keep(true) // 28-Dec: 3D is what the user asked for: it comes by itself once the browser has it again
      return
    }
    setNoWebGL(false)
    setLost('')
    setThree(!three)
    view.keep(!three)
  }
  const lost3d = () => {
    setThree(false)
    setNoWebGL(true) // 28-Dec: the 3D choice stays kept (the browser failed, the user did not pick 2D)
  }

  // Back is always there, in full screen too: one place back, from the first place to Browse
  const parent = trail[trail.length - 1]
  const goBack = () => {
    if (parent) onBack(trail.length - 1)
    else {
      if (full) exitFull()
      onBrowse()
    }
  }
  const backTitle = `Back to ${parent ? parent.label || 'the previous card' : 'Browse'}`
  const backButton = <Button type="button" variant="outline" size="sm" data-back="" onClick={goBack}>↩ {backTitle}</Button>
  const drawAgain = () => {
    setLost('')
    setRedraw((n) => n + 1)
  }

  // Show connections of the card clicked: at the card in the 3D picture and at the top of its details (the 2nd click of a
  // double-click does nothing: the button is gone from under the mouse then)
  const nearButton = (place: 'card' | 'panel') => (fresh && picked && canDrillAcross(picked.node) ? (
    <Button type="button" variant="outline" size="xs" data-near={place} aria-label={`Show connections of ${picked.node.label}`}
      title={`${picked.node.label} in the middle, with everything linked to it`}
      onClick={(event) => { if (event.detail < 2) goTo(picked.own) }}>
      <ArrowLeftRight aria-hidden="true" />Show connections
    </Button>
  ) : null)
  const cardButton = nearButton('card')
  const beside = cardButton && picked ? { id: picked.node.id, content: cardButton } : null

  const of = groups.reduce((sum, group) => sum + (group.within?.count ?? group.total), 0)
  const count = cards.filter((card) => !isCategoryCard(card.node.id)).length
  const height = full ? Math.max(360, screenHeight - FULL_ROOM) : undefined
  const title = middle?.label ?? ''

  usePageHelpContext('graph', graphHelpContext(reply, trail, picked, groups))
  // 19-Dec: in full screen (also the page-wide layer when the browser refuses its own) the assistant is drawn inside it
  usePageHelpHost(layout, full)

  return (
    <>
      {failed && (
        <div className={cn('ui-scope', ERROR_BOX)} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
          <span className="flex-1">{failed}</span>
          <span className="flex flex-none flex-wrap gap-2">
            <Button type="button" variant="outline" size="xs" onClick={() => { setFailure(null); setTries((n) => n + 1) }}>Try again</Button>
            <Button type="button" variant="outline" size="xs" data-back="" onClick={goBack}>↩ {backTitle}</Button>
          </span>
        </div>
      )}

      {loading && !reply ? (
        <Loading>Reading the connections…</Loading>
      ) : reply && picture && middle ? (
        <div ref={layout} aria-busy={loading || undefined}
          className={cn('graph-layout ui-scope grid items-start gap-3.5',
            panelHidden ? 'no-panel grid-cols-[minmax(0,1fr)]' : 'grid-cols-[minmax(0,1fr)_340px] max-[1100px]:grid-cols-[minmax(0,1fr)]',
            full && 'full fixed inset-0 z-[1000] m-0 overflow-auto bg-background px-4 py-3.5')}
          role={full ? 'dialog' : undefined} aria-label={full ? 'Knowledge graph, full screen' : undefined}>
          <div className="min-w-0">
            <nav className="graph-path mb-2.5 flex flex-wrap items-center gap-x-2.5 gap-y-1.5" aria-label="Path">
              <Button type="button" variant="outline" size="sm" onClick={goBack} title={backTitle}>↩ Back</Button>
              <Path key={at} trail={trail} onBack={onBack} onBrowse={onBrowse} middle={(
                <b aria-current="step" className="inline-flex min-w-0 items-center gap-1.5 rounded-md border border-border bg-card px-2 py-0.5 font-semibold text-heading [overflow-wrap:anywhere]">
                  <LookDot look={lookOf(middle)} />{middle.label}
                </b>
              )} />
              <span className="ml-auto flex flex-wrap gap-2">
                <Button type="button" variant="outline" size="sm" onClick={toggleView} aria-pressed={three}
                  title={three ? 'The same cards in a flat picture' : 'The same cards in 3D: drag to turn it'}>
                  {three ? '2D view' : '3D view'}
                </Button>
                <Button type="button" variant={full ? 'default' : 'outline'} size="sm" onClick={full ? exitFull : enterFull}>
                  {full ? 'Exit full screen' : '⛶ Full screen'}
                </Button>
                <Button type="button" variant="outline" size="sm" onClick={togglePanel} aria-expanded={!panelHidden}>
                  {panelHidden ? '« Show details' : 'Hide details »'}
                </Button>
              </span>
              <span className="flex basis-full items-center gap-1.5 text-xs text-muted-foreground" data-graph-hint="">
                <MousePointerClick aria-hidden="true" className="size-3.5 flex-none" />
                <span>
                  {!groups.length ? `No connections for ${middle.label}`
                    : `${count.toLocaleString('en-IN')} of ${of.toLocaleString('en-IN')} connections · click a card for its details, double-click it to see its connections`}
                  {trail.length > 0 ? ' · Double-click the card in the middle to go back' : ''}
                </span>
              </span>
              {openingNow?.error && (
                <div className={cn(ERROR_BOX, 'basis-full')} role="alert" data-opening="">
                  <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
                  <span className="flex-1">{openingNow.card.label}: {openingNow.error}</span>
                  <Button type="button" variant="outline" size="xs" className="flex-none" onClick={() => goTo(openingNow.card)}>Try again</Button>
                </div>
              )}
              {noWebGL && (
                <span className="flex basis-full items-center gap-1.5 text-xs text-muted-foreground" role="status">
                  <Info aria-hidden="true" className="size-3.5 flex-none text-info" />{view.missing}
                  <Button type="button" variant="outline" size="xs" className="flex-none" onClick={toggleView}>Try again</Button>
                </span>
              )}
            </nav>
            {/* the next card's connections can take some seconds to read: said over the drawing, in sight also when it is scrolled */}
            {(loading || (openingNow && !openingNow.error)) && (
              <div className="pointer-events-none sticky top-2 z-[2] flex h-0 justify-center" role="status" data-opening="">
                <span className="mt-2 inline-flex h-7 items-center gap-1.5 rounded-full border border-border bg-card px-3 text-xs font-medium whitespace-nowrap text-foreground shadow-md">
                  <Spinner className="size-3" />Please wait - opening {openingNow?.card.label ?? 'the card'}
                </span>
              </div>
            )}
            {three && lost === anchor ? (
              <DrawingFallback lost back={backButton} onRetry={drawAgain} />
            ) : (
              <DrawingGuard resetKey={`${anchor}|${three}`} back={backButton} onRetry={drawAgain}>
                <Suspense fallback={<Loading>{three ? 'Loading the 3D view…' : 'Drawing the graph…'}</Loading>}>
                  {three ? (
                    <Graph3D key={redraw} data={picture.data} center={anchor} selected={selectedId} title={title} subtitle=""
                      onSelect={clickCard} onOpen={openCard} onNoWebGL={lost3d} onLost={() => setLost(anchor)}
                      across={picture.across} onMore={showMore} onBack={closeList}
                      panelRoom={panelHidden && window.innerWidth > PANEL_BESIDE ? PANEL_ROOM : 0} beside={beside} height={height} />
                  ) : (
                    <GraphChart key={redraw} data={picture.data} center={anchor} selected={selectedId} title={title} subtitle=""
                      onSelect={clickCard} onOpen={openCard} groups={picture.across?.groups ?? []} onMore={showMore} onBack={closeList} height={height} />
                  )}
                </Suspense>
              </DrawingGuard>
            )}
          </div>
          {!panelHidden && selected && (
            <aside ref={aside} aria-label="Node details"
              className={cn('min-w-0 overflow-y-auto rounded-xl border border-border bg-card p-4 text-card-foreground shadow-[0_10px_26px_-24px_rgba(17,16,16,.35)] dark:shadow-none',
                full ? 'max-h-[calc(100vh-28px)]' : 'max-h-[700px] max-[1100px]:max-h-none')}>
              <CardPanel node={selected} facts={picked ? cardFacts(picked) : middleFacts(reply)} notes={picked ? [] : reply.notes ?? []}
                middle={picked ? middle : null} onMiddle={() => change((now) => ({ ...now, selected: '' }))} action={nearButton('panel')}
                extra={(
                  <GraphAcross key={at} anchor={middle} groups={groups} onMore={showMore} opening={listingNow && !listingNow.error ? listingNow.label : ''}
                    openError={listingNow?.error ?? ''} onAllLists={closeList} onFind={find} onFound={pickFound} onOpenFound={goTo}
                    text={picks.find} onText={(text) => change((now) => ({ ...now, find: text }))}
                    selectedId={selectedId} onPick={clickCard} onOpen={openCard} />
                )} />
            </aside>
          )}
        </div>
      ) : null}
    </>
  )
}
