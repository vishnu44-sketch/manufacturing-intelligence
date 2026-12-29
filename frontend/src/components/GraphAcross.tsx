// The connections of the card in the middle, in the side panel of the Knowledge graph (GraphConnections), 2D and 3D. 28-Dec
// (owner: "too many, not able to see"): one row for each group, as in the drawing (graphAcrossData.groupCard): its name and
// how many; a click (Space, Enter) opens all of them in the list popup. A group of one record is that record: a click its
// details, a double-click (Enter) goes inside. The rows pop in one after another (Motion; not for people who asked for less).
// With a long list: a search box over ALL the connections (by name or code, asked on the server a moment after the last key;
// a late answer to an older text is ignored) - its results take the rows' place until the box is empty; a click on one shows
// its details. Nothing across: a short line, never an empty panel.
import { ArrowLeftRight } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { wantsMotion } from '../charts/chartOption'
import { fullStop, linkFact } from '../charts/graphLook'
import type { GraphNode, GraphNodeReply } from '../types'
import { AuthError, problemText } from '../api'
import { type AcrossCard, type AcrossGroup, LIST_CARD, canDrillAcross, findWords, isListCard } from './graphAcrossData'
import { lookOf } from './graphData'
import LookDot from './LookDot'

const CAPTION = 'text-[10.5px] font-semibold tracking-[.07em] uppercase text-muted-foreground'
const LIST = 'overflow-hidden rounded-lg border border-border divide-y divide-border'
const CLICK_WAIT = 250 // ms: as the next band's list - a mouse click waits for a 2nd click (a double-click goes to its connections)
const FIND_WAIT = 250 // ms after the last key before the search asks
const LONG = 5 // records of a group: more, and there is a search box
const FIND_MOST = 100 // letters (knowledge_graph.MAX_SEARCH_CHARS)
const EASE_OUT: [number, number, number, number] = [0.22, 1, 0.36, 1]

interface GraphAcrossProps {
  anchor: GraphNode // the card whose across is shown
  only?: string // the names of the cards it is narrowed to
  more?: boolean // Show connections is offered
  leftOut?: NonNullable<GraphNodeReply['left_out']> // the groups that cannot be narrowed to them
  groups: AcrossGroup[]
  cards: AcrossCard[] // the one card of each group, in the same order
  selectedId: string | null
  onPick: (id: string) => void
  onOpen: (id: string, keyboard?: boolean) => void
  onFind: (q: string) => Promise<AcrossGroup[]> // every connection whose name or code holds the text, per group
  onFound: (group: string, card: AcrossCard) => void
  onOpenFound: (card: GraphNode) => void
  text: string // the text in the search box (kept with the place)
  onText: (text: string) => void
  onPoint?: (id: string | null) => void // the row under the mouse or with the keyboard's focus: its line in the drawing is stronger
}

