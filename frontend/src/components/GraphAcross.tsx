// 22-Dec: Show connections in the side panel of the Knowledge graph (GraphConnections; the bands: graphAcrossData.ts).
// 28-Dec: the panel's list of the page's one picture, in 2D and 3D (GraphConnections).
// Everything linked to one card (its connections), per band: its name, how many are listed of how many, the net sales of the links
// listed when the reply has them, and the cards popping in one after another (Motion; nothing moves for people who
// asked for less motion). One click on a card (Space): its details; a double-click (Enter): its own connections.
// Nothing across: a short line, never an empty panel.
// 23-Dec: a band lists its first 5 cards ("5 of 14"); 28-Dec: "Show all 14" opens the whole band in the list popup
// (GraphListPopup), as the "+9 more" tile of the drawing does, and so does a click (Space, Enter) on a list (products by
// category, RFQs won / lost / open ...). A band with more than 5: a search box over ALL the connections (by name or code,
// asked on the server a moment after the last key; a late answer to an older text is ignored) - its results take the place of
// the bands until the box is empty; a click on one shows its details (and adds its card to the drawing).
import { ArrowLeftRight } from 'lucide-react'
import { motion } from 'motion/react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { wantsMotion } from '../charts/chartOption'
import { linkFact } from '../charts/graphLook'
import { shortIndian } from '../charts/pickChart'
import type { GraphNode } from '../types'
import { AuthError, problemText } from '../api'
import { ACROSS_STEP, type AcrossCard, type AcrossGroup, CATEGORY_CARD, canDrillAcross, findWords, isCategoryCard } from './graphAcrossData'
import { lookOf } from './graphData'
import LookDot from './LookDot'

const CAPTION = 'text-[10.5px] font-semibold tracking-[.07em] uppercase text-muted-foreground'
const LIST = 'overflow-hidden rounded-lg border border-border divide-y divide-border'
const CLICK_WAIT = 250 // ms: as the next band's list - a mouse click waits for a 2nd click (a double-click goes to its connections)
const FIND_WAIT = 250 // ms after the last key before the search asks
const FIND_MOST = 100 // letters (knowledge_graph.MAX_SEARCH_CHARS)
const EASE_OUT: [number, number, number, number] = [0.22, 1, 0.36, 1]

interface GraphAcrossProps {
  anchor: GraphNode // the card whose across is shown
  groups: AcrossGroup[]
  selectedId: string | null
  onPick: (id: string) => void
  onOpen: (id: string, keyboard?: boolean) => void
  onMore: (group: string) => void // all cards of one band: its list popup
  onFind: (q: string) => Promise<AcrossGroup[]> // every connection whose name or code holds the text, per band
  onFound: (group: string, card: AcrossCard) => void
  onOpenFound: (card: GraphNode) => void
  text: string // the text in the search box (kept with the place)
  onText: (text: string) => void
}

