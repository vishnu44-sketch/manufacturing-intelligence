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
// 17-Dec (Vishnu: "if I click a product it shows nothing ... bring raw materials, drill down, drill up, drill across -
// only what is related to what I select"): the simulated BOM in the same path. A product's tree adds the BOM bands
// the server offers (Made of = down to its components, Used in = up, Supplied by / Supplies, Shares parts with =
// across to other products); an item (sub-assembly, part, raw material) and a supplier are cards of their own
// (graphData: 'item', 'supplier'). Opening a card of a BOM band extends the path like a sales band does (the server
// decides what may follow and says why not with a 400, shown as any error is); a product reached up the BOM shows
// its sales bands again and the sales drill goes on filtered by it. The BOM is a simulated record: its bands, an
// item's / supplier's card and the panel say so (a small muted badge); an item / supplier has no sales numbers -
// the panel shows its BOM facts (node.bom_facts) instead, a product with a BOM shows both. "See all" is never
// offered for a BOM band, and an item / supplier has no "Explain this" (its facts are already all there is).
// 17-Dec (Vishnu: "customer, then RFQ, then sales person, product category and names, BOM, raw, pre-plan, actual plan,
// shipment, warranty and service - the same for all"): the customer lifecycle in the same path. Six more card types
// (graphData: RFQ, planned build, shipment, serial, service ticket, warranty claim - simulated records) and the
// lifecycle bands (RFQs, Planned builds, Shipped, Service tickets, Warranty claims, Built, Carried, Built by, Shipped
// in) keyed by group.band like the BOM's, with the badge and no "See all"; opening a lifecycle card extends the path
// (a 400 from the server is shown as any error is). A customer / product / sales person top card shows its
// "Lifecycle" block (node.lifecycle_facts; 21-Dec owner: no tag says where a value comes from); a planned
// build shows planned vs actual side by side. A lifecycle card has no sales numbers and no "Explain this".
// 28-Dec (owner: "we don't want to control the user, they can go any place"): THE PAGE SHOWS ONE CARD WITH ITS CONNECTIONS
// AROUND IT (GraphConnections) - no chain, no next stage. A search hit, a Browse card, a double-click on any card: that card
// in the middle. The address is the card (/graph?step=customer:14); every place is one history entry with the path that led
// to it and what was done there (graphHistory.ts), so the page's Back, a double-click on the middle card and the browser's
// Back go one place back; a list popup open over the picture is an entry of its own (openList). An old address of a chain (several step=) opens its last card. /graph alone (the menu) opens the
// last place of this tab again. The guided chain and the all-bands tree of the notes above are gone.
// 28-Dec (owner: "when I select related it shows only related; when I click then only it shows whole"): a card gone into
// (double-click, a row of a list) is shown only for the cards the user came through (&only=... in the address); Show
// connections goes ACROSS: the whole card, for everyone, and the path narrows from there on. The two are two places.
// The Period is the Browse lists' only. Only cards that can reach a bill of materials are offered by the search and Browse
// (17-Dec): a hit / card the server marks has_bom: false is left out.
// 19-Dec (the owner's traceability plan, step 3): "Trace" (next to Browse) opens the TRACE search (GraphTrace, the
// address /graph?trace=...): type a serial, lot, supplier, work centre, order, claim, ticket or NC and see where it came
// from / where it went, hop by hop, a big result grouped into one card, the path with its counts, and the ranking of
// suppliers / work centres / lots by NCs and claims. Its own search card replaces this one; Browse comes back to the
// last place of this tab.
import { ArrowLeft, ArrowRight, ChevronRight, CircleAlert, GitBranch, LayoutGrid, Search, X } from 'lucide-react'
import { type KeyboardEvent, type ReactNode, useCallback, useEffect, useRef, useState } from 'react'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import { AuthError, api, problemText } from '../api'
import { Link, useRouter } from '../router'
import { TYPE_ICONS } from '../charts/graphLook'
import { wantsMotion } from '../charts/chartOption'
import { motion } from 'motion/react'
import { CountText, ICON_POP, MotionCard, ShareBar } from './MotionCard'
import type { GraphBrowseItem, GraphBrowseReply, GraphNode, GraphNodeType, GraphTypesReply } from '../types'
import {
  BOM_CHECKED, type BrowseOrigin, bomAnswers, TYPE_COLOURS, TYPE_NAMES, bandName, guidedStepId, hasBom, lookOf, nameOf, placeAddress,
  splitId, subOf, viewAddress,
} from './graphData'
import LookDot from './LookDot'
import { LIST_FIRST, type ListPopup, NO_PICKS, keptAcross, splitView, viewKey } from './graphAcrossData'
import GraphConnections, { DrawingGuard } from './GraphConnections'
import { type GraphEntry, type GraphPlace, entryState, graphEntry, keepLastPlace, lastPlace, placeKey } from './graphHistory'
import GraphTrace from './GraphTrace'
import { type TraceAddress, NO_TRACE, traceAddressPath } from './traceData'

