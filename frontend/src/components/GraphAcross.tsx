// 22-Dec: Show connections in the side panel of the Knowledge graph's 3D view (GraphGuided; the bands: graphAcrossData.ts).
// Everything linked to one card (its connections), per band: its name, how many are listed of how many, the net sales of the links
// listed when the reply has them, and the cards popping in one after another (Motion; nothing moves for people who
// asked for less motion). One click on a card (Space): its details; a double-click (Enter): a new chain from it -
// only a card a chain can start from (not a document page). Loading: a spinner line; an error: the page's error box
// with Try again; nothing across: a short line, never an empty panel.
// 23-Dec: a band lists its first 5 cards ("5 of 14"); "Show 5 more" adds the next ones, in step with the "+5 more"
// tile of the drawing. A band with more than 5: a search box over ALL the connections (by name or code, asked on the
// server a moment after the last key; a late answer to an older text is ignored) - its results take the place of the
// bands until the box is empty; a click on one adds its card to the drawing and shows its details. A band has at
// most 25 cards (the drawing's too): then a short line points to the search. A card's many products come by category
// first: a click (Space, Enter) on one opens its products in the band's place, "All categories" goes back.
import { ArrowLeftRight, ChevronLeft, CircleAlert, MousePointerClick, X } from 'lucide-react'
import { motion } from 'motion/react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import { wantsMotion } from '../charts/chartOption'
import { linkFact } from '../charts/graphLook'
import { shortIndian } from '../charts/pickChart'
import type { GraphNode } from '../types'
import { AuthError, problemText } from '../api'
import { ACROSS_STEP, type AcrossCard, type AcrossGroup, canStartChain, findWords, isCategoryCard, productWords, searchWords } from './graphAcrossData'
import { TYPE_COLOURS } from './graphData'

const CAPTION = 'text-[10.5px] font-semibold tracking-[.07em] uppercase text-muted-foreground'
const ERROR_BOX = 'flex items-start gap-2 rounded-lg border border-destructive/20 bg-danger-soft px-3.5 py-2.5 text-[13px] leading-snug text-destructive'
const LIST = 'overflow-hidden rounded-lg border border-border divide-y divide-border'
const CLICK_WAIT = 250 // ms: as the next band's list - a mouse click waits for a 2nd click (a double-click starts a chain)
const FIND_WAIT = 250 // ms after the last key before the search asks
const FIND_MOST = 100 // letters (knowledge_graph.MAX_SEARCH_CHARS)
const EASE_OUT: [number, number, number, number] = [0.22, 1, 0.36, 1]

interface GraphAcrossProps {
  anchor: GraphNode // the card whose across is shown
  groups: AcrossGroup[] | null // null: not read yet
  busy: boolean
  error: string
  selectedId: string | null
  onPick: (id: string) => void
  onOpen: (id: string, keyboard?: boolean) => void
  onRetry: () => void
  onClose: () => void
  onMore: (group: string) => void // the next cards of one band
  opening: string // the category whose products are being read ('': none)
  openError: string
  onAllCategories: () => void // back to the categories
  onFind: (q: string) => Promise<AcrossGroup[]> // every connection whose name or code holds the text, per band
  onFound: (group: string, card: AcrossCard) => void
  onOpenFound: (card: GraphNode) => void
}