/** One row: a list (a click opens it) or a record (a click, Space: its details, a double-click, Enter: its own connections). */
function AcrossRow({ card, link, note, active, index, moving, onPick, onOpen, onPoint }: { card: GraphNode; link: string; note?: string; active: boolean;
  index: number; moving: boolean; onPoint?: (id: string | null) => void; onPick: (id: string) => void; onOpen: (id: string, keyboard?: boolean) => void }) {
  const timer = useRef(0)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const words = isListCard(card.id) ? 'click to open the list'
    : canDrillAcross(card) ? 'click for its details · double-click to go inside' : 'click for its details'
  return (
    <motion.li title={note} data-selected={active || undefined} data-across-card={card.id}
      onMouseEnter={() => onPoint?.(card.id)} onMouseLeave={() => onPoint?.(null)} onFocus={() => onPoint?.(card.id)} onBlur={() => onPoint?.(null)}
      initial={moving ? { opacity: 0, x: 14, scale: 0.98 } : false} animate={{ opacity: 1, x: 0, scale: 1 }}
      transition={{ duration: 0.35, ease: EASE_OUT, delay: moving ? Math.min(index, 16) * 0.04 : 0 }}
      className={cn('flex items-baseline justify-between gap-2.5 px-3 py-1.5 text-[12.5px] transition-colors hover:bg-muted max-[700px]:flex-wrap',
        active && 'bg-primary-soft hover:bg-primary-soft')}>
      <span className="flex min-w-0 items-baseline gap-1.5">
        <LookDot look={lookOf(card)} className="translate-y-[3px]" />
        <button type="button" {...(isListCard(card.id) ? { 'aria-haspopup': 'dialog' as const, 'data-opens-list': card.id.slice(LIST_CARD.length) } : {})}
          aria-current={active ? 'true' : undefined}
          title={`${card.label}: ${words}`}
          onClick={(event) => {
            window.clearTimeout(timer.current)
            if (event.detail >= 2) return // the 2nd click of a double-click: the dblclick goes to its connections
            if (event.detail === 0 || isListCard(card.id)) onPick(card.id)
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
      <span className="text-right text-xs text-muted-foreground tabular-nums">{link}</span>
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

/** The search's results of one group: its name, how many, and the records found. */
function Found({ group, start, moving, selectedId, onPick, onOpen }: { group: AcrossGroup; start: number; moving: boolean;
  selectedId: string | null; onPick: (card: AcrossCard) => void; onOpen: (card: AcrossCard) => void }) {
  const [count, total] = [group.cards.length, group.total]
  return (
    <section aria-label={group.title} className="mt-2 first:mt-0">
      <div className="mb-1 flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className="inline-flex items-center gap-1.5">
          {group.looks.map((look) => <LookDot key={look} look={look} />)}
          <span className={CAPTION}>{group.title}</span>
        </span>
        <span className="text-[11.5px] text-muted-foreground tabular-nums">{count < total ? `${count} of ` : ''}{total.toLocaleString('en-IN')}</span>
      </div>
      <ul className={cn(LIST, 'm-0 list-none bg-card p-0')}>
        {group.cards.map((card, i) => (
          <AcrossRow key={card.node.id} card={card.node} link={card.node.line ?? linkFact(card.node, card.edge)} active={card.node.id === selectedId}
            index={start + i} moving={moving} onPick={() => onPick(card)} onOpen={() => onOpen(card)} />
        ))}
      </ul>
      {count < total && <div className="mt-1 text-[11.5px] text-muted-foreground">Type more of the name to narrow it</div>}
    </section>
  )
}

export default function GraphAcross({ anchor, only = '', more = false, leftOut = [], groups, cards, selectedId, onPick, onOpen, onFind, onFound,
  onOpenFound, text, onText, onPoint }: GraphAcrossProps) {
  const [moving] = useState(wantsMotion)
  const find = useFind(onFind, text)
  const searchable = groups.some((group) => group.total > LONG)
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
      {!cards.length ? (
        <div className="rounded-lg border border-dashed border-border px-3 py-2 text-[12.5px] text-muted-foreground" role="status">
          {only ? `${fullStop(`Nothing of ${anchor.label} is linked to ${only}`)}${more ? ' Show connections has everything about it.' : ''}` : 'No connections for this card.'}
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
                {!find.answer ? 'Searching…' : find.answer.error ? '' : find.answer.groups.length ? 'Click a result for its details, double-click it to go inside'
                  : `No match for "${find.q}".`}
              </div>
              {find.answer?.error && <div className="text-[12px] text-destructive" role="alert">{find.answer.error}</div>}
              {find.answer?.groups.map((group, i, list) => (
                <Found key={group.key} group={group} start={starts(list, i)} moving={moving} selectedId={selectedId}
                  onPick={(card) => onFound(group.key, card)}
                  onOpen={(card) => (isListCard(card.node.id) ? onFound(group.key, card) : onOpenFound(card.node))} />
              ))}
            </div>
          ) : (
            <ul className={cn(LIST, 'm-0 list-none bg-card p-0')}>
              {cards.map(({ node }, i) => (
                <AcrossRow key={groups[i].key} card={node} link={node.line ?? ''} note={groups[i].same ? 'The same for everyone' : undefined}
                  active={node.id === selectedId} index={i} moving={moving} onPick={onPick} onOpen={onOpen} onPoint={onPoint} />
              ))}
            </ul>
          )}
        </>
      )}
      {leftOut.length > 0 && (
        <div data-left-out="" className="mt-2 text-[11.5px] text-muted-foreground" title={leftOut.map((one) => one.why).join('\n')}>
          {leftOut.length === 1 ? leftOut[0].why : `Not shown: ${leftOut.map((one) => one.name).join(', ')}`}
        </div>
      )}
    </motion.section>
  )
}
