// 24-Dec (owner: "click a number, get a question in the chat box"): while the page assistant's panel is open, a click on
// a number tile, a card, a chart point or a graph card writes a question about it into the panel's text box
// (components/PageHelpWidget.tsx). Nothing is sent, no AI call is made; while the panel is closed nothing listens.
// How a thing on a page takes part - one of:
//   {...askAbout({ name, value })}  on a tile or a card (a data-ask attribute, read by ONE click listener on the document);
//                                   data-ask-item="..." on a box around tiles names what they are about ('' = nothing)
//   onAsk on charts/EChart.tsx      a chart point / bar / slice (charts/chartAsk.ts makes the words)
//   offerAsk(about)                 a card drawn on a canvas (the Knowledge graph, the pump's 3D model)
// The click itself goes on as before: the listener only reads it. Buttons, fields and links inside a card are left alone.
import { type RefObject, useEffect, useRef } from 'react'
import { cleanText } from '@/lib/cleanText'
import './pageHelpClick.css'
import type { PageHelpContext, PageHelpPage } from './pageHelpApi'
import { pageName } from './pageHelpChats'

/** What was clicked, in the words and the formatting on the screen. */
export interface AskAbout {
  item?: string // the machine, part, card ... it belongs to (else the box's data-ask-item, else the page's own selection)
  name?: string // a number: its name ...
  value?: string // ... and its value with its unit; with `card`: a short remark in brackets
  missing?: boolean // the value is not there ("No verified data", "Data unavailable")
  chart?: string // a chart: its title, `at` the period / category clicked, `value` what it shows there
  at?: string
  card?: string // a card of its own, e.g. "the customer Northern Tech"
  text?: string // a sentence shown on the page
}

/** The attribute of a clickable tile or card. */
export function askAbout(about: AskAbout): { 'data-ask': string } {
  return { 'data-ask': JSON.stringify(about) }
}

const EVENT = 'page-help-ask'

/** Offers a question for something without an element of its own (a canvas); from: the element it is drawn in. */
export function offerAsk(about: AskAbout | null | undefined, from: EventTarget = document): void {
  if (about) from.dispatchEvent(new CustomEvent(EVENT, { bubbles: true, detail: about }))
}

/** The pages whose numbers can be clicked. */
export const CLICK_PAGES: ReadonlySet<PageHelpPage> = new Set<PageHelpPage>(['lifecycle', 'maintenance', 'cost', 'graph'])

// ------------------------------------------------------------------------------------------------ the question

const short = (text: unknown, most: number) => {
  const words = cleanText(String(text ?? '')).replace(/\bsample data\b/gi, 'data').replace(/[\s.:]+$/, '')
  return words.length > most ? `${words.slice(0, most - 1).trimEnd()}…` : words
}

/** "Win rate" -> "win rate"; "RFQs", "STEP file", "L-01" stay. */
export const small = (text: string) => (/^[A-Z][a-z]/.test(text) ? text[0].toLowerCase() + text.slice(1) : text)

