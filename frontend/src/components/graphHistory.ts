// The Knowledge graph's own notes in the browser history. 28-Dec (owner: "we don't want to control the user, they can go
// any place"): the page shows one PLACE at a time - a card in the middle with its connections around it - and every
// place the user goes to is one history entry (router.tsx). Its state keeps, under `graph`:
//  - trail: the places before it, the first one first (the path at the top), each with what was done there (picks);
//  - picks: what was done on THIS place (an open list, more cards, the search, the card selected): written at every
//    change, so the page's Back, the browser's Back and Forward and a page refresh show the place as it was left;
//  - linked: how many of the trail are the browser's entries directly before this one: Back then goes back in the
//    browser's history (one place back is the same place for both). The others are opened in this entry's stead.
// Kept in history.state (not in memory): another tab has its own. The last place of this tab is kept too (sessionStorage):
// /graph alone (the menu) opens it again.
import type { AcrossPicks } from './graphAcrossData'

/** A place the user came through: its card ('customer:14') and name, and what was done there. */
export interface GraphPlace {
  id: string
  label: string
  picks?: AcrossPicks
}

export interface GraphEntry {
  at?: string // one id per entry made by the page (two entries of the same address are told apart)
  trail: GraphPlace[]
  linked: number
  picks?: AcrossPicks
}

const DEEP = 40 // how many places back are kept (the oldest are forgotten) ...
const PICKED = 12 // ... and how many of them with what was done there

const isObject = (value: unknown): value is Record<string, unknown> => Boolean(value) && typeof value === 'object' && !Array.isArray(value)

function isPicks(value: unknown): value is AcrossPicks {
  return isObject(value) && isObject(value.more) && Array.isArray(value.found) && Array.isArray(value.out) && isObject(value.open)
    && typeof value.find === 'string' && typeof value.selected === 'string'
}

function isPlace(value: unknown): value is GraphPlace {
  return isObject(value) && typeof value.id === 'string' && value.id.includes(':') && typeof value.label === 'string'
    && (value.picks === undefined || isPicks(value.picks))
}

/** What this history entry keeps for the graph page (nothing: an address opened directly, another page's entry). */
export function graphEntry(): GraphEntry {
  let state: unknown = null
  try {
    state = window.history.state
  } catch {
    state = null
  }
  const kept = isObject(state) ? state.graph : undefined
  if (!isObject(kept) || !Array.isArray(kept.trail) || !kept.trail.every(isPlace)) return { trail: [], linked: 0 }
  return {
    ...(typeof kept.at === 'string' ? { at: kept.at } : {}),
    trail: kept.trail,
    linked: typeof kept.linked === 'number' ? Math.max(0, Math.min(kept.linked, kept.trail.length)) : 0,
    ...(isPicks(kept.picks) ? { picks: kept.picks } : {}),
  }
}

let made = 0

/** The state of a new entry of the graph page (navigate's `state`). */
export function entryState(trail: GraphPlace[] = [], linked = 0, picks?: AcrossPicks): { graph: GraphEntry } {
  made += 1
  const kept = trail.slice(-DEEP)
  const places = kept.map((place, i) => (i < kept.length - PICKED ? { id: place.id, label: place.label } : place))
  return { graph: { at: `${Date.now()}-${made}`, trail: places, linked: Math.min(linked, places.length), ...(picks ? { picks } : {}) } }
}

/** Keeps what was done on the place shown now on its entry (at: only while the browser is still on that one). */
export function keepPicks(at: string, picks: AcrossPicks): void {
  const now = graphEntry()
  if (!at || now.at !== at) return
  const last = lastPlace()
  if (last) keepLastPlace({ ...last, picks })
  const write = (kept: AcrossPicks) => {
    const state = isObject(window.history.state) ? window.history.state : {}
    window.history.replaceState({ ...state, graph: { ...now, picks: kept } }, '')
  }
  try {
    write(picks)
  } catch {
    try {
      write({ ...picks, found: [], out: [] }) // too big to keep: without the cards the search added
    } catch {
      // the browser keeps nothing: Back shows the place as at first
    }
  }
}

// ---------- the last place of this tab ----------
const LAST_KEY = 'mi.graphPlace'

/** The place shown last in this tab, with its path; null: none. */
export function lastPlace(): { id: string; trail: GraphPlace[]; picks?: AcrossPicks } | null {
  try {
    const kept: unknown = JSON.parse(window.sessionStorage.getItem(LAST_KEY) ?? 'null')
    if (!isObject(kept) || typeof kept.id !== 'string' || !kept.id.includes(':')) return null
    return { id: kept.id, trail: Array.isArray(kept.trail) && kept.trail.every(isPlace) ? kept.trail : [],
      ...(isPicks(kept.picks) ? { picks: kept.picks } : {}) }
  } catch {
    return null // storage blocked or a broken value: the Browse start page
  }
}

/** Keeps the place shown now (null: none - Reset, sign-out). */
export function keepLastPlace(place: { id: string; trail: GraphPlace[]; picks?: AcrossPicks } | null): void {
  try {
    if (place) window.sessionStorage.setItem(LAST_KEY, JSON.stringify(place))
    else window.sessionStorage.removeItem(LAST_KEY)
  } catch {
    // storage full or blocked: the menu opens the Browse start page
  }
}