// the small type styles the page repeats
const LABEL = 'block h-4 text-[11px] leading-4 font-semibold tracking-[.06em] uppercase text-muted-foreground'
const HINT = 'flex min-h-4 items-center gap-1.5 text-[11.5px] leading-4 text-muted-foreground'
const CAPTION = 'text-[10.5px] font-semibold tracking-[.07em] uppercase text-muted-foreground'
const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3.5 py-2.5 text-[13px] leading-snug text-destructive'
// app.css styles every <select> outside a cascade layer: the properties it sets are marked important (!)
const SELECT = 'h-9 w-full cursor-pointer rounded-md! border! border-input! bg-card! px-2.5! py-0! text-[13px]! '
  + 'text-foreground! shadow-xs outline-none transition-[color,box-shadow] focus-visible:border-primary! '
  + 'focus-visible:ring-3 focus-visible:ring-primary/15'

export const FY_CHOICES: [string, string][] = [['', 'All data'], ['2526', 'FY 2025-26'], ['2627', 'FY 2026-27']]
const SEARCH_WAIT = 250 // ms after the last key before the search runs

/** The mark of what a card is (the same colours and icons as the graph). */
function Dot({ node, className }: { node: GraphNode; className?: string }) {
  return <LookDot look={lookOf(node)} className={className} />
}

/** 17-Dec (Vishnu: "only where a BOM is available - if not, don't add"): the cards offered - a card
 *  marked has_bom: false is left out; a product / category / customer / sales person without the field is asked
 *  about (GET /api/graph/lifecycle/has_bom, the answers kept: graphData.bomAnswers). If that cannot be read, the
 *  cards stay. */
function bomOnly<T extends { id: string; type: GraphNodeType; has_bom?: boolean }>(cards: T[]): Promise<T[]> {
  const known = cards.filter(hasBom)
  const ask = [...new Set(known.filter((card) => card.has_bom === undefined && BOM_CHECKED.includes(card.type)
    && !bomAnswers.has(card.id)).map((card) => card.id))].slice(0, 50)
  const keep = () => known.filter((card) => card.has_bom !== undefined || bomAnswers.get(card.id) !== false)
  if (!ask.length) return Promise.resolve(keep())
  return api.graphHasBom(ask)
    .then((reply) => {
      for (const id of ask) if (typeof reply.has_bom?.[id] === 'boolean') bomAnswers.set(id, reply.has_bom[id])
      return keep()
    })
    .catch(() => keep())
}

export const SEARCH_HINT = 'Type a name, or a word like customer, product, category, sales person or state'
export const MAX_HITS = 50 // "Show more" stops here (the server never gives more)
const MORE_STEP = 10 // hits one "Show more" adds
export const AT_MAX = `Showing ${MAX_HITS} - type more to narrow`