/** One card across: a click (Space) its details, a double-click (Enter) its own connections. */
function AcrossRow({ card, link, active, index, moving, onPick, onOpen }: { card: GraphNode; link: string; active: boolean;
  index: number; moving: boolean; onPick: (id: string) => void; onOpen: (id: string, keyboard?: boolean) => void }) {
  const timer = useRef(0)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const words = isCategoryCard(card.id) ? 'click to open it'
    : canDrillAcross(card) ? 'click for its details · double-click to see its connections' : 'click for its details'
  return (
    <motion.li data-selected={active || undefined} data-across-card={card.id}
      initial={moving ? { opacity: 0, x: 14, scale: 0.98 } : false} animate={{ opacity: 1, x: 0, scale: 1 }}
      transition={{ duration: 0.35, ease: EASE_OUT, delay: moving ? Math.min(index, 16) * 0.04 : 0 }}
      className={cn('flex items-baseline justify-between gap-2.5 px-3 py-1.5 text-[12.5px] transition-colors hover:bg-muted max-[700px]:flex-wrap',
        active && 'bg-primary-soft hover:bg-primary-soft')}>
      <span className="flex min-w-0 items-baseline gap-1.5">
        <LookDot look={lookOf(card)} className="translate-y-[3px]" />
        <button type="button" {...(isCategoryCard(card.id) ? { 'aria-haspopup': 'dialog' as const, 'data-opens-list': card.id.slice(CATEGORY_CARD.length) } : {})}
          aria-current={active ? 'true' : undefined}
          title={`${card.label}: ${words}`}
          onClick={(event) => {
            window.clearTimeout(timer.current)
            if (event.detail >= 2) return // the 2nd click of a double-click: the dblclick goes to its connections
            if (event.detail === 0 || isCategoryCard(card.id)) onPick(card.id)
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
function useFind(onFind: (q: string) => Promise<AcrossGroup[]>, text: string) {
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
  return { q, answer: answer?.q === q ? answer : null }
}

/** What a row says of its card: its link's numbers; a list card: how many cards, and their amount. */
function factOf({ node, edge }: AcrossCard): string {
  if (!isCategoryCard(node.id)) return linkFact(node, edge)
  return [node.sub, node.amount ? `INR ${shortIndian(node.amount)}` : ''].filter(Boolean).join(' · ')
}

/** One band: its name, how many are listed of how many, the net sales of the links listed, its cards. */
function Band({ group, start, moving, selectedId, onPick, onOpen, children }: { group: AcrossGroup; start: number; moving: boolean;
  selectedId: string | null; onPick: (card: AcrossCard) => void; onOpen: (card: AcrossCard, keyboard?: boolean) => void; children?: ReactNode }) {
  return (
    <section aria-label={group.title} className="mt-2 first:mt-0">
      <div className="mb-1 flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className="inline-flex items-center gap-1.5">
          {group.looks.map((look) => <LookDot key={look} look={look} />)}
          <span className={CAPTION}>{group.title}{group.link && group.link !== group.title ? ` · ${group.link}` : ''}</span>
        </span>
        <span className="text-[11.5px] text-muted-foreground tabular-nums">
          {group.all !== undefined ? group.all.toLocaleString('en-IN') : group.shown < group.total
            ? `${group.shown.toLocaleString('en-IN')} of ${group.total.toLocaleString('en-IN')}`
            : group.total.toLocaleString('en-IN')}
          {group.amount ? ` · INR ${shortIndian(group.amount)}` : ''}
        </span>
      </div>
      {group.within && (
        <div className="mb-1 text-[11.5px] text-muted-foreground">
          {group.within.words} in {group.within.categories.length.toLocaleString('en-IN')} {group.type === 'category' ? 'categories' : 'lists'} · click one to open it
        </div>
      )}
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

export default function GraphAcross({ anchor, groups, selectedId, onPick, onOpen, onMore, onFind, onFound,
  onOpenFound, text, onText }: GraphAcrossProps) {
  const [moving] = useState(wantsMotion)
  const count = groups.reduce((sum, group) => sum + group.cards.length, 0)
  const find = useFind(onFind, text)
  const searchable = groups.some((group) => group.within || group.total > ACROSS_STEP)
  const finding = searchable && find.q !== ''
  const starts = (list: AcrossGroup[], at: number) => list.slice(0, at).reduce((sum, group) => sum + group.cards.length, 0)
  return (
    <motion.section aria-label={`Connections of ${anchor.label}`} data-across=""
      initial={moving ? { opacity: 0, y: 10 } : false} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: EASE_OUT }}
      className="mt-4 rounded-lg border border-primary/25 bg-primary-soft/40 p-2.5">
      <div className="mb-1.5 flex items-center gap-2">
        <ArrowLeftRight aria-hidden="true" className="size-3.5 flex-none text-primary" />
        <div className={cn(CAPTION, 'min-w-0 flex-1 text-primary [overflow-wrap:anywhere]')}>Connections of {anchor.label}</div>
      </div>
      {!count ? (
        <div className="rounded-lg border border-dashed border-border px-3 py-2 text-[12.5px] text-muted-foreground" role="status">
          No connections for this card.
        </div>
      ) : (
        <>
          {searchable && (
            <input type="search" value={text} maxLength={FIND_MOST} aria-label={`Find a connection of ${anchor.label} by name or code`}
              placeholder={findWords(groups)} onChange={(event) => onText(event.target.value)}
              className="mb-2 h-8 w-full rounded-md border border-input bg-card px-2.5 text-[12.5px] text-foreground outline-none focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/15" />
          )}
          {finding ? (
            <div data-across-found="">
              <div className="mb-1.5 text-[11.5px] text-muted-foreground" role="status">
                {!find.answer ? 'Searching…' : find.answer.error ? '' : find.answer.groups.length ? 'Click a result for its details, double-click it for its connections'
                  : `No match for "${find.q}".`}
              </div>
              {find.answer?.error && <div className="text-[12px] text-destructive" role="alert">{find.answer.error}</div>}
              {find.answer?.groups.map((group, i, list) => (
                <Band key={group.key} group={group} start={starts(list, i)} moving={moving} selectedId={selectedId}
                  onPick={(card) => {
                    if (isCategoryCard(card.node.id)) onText('') // its cards take the results' place
                    onFound(group.key, card)
                  }}
                  onOpen={(card) => {
                    if (!isCategoryCard(card.node.id)) {
                      onOpenFound(card.node)
                      return
                    }
                    onText('')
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
              onPick={(card) => onPick(card.node.id)} onOpen={(card, keyboard) => onOpen(card.node.id, keyboard)}>
              {group.more > 0 && (
                <Button type="button" variant="outline" size="xs" className="mt-1.5 w-full border-dashed" onClick={() => onMore(group.key)}
                  aria-haspopup="dialog" data-opens-list={`${group.key}|`} aria-label={`Show all ${group.total}: ${group.title}`}>
                  Show all {group.total.toLocaleString('en-IN')}
                </Button>
              )}
            </Band>
          ))}
        </>
      )}
    </motion.section>
  )
}