/** One card across: a click (Space) its details, a double-click (Enter) a new chain from it. */
function AcrossRow({ card, link, active, index, moving, onPick, onOpen }: { card: GraphNode; link: string; active: boolean;
  index: number; moving: boolean; onPick: (id: string) => void; onOpen: (id: string, keyboard?: boolean) => void }) {
  const timer = useRef(0)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const starts = canStartChain(card)
  const words = isCategoryCard(card.id) ? 'click to see its products'
    : starts ? 'click for its details · double-click to start a new chain here' : 'click for its details'
  return (
    <motion.li data-selected={active || undefined} data-across-card={card.id}
      initial={moving ? { opacity: 0, x: 14, scale: 0.98 } : false} animate={{ opacity: 1, x: 0, scale: 1 }}
      transition={{ duration: 0.35, ease: EASE_OUT, delay: moving ? Math.min(index, 16) * 0.04 : 0 }}
      className={cn('flex items-baseline justify-between gap-2.5 px-3 py-1.5 text-[12.5px] transition-colors hover:bg-muted max-[700px]:flex-wrap',
        active && 'bg-primary-soft hover:bg-primary-soft')}>
      <span className="flex min-w-0 items-baseline gap-1.5">
        <span aria-hidden="true" className="inline-block size-2 flex-none translate-y-[-1px] rounded-full" style={{ background: TYPE_COLOURS[card.type] }} />
        <button type="button" aria-current={active ? 'true' : undefined}
          title={`${card.label}: ${words}`}
          onClick={(event) => {
            window.clearTimeout(timer.current)
            if (event.detail >= 2) return // the 2nd click of a double-click: the dblclick starts the chain
            if (event.detail === 0) onPick(card.id)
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
      </span>
      <span className="text-right text-xs text-muted-foreground tabular-nums [overflow-wrap:anywhere]">{link}</span>
    </motion.li>
  )
}

/** The search over all the connections: the text, and the answer to the last text asked (null: none yet). */
function useFind(onFind: (q: string) => Promise<AcrossGroup[]>) {
  const [text, setText] = useState('')
  const [answer, setAnswer] = useState<{ q: string; groups: AcrossGroup[]; error: string } | null>(null)
  const q = text.trim()
  useEffect(() => {
    if (!q) return
    let gone = false // another text (or closed) since: the answer is not wanted any more
    const timer = window.setTimeout(() => {
      onFind(q)
        .then((found) => { if (!gone) setAnswer({ q, groups: found, error: '' }) })
        .catch((err) => {
          if (!gone && !(err instanceof AuthError)) setAnswer({ q, groups: [], error: problemText(err, 'The search could not be done - please try again.') })
        })
    }, FIND_WAIT)
    return () => {
      gone = true
      window.clearTimeout(timer)
    }
  }, [q, onFind])
  return { text, setText, q, answer: answer?.q === q ? answer : null }
}

/** What a row says of its card: its link's numbers; a category card: how many products, and their net sales. */
function factOf({ node, edge }: AcrossCard): string {
  if (!isCategoryCard(node.id)) return linkFact(node, edge)
  return [node.sub, node.amount ? `INR ${shortIndian(node.amount)}` : ''].filter(Boolean).join(' · ')
}

/** One band: its name, how many are listed of how many, the net sales of the links listed, its cards. */
function Band({ group, start, moving, selectedId, onPick, onOpen, before, children }: { group: AcrossGroup; start: number; moving: boolean;
  selectedId: string | null; onPick: (card: AcrossCard) => void; onOpen: (card: AcrossCard, keyboard?: boolean) => void; before?: ReactNode; children?: ReactNode }) {
  return (
    <section aria-label={group.title} data-by-category={group.within ? '' : undefined} className="mt-2 first:mt-0">
      <div className="mb-1 flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="inline-block size-2 rounded-full" style={{ background: TYPE_COLOURS[group.type] }} />
          <span className={CAPTION}>{group.title}{group.link && group.link !== group.title ? ` · ${group.link}` : ''}</span>
        </span>
        <span className="text-[11.5px] text-muted-foreground tabular-nums">
          {group.shown < group.total
            ? `${group.shown.toLocaleString('en-IN')} of ${group.total.toLocaleString('en-IN')}`
            : group.total.toLocaleString('en-IN')}
          {group.amount ? ` · INR ${shortIndian(group.amount)}` : ''}
        </span>
      </div>
      {before}
      <ul className={cn(LIST, 'm-0 list-none bg-card p-0')}>
        {group.cards.map((card, i) => (
          <AcrossRow key={card.node.id} card={card.node} link={factOf(card)} active={card.node.id === selectedId}
            index={start + i} moving={moving} onPick={() => onPick(card)} onOpen={(_id, keyboard) => onOpen(card, keyboard)} />
        ))}
      </ul>
      {children}
    </section>
  )
}

export default function GraphAcross({ anchor, groups, busy, error, selectedId, onPick, onOpen, onRetry, onClose, onMore, opening, openError,
  onAllCategories, onFind, onFound, onOpenFound }: GraphAcrossProps) {
  const [moving] = useState(wantsMotion)
  const count = groups?.reduce((sum, group) => sum + group.cards.length, 0) ?? 0
  const find = useFind(onFind)
  const searchable = Boolean(groups?.some((group) => group.within || group.total > ACROSS_STEP))
  // a category opened or closed takes the pressed button away: the keyboard goes on from the band's first button
  const box = useRef<HTMLElement>(null)
  const openNow = groups?.find((group) => group.within)?.within?.open ?? ''
  const openBefore = useRef(openNow)
  useEffect(() => {
    if (openBefore.current === openNow) return
    openBefore.current = openNow
    if (document.activeElement === document.body) box.current?.querySelector<HTMLElement>('[data-by-category] button')?.focus()
  }, [openNow])
  const finding = searchable && find.q !== ''
  const starts = (list: AcrossGroup[], at: number) => list.slice(0, at).reduce((sum, group) => sum + group.cards.length, 0)
  return (
    <motion.section ref={box} aria-label={`Connections of ${anchor.label}`} data-across=""
      initial={moving ? { opacity: 0, y: 10 } : false} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: EASE_OUT }}
      className="mt-4 rounded-lg border border-primary/25 bg-primary-soft/40 p-2.5">
      <div className="mb-1.5 flex items-center gap-2">
        <ArrowLeftRight aria-hidden="true" className="size-3.5 flex-none text-primary" />
        <div className={cn(CAPTION, 'min-w-0 flex-1 text-primary [overflow-wrap:anywhere]')}>Connections of {anchor.label}</div>
        <Button type="button" variant="ghost" size="icon-sm" className="size-6" onClick={onClose} aria-label="Close the connections" title="Back to chain: hide the connections, the chain's cards come back">
          <X aria-hidden="true" />
        </Button>
      </div>
      {error ? (
        <div className={ERROR_BOX} role="alert">
          <CircleAlert aria-hidden="true" className="mt-px size-4 flex-none" />
          <span className="flex-1">{error}</span>
          <Button type="button" variant="outline" size="xs" onClick={onRetry}>Try again</Button>
        </div>
      ) : busy || !groups ? (
        <div className="flex items-center gap-2 px-1 py-2 text-[12.5px] text-muted-foreground" role="status">
          <Spinner />Reading the connections of {anchor.label}…
        </div>
      ) : !count ? (
        <div className="rounded-lg border border-dashed border-border px-3 py-2 text-[12.5px] text-muted-foreground" role="status">
          No connections for this card.
        </div>
      ) : (
        <>
          {opening && (
            <div className="mb-2 flex items-center gap-2 text-[12.5px] text-muted-foreground" role="status">
              <Spinner />Opening {opening}…
            </div>
          )}
          {openError && <div className="mb-2 text-[12px] text-destructive" role="alert">{openError}</div>}
          <div className="mb-2 flex items-center gap-1 text-[11.5px] text-muted-foreground">
            <MousePointerClick aria-hidden="true" className="size-3 flex-none" />
            Click a card for its details · double-click to start a new chain there
          </div>
          {searchable && (
            <input type="search" value={find.text} maxLength={FIND_MOST} aria-label={`Find a connection of ${anchor.label} by name or code`}
              placeholder={findWords(groups)} onChange={(event) => find.setText(event.target.value)}
              className="mb-2 h-8 w-full rounded-md border border-input bg-card px-2.5 text-[12.5px] text-foreground outline-none focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15" />
          )}
          {finding ? (
            <div data-across-found="">
              <div className="mb-1.5 text-[11.5px] text-muted-foreground" role="status">
                {!find.answer ? 'Searching…' : find.answer.error ? '' : find.answer.groups.length ? 'Click a result to add it to the drawing'
                  : `No match for "${find.q}".`}
              </div>
              {find.answer?.error && <div className="text-[12px] text-destructive" role="alert">{find.answer.error}</div>}
              {find.answer?.groups.map((group, i, list) => (
                <Band key={group.key} group={group} start={starts(list, i)} moving={moving} selectedId={selectedId}
                  onPick={(card) => {
                    if (isCategoryCard(card.node.id)) find.setText('') // its products take the results' place
                    onFound(group.key, card)
                  }}
                  onOpen={(card) => {
                    if (!isCategoryCard(card.node.id)) {
                      onOpenFound(card.node)
                      return
                    }
                    find.setText('')
                    onFound(group.key, card)
                  }}>
                  {group.shown < group.total && (
                    <div className="mt-1 text-[11.5px] text-muted-foreground">Type more of the name to narrow it</div>
                  )}
                </Band>
              ))}
            </div>
          ) : groups.filter((group) => group.cards.length > 0).map((group, i, list) => (
            <Band key={group.key} group={group} start={starts(list, i)} moving={moving} selectedId={selectedId}
              onPick={(card) => onPick(card.node.id)} onOpen={(card, keyboard) => onOpen(card.node.id, keyboard)}
              before={group.within && (group.within.open ? (
                <Button type="button" variant="outline" size="xs" className="mb-1.5" onClick={onAllCategories}
                  title={`Back to the ${group.within.categories.length} categories of its ${productWords(group.within.products)}`}>
                  <ChevronLeft aria-hidden="true" />All categories
                </Button>
              ) : (
                <div className="mb-1 text-[11.5px] text-muted-foreground">
                  {productWords(group.within.products)} in {group.within.categories.length.toLocaleString('en-IN')} categories · click one to see its products
                </div>
              ))}>
              {group.more > 0 ? (
                <Button type="button" variant="outline" size="xs" className="mt-1.5 w-full border-dashed" onClick={() => onMore(group.key)}
                  aria-label={`Show ${group.more} more: ${group.title}`}>
                  Show {group.more} more
                </Button>
              ) : group.left > 0 && (
                <div className="mt-1 text-[11.5px] text-muted-foreground" data-across-left="">{searchWords(group.left)}</div>
              )}
            </Band>
          ))}
        </>
      )}
    </motion.section>
  )
}