/** The search box with its suggestions (arrow keys + Enter, or a click). No AI call while typing: a type word
 * ("customers") lists the top ones by net sales, a small spelling mistake gives "Did you mean" hits, and only when
 * nothing is found does "Ask the Assistant instead" offer the chat - it fills the question box, it does not send it.
 * The note says how many there are in all ("Top 10 of 4,982 customers ..."); "Show more" at the bottom of the
 * list (a click, or the arrow keys + Enter) adds 10 more of the same search, up to 50. 17-Dec: a hit the server marks
 * has_bom: false (no record that reaches a bill of materials) is left out. */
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
        .then((answer) => bomOnly(answer.results).then((results) => ({ ...answer, results })))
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
      .then((answer) => bomOnly(answer.results).then((results) => ({ ...answer, results, came: answer.results.length })))
      .then((reply) => {
        if (mine !== turn.current) return
        setHits((old) => {
          const seen = new Set(old.map((n) => n.id))
          return [...old, ...reply.results.filter((n) => !seen.has(n.id))]
        })
        // nothing came: there is nothing more to show
        setTotal(reply.came && reply.total !== undefined ? reply.total : from)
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
                    {nameOf(node)}{subOf(node) ? ` · ${subOf(node)}` : ''}{node.amount_text ? ` · ${node.amount_text}` : ''}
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
            The numbers are net sales (credit notes subtracted), never after today{fresh?.period?.label ? ` · ${fresh.period.label}` : ''}.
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
      .then((answer) => bomOnly(answer.items).then((kept) => ({ answer, kept })))
      .then(({ answer, kept }) => {
        if (mine !== turn.current) return
        setReply(answer)
        setItems(kept) // 17-Dec: never a card with no bill of materials to reach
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
      .then((answer) => bomOnly(answer.items).then((kept) => ({ answer, kept })))
      .then(({ answer, kept }) => {
        if (mine !== turn.current) return
        setReply(answer)
        setItems((old) => {
          const seen = new Set(old.map((item) => item.id))
          return [...old, ...kept.filter((item) => !seen.has(item.id))]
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

const VIEW_KEY = 'mi.graphView' // '3d' when the user picked the 3D view
export const NO_WEBGL = '3D is switched off in this browser. Restart the browser to turn it on.'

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

/** Keeps the view picked (2D / 3D) in this browser. */
function keepView(is3d: boolean) {
  try {
    if (is3d) window.localStorage.setItem(VIEW_KEY, '3d')
    else window.localStorage.removeItem(VIEW_KEY)
  } catch {
    // storage blocked: this view until the page is loaded again
  }
}

const VIEW = { start: readView, keep: keepView, webgl: hasWebGL, missing: NO_WEBGL }

/** The name of a card whose connections were read ('' not known). view: its viewKey. */
const labelOf = (view: string) => keptAcross(view)?.node.label ?? ''

/** The place shown now, as it joins the path. */
function placeNow(view: string, now: GraphEntry): GraphPlace {
  const { id, only } = splitView(view)
  return { id, label: labelOf(view), ...(only.length ? { only } : {}), ...(now.across ? { across: true } : {}), ...(now.picks ? { picks: now.picks } : {}) }
}

/** The Knowledge graph page: the search (every type) and the Browse start page / lists to begin; a hit or a card opens
 *  that card with its connections around it (GraphConnections). /graph alone after leaving the page: the last place. */
export default function GraphPage() {
  const { route, navigate } = useRouter()
  const trace = route.kind === 'graph' ? route.trace : undefined
  const tracing = trace !== undefined
  // the card in the middle; an old address of a chain has several steps: its last card
  const steps = route.kind === 'graph' && route.steps && !tracing ? route.steps : null
  const id = steps ? guidedStepId(steps[steps.length - 1]) : ''
  // the cards it is shown for (the ones the user came through); none: the whole card
  const only = id && route.kind === 'graph' && !tracing ? (route.only ?? []).map(guidedStepId).filter((one) => one !== id && one.includes(':')) : []
  const view = viewKey(id, only) // (one text: the effects' dependency)
  const plain = !steps || (steps.length === 1 && steps[0] === id && route.kind === 'graph' && (route.only ?? []).length === only.length)
  const entry = graphEntry() // (read with the address: the router draws the page again on every new entry, Back and Forward)
  const at = entry.at ?? ''
  const [fy, setFy] = useState('')
  // Browse over a place (the place is kept behind it); with no card the Browse start page shows anyway
  const [browse, setBrowse] = useState<{ type: GraphNodeType | null } | null>(null)
  const first = useRef(true)
  // /graph alone with a place kept in this tab: nothing is shown until its address is back (no Browse flash)
  const [restoring, setRestoring] = useState(() => !tracing && !id && lastPlace() !== null)

  // the place shown is kept for this tab: /graph alone (the menu's link) opens the last one again (19-Dec: not while the
  // trace is shown - the place kept stays for Browse)
  useEffect(() => {
    if (tracing) return
    const now = graphEntry()
    if (first.current) {
      first.current = false
      const last = lastPlace()
      if (!id && last) {
        navigate(viewAddress(last.id, last.only), { replace: true, state: entryState(last.trail, 0, last.picks, last.across) })
        return
      }
    }
    setRestoring(false)
    if (!id) keepLastPlace(null)
    // an address opened directly (a link, a bookmark, an old chain): the entry gets its own notes, the address its card
    else if (!at || !plain) navigate(viewAddress(id, splitView(view).only), { replace: true, state: entryState(now.trail, now.linked, now.picks, now.across) })
    else keepLastPlace({ ...splitView(view), ...(now.across ? { across: true } : {}), trail: now.trail, picks: now.picks }) // (what is done there since: keepPicks)
  }, [id, view, at, plain, navigate, tracing])

  const [, setOver] = useState(0) // the list popup opened over this card: a new entry of the same address (no page scroll)
  const openList = useCallback((popup: Pick<ListPopup, 'base' | 'key'>) => {
    const now = graphEntry()
    if (now.picks?.popup) return // (the 2nd click of a double-click)
    window.history.pushState(entryState([...now.trail, placeNow(view, now)], now.linked + 1,
      { ...(now.picks ?? NO_PICKS), popup: { ...popup, q: '', pages: 1, top: 0, most: LIST_FIRST } }, now.across), '')
    setOver((n) => n + 1)
  }, [view])

  /** Another card in the middle - or the same one whole: a new history entry; the place left joins the path, with what was
   *  done there. (A search hit, a Browse card: whole.) */
  const open = useCallback((place: { id: string; only?: string[]; across?: boolean }) => {
    setBrowse(null)
    setRestoring(false)
    if (placeKey(place) === view) return
    const now = graphEntry()
    // (a card that could not be read is no place to come back to)
    const known = Boolean(id && keptAcross(view))
    const trail = known ? [...now.trail, placeNow(view, now)] : id ? now.trail : []
    navigate(viewAddress(place.id, place.only), { state: entryState(trail, known ? now.linked + 1 : 0, undefined, place.across || place.id === id), keepScroll: Boolean(id) }) // (from card to card the page stays where it is)
  }, [navigate, id, view])

  const leaving = useRef('') // the entry left by Back: a second press waits until the browser is there
  useEffect(() => { leaving.current = '' }, [at, view])
  /** Back to a place of the path: in the browser's history when it is there, else in this entry's stead. */
  const backTo = useCallback((index: number) => {
    const now = graphEntry()
    const place = now.trail[index]
    if (!place || (leaving.current && leaving.current === now.at)) return
    setBrowse(null)
    const far = now.trail.length - index
    if (far <= now.linked) {
      leaving.current = now.at ?? ''
      window.setTimeout(() => { if (leaving.current === now.at) leaving.current = '' }, 1000)
      window.history.go(-far)
    } else navigate(viewAddress(place.id, place.only), { replace: true, state: entryState(now.trail.slice(0, index), 0, place.picks, place.across), keepScroll: true })
  }, [navigate])

  /** The list popup closed: the entry before it - the same card without it - or, not in the browser's history, in its stead. */
  const closeList = useCallback(() => {
    const now = graphEntry()
    if (!now.picks?.popup) return
    const last = now.trail[now.trail.length - 1]
    const same = Boolean(last && placeKey(last) === view)
    if (same && now.linked > 0) return backTo(now.trail.length - 1)
    window.history.replaceState(entryState(same ? now.trail.slice(0, -1) : now.trail, 0, { ...now.picks, popup: undefined }, now.across), '')
    setOver((n) => n + 1)
  }, [backTo, view])

  const reset = () => {
    setBrowse(null)
    navigate(placeAddress())
  }
  const openBrowse = (type: GraphNodeType | null = null) => setBrowse({ type })
  const browsing = !id || browse !== null
  const browseType = browse?.type ?? null
  const topLabel = labelOf(view)
  const backToGraph = id ? (
    <Button type="button" variant="outline" size="sm" onClick={() => setBrowse(null)} title="Back to the picture as you left it">
      <ArrowLeft aria-hidden="true" />Back to {topLabel ? (topLabel.length > 28 ? `${topLabel.slice(0, 27)}…` : topLabel) : 'the picture'}
    </Button>
  ) : null

  // 19-Dec: the trace search (its own search card); a new start / direction is a new history entry, an opened group
  // or the ranking's choice the same one
  if (trace) {
    return (
      <GraphTrace address={trace} onAddress={(next: TraceAddress, replace?: boolean) => navigate(traceAddressPath(next), { replace })}
        onExplore={() => {
          setBrowse(null)
          const last = lastPlace()
          navigate(last ? viewAddress(last.id, last.only) : placeAddress(), last ? { state: entryState(last.trail, 0, last.picks, last.across) } : {})
        }} />
    )
  }

  return (
    <>
      {/* the search card is above the graph (z-20), so its suggestion list opens over the graph */}
      <Card className="ui-scope relative z-20 flex flex-wrap items-start gap-x-4 gap-y-3 px-5 py-4 max-[760px]:px-3.5">
        <GraphSearch onPick={open} />
        {browsing && (
          // the period of the Browse lists (the picture itself has no period)
          <div className="flex flex-[0_0_180px] flex-col gap-1.5 max-[700px]:flex-[1_1_140px]">
            <label className={LABEL} htmlFor="graph-fy">Period</label>
            <select id="graph-fy" className={SELECT} value={fy} onChange={(event) => setFy(event.target.value)}>
              {FY_CHOICES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <div className={HINT}>Of the Browse lists</div>
          </div>
        )}
        {/* pt-[22px]: the height of a label and its gap, so the buttons line up with the fields */}
        <div className="flex flex-none gap-2 pt-[22px]">
          <Button type="button" variant={browsing ? 'secondary' : 'outline'} className="h-9" onClick={() => openBrowse()}
            aria-pressed={browsing && browseType === null} title="The lists: customers, products, categories, ...">
            <LayoutGrid aria-hidden="true" />Browse
          </Button>
          <Button type="button" variant="outline" className="h-9" onClick={reset} disabled={!id}
            title="Forget the path: back to the Browse start page">
            Reset
          </Button>
          <Button type="button" variant="outline" className="h-9" onClick={() => navigate(traceAddressPath(NO_TRACE))}
            title="Trace a serial, lot, supplier, work centre, order, claim, ticket or NC: where it came from, where it went">
            <GitBranch aria-hidden="true" />Trace
          </Button>
        </div>
      </Card>

      {restoring && !id ? null : !browsing ? (
        // 24-Dec: an error anywhere in the page part shows a message with Try again and Back, never a blank page
        <DrawingGuard resetKey={view} onRetry={() => {}}
          back={<Button type="button" variant="outline" size="sm" onClick={() => openBrowse()}>↩ Back to Browse</Button>}>
          <GraphConnections view={view} at={at} across={entry.across === true} trail={entry.trail} picks={entry.picks} onOpen={open} onBack={backTo} onList={openList} onCloseList={closeList}
            onBrowse={() => openBrowse()} choice={VIEW} />
        </DrawingGuard>
      ) : browseType ? (
        <BrowseList key={browseType} type={browseType} within={[]} fy={fy} onPick={open}
          onStart={() => openBrowse()} onWithin={() => {}} back={backToGraph} />
      ) : (
        <BrowseStart fy={fy} onList={(type) => openBrowse(type)} back={backToGraph} />
      )}
    </>
  )
}
