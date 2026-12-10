// Knowledge graph (every user): search a customer, product, category, sales person or state - or browse for one -
// and see who buys what, from whom and where - drawn from the SS Manufacturing data live and read-only (0 AI tokens).
// 09-Dec (the manager's redesign):
//  - Browse (people do not remember names): with no node open, the start page shows one big card per list (GET
//    /api/graph/types: customers, products, categories, sales people, states, sale types - how many and their net
//    sales); a click opens that list as a grid of cards, the biggest first (GET /api/graph/browse), with a filter
//    box (it waits a moment after the last key) and "Show more" (24 at a time), for the FY chosen. A click on a card
//    draws its tree - the same as picking a search hit. "Browse" (next to Reset, and first in the path) brings the
//    start page back; the path then starts "Browse › Customers › ...". The search box stays at the top as it was.
//  - The 2D graph is a tree from top to bottom (charts/GraphChart.tsx): the node open now is a big card at the TOP,
//    under it one band of cards per kind of link (at most 12 each, "+N more" shows the rest; "See all" opens the
//    Browse list of that band within the top node: a category's or a customer's products, a product's / sales
//    person's / state's / sale type's customers - the panel's link groups offer "See all" too).
//  - A click on a card (the top one too) shows its details in the side panel (under the graph on a phone). A
//    double-click (or Open) goes into a card: it becomes the top card with only its own links, and the path above
//    the graph (Browse › Rekha › Northern Tech › ...) grows. A double-click on the top card goes back one step, as
//    do ↩ Back and a click on a name in the path. A line above the graph says so.
//  - One colour per node type everywhere (graphData.TYPE_COLOURS), the top card's too (never the brand blue).
// 10-Dec (Vishnu: "opening a card forgets the path - Customer A -> Rekha shows ALL of Rekha's customers, then
// customers -> products -> customers ... an endless loop"): THE PATH IS A FILTER (lineage drill-down). Every tree is
// GET /api/graph/path with the steps of the path (knowledge_graph.drill): a double-click (or Open) adds the card to
// the path and the next level shows only what matches ALL its steps - Customer A -> its products, categories, sales
// people, sale types; A -> Rekha -> only the products / categories / sale types Rekha sold to A, each card with that
// combination's net sales and invoices (the panel: with its quantity too). A type already in the path is never
// offered again, nor a type a step fixes (a customer's state, a product's category: graphData.FIXED_BY) - no loop.
//  - A product reached by a drill, or no type left: the top card says "End of this path" with the numbers of that
//    exact combination (net sales, quantity, invoices, last invoice date) and no bands; a combination with no sales
//    says "No sales for this combination" (never an empty graph or an error).
//  - The path above the graph (Browse › Customer A › Rekha › ...) stays: a name goes back to that step; ↩ Back and a
//    double-click on the top card go back one step. "Open on its own" (in the panel of a card) starts a new path
//    from that card alone - its own links, not filtered by the path; a card whose type the path cannot take (a
//    similar customer when a customer is in the path, a document page) opens on its own too.
//  - "See all" (a band, the panel) lists that type within the WHOLE path (browse with steps), and a card picked
//    there goes on with the path. The side panel of a card under the top one shows its numbers in this path (the
//    link) and its own totals (GET /api/graph/node, as before); "Explain this" still explains the node itself
//    (all its sales in the period), not only the path - said on the button. Similar customers, the FY (the same
//    path again for that year), the 3D view and documents (COVERED_BY of a category / product at the top) stay.
// Similar customers adds the customers who buy the same products. The FY filter draws the same node again for
// that year (and the Browse lists follow it). ⛶ Full screen shows only the graph (and its details) on the whole
// screen - Esc comes back; Hide details gives the graph the panel's room too (kept in this browser). ECharts loads
// lazily. "3D view" draws the same graph in 3D (charts/Graph3D.tsx: its code is fetched only then; kept in this
// browser; a browser without WebGL stays 2D).
// The look is Tailwind CSS + shadcn/ui (Button, Card, Input, Skeleton, Spinner), in the theme's colour names only
// (bg-card, text-foreground, primary = the blue brand, destructive = red for errors), so the page follows the light
// and the dark theme on its own. Each top-level block has the
// class "ui-scope" (the small reset of src/tailwind.css); the page returns no wrapper of its own, because
// .content > * gets a transform animation in app.css and full screen (position: fixed) must not sit inside it.
// 19-Nov: "Explain this" in the panel is the page's only AI call - only on a click: the server reads the node's
// facts itself and the AI writes 3-5 sentences from them (graphExplain); a node explained once is kept for the
// session (graphData.graphExplanations), so going back to it costs no tokens.
import { ArrowLeft, ArrowRight, ChevronRight, CircleAlert, Info, LayoutGrid, MousePointerClick, Search, Sparkles, X } from 'lucide-react'
import { type KeyboardEvent, type ReactNode, Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import { AuthError, api, problemText } from '../api'
import { Link } from '../router'
import { TYPE_ICONS } from '../charts/graphLook'
import { wantsMotion } from '../charts/chartOption'
import { motion } from 'motion/react'
import { CountText, ICON_POP, MotionCard, ShareBar } from './MotionCard'
import type {
  GraphBrowseItem, GraphBrowseReply, GraphEdge, GraphExplainReply, GraphGroup, GraphNode, GraphNodeReply, GraphNodeType,
  GraphPeriod, GraphSimilarReply, GraphTypesReply,
} from '../types'
import { Loading } from './common'
import {
  type BrowseOrigin, EMPTY_GRAPH, FIXED_BY, type GraphData, MAX_NODES, NEIGHBOURS, TYPE_COLOURS, TYPE_NAMES, bandName,
  canBrowseInPath, canExtendPath, forgetGraphPage, graphExplanations, graphReplies, groupTitle, loadGraphPage, mergeGraph,
  pathKey, saveGraphPage, splitId,
} from './graphData'

const GraphChart = lazy(() => import('../charts/GraphChart'))
const Graph3D = lazy(() => import('../charts/Graph3D'))

// the small type styles the page repeats
const LABEL = 'block h-4 text-[11px] leading-4 font-semibold tracking-[.06em] uppercase text-muted-foreground'
const HINT = 'flex min-h-4 items-center gap-1.5 text-[11.5px] leading-4 text-muted-foreground'
const CAPTION = 'text-[10.5px] font-semibold tracking-[.07em] uppercase text-muted-foreground'
const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3.5 py-2.5 text-[13px] leading-snug text-destructive'
// a name in the panel that selects that node: a button that reads like a link
const NODE_LINK = 'min-w-0 cursor-pointer rounded-sm text-left font-medium text-foreground [overflow-wrap:anywhere] '
  + 'hover:text-primary hover:underline underline-offset-2 outline-none focus-visible:ring-3 focus-visible:ring-ring/40'
// app.css styles every <select> outside a cascade layer: the properties it sets are marked important (!)
const SELECT = 'h-9 w-full cursor-pointer rounded-md! border! border-input! bg-card! px-2.5! py-0! text-[13px]! '
  + 'text-foreground! shadow-xs outline-none transition-[color,box-shadow] focus-visible:border-primary! '
  + 'focus-visible:ring-3 focus-visible:ring-primary/15'

export const FY_CHOICES: [string, string][] = [['', 'All data'], ['2526', 'FY 2025-26'], ['2627', 'FY 2026-27']]
const SEARCH_WAIT = 250 // ms after the last key before the search runs
const PANEL_LINKS = 10 // links listed per group in the side panel

function tooMany(left: number, label: string): string {
  return left > 0 ? `The graph shows at most ${MAX_NODES} nodes: ${left} more links of ${label} were left out. Reset or search to start again.` : ''
}

/** The coloured dot of a node type (the same colours as the graph). */
function Dot({ node, className }: { node: GraphNode; className?: string }) {
  return <span aria-hidden="true" className={cn('inline-block size-2.5 flex-none rounded-full', className)}
    style={{ background: TYPE_COLOURS[node.type] }} />
}

function TypeDot({ node }: { node: GraphNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted px-2.5 py-1 text-[10.5px] leading-none font-semibold tracking-[.07em] uppercase text-muted-foreground">
      <Dot node={node} className="size-2" />
      {node.type_name || TYPE_NAMES[node.type]}
    </span>
  )
}

/** One number of the selected node (Net sales, Quantity, ...). */
function Fact({ label, wide, big, children }: { label: string; wide?: boolean; big?: boolean; children: ReactNode }) {
  return (
    <div className={cn('min-w-0 rounded-lg border border-border bg-muted px-3 py-2', wide && 'col-span-2')}>
      <dt className={CAPTION}>{label}</dt>
      <dd className={cn('m-0 mt-0.5 font-semibold text-heading tabular-nums [overflow-wrap:anywhere]',
        big ? 'text-[15px]' : 'text-[13px]')}>{children}</dd>
    </div>
  )
}

/** A heading and a list of linked nodes in the panel (the links of one type, or the similar customers); action: a
 *  small button at the heading's end ("See all"). */
function LinkGroup({ title, action, children }: { title: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="mt-4">
      <div className="mb-1.5 flex items-center gap-2">
        <div className={cn(CAPTION, 'min-w-0 flex-1')}>{title}</div>
        {action}
      </div>
      {children}
    </section>
  )
}

const GROUP_LIST = 'overflow-hidden rounded-lg border border-border divide-y divide-border'
const GROUP_ROW = 'flex items-baseline justify-between gap-2.5 px-3 py-1.5 text-[12.5px] transition-colors hover:bg-muted max-[700px]:flex-wrap'
const GROUP_VALUE = 'whitespace-nowrap text-xs text-muted-foreground tabular-nums'

export const SEARCH_HINT = 'Type a name, or a word like customer, product, category, sales person or state'
export const MAX_HITS = 50 // "Show more" stops here (the server never gives more)
const MORE_STEP = 10 // hits one "Show more" adds
export const AT_MAX = `Showing ${MAX_HITS} - type more to narrow`

/** The search box with its suggestions (arrow keys + Enter, or a click). No AI call while typing: a type word
 * ("customers") lists the top ones by net sales, a small spelling mistake gives "Did you mean" hits, and only when
 * nothing is found does "Ask the Assistant instead" offer the chat - it fills the question box, it does not send it.
 * The note says how many there are in all ("Top 10 of 4,982 customers ..."); "Show more" at the bottom of the
 * list (a click, or the arrow keys + Enter) adds 10 more of the same search, up to 50. */
function GraphSearch({ onPick }: { onPick: (node: GraphNode) => void }) {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<GraphNode[]>([])
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0) // hits.length = the "Show more" row
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('') // the reply's own line: 'Top 10 of 4,982 customers by net sales ...'
  const [missing, setMissing] = useState('') // the text nothing was found for (it offers "Ask the Assistant instead")
  const [total, setTotal] = useState<number | null>(null) // how many in all (null: close spellings, no pages)
  const [moreBusy, setMoreBusy] = useState(false)
  const [searched, setSearched] = useState('') // the text the hits shown are for
  const turn = useRef(0) // a new text: a "Show more" still running is ignored

  useEffect(() => {
    const text = q.trim()
    turn.current += 1
    setMoreBusy(false)
    setMissing('')
    if (text.length < 2) {
      setHits([])
      setTotal(null)
      setError('')
      setNote('')
      return
    }
    let gone = false
    const timer = window.setTimeout(() => {
      setBusy(true)
      api.graphSearch(text)
        .then((reply) => {
          if (gone) return
          setSearched(text)
          setHits(reply.results)
          setTotal(reply.fuzzy || reply.total === undefined ? null : reply.total)
          setActive(0)
          setNote(reply.results.length ? reply.note ?? '' : '')
          setMissing(reply.results.length ? '' : text)
          setError(reply.results.length ? '' : `Nothing found for "${text}".`)
        })
        .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The search did not work - please try again.')) })
        .finally(() => { if (!gone) setBusy(false) })
    }, SEARCH_WAIT)
    return () => { gone = true; window.clearTimeout(timer) }
  }, [q])

  // more to show: only for the hits of the text in the box now (not old hits while a new search waits)
  const left = total !== null && searched === q.trim() && total > hits.length
  const canMore = left && hits.length < MAX_HITS
  const atMax = left && hits.length >= MAX_HITS

  const showMore = () => {
    if (!canMore || moreBusy) return
    const mine = turn.current
    const text = searched
    const from = hits.length
    setMoreBusy(true)
    api.graphSearch(text, '', { offset: from, limit: Math.min(MORE_STEP, MAX_HITS - from) })
      .then((reply) => {
        if (mine !== turn.current) return
        setHits((old) => {
          const seen = new Set(old.map((n) => n.id))
          return [...old, ...reply.results.filter((n) => !seen.has(n.id))]
        })
        // nothing came: there is nothing more to show
        setTotal(reply.results.length && reply.total !== undefined ? reply.total : from)
        setActive((i) => (i >= from ? from : i)) // from the "Show more" row: on the first new hit
        if (reply.note) setNote(reply.note)
        setError('')
      })
      .catch((err) => { if (mine === turn.current && !(err instanceof AuthError)) setError(problemText(err, 'More could not be read - please try again.')) })
      .finally(() => { if (mine === turn.current) setMoreBusy(false) })
  }

  const pick = (node: GraphNode) => {
    setOpen(false)
    setQ('')
    setHits([])
    onPick(node)
  }

  const rows = hits.length + (canMore ? 1 : 0) // the hits, and the "Show more" row
  const keys = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' && rows) {
      event.preventDefault()
      setOpen(true)
      setActive((i) => (i + 1) % rows)
    } else if (event.key === 'ArrowUp' && rows) {
      event.preventDefault()
      setActive((i) => (i - 1 + rows) % rows)
    } else if (event.key === 'Enter' && hits.length) {
      event.preventDefault()
      if (canMore && active === hits.length) showMore()
      else pick(hits[Math.min(active, hits.length - 1)])
    } else if (event.key === 'Escape') {
      setOpen(false)
    }
  }

  const showing = open && hits.length > 0
  const activeId = canMore && active === hits.length ? 'graph-hit-more' : `graph-hit-${Math.min(active, hits.length - 1)}`

  // the arrow keys keep the chosen row in sight (the list scrolls when it is long)
  useEffect(() => {
    if (showing) document.getElementById(activeId)?.scrollIntoView?.({ block: 'nearest' })
  }, [showing, activeId])
  return (
    <div className="flex min-w-0 flex-[1_1_340px] flex-col gap-1.5">
      <label className={LABEL} htmlFor="graph-q">Search</label>
      <div className="relative">
        <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input id="graph-q" type="text" role="combobox" autoComplete="off" value={q} maxLength={100}
          className="h-9 pl-9!"
          placeholder="A customer, product, category, sales person or state - e.g. Aurora"
          aria-autocomplete="list" aria-expanded={showing} aria-controls="graph-hits"
          aria-activedescendant={showing ? activeId : undefined}
          onChange={(event) => { setQ(event.target.value); setOpen(true) }}
          onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onKeyDown={keys} />
        {showing && (
          <div className="absolute inset-x-0 top-full z-30 mt-1.5 max-h-[360px] overflow-y-auto rounded-xl border border-border bg-popover p-1 text-popover-foreground shadow-[0_16px_36px_-12px_rgba(17,16,16,.22)] dark:shadow-[0_16px_36px_-12px_rgba(0,0,0,.6)]">
            {note && <div className={cn(CAPTION, 'px-2.5 pt-1.5 pb-1 normal-case tracking-normal text-[11px]')}>{note}</div>}
            <ul id="graph-hits" role="listbox" aria-label="Matching nodes">
              {hits.map((node, i) => (
                <li key={node.id} id={`graph-hit-${i}`} role="option" aria-selected={i === active}
                  className="flex cursor-pointer flex-wrap items-center gap-x-2.5 gap-y-0.5 rounded-lg px-2.5 py-2 transition-colors hover:bg-accent aria-selected:bg-accent"
                  onMouseDown={(event) => event.preventDefault()} onClick={() => pick(node)}>
                  <Dot node={node} />
                  {node.fuzzy && (
                    <span className="flex-none rounded-full border border-primary/20 bg-primary-soft px-1.5 py-px text-[10px] leading-4 font-semibold tracking-[.04em] text-primary uppercase">
                      Did you mean
                    </span>
                  )}
                  <span className="min-w-0 text-[13px] font-semibold text-foreground [overflow-wrap:anywhere]">{node.label}</span>
                  <span className="ml-auto text-[11.5px] text-muted-foreground [overflow-wrap:anywhere]">
                    {node.type_name}{node.sub ? ` · ${node.sub}` : ''}{node.amount_text ? ` · ${node.amount_text}` : ''}
                  </span>
                </li>
              ))}
              {canMore && (
                // a row of the list (not a button): the focus stays in the box, so the arrow keys reach it and
                // a click does not close the list (onMouseDown keeps the focus, as the hits do)
                <li id="graph-hit-more" role="option" aria-selected={active === hits.length} aria-busy={moreBusy || undefined}
                  className="flex cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2.5 py-2 text-[12.5px] font-semibold text-primary transition-colors hover:bg-accent aria-selected:bg-accent"
                  onMouseDown={(event) => event.preventDefault()} onClick={showMore}>
                  {moreBusy && <Spinner className="size-3" />}
                  {moreBusy ? 'Loading more…' : 'Show more'}
                </li>
              )}
            </ul>
            {atMax && <div className={cn(CAPTION, 'px-2.5 pt-1 pb-1.5 text-center normal-case tracking-normal text-[11px]')}>{AT_MAX}</div>}
          </div>
        )}
      </div>
      <div className="flex min-h-4 flex-wrap items-center gap-x-2.5 gap-y-1">
        <div className={HINT} role="status">
          {busy && <Spinner className="size-3" />}
          {busy ? 'Searching…' : error || (q.trim() ? '' : SEARCH_HINT)}
        </div>
        {missing && !busy && (
          // only when nothing is found: the chat opens with the text in its box - nothing is sent (no AI tokens)
          // until the user presses Ask. app.css colours every <a> outside a cascade layer: hence the (!)
          <Link to={`/new?q=${encodeURIComponent(missing)}`}
            className={cn(buttonVariants({ variant: 'link', size: 'xs' }),
              'h-4 px-0 text-[11.5px] font-semibold text-primary! hover:text-primary!')}>
            Ask the Assistant instead
            <ArrowRight aria-hidden="true" className="size-3" />
          </Link>
        )}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- Browse (09-Dec: "people don't remember names")

/** A node type's icon tile: its white icon on its colour (the same pictures as the graph's cards). */
function TypeIcon({ type, className, fly }: { type: GraphNodeType; className?: string; fly?: boolean }) {
  // 09-Dec: fly = the start card's icon and the list's icon are one (Motion layoutId): opening a list, it flies there
  return (
    <motion.span aria-hidden="true" layoutId={fly && wantsMotion() ? `browse-icon-${type}` : undefined}
      className={cn('flex flex-none items-center justify-center rounded-lg text-white', ICON_POP, className)}
      style={{ background: TYPE_COLOURS[type] }}>
      <svg viewBox="0 0 24 24" className="size-[60%]"><path d={TYPE_ICONS[type]} fill="currentColor" /></svg>
    </motion.span>
  )
}

export const BROWSE_PAGE = 24 // cards one page of a Browse list has ("Show more" adds as many)
const BROWSE_GRID = 'grid grid-cols-[repeat(auto-fill,minmax(230px,1fr))] gap-3 max-[520px]:grid-cols-1'
// a big card that is a button: the type's colour as a strip on its left
const BROWSE_CARD = 'group flex min-w-0 cursor-pointer items-start gap-3 rounded-xl border border-border border-l-4 bg-card '
  + 'p-3.5 text-left text-card-foreground shadow-[0_6px_18px_-14px_rgba(17,16,16,.35)] transition-[box-shadow,transform] '
  + 'outline-none hover:-translate-y-px hover:shadow-[0_12px_26px_-16px_rgba(17,16,16,.45)] focus-visible:ring-3 '
  + 'focus-visible:ring-ring/40 dark:shadow-none dark:hover:bg-accent'

/** A GraphNode for a Browse card (what the page needs to open its tree; the node reply fills in the rest). */
export function browseNode(item: GraphBrowseItem): GraphNode {
  const [, key] = splitId(item.id)
  return { id: item.id, type: item.type, type_name: TYPE_NAMES[item.type], key, label: item.label, sub: item.sub,
    amount: item.sales, amount_text: item.sales_text, ...(item.invoices ? { invoices: item.invoices } : {}) }
}

/** The Browse start page: one big card per list, with how many have sales in the period and their net sales. */
function BrowseStart({ fy, onList, back }: { fy: string; onList: (type: GraphNodeType) => void; back: ReactNode }) {
  const [reply, setReply] = useState<{ fy: string; answer: GraphTypesReply } | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)

  useEffect(() => {
    let gone = false
    setError('')
    api.graphTypes(fy)
      .then((answer) => { if (!gone) setReply({ fy, answer }) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The lists could not be read - please try again.')) })
    return () => { gone = true }
  }, [fy, tries])

  const fresh = reply && reply.fy === fy ? reply.answer : null
  return (
    <Card className="ui-scope gap-0 px-5 py-5 max-[760px]:px-3.5" role="region" aria-label="Browse">
      <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1">
          <h2 className="m-0 text-base font-semibold text-heading">Browse the data</h2>
          <p className="m-0 mt-1 max-w-[760px] text-[13px] leading-relaxed text-muted-foreground">
            Pick a list - the biggest by net sales come first - and click a card to see its links: who buys what, from
            whom and where. Know the name? Type it in the search above. The numbers are net sales (credit notes
            subtracted), never after today{fresh?.period?.label ? ` · ${fresh.period.label}` : ''}. This page only reads the data and never asks the AI.
          </p>
        </div>
        {back}
      </div>
      {error ? (
        <div className={cn(ERROR_BOX, 'mt-4')} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
          <span className="flex-1">{error}</span>
          <Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>
        </div>
      ) : !fresh ? (
        <div className={cn(BROWSE_GRID, 'mt-4')} aria-hidden="true">
          {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-[92px] rounded-xl" />)}
        </div>
      ) : (
        <ul className={cn(BROWSE_GRID, 'm-0 mt-4 list-none p-0')} aria-label="Lists">
          {fresh.types.map((list, i) => (
            <li key={list.type} className="min-w-0">
              <MotionCard colour={TYPE_COLOURS[list.type]} index={i}>
                <button type="button" className={cn(BROWSE_CARD, 'h-full w-full p-4')} style={{ borderLeftColor: TYPE_COLOURS[list.type] }}
                  onClick={() => onList(list.type)}>
                  <TypeIcon type={list.type} className="size-11 rounded-xl" fly />
                  <span className="min-w-0 flex-1">
                    <span className="block text-[15px] font-semibold text-heading">{list.name}</span>
                    <CountText text={`${list.count.toLocaleString('en-IN')} with sales`}
                      className="mt-0.5 block text-[12.5px] text-muted-foreground tabular-nums" />
                    <CountText text={list.sales_text} className="mt-1.5 block text-[15px] font-semibold text-foreground tabular-nums" />
                  </span>
                  <ChevronRight aria-hidden="true" className="mt-1 size-4 flex-none text-faint transition-transform duration-300 group-hover/mc:translate-x-1" />
                </button>
              </MotionCard>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

/** A step of a path a Browse list is opened within (10-Dec): a node's id, type and name. */
export type BrowseStep = NonNullable<BrowseOrigin['parent']>

interface BrowseListProps {
  type: GraphNodeType
  within: BrowseStep[] // 10-Dec: the path the list is opened within ([] = all of them)
  fy: string
  onPick: (node: GraphNode) => void
  onStart: () => void // back to the start page
  onWithin: (within: BrowseStep[]) => void // the same list without the path (all of them)
  back: ReactNode
}

/** One Browse list: a grid of cards, the biggest first, a filter box and "Show more". 10-Dec: opened within a path
 *  ("See all"), only the items of that whole combination (every step a filter), with its sales. */
function BrowseList({ type, within, fy, onPick, onStart, onWithin, back }: BrowseListProps) {
  const [q, setQ] = useState('')
  const [text, setText] = useState('') // the filter the list is for (a moment after the last key)
  const [items, setItems] = useState<GraphBrowseItem[]>([])
  const [reply, setReply] = useState<GraphBrowseReply | null>(null)
  const [loading, setLoading] = useState(true)
  const [moreBusy, setMoreBusy] = useState(false)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const turn = useRef(0) // a new list or filter: a "Show more" still running is ignored
  const stepIds = within.map((step) => step.id).join('\n') // the path as one value (the effect's dependency)

  useEffect(() => {
    const timer = window.setTimeout(() => setText(q.trim()), SEARCH_WAIT)
    return () => window.clearTimeout(timer)
  }, [q])

  useEffect(() => {
    const mine = ++turn.current
    setLoading(true)
    setMoreBusy(false)
    setError('')
    api.graphBrowse({ type, fy, q: text, steps: stepIds ? stepIds.split('\n') : [], limit: BROWSE_PAGE })
      .then((answer) => {
        if (mine !== turn.current) return
        setReply(answer)
        setItems(answer.items)
      })
      .catch((err) => {
        if (mine !== turn.current || err instanceof AuthError) return
        setItems([])
        setReply(null)
        setError(problemText(err, 'The list could not be read - please try again.'))
      })
      .finally(() => { if (mine === turn.current) setLoading(false) })
  }, [type, fy, text, stepIds, tries])

  const showMore = () => {
    if (moreBusy || !reply) return
    const mine = turn.current
    setMoreBusy(true)
    api.graphBrowse({ type, fy, q: text, steps: stepIds ? stepIds.split('\n') : [], offset: items.length, limit: BROWSE_PAGE })
      .then((answer) => {
        if (mine !== turn.current) return
        setReply(answer)
        setItems((old) => {
          const seen = new Set(old.map((item) => item.id))
          return [...old, ...answer.items.filter((item) => !seen.has(item.id))]
        })
        if (!answer.items.length) setReply({ ...answer, total: items.length }) // nothing came: nothing more
      })
      .catch((err) => { if (mine === turn.current && !(err instanceof AuthError)) setError(problemText(err, 'More could not be read - please try again.')) })
      .finally(() => { if (mine === turn.current) setMoreBusy(false) })
  }

  const name = bandName(type)
  const total = reply?.total ?? 0
  const top = items.reduce((most, item) => Math.max(most, item.sales ?? 0), 0) // the bars are against the biggest
  const moving = wantsMotion()
  const label = (reply?.path?.length ? reply.path : within).map((step) => step.label).join(' › ')
  return (
    <Card className="ui-scope gap-0 px-5 py-5 max-[760px]:px-3.5" role="region" aria-label={`Browse ${name.toLowerCase()}`}>
      <nav aria-label="Browse path" className="flex flex-wrap items-center gap-1 text-[13px]">
        <button type="button" onClick={onStart}
          className="cursor-pointer rounded-md px-1.5 py-0.5 font-medium text-muted-foreground underline-offset-2 outline-none hover:bg-accent hover:text-primary hover:underline focus-visible:ring-3 focus-visible:ring-ring/40">
          Browse
        </button>
        <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-faint" />
        <b aria-current="page" className="rounded-md px-1.5 py-0.5 font-semibold text-heading">{name}</b>
        <span className="ml-auto">{back}</span>
      </nav>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <TypeIcon type={type} className="size-10 rounded-xl" fly />
        <div className="min-w-0 flex-1">
          <h2 className="m-0 text-base font-semibold text-heading [overflow-wrap:anywhere]">
            {name}{label ? <span className="font-normal text-muted-foreground"> of {label}</span> : null}
          </h2>
          <div className="text-[12.5px] text-muted-foreground" role="status">
            {loading ? 'Reading the list…' : reply
              ? `${total ? `Showing ${items.length.toLocaleString('en-IN')} of ${total.toLocaleString('en-IN')}` : 'None'} · the biggest by net sales first · ${reply.period?.label ?? ''}`
              : ''}
          </div>
        </div>
        {within.length > 0 && (
          <Button type="button" variant="outline" size="sm" onClick={() => onWithin([])} title={`All ${name.toLowerCase()}, not only those of ${label}`}>
            <X aria-hidden="true" />All {name.toLowerCase()}
          </Button>
        )}
      </div>
      <div className="relative mt-3.5 max-w-[460px]">
        <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input type="search" value={q} maxLength={100} className="h-9 pl-9!" aria-label={`Filter ${name.toLowerCase()}`}
          placeholder="Type part of a name to filter" onChange={(event) => setQ(event.target.value)} />
      </div>
      {error && (
        <div className={cn(ERROR_BOX, 'mt-3.5')} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
          <span className="flex-1">{error}</span>
          <Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>
        </div>
      )}
      {loading && !items.length ? (
        <div className={cn(BROWSE_GRID, 'mt-4')} aria-hidden="true">
          {Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-[84px] rounded-xl" />)}
        </div>
      ) : items.length ? (
        <ul className={cn(BROWSE_GRID, 'm-0 mt-4 list-none p-0', loading && 'opacity-60')} aria-label={name}>
            {items.map((item, i) => (
              <motion.li key={item.id} className="min-w-0" layout={moving ? 'position' : false}>
                <MotionCard colour={TYPE_COLOURS[item.type]} index={i % BROWSE_PAGE}>
                  <button type="button" className={cn(BROWSE_CARD, 'h-full w-full')} style={{ borderLeftColor: TYPE_COLOURS[item.type] }}
                    title={item.label} onClick={() => onPick(browseNode(item))}>
                    <TypeIcon type={item.type} className="size-9" />
                    <span className="min-w-0 flex-1">
                      <span className="line-clamp-2 text-[13.5px] leading-snug font-semibold text-heading [overflow-wrap:anywhere]">{item.label}</span>
                      {item.sub && <span className="mt-0.5 block truncate text-xs text-muted-foreground">{item.sub}</span>}
                      <span className="mt-1.5 flex flex-wrap gap-x-2 text-[12.5px] tabular-nums">
                        <b className="font-semibold text-foreground">{item.sales_text}</b>
                        {item.invoices ? <span className="text-muted-foreground">{item.invoices.toLocaleString('en-IN')} invoice{item.invoices === 1 ? '' : 's'}</span> : null}
                      </span>
                      {top > 0 && item.sales != null && item.sales > 0 && (
                        <ShareBar pct={(item.sales / top) * 100} colour={TYPE_COLOURS[item.type]}
                          label={`${Math.round((item.sales / top) * 100)}% of the top one's net sales`} />
                      )}
                    </span>
                    {/* 09-Dec: its place in the list (the biggest first) */}
                    <span aria-hidden="true" data-rank={i + 1}
                      className="flex-none rounded-full bg-muted px-1.5 py-0.5 text-[10.5px] font-semibold text-muted-foreground tabular-nums">
                      #{i + 1}
                    </span>
                  </button>
                </MotionCard>
              </motion.li>
            ))}
        </ul>
      ) : !loading && !error ? (
        <div className="mt-4 rounded-lg border border-dashed border-input px-4 py-6 text-center text-[13px] text-muted-foreground">
          {text ? `Nothing found for "${text}".` : `No ${name.toLowerCase()} with sales in this period.`}
        </div>
      ) : null}
      {items.length > 0 && items.length < total && (
        <div className="mt-4 flex justify-center">
          <Button type="button" variant="outline" onClick={showMore} aria-busy={moreBusy || undefined}
            className={cn(moreBusy && 'pointer-events-none opacity-80')}>
            {moreBusy && <Spinner />}{moreBusy ? 'Loading more…' : 'Show more'}
          </Button>
        </div>
      )}
    </Card>
  )
}

/** "Explain this" of one node: not asked yet, the AI is writing, its sentences, or a friendly error. */
export type ExplainState = { state: 'idle' } | { state: 'loading' } | { state: 'done'; reply: GraphExplainReply }
  | { state: 'failed'; message: string }
const NOT_EXPLAINED: ExplainState = { state: 'idle' }
export const EXPLAIN_FAILED = 'The explanation could not be made - please try again.'

/** What the AI wrote about the node (or the wait / the error), under the panel's buttons. */
function Explanation({ explain, label }: { explain: ExplainState; label: string }) {
  if (explain.state === 'loading') {
    return (
      <div className={cn(HINT, 'mt-2.5')} role="status">
        <Spinner className="size-3" />The AI is writing about {label}…
      </div>
    )
  }
  if (explain.state === 'failed') {
    return (
      <div className={cn(ERROR_BOX, 'mt-2.5 text-[12.5px]')} role="alert">
        <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />{explain.message}
      </div>
    )
  }
  if (explain.state !== 'done') return null
  const { reply } = explain
  const about = [`AI · ${reply.model_label || reply.model}`, reply.model_note,
    reply.tokens ? `${reply.tokens.toLocaleString('en-IN')} tokens` : ''].filter(Boolean).join(' · ')
  return (
    <Card role="region" aria-label="AI explanation" className="mt-2.5 bg-muted px-3 py-2.5 shadow-none">
      <p className="m-0 text-[12.5px] leading-relaxed text-body">{reply.text}</p>
      <div className="mt-1.5 flex items-center gap-1.5 text-[11px] leading-4 text-muted-foreground">
        <Sparkles aria-hidden="true" className="size-3 flex-none text-primary" />{about}
      </div>
    </Card>
  )
}

interface PanelProps {
  selected: GraphNode | null
  detail: GraphNodeReply | null
  loading: boolean
  error: string
  inMiddle: boolean // this node is the top card of the graph now
  // 10-Dec: the path as a filter
  pathTypes: GraphNodeType[] // the types of the path's steps ("See all" of the top card's groups follows the path)
  pathLength: number
  canGoIn: boolean // Open adds this card to the path
  pathLink?: GraphEdge // this card's link to the top card: its numbers in this path
  topLabel: string
  onAlone: () => void // "Open on its own": a new path from this card alone
  similar: GraphSimilarReply | null
  similarBusy: boolean
  explain: ExplainState // "Explain this" of the node shown, in this period
  onExplain: () => void
  onOpen: () => void
  onSimilar: () => void
  onSelect: (node: GraphNode) => void
  onSeeAll: (type: GraphNodeType, within: GraphNode | null) => void // the Browse list within the path (null) / this node
}

/** The details of the selected node: its totals, its top links, and what can be done with it. */
function Panel({ selected, detail, loading, error, inMiddle, pathTypes, pathLength, canGoIn, pathLink, topLabel, onAlone,
  similar, similarBusy, explain, onExplain, onOpen, onSimilar, onSelect, onSeeAll }: PanelProps) {
  if (!selected) {
    return (
      <div className="rounded-lg border border-dashed border-input px-4 py-6 text-center text-[12.5px] leading-relaxed text-muted-foreground">
        Click a card on the graph to see its details here.
      </div>
    )
  }
  const node = detail && detail.node.id === selected.id ? detail.node : selected
  const byId = new Map((detail?.neighbours ?? []).map((n) => [n.id, n]))
  const other = (source: string, target: string) => byId.get(source === node.id ? target : source)
  const pathTop = inMiddle && Boolean(detail?.state) // the top card of a path: the numbers of the whole combination
  const finished = pathTop && (detail?.state === 'end' || detail?.state === 'empty')
  // the link's numbers in this path (what this card did with the top one), above its own totals
  const linkFacts = !inMiddle && pathLink?.amount_text
    ? [`INR ${pathLink.amount_text}`, pathLink.quantity_text ? `qty ${pathLink.quantity_text}` : '',
      pathLink.invoices_text ? `${pathLink.invoices_text} invoice${pathLink.invoices === 1 ? '' : 's'}` : ''].filter(Boolean).join(' · ')
    : ''
  const browsable = (type: GraphNodeType) => canBrowseInPath(type, inMiddle ? pathTypes : [node.type])
  return (
    <>
      <TypeDot node={node} />
      <div className="mt-2.5 text-base leading-snug font-semibold text-heading [overflow-wrap:anywhere]">{node.label}</div>
      {node.sub && <div className="mt-0.5 text-[12.5px] text-muted-foreground [overflow-wrap:anywhere]">{node.sub}</div>}
      {pathTop && node.within && (
        <div className="mt-1 text-[12.5px] text-muted-foreground [overflow-wrap:anywhere]">
          Within <span className="font-medium text-foreground">{node.within}</span>
        </div>
      )}
      {linkFacts && (
        <div className="mt-3 rounded-lg border border-border bg-muted px-3 py-2 text-[12.5px] leading-snug">
          <div className={CAPTION}>In this path · with {topLabel}</div>
          <div className="mt-0.5 font-semibold text-heading tabular-nums">{linkFacts}</div>
        </div>
      )}
      {detail && detail.node.id === node.id ? (
        <>
          {finished && (
            <div role="status" className="mt-3 flex items-start gap-2 rounded-lg border border-border bg-muted px-3 py-2 text-[12.5px] leading-snug font-medium text-heading">
              <Info aria-hidden="true" className="mt-px size-4 flex-none text-info" />
              {/* the server's own line: "End of this path: these are the numbers of ..." / "No sales for this combination in ..." */}
              <span>{detail.notes[0] ?? (detail.state === 'end' ? 'End of this path' : 'No sales for this combination')}</span>
            </div>
          )}
          {linkFacts && <div className={cn(CAPTION, 'mt-3.5')}>On its own (all its sales)</div>}
          <dl className={cn('m-0 grid grid-cols-2 gap-2', linkFacts ? 'mt-1.5' : 'mt-3.5')}>
            {node.amount_text && detail.state !== 'empty' && <Fact label="Net sales" wide big>INR {node.amount_text}</Fact>}
            {node.quantity_text !== undefined && node.type !== 'document' && detail.state !== 'empty' && <Fact label="Quantity">{node.quantity_text}</Fact>}
            {node.invoices_text !== undefined && detail.state !== 'empty' && <Fact label="Invoices">{node.invoices_text}</Fact>}
            {pathTop && node.last_invoice && <Fact label="Last invoice" wide>{node.last_invoice}</Fact>}
            {node.data_from && <Fact label="Lines dated" wide>{node.data_from} to {node.data_to}</Fact>}
          </dl>
          <div className="mt-2 text-xs leading-relaxed text-muted-foreground">{detail.period.text}</div>
          {node.text && (
            <blockquote className="mx-0 mt-3 mb-0 rounded-r-lg border-l-[3px] bg-muted px-3 py-2 text-xs leading-relaxed text-body"
              style={{ borderLeftColor: TYPE_COLOURS.document }}>
              {node.text}…
            </blockquote>
          )}
          {(finished ? detail.notes.slice(1) : detail.notes).map((note) => <div key={note} className="mt-2 text-xs leading-relaxed text-muted-foreground">{note}</div>)}
          <div className="mt-3.5 flex flex-wrap gap-2">
            {(inMiddle || canGoIn) && (
              <Button type="button" variant="outline" size="sm" onClick={onOpen} disabled={inMiddle}
                title={inMiddle ? undefined : 'Add it to the path: the next row shows only what matches the whole path'}>
                {inMiddle ? 'At the top' : 'Open'}
              </Button>
            )}
            {(!inMiddle || pathLength > 1) && (
              <Button type="button" variant="outline" size="sm" onClick={onAlone}
                title="A new path from this card alone: its own links, not filtered by the path">
                Open on its own
              </Button>
            )}
            {node.type === 'customer' && (
              <Button type="button" variant="outline" size="sm" onClick={onSimilar} aria-busy={similarBusy || undefined}
                className={cn(similarBusy && 'pointer-events-none opacity-80')}>
                {similarBusy && <Spinner />}Similar customers
              </Button>
            )}
            {explain.state !== 'done' && (
              // only on a click: the AI writes a few sentences from the server's facts (uses AI tokens)
              <Button type="button" variant="outline" size="sm" onClick={onExplain} disabled={explain.state === 'loading'}
                title={pathTop && pathLength > 1
                  ? `The AI explains ${node.label} on its own (all its sales in the period, not only this path), from its numbers (uses AI tokens)`
                  : 'The AI explains this node in a few sentences, from its numbers (uses AI tokens)'}>
                <Sparkles aria-hidden="true" />Explain this
              </Button>
            )}
            {node.ask && (
              // app.css colours every <a> outside a cascade layer: the link's own colours are marked important (!)
              <Link to={`/new?q=${encodeURIComponent(node.ask)}`}
                className={cn(buttonVariants({ size: 'sm' }), 'text-primary-foreground! hover:text-primary-foreground!')}>
                Ask about this
              </Link>
            )}
          </div>
          <Explanation explain={explain} label={node.label} />
          {similar && similar.customer.id === node.id && (
            <LinkGroup title={<>Buys like this customer ({similar.products} products in {similar.period.label})</>}>
              {similar.similar.length ? (
                <ul className={GROUP_LIST}>
                  {similar.similar.map((friend) => (
                    <li key={friend.id} className={GROUP_ROW}>
                      <button type="button" className={NODE_LINK} onClick={() => onSelect(friend)}>{friend.label}</button>
                      <span className={GROUP_VALUE}>{friend.shared_products} shared · {friend.score_text}</span>
                    </li>
                  ))}
                </ul>
              ) : <div className="text-[12.5px] text-muted-foreground">No other customer bought the same products in this period.</div>}
            </LinkGroup>
          )}
          {detail.groups.filter((group) => group.shown > 0).map((group) => (
            <LinkGroup key={`${group.edge}-${group.type}`} title={groupTitle(group.edge, group.type, group.shown, group.total)}
              action={browsable(group.type) && group.edge !== 'BUYS_LIKE' && group.total > Math.min(group.shown, PANEL_LINKS) ? (
                <Button type="button" variant="link" size="xs" className="h-4 flex-none px-0 text-[11.5px] font-semibold"
                  onClick={() => onSeeAll(group.type, inMiddle ? null : node)} aria-label={`See all ${group.total} ${bandName(group.type).toLowerCase()}`}>
                  See all<ArrowRight aria-hidden="true" className="size-3" />
                </Button>
              ) : undefined}>
              <ul className={GROUP_LIST}>
                {detail.edges.filter((edge) => edge.type === group.edge && other(edge.source, edge.target)?.type === group.type)
                  .slice(0, PANEL_LINKS).map((edge) => {
                    const neighbour = other(edge.source, edge.target)
                    if (!neighbour) return null
                    const value = edge.amount_text ?? (edge.model ? `model ${edge.model}` : edge.mentions ? `${edge.mentions} mentions` : '')
                    return (
                      <li key={edge.id} className={GROUP_ROW}>
                        <button type="button" className={NODE_LINK} onClick={() => onSelect(neighbour)}>{neighbour.label}</button>
                        <span className={GROUP_VALUE}>{value}</span>
                      </li>
                    )
                  })}
              </ul>
            </LinkGroup>
          ))}
        </>
      ) : error ? (
        <div className={cn(ERROR_BOX, 'mt-3 text-[12.5px]')}>
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />{error}
        </div>
      ) : loading ? (
        <div className="mt-3.5">
          <Loading>Reading its links…</Loading>
          <div className="mt-2 grid grid-cols-2 gap-2" aria-hidden="true">
            <Skeleton className="col-span-2 h-12" />
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
          </div>
        </div>
      ) : null}
    </>
  )
}

/** A node's own neighbourhood as the whole graph (the node first). */
function neighbourhood(reply: GraphNodeReply): { graph: GraphData; left: number } {
  return mergeGraph(EMPTY_GRAPH, [reply.node, ...reply.neighbours], reply.edges)
}

// after going back, the rest of a double-click (a 2nd click, the dblclick) must not go back or in again
const BACK_QUIET = 500 // ms
const PANEL_KEY = 'mi.graphPanel' // 'hidden' when the user hid the details panel
const FULL_ROOM = 150 // px of the screen above and under the graph in full screen (path, title, note)
const VIEW_KEY = 'mi.graphView' // '3d' when the user picked the 3D view
export const NO_WEBGL = '3D needs WebGL, which this browser does not have.'

/** Did the user hide the details panel in this browser? (No storage: shown.) */
function readPanelHidden(): boolean {
  try {
    return window.localStorage.getItem(PANEL_KEY) === 'hidden'
  } catch {
    return false
  }
}

/** Does this browser have WebGL? (Checked before the 3D code is fetched; the test context is let go at once.) */
export function hasWebGL(): boolean {
  try {
    const canvas = document.createElement('canvas')
    const gl = (canvas.getContext('webgl2') ?? canvas.getContext('webgl')) as WebGLRenderingContext | null
    if (!gl) return false
    gl.getExtension?.('WEBGL_lose_context')?.loseContext()
    return true
  } catch {
    return false
  }
}

/** The view to start in: 3D when the user picked it in this browser and WebGL is there. */
function readView(): { three: boolean; missing: boolean } {
  let wanted = false
  try {
    wanted = window.localStorage.getItem(VIEW_KEY) === '3d'
  } catch {
    // no storage: 2D
  }
  const three = wanted && hasWebGL()
  return { three, missing: wanted && !three }
}

/** How many links each band of the tree has in all, from a node reply's groups ('similar': the "buys like" ones). */
export function bandTotals(groups: GraphGroup[]): Record<string, number> {
  const totals: Record<string, number> = {}
  for (const group of groups) {
    const key = group.edge === 'BUYS_LIKE' ? 'similar' : group.type
    totals[key] = (totals[key] ?? 0) + group.total
  }
  return totals
}

/** What the page shows under the search: the graph, or the Browse start page / one of its lists (10-Dec: within a
 *  path - "See all"). */
interface BrowseAt { type: GraphNodeType | null; within: BrowseStep[] }

/** A path step as a node (a Browse list's path: what goTo needs - the reply brings the rest). */
function stepNode(step: BrowseStep): GraphNode {
  return { id: step.id, type: step.type, type_name: TYPE_NAMES[step.type], key: splitId(step.id)[1], label: step.label,
    sub: '', amount: null, amount_text: '' }
}

const asStep = (node: GraphNode): BrowseStep => ({ id: node.id, type: node.type, label: node.label })

/** The hint under the path: what the next row shows, and the types a step fixes (left out). */
function pathHint(trail: GraphNode[]): string {
  const fixed = trail.flatMap((step) => (FIXED_BY[step.type] ?? [])
    .filter((type) => !trail.some((other) => other.type === type))
    .map((type) => `${TYPE_NAMES[type]} is fixed by the ${TYPE_NAMES[step.type].toLowerCase()}`))
  return fixed.length ? ` · ${fixed.join(' · ')}` : ''
}

export default function GraphPage() {
  // back on the page: the graph as the user left it (graphData.loadGraphPage), else the Browse start page
  const [saved] = useState(loadGraphPage)
  const [fy, setFy] = useState(saved?.fy ?? '')
  const [graph, setGraph] = useState<GraphData>(saved?.graph ?? EMPTY_GRAPH)
  const [trail, setTrail] = useState<GraphNode[]>(saved?.trail ?? []) // the nodes gone into: the last is the top card
  const [origin, setOrigin] = useState<BrowseOrigin | null>(saved?.origin ?? null) // the Browse list the path began in
  const [totals, setTotals] = useState<Record<string, number>>(saved?.totals ?? {})
  const [selected, setSelected] = useState<GraphNode | null>(saved?.selected ?? null)
  const [detail, setDetail] = useState<GraphNodeReply | null>(saved?.detail ?? null)
  const [detailError, setDetailError] = useState('')
  const [loading, setLoading] = useState(false)
  const [similar, setSimilar] = useState<GraphSimilarReply | null>(saved?.similar ?? null)
  const [similarBusy, setSimilarBusy] = useState(false)
  // "Explain this" per `${fy}|${id}`: the kept replies come back with the page (no AI call again)
  const [explains, setExplains] = useState<Record<string, ExplainState>>(() => Object.fromEntries(
    [...graphExplanations].map(([at, reply]) => [at, { state: 'done', reply } as ExplainState])))
  const [period, setPeriod] = useState<GraphPeriod | null>(saved?.period ?? null)
  const [message, setMessage] = useState(saved?.message ?? '')
  const [error, setError] = useState('')
  // the graph, or Browse (the start page, or a list); with no graph Browse shows anyway
  const [view, setView] = useState<'graph' | 'browse'>(saved?.graph.nodes.length ? 'graph' : 'browse')
  const [browse, setBrowse] = useState<BrowseAt>({ type: null, within: [] })
  const replies = useRef(graphReplies) // `${fy}|${id}` -> the API's reply (kept while the app is open)
  const turn = useRef(0) // only the latest request may change the page
  const drawn = useRef<GraphData>(saved?.graph ?? EMPTY_GRAPH) // the graph as it is now (Similar customers merge into it)
  const selectedId = useRef<string | null>(saved?.selected?.id ?? null)
  const wentBack = useRef({ at: 0, from: '' })
  const layout = useRef<HTMLDivElement>(null)
  const [panelHidden, setPanelHidden] = useState(readPanelHidden)
  const [full, setFull] = useState(false)
  const [screenHeight, setScreenHeight] = useState(() => window.innerHeight)
  const [startView] = useState(readView)
  const [three, setThree] = useState(startView.three) // the 3D view is shown
  const [noWebGL, setNoWebGL] = useState(startView.missing)

  const center = trail.length ? trail[trail.length - 1].id : null
  const pathTypes = useMemo(() => trail.map((step) => step.type), [trail])

  // keep the page as it is now, so leaving it and coming back (or a refresh) shows the same graph
  useEffect(() => {
    saveGraphPage(graph.nodes.length ? { fy, graph, trail, selected, detail, similar, period, message, origin, totals } : null)
  }, [fy, graph, trail, selected, detail, similar, period, message, origin, totals])

  const draw = useCallback((next: GraphData) => {
    drawn.current = next
    setGraph(next)
  }, [])

  const pickNode = useCallback((node: GraphNode | null) => {
    selectedId.current = node?.id ?? null
    setSelected(node)
  }, [])

  const fetchNode = useCallback((id: string, year: string) => {
    const cached = replies.current.get(`${year}|${id}`)
    if (cached) return Promise.resolve(cached)
    const [type, key] = splitId(id)
    return api.graphNode(type, key, year, NEIGHBOURS).then((reply) => {
      replies.current.set(`${year}|${id}`, reply)
      return reply
    })
  }, [])

  /** 10-Dec: the tree of a path (every step a filter), kept like a node's reply. */
  const fetchPath = useCallback((ids: string[], year: string) => {
    const at = pathKey(year, ids)
    const cached = replies.current.get(at)
    if (cached) return Promise.resolve(cached)
    return api.graphPath(ids, year, NEIGHBOURS).then((reply) => {
      replies.current.set(at, reply)
      return reply
    })
  }, [])

  const failed = useCallback((err: unknown, fallback: string) => {
    if (!(err instanceof AuthError)) setError(problemText(err, fallback))
  }, [])

  /** The last node of the path as the top card, with under it only what matches the WHOLE path (10-Dec: the path
   *  is a filter - GET /api/graph/path); the graph before it goes away. */
  const goTo = useCallback((path: GraphNode[], year: string, fallback: string, from?: BrowseOrigin | null) => {
    const mine = ++turn.current
    setError('')
    setLoading(true)
    fetchPath(path.map((step) => step.id), year)
      .then((reply) => {
        if (mine !== turn.current) return
        const { graph: next, left } = neighbourhood(reply)
        draw(next)
        setTrail([...(reply.path ?? path).slice(0, -1), reply.node])
        if (from !== undefined) setOrigin(from)
        setTotals(bandTotals(reply.groups))
        setSimilar(null)
        setMessage(tooMany(left, reply.node.label))
        setPeriod(reply.period)
        pickNode(reply.node)
        setDetail(reply)
        setDetailError('')
      })
      .catch((err) => { if (mine === turn.current) failed(err, fallback) })
      .finally(() => { if (mine === turn.current) setLoading(false) })
  }, [fetchPath, draw, pickNode, failed])

  /** A search hit, a Browse card or "Open on its own": a new path that starts with it (from: the Browse list it was
   *  picked in) - its own links, not filtered by any other step. */
  const start = useCallback((node: GraphNode, from: BrowseOrigin | null = null) => {
    pickNode(node)
    setDetail(null)
    setView('graph')
    goTo([node], fy, 'The graph could not be drawn - please try again.', from)
  }, [fy, goTo, pickNode])

  /** Back to the node at this place on the path. */
  const back = useCallback((index: number) => {
    if (index < 0 || index >= trail.length - 1) return
    wentBack.current = { at: Date.now(), from: center ?? '' }
    goTo(trail.slice(0, index + 1), fy, 'The graph could not be drawn again.')
  }, [trail, center, fy, goTo])

  /** A double-click or Open: into that node - it is added to the path, the next row is filtered by every step (a
   *  node already on the path: back to it). A node the path cannot take (its type is in the path or fixed by it,
   *  the path ended, a document page) opens on its own: a new path. A double-click on the top card goes back one
   *  step. */
  const open = useCallback((id: string) => {
    if (Date.now() - wentBack.current.at < BACK_QUIET && id === wentBack.current.from) return
    if (id === center) {
      back(trail.length - 2)
      return
    }
    const node = graph.nodes.find((n) => n.id === id)
    if (!node) return
    const at = trail.findIndex((n) => n.id === id)
    if (at >= 0) {
      goTo(trail.slice(0, at + 1), fy, `The links of ${node.label} could not be read.`)
    } else if (canExtendPath(trail, node, graph.nodes.find((n) => n.id === center)?.path_state)) {
      goTo([...trail, node], fy, `The links of ${node.label} could not be read.`)
    } else {
      start(node)
    }
  }, [center, graph, trail, fy, goTo, back, start])

  /** A click in the panel: the node's details (the graph stays as it is). */
  const select = useCallback((node: GraphNode) => {
    pickNode(node)
    setDetailError('')
    if (detail?.node.id === node.id) return
    setDetail(null)
    setLoading(true)
    // the top card: the numbers of the whole path; any other card: its own (GET /api/graph/node)
    const reading = node.id === center ? fetchPath(trail.map((step) => step.id), fy) : fetchNode(node.id, fy)
    reading
      .then((reply) => { if (selectedId.current === node.id) setDetail(reply) })
      .catch((err) => {
        if (selectedId.current === node.id && !(err instanceof AuthError)) setDetailError(problemText(err, 'Its details could not be read.'))
      })
      .finally(() => setLoading(false))
  }, [detail, fetchNode, fetchPath, center, trail, fy, pickNode])

  /** A click on the graph: the card's details in the panel (the top card's too - a double-click on it goes back). */
  const clickNode = useCallback((id: string) => {
    const node = graph.nodes.find((n) => n.id === id)
    if (node) select(node)
  }, [graph, select])

  const showSimilar = useCallback(() => {
    if (!selected || selected.type !== 'customer') return
    setSimilarBusy(true)
    api.graphSimilar(selected.key, fy)
      .then((reply) => {
        setSimilar(reply)
        const merged = mergeGraph(drawn.current, [reply.customer, ...reply.similar], reply.edges)
        draw(merged.graph)
        setMessage(tooMany(merged.left, reply.customer.label))
      })
      .catch((err) => failed(err, 'The similar customers could not be found.'))
      .finally(() => setSimilarBusy(false))
  }, [selected, fy, failed, draw])

  /** "Explain this": one AI call for the selected node in this period - never again for a node already explained. */
  const explainNode = useCallback(() => {
    if (!selected) return
    const at = `${fy}|${selected.id}`
    const kept = graphExplanations.get(at)
    if (kept) {
      setExplains((old) => ({ ...old, [at]: { state: 'done', reply: kept } }))
      return
    }
    const set = (state: ExplainState | null) => setExplains((old) => {
      const next = { ...old }
      if (state) next[at] = state
      else delete next[at]
      return next
    })
    set({ state: 'loading' })
    const [type, key] = splitId(selected.id)
    api.graphExplain(type, key, fy)
      .then((reply) => {
        graphExplanations.set(at, reply)
        set({ state: 'done', reply })
      })
      .catch((err) => set(err instanceof AuthError ? null : { state: 'failed', message: problemText(err, EXPLAIN_FAILED) }))
  }, [selected, fy])

  /** Another FY: the top card drawn again with that year's numbers (the path stays); the Browse lists follow. */
  const changeFy = (year: string) => {
    setFy(year)
    setSimilar(null)
    if (trail.length) goTo(trail, year, 'The graph could not be drawn for that year.')
  }

  const togglePanel = () => {
    const next = !panelHidden
    setPanelHidden(next)
    try {
      if (next) window.localStorage.setItem(PANEL_KEY, 'hidden')
      else window.localStorage.removeItem(PANEL_KEY)
    } catch {
      // storage blocked: hidden until the page is loaded again
    }
  }

  const rememberView = (is3d: boolean) => {
    try {
      if (is3d) window.localStorage.setItem(VIEW_KEY, '3d')
      else window.localStorage.removeItem(VIEW_KEY)
    } catch {
      // storage blocked: this view until the page is loaded again
    }
  }

  const toggleView = () => {
    if (!three && !hasWebGL()) {
      setNoWebGL(true)
      return
    }
    setNoWebGL(false)
    setThree(!three)
    rememberView(!three)
  }

  // the 3D view could not start WebGL after all: back to 2D, with the message
  const lost3d = useCallback(() => {
    setThree(false)
    setNoWebGL(true)
    rememberView(false)
  }, [])

  /** Full screen: the graph part on the whole page, and the browser's own full screen when it allows it. */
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

  /** Browse: the start page (type null) or a list (within a path: "See all"); the graph is kept behind it. */
  const openBrowse = useCallback((type: GraphNodeType | null = null, within: BrowseStep[] = []) => {
    exitFull()
    setBrowse({ type, within })
    setView('browse')
  }, [exitFull])

  /** "See all" of a band (on the graph) or of the top card's link group (in the panel): its Browse list within the
   *  whole path (10-Dec); of another card's link group (within): within that card alone. */
  const seeAll = useCallback((type: string, within?: GraphNode | null) => {
    const steps = within ? [within] : trail
    if (!canBrowseInPath(type, steps.map((step) => step.type))) return
    openBrowse(type as GraphNodeType, steps.map(asStep))
  }, [trail, openBrowse])

  /** A card of a Browse list: within a path it goes on with that path (the path nav keeps where it began when the
   *  list is within the path drawn now; else the path's steps are the whole nav); else a new path that starts with
   *  it. */
  const pickInList = useCallback((node: GraphNode) => {
    const { type, within } = browse
    if (!type) return
    if (!within.length) {
      start(node, { type, parent: null })
      return
    }
    const same = within.every((step, i) => trail[i]?.id === step.id)
    pickNode(node)
    setDetail(null)
    setView('graph')
    goTo([...within.map(stepNode), node], fy, 'The graph could not be drawn - please try again.', same ? undefined : null)
  }, [browse, trail, fy, start, goTo, pickNode])

  const reset = () => {
    exitFull()
    turn.current += 1
    forgetGraphPage()
    draw(EMPTY_GRAPH)
    setTrail([])
    setOrigin(null)
    setTotals({})
    pickNode(null)
    setDetail(null)
    setSimilar(null)
    setExplains({})
    setPeriod(null)
    setMessage('')
    setError('')
    setLoading(false)
    setBrowse({ type: null, within: [] })
    setView('browse')
  }

  const centerNode = graph.nodes.find((node) => node.id === center)
  const title = centerNode ? `${centerNode.label} · ${period?.label ?? ''}` : ''
  const showGraph = view === 'graph' && graph.nodes.length > 0
  // on a Browse page while a graph is kept: the way back to it
  const backToGraph = graph.nodes.length > 0 && centerNode ? (
    <Button type="button" variant="outline" size="sm" onClick={() => setView('graph')} title="Back to the graph as you left it">
      <ArrowLeft aria-hidden="true" />Back to {centerNode.label.length > 28 ? `${centerNode.label.slice(0, 27)}…` : centerNode.label}
    </Button>
  ) : null
  const PATH_LINK = 'cursor-pointer rounded-md px-1.5 py-0.5 text-left font-medium text-muted-foreground underline-offset-2 '
    + 'transition-colors [overflow-wrap:anywhere] outline-none hover:bg-accent hover:text-primary hover:underline '
    + 'focus-visible:ring-3 focus-visible:ring-ring/40'

  return (
    <>
      {/* the search card is above the graph (z-20), so its suggestion list opens over the graph */}
      <Card className="ui-scope relative z-20 flex flex-wrap items-start gap-x-4 gap-y-3 px-5 py-4 max-[760px]:px-3.5">
        <GraphSearch onPick={start} />
        <div className="flex flex-[0_0_180px] flex-col gap-1.5 max-[700px]:flex-[1_1_140px]">
          <label className={LABEL} htmlFor="graph-fy">Period</label>
          <select id="graph-fy" className={SELECT} value={fy} onChange={(event) => changeFy(event.target.value)}>
            {FY_CHOICES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
          <div className={HINT}>{period ? `${period.from} to ${period.to}` : 'Never after today'}</div>
        </div>
        {/* pt-[22px]: the height of a label and its gap, so the buttons line up with the fields */}
        <div className="flex flex-none gap-2 pt-[22px]">
          <Button type="button" variant={showGraph ? 'outline' : 'secondary'} className="h-9" onClick={() => openBrowse()}
            aria-pressed={!showGraph && browse.type === null} title="The lists: customers, products, categories, ...">
            <LayoutGrid aria-hidden="true" />Browse
          </Button>
          <Button type="button" variant="outline" className="h-9" onClick={reset} disabled={!graph.nodes.length && !error}>
            Reset
          </Button>
        </div>
      </Card>

      {error && (
        <div className={cn('ui-scope', ERROR_BOX)} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />{error}
        </div>
      )}
      {message && showGraph && (
        <div className="ui-scope flex items-start gap-2 rounded-lg border border-border bg-card px-3.5 py-2.5 text-[12.5px] leading-snug text-muted-foreground" role="status">
          <Info aria-hidden="true" className="mt-px size-4 flex-none text-info" />{message}
        </div>
      )}

      {showGraph ? (
        <div ref={layout}
          className={cn('graph-layout ui-scope grid items-start gap-3.5',
            panelHidden ? 'no-panel grid-cols-[minmax(0,1fr)]'
              : 'grid-cols-[minmax(0,1fr)_340px] max-[1100px]:grid-cols-[minmax(0,1fr)]',
            full && 'full fixed inset-0 z-[1000] m-0 overflow-auto bg-background px-4 py-3.5')}
          role={full ? 'dialog' : undefined} aria-label={full ? 'Knowledge graph, full screen' : undefined}>
          <div className="min-w-0">
            <nav className="graph-path mb-2.5 flex flex-wrap items-center gap-x-2.5 gap-y-1.5" aria-label="Path">
              {trail.length > 1 && (
                <Button type="button" variant="outline" size="sm" onClick={() => back(trail.length - 2)}
                  title="Back one step (or double-click the top card)">↩ Back</Button>
              )}
              <ol className="m-0 flex min-w-0 list-none flex-wrap items-center gap-1 p-0 text-[13px]">
                <li className="flex items-center">
                  <button type="button" onClick={() => openBrowse()} className={PATH_LINK}>Browse</button>
                </li>
                {origin && (
                  <li className="flex min-w-0 items-center gap-1">
                    <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-faint" />
                    <button type="button" onClick={() => openBrowse(origin.type, origin.parent ? [origin.parent] : [])} className={PATH_LINK}>
                      {bandName(origin.type)}{origin.parent ? ` of ${origin.parent.label}` : ''}
                    </button>
                  </li>
                )}
                {trail.map((node, i) => (
                  <li key={node.id} className="flex min-w-0 items-center gap-1">
                    <ChevronRight aria-hidden="true" className="size-3.5 flex-none text-faint" />
                    {i < trail.length - 1
                      ? <button type="button" onClick={() => back(i)} className={PATH_LINK}>{node.label}</button>
                      : (
                        <b aria-current="step" className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2 py-0.5 font-semibold text-heading [overflow-wrap:anywhere]">
                          <span aria-hidden="true" className="size-2 flex-none rounded-full" style={{ background: TYPE_COLOURS[node.type] }} />
                          {node.label}
                        </b>
                      )}
                  </li>
                ))}
              </ol>
              <span className="ml-auto flex flex-wrap gap-2">
                <Button type="button" variant="outline" size="sm" onClick={toggleView} aria-pressed={three}
                  title={three ? 'Back to the flat tree' : 'The same graph in 3D: drag to turn it'}>
                  {three ? '2D view' : '3D view'}
                </Button>
                <Button type="button" variant={full ? 'default' : 'outline'} size="sm" onClick={full ? exitFull : enterFull}>
                  {full ? 'Exit full screen' : '⛶ Full screen'}
                </Button>
                <Button type="button" variant="outline" size="sm" onClick={togglePanel} aria-expanded={!panelHidden}>
                  {panelHidden ? '« Show details' : 'Hide details »'}
                </Button>
              </span>
              <span className="flex basis-full items-center gap-1.5 text-xs text-muted-foreground">
                <MousePointerClick aria-hidden="true" className="size-3.5 flex-none" />
                {centerNode?.path_state === 'end' || centerNode?.path_state === 'empty'
                  ? `${centerNode.path_state === 'end' ? 'End of this path' : 'No sales for this combination'} · go back a step, or open a card on its own`
                  : `Double-click a card to go inside - the next row shows only what matches the whole path${pathHint(trail)}`}
                {trail.length > 1 ? ' · Double-click the top card to go back' : ''}
              </span>
              {noWebGL && (
                <span className="flex basis-full items-center gap-1.5 text-xs text-muted-foreground" role="status">
                  <Info aria-hidden="true" className="size-3.5 flex-none text-info" />{NO_WEBGL}
                </span>
              )}
            </nav>
            <Suspense fallback={<Loading>{three ? 'Loading the 3D view…' : 'Drawing the graph…'}</Loading>}>
              {three ? (
                <Graph3D data={graph} center={center} selected={selected?.id ?? null} title={title}
                  subtitle={period?.text ?? ''} onSelect={clickNode} onOpen={open} onNoWebGL={lost3d}
                  height={full ? Math.max(360, screenHeight - FULL_ROOM) : undefined} />
              ) : (
                <GraphChart data={graph} center={center} selected={selected?.id ?? null} title={title}
                  subtitle={period?.text ?? ''} onSelect={clickNode} onOpen={open} onSeeAll={seeAll} totals={totals} pathTypes={pathTypes}
                  height={full ? Math.max(360, screenHeight - FULL_ROOM) : undefined} />
              )}
            </Suspense>
          </div>
          {!panelHidden && (
            <aside aria-label="Node details"
              className={cn('min-w-0 overflow-y-auto rounded-xl border border-border bg-card p-4 text-card-foreground shadow-[0_10px_26px_-24px_rgba(17,16,16,.35)] dark:shadow-none',
                full ? 'max-h-[calc(100vh-28px)]' : 'max-h-[700px] max-[1100px]:max-h-none')}>
              <Panel selected={selected} detail={detail} loading={loading} error={detailError}
                inMiddle={selected?.id === center} pathTypes={pathTypes} pathLength={trail.length}
                canGoIn={Boolean(selected) && canExtendPath(trail, selected as GraphNode, centerNode?.path_state)}
                pathLink={selected && selected.id !== center ? graph.edges.find((edge) => (edge.source === center && edge.target === selected.id)
                  || (edge.target === center && edge.source === selected.id)) : undefined}
                topLabel={centerNode?.label ?? ''} onAlone={() => selected && start(selected)}
                similar={similar} similarBusy={similarBusy}
                explain={(selected && explains[`${fy}|${selected.id}`]) || NOT_EXPLAINED} onExplain={explainNode}
                onOpen={() => selected && open(selected.id)} onSimilar={showSimilar} onSelect={select}
                onSeeAll={(type, within) => seeAll(type, within)} />
            </aside>
          )}
        </div>
      ) : loading && view === 'graph' ? (
        <Loading>Reading the links…</Loading>
      ) : browse.type ? (
        <BrowseList key={`${browse.type}|${browse.within.map((step) => step.id).join('|')}`} type={browse.type} within={browse.within}
          fy={fy} onPick={pickInList} onStart={() => openBrowse()} onWithin={(within) => openBrowse(browse.type, within)}
          back={backToGraph} />
      ) : (
        <BrowseStart fy={fy} onList={(type) => openBrowse(type)} back={backToGraph} />
      )}
    </>
  )
}
