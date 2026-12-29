// The Knowledge graph's own notes in the browser history. 28-Dec (owner: "we don't want to control the user, they can go
// any place"): the page shows one PLACE at a time - a card in the middle with its connections around it - and every
// place the user goes to is one history entry (router.tsx). Its state keeps, under `graph`:
//  - trail: the places before it, the first one first (the path at the top), each with what was done there (picks);
//  - picks: what was done on THIS place (the search, the card selected, an open list popup): written at every
//    change, so the page's Back, the browser's Back and Forward and a page refresh show the place as it was left;
//  - linked: how many of the trail are the browser's entries directly before this one: Back then goes back in the
//    browser's history (one place back is the same place for both). The others are opened in this entry's stead.
// 28-Dec: an open list popup is an entry of its own: the same card again, its picks with `popup`. Back from a record picked in
// it opens it as it was left, the next Back closes it. The path at the top names each card once (pathOf).
// 28-Dec: a place is a card seen only for the cards the user came through (`only`, in the address too) or whole; whole after a
// path (`across`: Show connections) is a place of its own: Back from it is the related view it came from; one step in the path.
// Kept in history.state (not in memory): another tab has its own. The last place of this tab is kept too (sessionStorage):
// /graph alone (the menu) opens it again.
import { type AcrossPicks, NO_PICKS, viewKey } from './graphAcrossData'

/** A place the user came through: its card ('customer:14') and name, and what was done there. */
export interface GraphPlace {
  id: string
  label: string
  only?: string[] // the cards it was seen for (none: the whole card)
  across?: boolean // the user went from a path to the whole card here: the path narrows from here on
  picks?: AcrossPicks
}

export interface GraphEntry {
  at?: string // one id per entry made by the page (two entries of the same address are told apart)
  trail: GraphPlace[]
  linked: number
  across?: boolean
  picks?: AcrossPicks
}

const DEEP = 40 // how many places back are kept (the oldest are forgotten) ...
const PICKED = 12 // ... and how many of them with what was done there

const isObject = (value: unknown): value is Record<string, unknown> => Boolean(value) && typeof value === 'object' && !Array.isArray(value)

function isPicks(value: unknown): value is AcrossPicks {
  return isObject(value) && Array.isArray(value.found) && typeof value.find === 'string' && typeof value.selected === 'string'
    && (value.popup === undefined || isPopup(value.popup))
}

const isPopup = (value: unknown) => isObject(value) && [value.base, value.key, value.q].every((one) => typeof one === 'string')
  && typeof value.pages === 'number' && typeof value.top === 'number' && (value.most === undefined || typeof value.most === 'number')
  && (value.before === undefined || (isObject(value.before) && typeof value.before.pages === 'number' && typeof value.before.top === 'number'))

const isSteps = (value: unknown): value is string[] => Array.isArray(value) && value.every((one) => typeof one === 'string' && one.includes(':'))

function isPlace(value: unknown): value is GraphPlace {
  return isObject(value) && typeof value.id === 'string' && value.id.includes(':') && typeof value.label === 'string'
    && (value.only === undefined || isSteps(value.only)) && (value.picks === undefined || isPicks(value.picks))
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
    ...(kept.across === true ? { across: true } : {}),
    ...(isPicks(kept.picks) ? { picks: kept.picks } : {}),
  }
}

/** The name of a place: its card and the cards it is seen for. */
export const placeKey = (place: Pick<GraphPlace, 'id' | 'only'>): string => viewKey(place.id, place.only)

/** The path at the top: each card once in a row - with its list popup open, or whole after its related view, it is one step
 *  (at: its place in the trail, the last one of them: as it was left). now: the card shown (its id). */
export function pathOf(trail: GraphPlace[], now: string): { place: GraphPlace; at: number }[] {
  return trail.map((place, at) => ({ place, at })).filter(({ place, at }) => place.id !== (trail[at + 1]?.id ?? now))
}

let made = 0

/** The state of a new entry of the graph page (navigate's `state`). */
export function entryState(trail: GraphPlace[] = [], linked = 0, picks?: AcrossPicks, across = false): { graph: GraphEntry } {
  made += 1
  const kept = trail.slice(-DEEP)
  const places = kept.map((place, i) => (i >= kept.length - PICKED ? place : { id: place.id, label: place.label,
    ...(place.only?.length ? { only: place.only } : {}), ...(place.across ? { across: true } : {}),
    ...(place.picks?.popup ? { picks: { ...NO_PICKS, popup: place.picks.popup } } : {}) }))
  return { graph: { at: `${Date.now()}-${made}`, trail: places, linked: Math.min(linked, places.length), ...(across ? { across } : {}), ...(picks ? { picks } : {}) } }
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
      write({ ...picks, found: [] }) // too big to keep: without the cards the search added
    } catch {
      // the browser keeps nothing: Back shows the place as at first
    }
  }
}

// ---------- the last place of this tab ----------
const LAST_KEY = 'mi.graphPlace'

export type LastPlace = Omit<GraphPlace, 'label'> & { trail: GraphPlace[] }

/** The place shown last in this tab, with its path; null: none. (A list popup open there: closed - the menu opens the card.) */
export function lastPlace(): LastPlace | null {
  try {
    const kept: unknown = JSON.parse(window.sessionStorage.getItem(LAST_KEY) ?? 'null')
    if (!isObject(kept) || typeof kept.id !== 'string' || !kept.id.includes(':')) return null
    const trail: GraphPlace[] = Array.isArray(kept.trail) && kept.trail.every(isPlace) ? kept.trail : []
    const picks = isPicks(kept.picks) ? kept.picks : undefined
    const place = { id: kept.id, ...(isSteps(kept.only) && kept.only.length ? { only: kept.only } : {}), ...(kept.across === true ? { across: true } : {}) }
    const before = trail[trail.length - 1]
    if (picks?.popup && before && placeKey(before) === placeKey(place)) trail.pop()
    return { ...place, trail, ...(picks ? { picks: { ...picks, popup: undefined } } : {}) }
  } catch {
    return null // storage blocked or a broken value: the Browse start page
  }
}

/** Keeps the place shown now (null: none - Reset, sign-out). */
export function keepLastPlace(place: LastPlace | null): void {
  try {
    if (place) window.sessionStorage.setItem(LAST_KEY, JSON.stringify(place))
    else window.sessionStorage.removeItem(LAST_KEY)
  } catch {
    // storage full or blocked: the menu opens the Browse start page
  }
}
