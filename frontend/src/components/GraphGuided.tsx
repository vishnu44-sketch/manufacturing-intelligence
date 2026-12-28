// The Knowledge graph's guided chain, 17-Dec (Vishnu: "click a customer -> only its RFQs; click an RFQ -> only its
// sales person; the sales person -> only the category; the category -> only the products; a product -> its BOM; a BOM
// part -> its raw material; then pre-plan -> actual plan -> shipment -> service / warranty. Every step shows ONLY what
// is related to all the steps picked before it"; then "no new mode - the existing page"). GraphPage shows it for the
// steps of the address; the search and the Browse lists start it, at any stage (a product, a category, a sales
// person, a state's customers ...).
//  - Every step is GET /api/graph/lifecycle with ALL the steps (?step=customer:14&step=rfq:RFQ-...): the top card
//    and ONLY its next band (graphData.guidedGraph). 18-Dec (Vishnu: "double click only it should go inside, one
//    click it should show that details"): one click on a card (2D, 3D, the side panel's list; Space on a listed
//    card) selects it and shows its details in the panel - the path stays; a double-click (Enter on a listed card,
//    Go inside in its details) adds it to the steps. The server keeps the order and the filtering; a 400 / 404 is
//    shown as any error is, with "Try again" and the way back. A service visit / ticket / warranty claim is the end: its details
//    only (18-Dec: its record as tiles; the shipment step's facts carry the payment, warranty, visits, complaints).
//    A document page (search) keeps its own links (GET /api/graph/path), each a new chain.
//  - The stepper above the graph: the reply's stages (from the stage the chain started at) as pills - done (a click
//    goes back to that step), current (the top card), next (the band drawn) and later. The path (breadcrumb): ↩ Back,
//    Browse, the steps' names. A double-click on the top card goes back one step.
//  - When the reply has a reason (no BOM for this product, a Lost RFQ, no production, no service): a reason card in
//    the graph's place (its title and the server's own words) - never an empty drawing.
//  - The side panel: the selected card's details - the top card's facts (top_facts) as KPI tiles (a planned value
//    tagged "Planned"; 21-Dec owner: no tag says where the data comes from), a band card's own facts or else its
//    key numbers; a plan card's planned vs actual; the BOM facts; the notes - and always under them the next band
//    as a list.
//  - Each click is a new address (history entry), so Back and Forward walk the chain; a reply is kept
//    (graphData.guidedReplies), so going back asks nothing again.
//  - 3D: the same top card and band, in the lifecycle's layers (Graph3D guided -> graphLayers.guidedLayers).
//  - 22-Dec, 3D only: Show connections of the selected card (the top card when none): GET /api/graph/node for it
//    (kept for the session), its cards drawn around it while the other cards hide (Graph3D across) and listed per
//    band in the panel (GraphAcross); a double-click on one (Start a new chain here) starts a new chain from it.
//    Back to chain, 2D or another step closes it. 23-Dec: its cards show the amount of their link to that card; each
//    band starts with its 5 biggest, "+5 more" (a dashed tile in 3D, a button in the panel: showMoreAcross) adds
//    the next 5 up to 25, and the panel's search finds any connection by name or code (findAcross) - picked, it joins
//    its band. More than 25 products: their categories first, a click opens one in place (openCategory), never a chain.
// 0 AI tokens: it only reads the data.
import { ArrowLeftRight, ChevronRight, CircleAlert, Info, MousePointerClick, X } from 'lucide-react'
import { Component, type ReactNode, Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import { AuthError, api, problemText } from '../api'
import type { GraphLifecycleFact, GraphLifecycleReply, GraphNode, GraphNodeReply } from '../types'
import { usePageHelpContext, usePageHelpHost } from '../pageHelp'
import type { PageHelpContext } from '../pageHelpApi'
import { askAbout, offerAsk, small } from '../pageHelpClick'
import { cleanText } from '@/lib/cleanText'
import { Loading } from './common'
import GraphAcross from './GraphAcross'
import {
  ACROSS_COPY, ACROSS_MOST, ACROSS_STEP, type AcrossCard, type AcrossPicks, NO_PICKS, acrossCacheKey, acrossCardId, acrossKey,
  acrossView, byCategory, canDrillAcross, canStartChain, categoryKey, isCategoryCard, keepAcross, keptAcross, shownAcross,
  withFound, withFoundCategories,
} from './graphAcrossData'
import {
  FULL_CHAIN, FULL_CHAIN_TITLE, GUIDED_STAGES, NEIGHBOURS, TYPE_COLOURS, bandName, documentReply, guidedBandKey,
  guidedGraph, guidedPills, guidedReplies, guidedSourceTag, guidedStepId, guidedTotals, isDocumentStart, isEndCard, isFullChain,
  isSimulatedType, kindLine, lookOf, nameOf, planVsActual, subOf,
} from './graphData'
import { type GraphFrom, type GraphShown, graphEntry, keepShown } from './graphHistory'
import LookDot from './LookDot'

const GraphChart = lazy(() => import('../charts/GraphChart'))
const Graph3D = lazy(() => import('../charts/Graph3D'))

const CAPTION = 'text-[10.5px] font-semibold tracking-[.07em] uppercase text-muted-foreground'
const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3.5 py-2.5 text-[13px] leading-snug text-destructive'
const PATH_LINK = 'cursor-pointer rounded-md px-1.5 py-0.5 text-left font-medium text-muted-foreground underline-offset-2 '
  + 'transition-colors [overflow-wrap:anywhere] outline-none hover:bg-accent hover:text-primary hover:underline '
  + 'focus-visible:ring-3 focus-visible:ring-ring/40'
const LIST = 'overflow-hidden rounded-lg border border-border divide-y divide-border'
const QUIET = 500 // ms: the rest of a double-click (its 2nd click, the dblclick) on the card just opened does nothing
const CLICK_WAIT = 250 // ms: a list card's mouse click waits this long for a 2nd click (a double-click goes inside)
const OPEN_WAIT = 400 // ms: the hidden details panel opens this long after a click (not when it was a double-click)
const CLICK_HINT = 'Click a card for its details · double-click to go inside'
const SEARCH_WAIT = 250 // ms after the last key before "Find in this list" asks
const BAND_PAGE = 25 // cards one page of the next band has (Show more adds as many)
const FULL_ROOM = 150 // px of the screen above and under the graph in full screen (path, title, note)
const PANEL_ROOM = 354 // px the details panel takes beside the graph (its 340 px and the gap) ...
const PANEL_BESIDE = 1100 // ... in a window wider than this (else it stands under the graph)
export const READ_LIMIT = 60_000 // ms: a read with no answer for this long ends in the error box (Try again), never an endless wait
const SLOW_READ = 'This is taking too long - please try again.'
const PANEL_KEY = 'mi.graphPanel' // 'hidden' when the user hid the details panel (kept in this browser)

/** Did the user hide the details panel in this browser? (No storage: shown.) */
function readPanelHidden(): boolean {
  try {
    return window.localStorage.getItem(PANEL_KEY) === 'hidden'
  } catch {
    return false
  }
}

/** The 2D / 3D choice of this browser (GraphPage's). */
export interface GuidedView {
  start: () => { three: boolean; missing: boolean }
  keep: (is3d: boolean) => void
  webgl: () => boolean
  missing: string // the words when there is no WebGL
}

interface GraphGuidedProps {
  steps: string[] // the steps of the address ('customer:14', 'rfq:RFQ-2425-002078', ...): at least one
  // a new address with these steps (a new history entry); shown: the connections it is opened out of (kept for Back)
  onSteps: (steps: string[], origin?: { shown?: GraphShown }) => void
  onBrowse: () => void // the Browse start page (the breadcrumb's first name)
  view: GuidedView
  // 24-Dec: the graph page this chain was opened from (graphHistory.ts; null: none - Back from its first card goes to
  // Browse), the way back to it, and the history entry shown now (its connections are drawn again: see `shown` there)
  from?: GraphFrom | null
  onReturn?: (from: GraphFrom) => void
  entry?: string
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
 *  in its place - without it React would take the whole page away (a blank screen). Another step (resetKey) or Try
 *  again draws anew. GraphPage puts one around the whole chain too (its path, panel and lists). */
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

/** 18-Dec: an RFQ whose chain goes all the way to delivery and after-sale service (the server's full_chain) - the
 *  chips' size, in the success colour. */
function FullChainBadge() {
  return (
    <Badge variant="success" title={FULL_CHAIN_TITLE} data-full-chain=""
      className="flex-none px-1.5 py-px text-[10px] leading-4 font-semibold tracking-[.04em] uppercase">
      {FULL_CHAIN}
    </Badge>
  )
}

/** A fact's tag: only "Planned" for a planned value; none for the others (18-Dec / 21-Dec owner: the UI never says
 *  where the data comes from). */
function SourceTag({ source }: { source: GraphLifecycleFact['source'] }) {
  const words = guidedSourceTag(source)
  if (!words) return null
  return (
    <span className="flex-none rounded-full border border-info/30 px-1.5 py-px text-[10px] leading-4 font-semibold tracking-[.04em] text-info uppercase">
      {words}
    </span>
  )
}

/** The stepper: the 10 stages as pills - done ones go back to that step. */
function Stepper({ reply, steps, trail, onBack }: { reply: GraphLifecycleReply | null; steps: number; trail: GraphNode[];
  onBack: (index: number) => void }) {
  const pills = guidedPills(reply, steps)
  return (
    <nav aria-label="Lifecycle stages" className="ui-scope">
      <ol className="m-0 flex list-none flex-wrap items-center gap-1 p-0">
        {pills.map((pill, i) => {
          const words = <><span className="tabular-nums opacity-70">{i + 1}</span> {pill.title}</>
          const base = 'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11.5px] leading-5 font-semibold whitespace-nowrap'
          return (
            <li key={`${i}-${pill.title}`} className="flex items-center gap-1" data-state={pill.state}>
              {i > 0 && <ChevronRight aria-hidden="true" className="size-3 flex-none text-faint" />}
              {pill.state === 'done' && i < steps ? (
                <button type="button" onClick={() => onBack(i)} title={`Back to ${trail[i]?.label ?? pill.title}`}
                  className={cn(base, 'cursor-pointer border-primary/25 bg-primary-soft text-primary outline-none transition-colors hover:bg-primary/15 focus-visible:ring-3 focus-visible:ring-ring/40')}>
                  {words}
                </button>
              ) : pill.state === 'current' ? (
                <span aria-current="step" className={cn(base, 'border-primary bg-primary text-primary-foreground')}>{words}</span>
              ) : pill.state === 'next' ? (
                <span className={cn(base, 'border-dashed border-primary/50 text-primary')} title="Shown under the top card now">{words}</span>
              ) : (
                <span className={cn(base, 'border-border text-muted-foreground opacity-70')}>{words}</span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

/** Where the top card stands: its stage (0-based), how many stages the chain has, its title ({0, 0, ''}: a
 *  document page - no chain). */
function stageOf(reply: GraphLifecycleReply): { index: number; count: number; title: string } {
  if (reply.mode === 'document') return { index: 0, count: 0, title: '' }
  const stages = reply.stages ?? []
  const marked = stages.findIndex((stage) => stage.current)
  if (marked >= 0) return { index: marked, count: stages.length, title: stages[marked].title }
  const index = Math.max(0, (reply.stage_index || 1) - 1)
  return { index, count: stages.length || GUIDED_STAGES.length, title: stages[index]?.title ?? GUIDED_STAGES[index] ?? '' }
}

/** The next band's list in the panel, paged (17-Dec: "PRE_PLAN 25 of 584"): the cards listed, how many in all, the
 *  text found ("Find in this list"), and Show more. */
interface BandPaging {
  cards: GraphNode[]
  total: number
  find: string
  onFind: (text: string) => void
  onMore: () => void
  busy: boolean
  error: string
}

/** 18-Dec (Vishnu: "one click it should show that details, double click only it should go inside"): the key numbers
 *  a band card carries when the reply sent no facts for it (only the after-sale cards carry their record) - its
 *  amount, quantity, invoices, item / visit type, last invoice - as KPI tiles. */
function cardKeyFacts(node: GraphNode): { label: string; value: string }[] {
  const tiles: { label: string; value: string }[] = []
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

/** 23-Dec: the key numbers of a card across: its link to the anchor (what this customer bought of this product), then
 *  its own total under its own name - the two are never mixed. A card whose link has no sales: its own numbers. */
function acrossFacts({ own, edge }: AcrossCard): { label: string; value: string }[] {
  if (isSimulatedType(own.type) || own.amount === null || own.amount === undefined) return cardKeyFacts(own)
  const total = { label: 'Total net sales', value: own.amount_text || own.amount.toLocaleString('en-IN') }
  if (typeof edge?.amount !== 'number') return [total]
  return [{ label: 'Net sales of this link', value: edge.amount_text || edge.amount.toLocaleString('en-IN') },
    ...(edge.quantity ? [{ label: 'Quantity', value: edge.quantity_text || String(edge.quantity) }] : []),
    ...(edge.invoices ? [{ label: 'Invoices', value: edge.invoices_text || String(edge.invoices) }] : []), total]
}

/** 23-Dec: the facts of the card whose connections are shown: its own totals, and how many of each group it has - the
 *  headings' numbers. Never the chain's (those count only what belongs to the steps before it). */
export function connectionFacts(reply: GraphNodeReply): { label: string; value: string }[] {
  const { node } = reply
  const groups = (reply.groups ?? []).filter((group) => !isSimulatedType(node.type) && group.total > 0)
  const own = cardKeyFacts(node).map((fact) => (fact.label === 'Amount' ? { ...fact, label: 'Net sales' } : fact))
  return [...own, ...groups.map((group) => ({ label: group.title || bandName(group.band ?? group.type), value: group.total.toLocaleString('en-IN') }))]
}

/** 24-Dec: a card for a question to the page assistant (pageHelpClick.tsx): its kind and name, its second line. */
const cardAsk = (node: GraphNode) => ({ item: '', card: `the ${small(nameOf(node))} ${node.label}`, value: subOf(node) })

/** 18-Dec: what the guided chain shows, for the page assistant (pageHelp.tsx): the path (the steps' names), the card
 *  selected by one click (or the top card) with its facts, the top card's facts, the next band and its count, and why
 *  the chain stops when it does. */
export function graphHelpContext(reply: GraphLifecycleReply | null, trail: GraphNode[], selected: GraphNode | null,
  nextBand: string | null, nextCount: number, anchor: GraphNode | null = null, connections: { label: string; value: string }[] = []): PageHelpContext {
  const title = 'Knowledge graph'
  if (!reply || !selected) return { title }
  const top = reply.node
  const factLines = (facts: { label: string; value: string }[]) => facts.map((f) => cleanText(`${f.label}: ${f.value}`)).filter(Boolean)
  const topFacts = reply.top_facts?.length ? reply.top_facts : top.lifecycle_facts ?? []
  const own = selected.id === anchor?.id ? connections : selected.id === top.id ? topFacts
    : selected.lifecycle_facts?.length ? selected.lifecycle_facts : selected.facts?.length ? selected.facts : cardKeyFacts(selected)
  const selection = {
    path: trail.map((n) => cleanText(n.label)),
    selected_card: {
      type: nameOf(selected), name: cleanText(selected.label), sub: cleanText(selected.sub),
      facts: factLines(own).slice(0, 12),
    },
  }
  const summary = [
    `Top card: ${cleanText(top.label)} (${nameOf(top)})`,
    ...factLines(top.id === anchor?.id ? connections : topFacts).slice(0, 8),
    ...(anchor ? [`All connections of ${cleanText(anchor.label)} are shown, not only those within the chain`]
      : nextBand && !reply.reason ? [`Next stage: ${bandName(nextBand)} - ${nextCount.toLocaleString('en-IN')} cards`] : []),
    ...(reply.reason ? [`The chain stops here: ${cleanText(reply.reason.title)} - ${cleanText(reply.reason.text)}`] : []),
  ]
  return { title, selection, summary }
}

/** The way a list card is picked: one click (or Space) shows its details, a double-click (or Enter) goes inside.
 *  A mouse click waits CLICK_WAIT ms first, so the 2nd click of a double-click lands on the same row (the details
 *  above it do not move it) and no stray "details" is left behind. */
function BandRow({ card, active, isDoc, onPick, onOpen }: { card: GraphNode; active: boolean; isDoc: boolean;
  onPick: (id: string) => void; onOpen: (id: string, keyboard?: boolean) => void }) {
  const timer = useRef(0)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const end = isEndCard(card) || (isDoc && card.type === 'document')
  return (
    <li data-selected={active || undefined}
      className={cn('flex items-baseline justify-between gap-2.5 px-3 py-1.5 text-[12.5px] transition-colors hover:bg-muted max-[700px]:flex-wrap',
        active && 'bg-primary-soft hover:bg-primary-soft')}>
      <span className="flex min-w-0 flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
        <button type="button" aria-current={active ? 'true' : undefined}
          title={end ? `${card.label}: click for its details` : isDoc ? `${card.label}: click for its details · double-click to start its chain`
            : `${card.label}: click for its details · double-click to go inside`}
          onClick={(event) => {
            window.clearTimeout(timer.current)
            if (event.detail >= 2) return // the 2nd click of a double-click: the dblclick goes inside
            if (event.detail === 0) onPick(card.id) // the keyboard / a script: at once
            else timer.current = window.setTimeout(() => onPick(card.id), CLICK_WAIT)
          }}
          onDoubleClick={() => {
            window.clearTimeout(timer.current)
            onOpen(card.id)
          }}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              onOpen(card.id, true)
            } else if (event.key === ' ') {
              event.preventDefault()
              onPick(card.id)
            }
          }}
          className={cn('min-w-0 cursor-pointer rounded-sm text-left font-medium text-foreground [overflow-wrap:anywhere] outline-none underline-offset-2 hover:text-primary hover:underline focus-visible:ring-3 focus-visible:ring-ring/40',
            active && 'text-primary')}>
          {card.label}
        </button>
        {isFullChain(card) && <FullChainBadge />}
      </span>
      <span className="text-right text-xs text-muted-foreground [overflow-wrap:anywhere]">{card.sub}</span>
    </li>
  )
}

/** The side panel: the selected card's details (the top card's facts with their source, a plan's planned vs
 *  actual, its BOM facts, the notes; a band card's own facts or its key numbers, as KPI tiles, with Go inside) and,
 *  always under them, the next band as a list (one click: its details, a double-click / Enter: inside). */
function GuidedPanel({ node, top, reply, list, selectedId, onPick, onOpen, onTop, across = null, extra = null, connections = null, action = null }: { node: GraphNode;
  top: boolean; reply: GraphLifecycleReply; list: BandPaging; selectedId: string | null; onPick: (id: string) => void;
  onOpen: (id: string, keyboard?: boolean) => void; onTop: () => void;
  across?: AcrossCard | null // 22-Dec: a card across another one (Drill across): a new chain may start from it, never 'Go inside'
  extra?: ReactNode // 22-Dec: the cards across (GraphAcross), between the details and the next band
  connections?: GraphNodeReply | null // 23-Dec: node's own connections are shown: its numbers are theirs, not the chain's
  action?: ReactNode // 24-Dec: Show connections / Back to chain, as above the graph - at the top of the details
}) {
  const { cards, total } = list
  // a band card picked: its own record (a visit, ticket, claim, shipment, plan ... carries its facts), else the key
  // numbers it has
  const facts: { label: string; value: string; source?: GraphLifecycleFact['source'] }[] = connections ? connectionFacts(connections) : top
    ? (reply.top_facts?.length ? reply.top_facts : node.lifecycle_facts ?? [])
    : (node.lifecycle_facts?.length ? node.lifecycle_facts : node.facts?.length ? node.facts : across ? acrossFacts(across) : cardKeyFacts(node))
  const plan = node.type === 'plan' ? planVsActual(node) : []
  const isDoc = reply.mode === 'document'
  const band = isDoc ? 'links' : guidedBandKey(reply.next_band)
  const { index, count, title: stage } = stageOf(reply)
  const ends = cards.length > 0 && cards.every(isEndCard)
  const paged = !isDoc && (total > cards.length || list.find !== '')
  const end = isEndCard(node) || (isDoc && node.type === 'document')
  const empty = !top && !facts.length && !plan.length && !node.bom_facts?.length && !node.text && !node.sub
  return (
    <>
      <section aria-label={top ? 'Top card details' : 'Card details'} data-ask-item={`${small(nameOf(node))} ${node.label}`}>
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted px-2.5 py-1 text-[10.5px] leading-none font-semibold tracking-[.07em] uppercase text-muted-foreground">
            <LookDot look={lookOf(node)} />
            {nameOf(node)}
          </span>
          {isFullChain(node) && <FullChainBadge />}
          {action && <span className="ml-auto flex">{action}</span>}
        </div>
        <div className="mt-2.5 text-base leading-snug font-semibold text-heading [overflow-wrap:anywhere]">{node.label}</div>
        {subOf(node) && <div className="mt-0.5 text-[12.5px] text-muted-foreground [overflow-wrap:anywhere]">{subOf(node)}</div>}
        {kindLine(node) && <div data-kind-line="" className="mt-1 text-[12.5px] text-body [overflow-wrap:anywhere]">{kindLine(node)}</div>}
        {connections && (reply.path?.length ?? 0) > 1 && <div className="mt-1 text-[12.5px] text-muted-foreground">All its connections, not only those within the chain</div>}
        {connections && top ? null : top ? (
          count > 0 && <div className="mt-1 text-[12.5px] text-muted-foreground">Stage {index + 1} of {count}{stage ? ` · ${stage}` : ''}</div>
        ) : (
          <>
            {isEndCard(node) && <div className="mt-1 text-[12.5px] text-muted-foreground">The end of the chain · After-sale service</div>}
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
              {across ? (canStartChain(node) && (
                <Button type="button" size="xs" onClick={() => onOpen(node.id, true)}
                  title={`A new chain from ${node.label} (or double-click it)`}>
                  Start a new chain here ›
                </Button>
              )) : !end && (
                <Button type="button" size="xs" onClick={() => onOpen(node.id, true)}
                  title={isDoc ? `Start the chain from ${node.label}` : `Go inside ${node.label} (or double-click it)`}>
                  Go inside ›
                </Button>
              )}
              <Button type="button" variant="link" size="xs" className="h-4 px-0 text-[11.5px] font-semibold" onClick={onTop}>
                Back to {reply.node.label}
              </Button>
            </div>
          </>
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
                  {fact.source !== undefined && <SourceTag source={fact.source} />}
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
        {node.bom_facts?.length ? (
          <section aria-label="Bill of materials" className="mt-3.5">
            <div className={cn(CAPTION, 'mb-1.5')}>Bill of materials</div>
            <dl className="m-0 grid grid-cols-2 gap-2">
              {node.bom_facts.map((fact) => (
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
        {(connections ? connections.notes : top ? reply.notes : [])?.map((note) => <div key={note} className="mt-2 text-xs leading-relaxed text-muted-foreground">{note}</div>)}
      </section>
      {extra}
      {/* (the next band counts within the chain: hidden, as its row is, while connections are shown) */}
      {band && !extra && (cards.length > 0 || list.find !== '') && (
        <section aria-label={isDoc ? 'Its links' : bandName(band)} className="mt-4">
          <div className="mb-0.5 flex items-center gap-2">
            <div className={cn(CAPTION, 'min-w-0 flex-1')}>
              {isDoc ? 'Its links' : `${ends ? 'Last stage' : 'Next'} · ${bandName(band)}`} ({total})
            </div>
          </div>
          <div className="mb-1.5 flex items-center gap-1 text-[11.5px] text-muted-foreground">
            <MousePointerClick aria-hidden="true" className="size-3 flex-none" />
            {ends ? 'Click a card for its details' : CLICK_HINT}
          </div>
          {paged && (
            <>
              <input type="search" value={list.find} maxLength={60} aria-label="Find in this list" placeholder="Find in this list"
                onChange={(event) => list.onFind(event.target.value)}
                className="mb-1.5 h-8 w-full rounded-md border border-input bg-card px-2.5 text-[12.5px] text-foreground outline-none focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15" />
              <div className="mb-1.5 text-[11.5px] text-muted-foreground" role="status">
                {list.busy ? 'Reading…' : cards.length ? `Showing ${cards.length.toLocaleString('en-IN')} of ${total.toLocaleString('en-IN')}`
                  : `Nothing found for "${list.find.trim()}".`}
              </div>
            </>
          )}
          <ul className={cn(LIST, 'm-0 list-none p-0')}>
            {cards.map((card) => (
              <BandRow key={card.id} card={card} active={card.id === selectedId} isDoc={isDoc} onPick={onPick} onOpen={onOpen} />
            ))}
          </ul>
          {list.error && <div className="mt-1.5 text-[12px] text-destructive" role="alert">{list.error}</div>}
          {paged && cards.length > 0 && cards.length < total && (
            <div className="mt-2 flex justify-center">
              <Button type="button" variant="outline" size="sm" onClick={list.onMore} disabled={list.busy}>
                {list.busy ? 'Loading more…' : 'Show more'}
              </Button>
            </div>
          )}
        </section>
      )}
    </>
  )
}

/** The reply of these steps - a document page: its own links, as before (no chain); anything else: the chain from
 *  its stage. */
function readSteps(ids: string[]): Promise<GraphLifecycleReply> {
  return isDocumentStart(ids)
    ? api.graphPath(ids.slice(0, 1), '', NEIGHBOURS).then(documentReply)
    : api.graphLifecycle(ids)
}

export default function GraphGuided({ steps, onSteps, onBrowse, view, from = null, onReturn, entry = '' }: GraphGuidedProps) {
  const key = steps.join('\n')
  const [shown, setShown] = useState<{ key: string; reply: GraphLifecycleReply } | null>(null)
  const [failure, setFailure] = useState<{ key: string; text: string } | null>(null)
  const [tries, setTries] = useState(0)
  const [picked, setPicked] = useState<{ key: string; id: string } | null>(null) // a band card shown in the panel
  const recent = useRef({ id: '', at: 0 })
  const [startView] = useState(view.start)
  const [three, setThree] = useState(startView.three)
  const [noWebGL, setNoWebGL] = useState(startView.missing)
  const [panelHidden, setPanelHidden] = useState(readPanelHidden)
  const [full, setFull] = useState(false)
  const [screenHeight, setScreenHeight] = useState(() => window.innerHeight)
  const layout = useRef<HTMLDivElement>(null)
  // the next band's list in the panel: the text to find in it (typed, and asked a moment after the last key) and the
  // cards read for it (Show more / found), per step and text
  const [find, setFind] = useState({ key: '', text: '' })
  const [asked, setAsked] = useState({ key: '', q: '' })
  const [listed, setListed] = useState<{ key: string; q: string; cards: GraphNode[]; total: number } | null>(null)
  const [listBusy, setListBusy] = useState(false)
  const [listError, setListError] = useState('')
  const listTurn = useRef(0)
  // 22-Dec: Drill across (3D only) - the card whose across is shown (per steps: another step closes it), the reply
  // read for it (kept for the session: graphAcrossData.keptAcross), its failure, and Try again
  // (23-Dec: and what was done with it - AcrossPicks: "+5 more", the cards found, the open category; all gone with it)
  const [acrossAt, setAcrossAt] = useState<({ key: string; node: GraphNode } & AcrossPicks) | null>(null)
  const [acrossPage, setAcrossPage] = useState<{ id: string; category: string; error: string } | null>(null) // the category being read
  const [acrossShown, setAcrossShown] = useState<{ id: string; reply: GraphNodeReply } | null>(null)
  const [acrossFailure, setAcrossFailure] = useState<{ id: string; text: string } | null>(null)
  const [acrossTries, setAcrossTries] = useState(0)
  // 24-Dec (owner: "when I click stay on same page then go in that target page, in that middle don't open any other
  // pages"): the card across whose new chain is being read (per steps) - the connections stay drawn until it is here
  const [starting, setStarting] = useState<{ key: string; card: GraphNode; error: string } | null>(null)
  const startTurn = useRef(0)
  const acrossNow = useRef(acrossAt)
  acrossNow.current = acrossAt
  // 24-Dec: the 3D picture stopped (its WebGL context was lost) on these steps, and how often the drawing was made anew
  const [lost, setLost] = useState('')
  const [redraw, setRedraw] = useState(0)

  // the reply of these steps: the one read now, else one kept from before (going back asks nothing again)
  const fresh = steps.length ? (shown?.key === key ? shown.reply : guidedReplies.get(key) ?? null) : null
  const failed = failure?.key === key ? failure.text : ''
  const loading = steps.length > 0 && !fresh && !failed
  // while the next step is read, the chain drawn stays (no flash, the 3D view keeps its scene); clicks wait
  const held = useRef<GraphLifecycleReply | null>(null)
  useEffect(() => { if (fresh) held.current = fresh }, [fresh])
  const reply = fresh ?? (loading ? held.current : null)

  useEffect(() => {
    if (!key || guidedReplies.has(key)) return
    let gone = false
    // 24-Dec: no answer for a long time: the error box with Try again (an answer that still comes is shown after all)
    const slow = window.setTimeout(() => { if (!gone) setFailure({ key, text: SLOW_READ }) }, READ_LIMIT)
    readSteps(key.split('\n'))
      .then((answer) => {
        window.clearTimeout(slow)
        if (gone) return
        guidedReplies.set(key, answer)
        setFailure((now) => (now?.key === key ? null : now))
        setShown({ key, reply: answer })
      })
      .catch((err) => {
        window.clearTimeout(slow)
        if (!gone && !(err instanceof AuthError)) setFailure({ key, text: problemText(err, 'This step could not be read - please try again.') })
      })
    return () => {
      gone = true
      window.clearTimeout(slow)
    }
  }, [key, tries])

  // 24-Dec: the history entry shown now kept its connections (the user left it for a card across, and is back - the
  // page's Back or the browser's): they are drawn again, as they were
  useEffect(() => {
    setLost('')
    const kept = key ? graphEntry().shown : undefined
    if (!kept) {
      // 28-Dec: that chain step left (not only gone deeper from it): going into it again shows its chain, not its connections
      setAcrossAt((now) => (now && (key === now.key || key.startsWith(`${now.key}\n`)) ? now : null))
      return
    }
    const { node, ...picks } = kept
    setAcrossAt({ key, node, ...picks })
    setPicked({ key, id: node.id })
  }, [key, entry])

  const findText = find.key === key ? find.text : ''
  const q = asked.key === key ? asked.q : ''
  useEffect(() => {
    const timer = window.setTimeout(() => setAsked({ key, q: findText.trim() }), SEARCH_WAIT)
    return () => window.clearTimeout(timer)
  }, [key, findText])

  const first = useMemo(() => (reply ? guidedGraph(reply) : null), [reply]) // the reply's own cards
  const bandTotal = reply ? (reply.groups ?? []).reduce((sum, group) => sum + (group.total ?? 0), 0) : 0
  const own = listed && listed.key === key && listed.q === q ? listed : null
  const listCards = useMemo(() => own?.cards ?? first?.nodes.slice(1) ?? [], [own, first])
  const listTotal = own ? own.total : Math.max(bandTotal, listCards.length)

  // a text to find: the band's cards that hold it (GET /api/graph/lifecycle with q); none: the reply's own again
  useEffect(() => {
    const mine = ++listTurn.current
    setListError('')
    if (!key || !q || isDocumentStart(key.split('\n'))) {
      setListBusy(false)
      return
    }
    setListBusy(true)
    api.graphLifecycle(key.split('\n'), { q, limit: BAND_PAGE })
      .then((answer) => {
        if (mine !== listTurn.current) return
        const total = (answer.groups ?? []).reduce((sum, group) => sum + (group.total ?? 0), 0)
        const found = guidedGraph({ ...answer, reason: null }).nodes.slice(1)
        setListed({ key, q, cards: found, total: Math.max(total, found.length) })
      })
      .catch((err) => { if (mine === listTurn.current && !(err instanceof AuthError)) setListError(problemText(err, 'The list could not be read - please try again.')) })
      .finally(() => { if (mine === listTurn.current) setListBusy(false) })
  }, [key, q])

  /** Show more: the next page of the band (of the text found), added to the list. */
  const showMore = () => {
    if (!reply || listBusy) return
    const mine = ++listTurn.current
    const from = listCards.length
    const base = listCards
    setListBusy(true)
    setListError('')
    api.graphLifecycle(steps, { q: q || undefined, offset: from, limit: BAND_PAGE })
      .then((answer) => {
        if (mine !== listTurn.current) return
        const seen = new Set(base.map((card) => card.id))
        const more = guidedGraph({ ...answer, reason: null }).nodes.slice(1).filter((card) => !seen.has(card.id))
        const total = (answer.groups ?? []).reduce((sum, group) => sum + (group.total ?? 0), 0)
        // nothing came: nothing more to show
        setListed({ key, q, cards: [...base, ...more], total: more.length ? Math.max(total, base.length + more.length) : base.length })
      })
      .catch((err) => { if (mine === listTurn.current && !(err instanceof AuthError)) setListError(problemText(err, 'More could not be read - please try again.')) })
      .finally(() => { if (mine === listTurn.current) setListBusy(false) })
  }

  // the drawing: the reply's own cards and those listed (found / Show more) too, up to the node cap
  const graph = useMemo(() => {
    if (!reply || !first) return null
    const extra = listCards.filter((card) => !first.nodes.some((one) => one.id === card.id))
    if (!extra.length || reply.mode === 'document') return first
    return guidedGraph({ ...reply, neighbours: [...first.nodes.slice(1), ...extra], edges: first.edges })
  }, [reply, first, listCards])
  const cards = useMemo(() => graph?.nodes.slice(1) ?? [], [graph])
  const totals = useMemo(() => (reply && graph ? guidedTotals(reply, graph.nodes.length - 1) : {}), [reply, graph])
  const trail = useMemo(() => {
    if (!reply) return []
    const path = reply.path?.length ? reply.path : [reply.node]
    return path[path.length - 1]?.id === reply.node.id ? [...path.slice(0, -1), reply.node] : [...path, reply.node]
  }, [reply])
  const isDoc = reply?.mode === 'document'
  const band = reply ? guidedBandKey(reply.next_band) : null
  const reason = reply?.reason ?? null
  const top = reply?.node ?? null
  // 22-Dec: Drill across - only in 3D, on a chain (not a document page, not a chain that stops here)
  const anchor = three && reply && !isDoc && !reason && acrossAt?.key === key ? acrossAt.node : null
  const anchorKey = anchor ? acrossCacheKey(anchor) : ''
  const acrossReply = anchor ? (acrossShown?.id === anchorKey ? acrossShown.reply : keptAcross(anchor) ?? null) : null
  const acrossError = anchor && acrossFailure?.id === anchorKey ? acrossFailure.text : ''
  const acrossBusy = Boolean(anchor) && !acrossReply && !acrossError
  useEffect(() => {
    if (!anchor || keptAcross(anchor)) return
    let gone = false
    const id = acrossCacheKey(anchor)
    const slow = window.setTimeout(() => { if (!gone) setAcrossFailure({ id, text: SLOW_READ }) }, READ_LIMIT)
    api.graphConnections(anchor.type, acrossKey(anchor), ACROSS_MOST)
      .then((answer) => {
        window.clearTimeout(slow)
        keepAcross(anchor, answer)
        if (gone) return
        setAcrossFailure((now) => (now?.id === id ? null : now))
        setAcrossShown({ id, reply: answer })
      })
      .catch((err) => {
        window.clearTimeout(slow)
        if (!gone && !(err instanceof AuthError)) setAcrossFailure({ id, text: problemText(err, 'The connections of this card could not be read - please try again.') })
      })
    return () => {
      gone = true
      window.clearTimeout(slow)
    }
  }, [anchor, acrossTries])
  /** Every card there is of each band (a band of many products: its categories, or the products of the open one). */
  const allAcross = useCallback((category: string) => {
    if (!anchor || !acrossReply) return null
    return byCategory(acrossView(acrossReply, anchor.id), acrossReply, anchor.id, category, category ? keptAcross(anchor, category) : undefined)
  }, [anchor, acrossReply])
  const acrossCategory = acrossAt?.category ?? ''
  const acrossAll = useMemo(() => allAcross(acrossCategory), [allAcross, acrossCategory])
  const acrossInfo = useMemo(() => (acrossAll && acrossAt ? shownAcross(acrossAll, acrossAt.more, acrossAt.found, acrossAt.out) : null), [acrossAll, acrossAt])
  const acrossCards = useMemo(() => acrossInfo?.nodes ?? [], [acrossInfo])
  // 23-Dec (owner: the card said 524 products, the heading 591): the chain's card counts the RFQ lines within the steps
  // before it, its connections are all of its records - while they are shown the card is the one they came with
  const acrossNode = useMemo(() => (anchor && acrossReply
    ? { ...anchor, quantity: undefined, quantity_text: undefined, invoices: undefined, invoices_text: undefined,
      lifecycle_facts: undefined, facts: undefined, ...acrossReply.node, id: anchor.id, view: anchor.view, type_name: anchor.view ? anchor.type_name : acrossReply.node.type_name }
    : null), [anchor, acrossReply])
  const acrossTurn = useRef(0)
  const opening = acrossPage && acrossPage.id === anchorKey && !acrossPage.error ? acrossPage.category : ''
  /** 23-Dec: ACROSS_STEP more cards of one band ("+5 more" in 3D, "Show 5 more" in the panel), up to ACROSS_MOST. */
  const showMoreAcross = (group: string) => {
    if (!acrossInfo?.groups.some((one) => one.key === group && one.more > 0)) return
    setAcrossAt((now) => now && { ...now, more: { ...now.more, [group]: (now.more[group] ?? 0) + ACROSS_STEP } })
  }
  /** 23-Dec: opens one category of the anchor's many products in place of the category cards (never the category's own
   *  chain); its products are read once. found: a product the search found, shown in it. */
  const openCategory = (category: string, found?: { base: string; card: AcrossCard }) => {
    const at = acrossAt
    if (!anchor || !at || !category || (opening === category && !found)) return
    const productBand = allAcross('')?.groups.find((one) => one.within)?.within?.band ?? 'product'
    const mine = ++acrossTurn.current
    const show = () => {
      const view = allAcross(category)
      if (!view) return
      setAcrossPage(null)
      setAcrossAt((now) => {
        if (!now || now.key !== at.key || now.node.id !== at.node.id) return now
        const next = { ...now, category }
        return found ? withFound(next, view, categoryKey(found.base, category), found.card, selectedId) : next
      })
    }
    if (keptAcross(anchor, category)) {
      show()
      return
    }
    setAcrossPage({ id: anchorKey, category, error: '' })
    const slow = window.setTimeout(() => {
      if (mine !== acrossTurn.current) return
      acrossTurn.current++ // (its late answer is only kept: a click on the category then opens it at once)
      setAcrossPage({ id: anchorKey, category, error: SLOW_READ })
    }, READ_LIMIT)
    api.graphConnections(anchor.type, acrossKey(anchor), ACROSS_MOST, { band: productBand, category })
      .then((answer) => {
        window.clearTimeout(slow)
        keepAcross(anchor, answer, category)
        if (mine === acrossTurn.current) show() // (else closed, or another category asked for since)
      })
      .catch((err) => {
        window.clearTimeout(slow)
        if (mine === acrossTurn.current && !(err instanceof AuthError)) {
          setAcrossPage({ id: anchorKey, category, error: problemText(err, 'The products of this category could not be read - please try again.') })
        }
      })
  }
  /** 23-Dec: back from an open category to the category cards. */
  const closeCategory = () => {
    acrossTurn.current++
    setAcrossPage(null)
    setAcrossAt((now) => now && { ...now, category: '' })
    if (pickedAcross && selected?.type === 'product') setPicked(null)
  }
  /** 23-Dec: the anchor's connections whose name or code holds q, of every band - also those not shown yet. */
  const findAcross = useCallback((q: string) => {
    const all = allAcross('')
    if (!anchor || !all) return Promise.resolve([])
    return api.graphConnections(anchor.type, acrossKey(anchor), ACROSS_MOST, { q })
      .then((answer) => withFoundCategories(acrossView(answer, anchor.id).groups, all, anchor.id, q))
  }, [anchor, allAcross])
  // the 3D drawing with the cards across added beside the anchor (one the chain draws too: a copy, ACROSS_COPY)
  const drawn3d = useMemo(() => {
    if (!graph || !anchor || !acrossInfo || !graph.nodes.some((one) => one.id === anchor.id)) return { data: graph, across: null }
    const before = new Set(graph.nodes.map((one) => one.id))
    const drawnId = (id: string) => (id !== anchor.id && before.has(id) ? `${id}${ACROSS_COPY}` : id)
    const added = acrossInfo.nodes.map((one) => ({ ...one, id: drawnId(one.id) }))
    const links = acrossInfo.edges.map((edge) => ({ ...edge, source: drawnId(edge.source), target: drawnId(edge.target) }))
    // 22-Dec: the bands too - the 3D view draws each one as its own column with a heading ("Customers · 5 of 14")
    const groups = acrossInfo.groups.map((group) => ({ key: group.key, title: group.title, total: group.total, more: group.more,
      left: group.left, look: group.looks.length === 1 ? group.looks[0] : 'item', back: Boolean(group.within?.open), ids: group.cards.map((card) => drawnId(card.node.id)) }))
    return { data: { nodes: [...graph.nodes.map((one) => (acrossNode && one.id === anchor.id ? acrossNode : one)), ...added], edges: [...graph.edges, ...links] },
      across: { anchor: anchor.id, ids: added.map((one) => one.id), groups } }
  }, [graph, anchor, acrossInfo, acrossNode])
  const inBand = (id: string) => cards.some((one) => one.id === id) || listCards.some((one) => one.id === id)
  const pickedCard = picked?.key === key
    ? cards.find((card) => card.id === picked.id) ?? listCards.find((card) => card.id === picked.id)
      ?? acrossCards.find((card) => card.id === picked.id) ?? null : null
  const selectedId = pickedCard?.id ?? top?.id ?? null
  const chosen = pickedCard ?? top
  const selected = acrossNode && chosen?.id === acrossNode.id ? acrossNode : chosen
  const pickedAcross = Boolean(pickedCard && pickedCard.id !== top?.id && !inBand(pickedCard.id))
  const acrossCard = pickedAcross ? acrossInfo?.groups.flatMap((group) => group.cards).find((card) => card.node.id === selectedId) ?? null : null
  // in the 3D drawing: the copy of a card that is across and in the (hidden) chain
  const selected3d = selectedId && drawn3d.across?.ids.includes(`${selectedId}${ACROSS_COPY}`) ? `${selectedId}${ACROSS_COPY}` : selectedId
  // a new card selected: the panel scrolls back to its details (the graph itself never moves)
  const aside = useRef<HTMLElement>(null)
  useEffect(() => {
    if (aside.current && aside.current.scrollTop > 0) aside.current.scrollTop = 0
  }, [selectedId])
  const stage = reply ? stageOf(reply) : { index: 0, count: 0, title: '' }

  const go = (next: string[], origin?: { shown?: GraphShown }) => {
    setFailure(null)
    onSteps(next, origin)
  }
  // 24-Dec: the steps changed some other way (the browser's Back, the path, Browse) while a card's chain is read: given up
  useEffect(() => () => {
    startTurn.current++
    setStarting(null)
  }, [key])
  const startingNow = anchor && starting?.key === key ? starting : null
  const back = (index: number) => {
    if (index < 0 || index >= steps.length - 1) return
    go(steps.slice(0, index + 1))
  }
  const quiet = (id: string) => id === recent.current.id && Date.now() - recent.current.at < QUIET
  // a click while the details panel is hidden: the panel opens a moment later (a double-click goes inside instead,
  // so the graph does not change its width between its two clicks)
  const openPanel = useRef(0)
  useEffect(() => () => window.clearTimeout(openPanel.current), [])
  const cancelOpen = () => window.clearTimeout(openPanel.current)

  /** 18-Dec (Vishnu: "double click only it should go inside, one click it should show that details"): a card under
   *  the top one is added to the steps (a document page's link: a new chain from it); a service visit / ticket /
   *  warranty claim is the end of the chain: its details only. The card stays selected while the step is read. */
  const goOn = (id: string) => {
    const card = cards.find((one) => one.id === id) ?? listCards.find((one) => one.id === id)
    if (card) offerAsk(cardAsk(card)) // 24-Dec: also when a double-click / Enter goes straight inside
    const other = card ? null : acrossCards.find((one) => one.id === id)
    if (reply && !loading && other) {
      startFrom(other)
      return
    }
    if (!reply || loading || !card) return
    cancelOpen()
    if (isEndCard(card) || (isDoc && card.type === 'document')) {
      setPicked({ key, id })
      return
    }
    const next = isDoc ? [guidedStepId(id)] : [...steps, guidedStepId(id)]
    recent.current = { id, at: Date.now() }
    setPicked({ key: next.join('\n'), id })
    go(next)
  }
  /** 22-Dec: a double-click on a card across (Enter, Start a new chain here): a new chain from it (a new history
   *  entry: Back returns); a card a chain cannot start from (a document page): its details only. */
  const startFrom = (card: GraphNode) => {
    cancelOpen()
    if (!canStartChain(card)) {
      setPicked({ key, id: card.id })
      return
    }
    recent.current = { id: card.id, at: Date.now() }
    const next = [guidedStepId(card.id)]
    const open = () => {
      // 24-Dec: the connections it is opened out of go along (graphHistory.ts): Back returns to them, not out of the graph
      const now = acrossNow.current
      const shown = anchor && now?.key === key ? { node: now.node, more: now.more, found: now.found, out: now.out, category: now.category } : undefined
      setStarting(null)
      setPicked(null)
      setAcrossAt(null)
      go(next, shown ? { shown } : undefined)
    }
    // 24-Dec: from the connections (the chain behind them is hidden): they stay as they are, the card selected, until
    // its chain is read - then straight to it, the old chain is never drawn in between. Not read: the connections
    // stay, with the error and Try again. The address changes only with the new chain (Back: one entry, as before).
    if (!anchor || guidedReplies.has(next.join('\n'))) {
      startTurn.current++
      open()
      return
    }
    if (starting?.key === key && !starting.error) return // one read at a time: more double-clicks wait
    const mine = ++startTurn.current
    if (acrossCards.some((one) => one.id === card.id)) setPicked({ key, id: card.id })
    setStarting({ key, card, error: '' })
    const slow = window.setTimeout(() => {
      if (mine !== startTurn.current) return
      startTurn.current++ // (its late answer is only kept: Try again then opens the chain at once)
      setStarting({ key, card, error: SLOW_READ })
    }, READ_LIMIT)
    readSteps(next)
      .then((answer) => {
        window.clearTimeout(slow)
        guidedReplies.set(next.join('\n'), answer)
        if (mine === startTurn.current) open() // (else: Back to chain, another page or 2D since)
      })
      .catch((err) => {
        window.clearTimeout(slow)
        if (mine === startTurn.current && !(err instanceof AuthError)) {
          setStarting({ key, card, error: problemText(err, 'This step could not be read - please try again.') })
        }
      })
  }
  /** 24-Dec: the new chain being read is given up (Back to chain, another step, 2D): its late reply opens nothing. */
  const stopStarting = () => {
    startTurn.current++
    setStarting(null)
  }
  /** 22-Dec: Drill across a card of the drawing (the top card or one of its band): its across beside it in 3D and
   *  listed in the panel (the hidden panel opens). */
  const openAcross = (card: GraphNode) => {
    if (!canDrillAcross(card)) return
    stopStarting()
    keepShown(null)
    setAcrossFailure(null)
    acrossTurn.current++
    setAcrossPage(null)
    setAcrossAt({ key, node: card, ...NO_PICKS }) // (each band from its first 5 again)
    if (panelHidden) {
      cancelOpen()
      setPanelHidden(false)
    }
  }
  const closeAcross = () => {
    stopStarting()
    keepShown(null) // (closed by the user: Back to this page does not open them again)
    acrossTurn.current++
    setAcrossPage(null)
    setAcrossAt(null)
    if (pickedAcross) setPicked(null)
  }
  /** 23-Dec: a search result picked: its card joins its band (when not shown yet; a full band gives up its smallest
   *  card) and its details are shown. A category: opened; a product of a band by category: its category opens. */
  const pickFound = (group: string, card: AcrossCard) => {
    const id = card.node.id
    offerAsk(cardAsk(card.node))
    if (isCategoryCard(id)) {
      openCategory(card.node.key)
      return
    }
    const within = acrossAll?.groups.find((one) => one.within?.base === group)?.within
    if (within && !acrossCards.some((one) => one.id === id)) openCategory(card.own.category ?? '', { base: group, card })
    else if (acrossAll) setAcrossAt((now) => now && withFound(now, acrossAll, group, card, selectedId))
    setPicked(id === top?.id ? null : { key, id })
  }
  /** One click (a node, a list card, Space): select it and show its details - the path stays. */
  const clickCard = (id: string) => {
    if (!reply || quiet(id)) return
    // 24-Dec: a question about it for the page assistant's text box (pageHelpClick.tsx; nothing while it is closed)
    const about = id === top?.id ? top : [...cards, ...listCards, ...acrossCards].find((one) => one.id === id)
    if (about) offerAsk(cardAsk(about))
    if (isCategoryCard(id)) {
      openCategory(acrossCards.find((one) => one.id === id)?.key ?? '')
      return
    }
    if (id === reply.node.id) setPicked(null)
    else if (inBand(id) || acrossCards.some((one) => one.id === id)) setPicked({ key, id })
    else return
    if (panelHidden) {
      cancelOpen()
      openPanel.current = window.setTimeout(() => setPanelHidden(false), OPEN_WAIT)
    }
  }
  /** A double-click (Enter, Go inside - never ignored as the rest of a double-click): on the top card back one step,
   *  on a card under it inside. */
  const openCard = (id: string, keyboard = false) => {
    if (!reply || (!keyboard && quiet(id))) return
    if (isCategoryCard(id)) { // Enter / a double-click on a category card: opens it as one click does
      clickCard(id)
      return
    }
    if (id === reply.node.id) {
      cancelOpen()
      if (steps.length > 1) {
        recent.current = { id, at: Date.now() }
        back(steps.length - 2)
      }
    } else goOn(id)
  }

  /** Full screen: the chain on the whole page, and the browser's own full screen when it allows it. */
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
    stopStarting()
    keepShown(null)
    setLost('')
    setAcrossAt(null) // 22-Dec: Drill across is a 3D view only
    setThree(!three)
    view.keep(!three)
  }
  const lost3d = () => {
    stopStarting()
    keepShown(null)
    setThree(false)
    setNoWebGL(true) // 28-Dec: the 3D choice stays kept (the browser failed, the user did not pick 2D)
  }

  // 22-Dec: the Drill across button (3D only, on a chain): across the selected card of the drawing (the top card
  // when none); pressed while that card's across - or a card across it - is shown: Close across
  const acrossShowing = Boolean(anchor) && (selected?.id === anchor?.id || pickedAcross)
  const acrossFor = selected && !pickedAcross ? selected : top
  const acrossButton = three && reply && !isDoc && !reason && acrossFor ? (
    acrossShowing ? (
      <Button type="button" variant="default" size="sm" onClick={closeAcross} aria-pressed="true"
        title="Back to chain: hide the connections, the chain's cards come back">
        <X aria-hidden="true" />Back to chain
      </Button>
    ) : (
      <Button type="button" variant="outline" size="sm" onClick={() => openAcross(acrossFor)} aria-pressed="false"
        disabled={loading || !canDrillAcross(acrossFor)}
        title={canDrillAcross(acrossFor) ? `Show connections of ${acrossFor.label}: everything linked to it, around it`
          : `No connections can be shown for ${acrossFor.label}`}>
        <ArrowLeftRight aria-hidden="true" />Show connections
      </Button>
    )
  ) : null
  // 24-Dec (owner: "the user must click and move the mouse to the top, a little hard"): the same button near the card -
  // beside it in the 3D picture ('card': Graph3D `beside`, only while it can be pressed) and at the top of its details
  // ('panel'). The same condition, words and handlers as the button above; its name also says whose connections. The
  // 2nd click of a double-click does nothing (the button changes under the mouse).
  const once = (run: () => void) => (event: { detail: number }) => { if (event.detail < 2) run() }
  const nearButton = (place: 'card' | 'panel') => {
    if (!acrossButton || !acrossFor) return null
    if (acrossShowing) {
      return (
        <Button type="button" variant="default" size="xs" onClick={once(closeAcross)} aria-pressed="true" data-near={place}
          aria-label={`Back to chain: hide the connections of ${anchor?.label ?? acrossFor.label}`}
          title="Back to chain: hide the connections, the chain's cards come back">
          <X aria-hidden="true" />Back to chain
        </Button>
      )
    }
    const can = canDrillAcross(acrossFor)
    if (place === 'card' && (loading || !can)) return null
    return (
      <Button type="button" variant="outline" size="xs" onClick={once(() => openAcross(acrossFor))} aria-pressed="false" data-near={place}
        disabled={loading || !can} aria-label={`Show connections of ${acrossFor.label}`}
        title={can ? `Show connections of ${acrossFor.label}: everything linked to it, around it`
          : `No connections can be shown for ${acrossFor.label}`}>
        <ArrowLeftRight aria-hidden="true" />Show connections
      </Button>
    )
  }
  const besideButton = nearButton('card')
  // (beside the card the button is about: the one whose connections are shown, else the selected one)
  const beside = besideButton ? { id: acrossShowing && anchor ? anchor.id : acrossFor?.id ?? '', content: besideButton } : null

  // 23-Dec (Vishnu: "where is that back button"): Back is always there, in full screen too - the connections close
  // first, then one step at a time; from the first card it goes to the Browse start page
  // 24-Dec (owner: "main back came totally out"): a chain opened out of a card's connections goes back to them
  const cameFrom = steps.length === 1 && onReturn ? from : null
  const goBack = () => {
    if (anchor) closeAcross()
    else if (steps.length > 1) back(steps.length - 2)
    else if (cameFrom?.shown) onReturn?.(cameFrom)
    else {
      if (full) exitFull()
      onBrowse()
    }
  }
  /** 28-Dec (owner: "I click that product two times to go back, it is not going"): a double-click on the card in the
   *  middle of the 3D drawing goes straight back to the connections its chain was opened from ("it should stay on
   *  connections only"): its own connections never close to the chain in between; opened from none: nothing changes.
   *  Always one place back, to where that card was opened: the top card's connections inside a chain go to the step
   *  before it, the connections of a card under the top one to the chain they were shown from. */
  const under = anchor !== null && anchor.id !== top?.id
  const goesBack = under || steps.length > 1 || Boolean(cameFrom?.shown)
  const openDrawn = (id: string) => {
    const middle = anchor ? id === anchor.id : steps.length === 1 && id === reply?.node.id
    if (!middle) {
      openCard(id)
      return
    }
    if (quiet(id) || !goesBack) return
    cancelOpen()
    recent.current = { id, at: Date.now() }
    if (under) closeAcross()
    else if (steps.length > 1) back(steps.length - 2)
    else if (cameFrom) onReturn?.(cameFrom)
  }
  /** 24-Dec: the way back from a page that shows no chain (the chain stops, a step not read, a drawing that failed):
   *  one step back; from the first card to the page it was opened from (its connections shown again); none: Browse. */
  const previous = () => {
    if (steps.length > 1) back(steps.length - 2)
    else if (cameFrom) onReturn?.(cameFrom)
    else {
      if (full) exitFull()
      onBrowse()
    }
  }
  const previousWords = steps.length > 1 ? '↩ Back one step'
    : cameFrom?.shown ? `↩ Back to the connections of ${cameFrom.shown.node.label}`
      : cameFrom ? `↩ Back to ${cameFrom.label || 'the previous page'}` : '↩ Back to Browse'
  const previousButton = <Button type="button" variant="outline" size="sm" data-back="" onClick={previous}>{previousWords}</Button>
  const drawAgain = () => {
    setLost('')
    setRedraw((n) => n + 1)
  }

  const nextStage = (reply?.stages?.[stage.index + 1]?.title ?? '') || (band ? bandName(band) : '')
  const title = top ? `${top.label}${stage.title ? ` · ${stage.title}` : ''}` : ''
  const ends = cards.length > 0 && cards.every(isEndCard)
  const hint = !reply ? ''
    : isDoc ? 'A document page: click a category or product on it for its details, double-click it to start its chain'
      : reason ? 'The chain stops here: go back a step, or pick another card before it'
        : ends ? 'The last stage: click a card for its details'
          : band && cards.length ? `${CLICK_HINT} - the row under ${top?.label} is the next stage (${nextStage}): only what belongs to every step above`
            : 'The end of this chain'

  // 23-Dec: as the headings: how many are shown of how many there are
  const acrossOf = acrossInfo?.groups.reduce((sum, group) => sum + group.total, 0) ?? 0
  const acrossWords = `${acrossCards.length.toLocaleString('en-IN')}${acrossOf > acrossCards.length ? ` of ${acrossOf.toLocaleString('en-IN')}` : ''} cards`

  // 18-Dec: the page assistant reads the path, the selected card and the next band
  usePageHelpContext('graph', graphHelpContext(reply, trail, selected, band, band ? totals[band] ?? cards.length : 0,
    acrossNode, acrossReply ? connectionFacts(acrossReply) : []))
  // 19-Dec: in full screen (also the page-wide layer when the browser refuses its own) the assistant is drawn inside it
  usePageHelpHost(layout, full)

  return (
    <>
      {reply && !isDoc && <Stepper reply={reply} steps={steps.length} trail={trail} onBack={back} />}

      {failed && (
        <div className={cn('ui-scope', ERROR_BOX)} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
          <span className="flex-1">{failed}</span>
          <span className="flex flex-none flex-wrap gap-2">
            <Button type="button" variant="outline" size="xs" onClick={() => { setFailure(null); setTries((n) => n + 1) }}>Try again</Button>
            <Button type="button" variant="outline" size="xs" data-back="" onClick={previous}>{previousWords}</Button>
          </span>
        </div>
      )}

      {loading && !reply ? (
        <Loading>Reading the next stage…</Loading>
      ) : reply && graph && top ? (
        <div ref={layout}
          className={cn('graph-layout ui-scope grid items-start gap-3.5',
            panelHidden ? 'no-panel grid-cols-[minmax(0,1fr)]' : 'grid-cols-[minmax(0,1fr)_340px] max-[1100px]:grid-cols-[minmax(0,1fr)]',
            full && 'full fixed inset-0 z-[1000] m-0 overflow-auto bg-background px-4 py-3.5')}
          role={full ? 'dialog' : undefined} aria-label={full ? 'Knowledge graph, full screen' : undefined}>
          <div className="min-w-0">
            <nav className="graph-path mb-2.5 flex flex-wrap items-center gap-x-2.5 gap-y-1.5" aria-label="Path">
              <Button type="button" variant="outline" size="sm" onClick={goBack}
                title={anchor ? 'Back to the chain' : steps.length > 1 ? 'Back one step (or double-click the top card)'
                  : cameFrom?.shown ? `Back to the connections of ${cameFrom.shown.node.label}` : 'Back to Browse'}>↩ Back</Button>
              <ol className="m-0 flex min-w-0 list-none flex-wrap items-center gap-1 p-0 text-[13px]">
                <li className="flex items-center">
                  <button type="button" onClick={onBrowse} className={PATH_LINK}>Browse</button>
                </li>
                {trail.map((node, i) => (
                  <li key={`${i}-${node.id}`} className="flex min-w-0 items-center gap-1">
                    <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-faint" />
                    {i < trail.length - 1
                      ? <button type="button" onClick={() => back(i)} className={PATH_LINK}>{node.label}</button>
                      : (
                        <b aria-current="step" className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2 py-0.5 font-semibold text-heading [overflow-wrap:anywhere]">
                          <LookDot look={lookOf(node)} />
                          {node.label}
                        </b>
                      )}
                  </li>
                ))}
              </ol>
              <span className="ml-auto flex flex-wrap gap-2">
                {acrossButton}
                {!reason && (
                  <Button type="button" variant="outline" size="sm" onClick={toggleView} aria-pressed={three}
                    title={three ? 'Back to the flat tree' : 'The same stage in 3D, in the lifecycle\'s layers: drag to turn it'}>
                    {three ? '2D view' : '3D view'}
                  </Button>
                )}
                <Button type="button" variant={full ? 'default' : 'outline'} size="sm" onClick={full ? exitFull : enterFull}>
                  {full ? 'Exit full screen' : '⛶ Full screen'}
                </Button>
                <Button type="button" variant="outline" size="sm" onClick={togglePanel} aria-expanded={!panelHidden}>
                  {panelHidden ? '« Show details' : 'Hide details »'}
                </Button>
              </span>
              {/* 22-Dec (owner): while the connections are shown the chain's row is hidden - its hint goes too */}
              {!drawn3d.across && (
                <span className="flex basis-full items-center gap-1.5 text-xs text-muted-foreground">
                  <MousePointerClick aria-hidden="true" className="size-3.5 flex-none" />
                  {loading ? 'Reading the next stage…' : hint}{(steps.length > 1 || (three && cameFrom?.shown)) && !reason && !loading ? ' · Double-click the top card to go back' : ''}
                </span>
              )}
              {anchor && (
                <span className="flex basis-full items-center gap-1.5 text-xs text-primary" data-across-hint="">
                  <ArrowLeftRight aria-hidden="true" className="size-3.5 flex-none" />
                  {acrossBusy ? `Reading the connections of ${anchor.label}…`
                    : acrossError ? `The connections of ${anchor.label} could not be read`
                      : acrossCards.length ? `Connections of ${anchor.label}: ${acrossWords} - click one for its details, double-click it to start a new chain there${acrossInfo?.groups.some((group) => group.within && !group.within.open) ? '; a category card opens its products' : ''}${opening ? ` · Opening ${opening}…` : ''}`
                        : `No connections for ${anchor.label}`}{goesBack ? ' · Double-click the card in the middle to go back' : ''}
                </span>
              )}
              {startingNow && !startingNow.error && (
                <span className="flex basis-full items-center gap-1.5 text-xs text-muted-foreground" role="status" data-across-start="">
                  <MousePointerClick aria-hidden="true" className="size-3.5 flex-none" />
                  Opening the chain of {startingNow.card.label}…
                </span>
              )}
              {startingNow?.error && (
                <div className={cn(ERROR_BOX, 'basis-full')} role="alert" data-across-start="">
                  <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
                  <span className="flex-1">{startingNow.error}</span>
                  <Button type="button" variant="outline" size="xs" className="flex-none" onClick={() => startFrom(startingNow.card)}>Try again</Button>
                </div>
              )}
              {noWebGL && (
                <span className="flex basis-full items-center gap-1.5 text-xs text-muted-foreground" role="status">
                  <Info aria-hidden="true" className="size-3.5 flex-none text-info" />{view.missing}
                  <Button type="button" variant="outline" size="xs" className="flex-none" onClick={toggleView}>Try again</Button>
                </span>
              )}
            </nav>
            {/* 24-Dec: a chain being read from a card of the connections can take some seconds and the line above may be
                scrolled away (the connections make the drawing tall): the same words stay in sight over the drawing */}
            {startingNow && !startingNow.error && (
              <div className="pointer-events-none sticky top-2 z-[2] flex h-0 justify-center" aria-hidden="true" data-across-opening="">
                <span className="mt-2 inline-flex h-7 items-center gap-1.5 rounded-full border border-border bg-card px-3 text-xs font-medium text-foreground shadow-md">
                  <Spinner className="size-3" />Please wait - opening {startingNow.card.label}
                </span>
              </div>
            )}
            {reason ? (
              // no next band: why, in the graph's place - never an empty drawing
              <Card role="region" aria-label="Why the chain stops here"
                className="items-start gap-0 border-dashed px-5 py-6 shadow-none max-[760px]:px-3.5">
                <div className="flex items-start gap-3">
                  <Info aria-hidden="true" className="mt-0.5 size-5 flex-none text-info" />
                  <div className="min-w-0">
                    <h3 className="m-0 text-[15px] font-semibold text-heading">{reason.title}</h3>
                    <p className="m-0 mt-1 max-w-[680px] text-[13px] leading-relaxed text-muted-foreground">{reason.text}</p>
                    <p className="m-0 mt-2 text-xs text-muted-foreground">
                      After <span className="font-medium text-foreground">{top.label}</span>{stage.title ? ` (${stage.title})` : ''} there is nothing to show.
                    </p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      {previousButton}
                      {(steps.length > 1 || cameFrom) && <Button type="button" variant="outline" size="sm" onClick={onBrowse}>Browse</Button>}
                    </div>
                  </div>
                </div>
              </Card>
            ) : three && lost === key ? (
              <DrawingFallback lost back={previousButton} onRetry={drawAgain} />
            ) : (
              <DrawingGuard resetKey={`${key}|${three}`} back={previousButton} onRetry={drawAgain}>
              <Suspense fallback={<Loading>{three ? 'Loading the 3D view…' : 'Drawing the graph…'}</Loading>}>
                {three ? (
                  <Graph3D key={redraw} data={drawn3d.data ?? graph} center={top.id} selected={selected3d} title={title} subtitle=""
                    onSelect={(id) => clickCard(acrossCardId(id))} onOpen={(id) => openDrawn(acrossCardId(id))} onNoWebGL={lost3d}
                    onLost={() => setLost(key)}
                    guided={!isDoc} across={drawn3d.across} onMore={showMoreAcross} onBack={closeCategory}
                    panelRoom={panelHidden && window.innerWidth > PANEL_BESIDE ? PANEL_ROOM : 0} beside={beside}
                    height={full ? Math.max(360, screenHeight - FULL_ROOM) : undefined} />
                ) : (
                  <GraphChart key={redraw} data={graph} center={top.id} selected={selectedId} title={title} subtitle=""
                    onSelect={clickCard} onOpen={openCard} totals={totals}
                    height={full ? Math.max(360, screenHeight - FULL_ROOM) : undefined} />
                )}
              </Suspense>
              </DrawingGuard>
            )}
          </div>
          {!panelHidden && selected && (
            <aside ref={aside} aria-label="Node details"
              className={cn('min-w-0 overflow-y-auto rounded-xl border border-border bg-card p-4 text-card-foreground shadow-[0_10px_26px_-24px_rgba(17,16,16,.35)] dark:shadow-none',
                full ? 'max-h-[calc(100vh-28px)]' : 'max-h-[700px] max-[1100px]:max-h-none')}>
              <GuidedPanel node={selected} top={selected.id === top.id} reply={reply}
                list={{ cards: isDoc ? cards : listCards, total: isDoc ? cards.length : listTotal, find: findText,
                  onFind: (text) => setFind({ key, text }), onMore: showMore, busy: listBusy, error: listError }}
                selectedId={selectedId} onPick={clickCard} onOpen={openCard} onTop={() => setPicked(null)} across={acrossCard}
                connections={acrossNode && selected.id === acrossNode.id ? acrossReply : null} action={nearButton('panel')}
                extra={anchor ? (
                  <GraphAcross key={anchorKey} anchor={anchor} groups={acrossInfo?.groups ?? null} busy={acrossBusy} error={acrossError}
                    onMore={showMoreAcross} opening={opening} onAllCategories={closeCategory}
                    openError={acrossPage?.id === anchorKey ? acrossPage.error : ''}
                    onFind={findAcross} onFound={pickFound} onOpenFound={startFrom}
                    selectedId={selectedId} onPick={clickCard} onOpen={openCard} onClose={closeAcross}
                    onRetry={() => { setAcrossFailure(null); setAcrossTries((n) => n + 1) }} />
                ) : null} />
            </aside>
          )}
        </div>
      ) : null}
    </>
  )
}
