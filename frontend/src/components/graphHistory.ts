// The Knowledge graph's own notes in the browser history, 24-Dec (owner: "no raw material assigned ... add back button
// from there, because the main back came totally out - it should go to the previous page"). Each address of the chain
// is a history entry (router.tsx); its state keeps, under `graph`:
//  - from: the graph page this chain was opened from (its steps and top card's name; the connections shown there when
//    it was opened out of "Show connections"; that page's own `from`, so Back walks all the way home). It goes along
//    with every step of the same chain, so Back from the chain's first card knows where to return.
//  - shown: the connections shown on THIS entry when the user left it for a card across (or came back to it): the
//    browser's Back, and the page's Back, draw them again. Closed by the user: forgotten.
// Kept in history.state (not in memory): it follows Back / Forward and a page refresh, and another tab has none.
import type { GraphNode } from '../types'
import type { AcrossPicks } from './graphAcrossData'

/** The connections shown on a page: the card they are of, and what was done with them ("+5 more", a category ...). */
export interface GraphShown extends AcrossPicks {
  node: GraphNode
}

/** The graph page a chain was opened from. */
export interface GraphFrom {
  steps: string[]
  label: string // its top card's name ('' not known)
  shown?: GraphShown // the connections it showed then
  from?: GraphFrom // where that page was opened from
}

export interface GraphEntry {
  at?: string // one id per entry made by the page (two entries of the same address are told apart)
  from?: GraphFrom
  shown?: GraphShown
}

const DEEP = 12 // how many pages back are kept (the oldest are forgotten)

function isFrom(value: unknown): value is GraphFrom {
  const from = value as GraphFrom | null
  return Boolean(from) && typeof from === 'object' && Array.isArray(from?.steps) && from.steps.length > 0
    && from.steps.every((step) => typeof step === 'string')
}

function isShown(value: unknown): value is GraphShown {
  const shown = value as GraphShown | null
  return Boolean(shown) && typeof shown === 'object' && typeof shown?.node?.id === 'string' && typeof shown.node.type === 'string'
    && typeof shown.more === 'object' && Array.isArray(shown.found) && Array.isArray(shown.out) && typeof shown.category === 'string'
}

/** What this history entry keeps for the graph page ({}: nothing - an address opened directly, another page's entry). */
export function graphEntry(): GraphEntry {
  let state: unknown = null
  try {
    state = window.history.state
  } catch {
    state = null
  }
  const kept = state && typeof state === 'object' ? (state as { graph?: GraphEntry }).graph : undefined
  if (!kept || typeof kept !== 'object') return {}
  return {
    ...(typeof kept.at === 'string' ? { at: kept.at } : {}),
    ...(isFrom(kept.from) ? { from: kept.from } : {}),
    ...(isShown(kept.shown) ? { shown: kept.shown } : {}),
  }
}

/** `from` with at most DEEP pages behind it. */
function trimmed(from: GraphFrom | undefined, deep = DEEP): GraphFrom | undefined {
  if (!from || deep <= 0) return undefined
  const { from: before, ...own } = from
  const rest = trimmed(before, deep - 1)
  return rest ? { ...own, from: rest } : own
}

let made = 0

/** The state of a new entry of the graph page (navigate's `state`). */
export function entryState(from?: GraphFrom, shown?: GraphShown): { graph: GraphEntry } {
  made += 1
  const kept = trimmed(from)
  return { graph: { at: `${Date.now()}-${made}`, ...(kept ? { from: kept } : {}), ...(shown ? { shown } : {}) } }
}

/** Keeps (null: forgets) the connections shown on the entry the user is on now; its address and the rest stay. */
export function keepShown(shown: GraphShown | null): void {
  const now = graphEntry()
  if (!shown && !now.shown) return
  const { shown: _before, ...rest } = now
  const write = (kept: GraphShown | null) => {
    const state = window.history.state && typeof window.history.state === 'object' ? window.history.state as Record<string, unknown> : {}
    window.history.replaceState({ ...state, graph: kept ? { ...rest, shown: kept } : rest }, '')
  }
  try {
    write(shown)
  } catch {
    try {
      write(shown ? { node: shown.node, more: {}, found: [], out: [], category: '' } : null) // too big to keep: the card alone
    } catch {
      // the browser keeps nothing: Back shows the chain without its connections
    }
  }
}