/** "Flagged runs" are, "Win rate" is ("Cost for 3 pumps" is: the words after for / of / in ... do not count). */
export function isOrAre(name: string): 'is' | 'are' {
  const head = name.split(/\s+(?:for|per|on|with|of|in|by|at|from|so)\s+|\s*[(,·]/i)[0].trim()
  return /[^su]s$/i.test(head.split(/\s+/).pop() ?? '') ? 'are' : 'is'
}

/** The item on screen, from what the page told the assistant (pageHelp.tsx). */
export function itemOnPage(page: PageHelpPage, context: PageHelpContext): string {
  const s = (context.selection ?? {}) as Record<string, unknown>
  const word = (v: unknown) => (typeof v === 'string' || typeof v === 'number' ? String(v) : '')
  if (page === 'lifecycle') {
    const product = word(s.product_name) || word(s.product) || small(word(s.scope))
    const stage = s.stage ? word(context.title).split(' - ')[1] ?? '' : ''
    return [short(product, 90), stage ? `${stage} stage` : ''].filter(Boolean).join(', ')
  }
  if (page === 'maintenance') return s.run ? `run ${word(s.run)}` : s.machine ? `machine ${word(s.machine)}` : ''
  if (page === 'cost') {
    const part = word(s.part)
    return part === 'new design' ? 'the new design' : [word(s.pump), part].filter(Boolean).join(', ')
  }
  return ''
}

const COMPARE = 'How does this compare with the rest of the chart?'

/** The question for the text box: the page, the item, the number's name and its value; '' when there is nothing to ask. */
export function questionFor(page: PageHelpPage, context: PageHelpContext, about: AskAbout, most = 400): string {
  const item = short(about.item ?? itemOnPage(page, context), 120)
  const place = [pageName(page, context.title), item].filter(Boolean).join(', ')
  const value = short(about.value, 110)
  let words = ''
  if (about.card) words = `Tell me about ${short(about.card, 120)}${value ? ` (${value})` : ''}.`
  else if (about.chart) {
    if (value && about.at) words = `the chart "${short(about.chart, 80)}" shows ${value} for ${short(about.at, 60)}. ${COMPARE}`
  } else if (about.text) words = `"${short(about.text, 170)}". What does this mean?`
  else if (about.name) {
    const name = small(short(about.name, 90))
    if (about.missing) words = `there is no value for ${name}${value ? ` (${value})` : ''}. What is missing?`
    else if (value) words = `${name} ${isOrAre(name)} ${value}. What does this mean?`
  }
  if (!words) return ''
  const question = `${place}: ${words}`
  // an unusually small limit: the item goes first, the question's end stays
  return question.length <= most ? question : `${pageName(page, context.title)}: ${words}`.slice(0, most)
}

// ------------------------------------------------------------------------------------------------ the clicks

const CONTROLS = 'button, a[href], input, select, textarea, label, summary, option, [role="button"], [role="tab"], [role="menuitem"], [contenteditable="true"]'
const DRAG_PX = 6 // pressed and let go further apart than this: a drag (turning the 3D view, selecting text)

/** With the item of the box around it (data-ask-item), when it names none itself. */
function inBox(about: AskAbout, el: Element | null): AskAbout {
  const box = about.item === undefined ? el?.closest('[data-ask-item]') : null
  return box ? { ...about, item: box.getAttribute('data-ask-item') ?? '' } : about
}

function read(el: Element | null): AskAbout | null {
  try {
    const about = JSON.parse(el?.getAttribute('data-ask') ?? 'null') as AskAbout | null
    return about && inBox(about, el)
  } catch {
    return null
  }
}

/** What a click on this element is about: the nearest tile / card, unless a button or a field inside it was clicked. A
 *  card opened by one button lying over it (data-card-open): the number under the mouse, else the card. */
export function askOfClick(target: Element, x?: number, y?: number): AskAbout | null {
  const tile = target.closest('[data-ask]')
  if (!tile) return null
  const control = target.closest(CONTROLS)
  if (control && control !== tile && tile.contains(control)) return null
  if (tile.hasAttribute('data-card-open') && x !== undefined && y !== undefined) {
    for (const inside of tile.parentElement?.querySelectorAll('[data-ask]') ?? []) {
      const at = inside.getBoundingClientRect()
      if (inside !== tile && at.width > 0 && x >= at.left && x <= at.right && y >= at.top && y <= at.bottom) return read(inside)
    }
  }
  return read(tile)
}

/** While `on`: tells what was clicked on the page (never inside `root`, the assistant itself, nor on a dialog that covers
 *  it). It listens before the page does, so the page as it was when it was clicked is the one asked about. */
export function useAskClicks(on: boolean, root: RefObject<HTMLElement | null>, onAsk: (about: AskAbout) => void) {
  const call = useRef(onAsk)
  call.current = onAsk
  useEffect(() => {
    if (!on) return
    let from: { x: number; y: number; id: number } | null = null
    let dragged = false
    const covered = (target: EventTarget | null) => {
      const dialog = target instanceof Element ? target.closest('[role="dialog"], [role="alertdialog"]') : null
      return !!dialog && !dialog.contains(root.current)
    }
    const down = (e: PointerEvent) => { from = { x: e.clientX, y: e.clientY, id: e.pointerId }; dragged = false }
    // the pointer that was pressed only: the 3D graph's library sends a made-up 'pointerup' at 0, 0 after each press
    const up = (e: PointerEvent) => { if (from && e.pointerId === from.id) dragged = Math.hypot(e.clientX - from.x, e.clientY - from.y) > DRAG_PX }
    const key = () => { dragged = false }
    const click = (e: MouseEvent) => {
      const target = e.target
      if (!(target instanceof Element) || e.button !== 0 || root.current?.contains(target) || covered(target)) return
      if (e.detail > 0 && dragged) return // detail 0: the keyboard
      const about = askOfClick(target, e.detail > 0 ? e.clientX : undefined, e.detail > 0 ? e.clientY : undefined)
      if (about) call.current(about)
    }
    const offered = (e: Event) => {
      if (!dragged && !covered(e.target)) call.current(inBox((e as CustomEvent<AskAbout>).detail, e.target instanceof Element ? e.target : null))
    }
    document.addEventListener('pointerdown', down, true)
    document.addEventListener('pointerup', up, true)
    document.addEventListener('keydown', key, true)
    document.addEventListener('click', click, true)
    document.addEventListener(EVENT, offered)
    document.documentElement.setAttribute('data-ask-clicks', '') // the pointer shows what can be clicked
    return () => {
      document.removeEventListener('pointerdown', down, true)
      document.removeEventListener('pointerup', up, true)
      document.removeEventListener('keydown', key, true)
      document.removeEventListener('click', click, true)
      document.removeEventListener(EVENT, offered)
      document.documentElement.removeAttribute('data-ask-clicks')
    }
  }, [on, root])
}
