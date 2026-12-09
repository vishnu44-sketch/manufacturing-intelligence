// The parts of a conversation that the Assistant (AskPage) and ML Insights (InsightsPage) share:
// - useAsk: asks a question with the streamed answer (/api/ask/stream; the plain /api/ask when the stream
//   cannot be used) and keeps what is shown while it runs - the question being asked, the steps so far and
//   the answer's text as it grows, or the message when it failed;
// - QuestionBubble / Bubble / QuestionTime: a question on the right (the copy button, the pencil to edit it);
// - PendingQuestion: the question being asked with "Thinking…", the live steps or the growing answer;
// - QuestionBox: the rounded (pill) question box with the round send button inside (Enter sends, Shift+Enter a new line);
// - useModelChoice / ModelPicker (18-Nov, administrators only): the small "which AI model answers" pill in the box;
// - useFollow / JumpButton / AutoScrollSwitch (23-Nov): the thread follows the answer while it is written (like
//   ChatGPT), stops when the user scrolls up, "Jump to latest" brings it back; the "Auto-scroll" switch in the box.
// The finished answer is AnswerCard (AnswerCard.tsx). Colours are Tailwind token classes only (light and dark theme).
import { type KeyboardEvent, type ReactNode, type RefObject, useCallback, useEffect, useRef, useState } from 'react'
import { ArrowDown, ArrowDownToLine, ArrowUp, Check, ChevronDown, Copy, Cpu, Pencil } from 'lucide-react'
import { toast } from 'sonner'
import { cn } from '@/lib/utils'
import { copyText } from '../lib/clipboard'
import { AuthError, StreamUnavailable, api, problemText } from '../api'
import { Link } from '../router'
import type { AskMode, AskResponse, Card, ChatSummary, Me, ModelOption } from '../types'
import { Button } from './ui/button'
import { Card as Box } from './ui/card'
import { Dots } from './ui/dots'
import { Spinner } from './ui/spinner'
import { Switch } from './ui/switch'
import { Textarea } from './ui/textarea'

/** The card of "Thinking…" and of the streamed steps. */
const WAIT_BOX = 'self-start max-w-full rounded-xl border border-border bg-card px-4 py-3 text-[13px] text-muted-foreground shadow-xs'

/** A chosen model that is known to be slow (its /api/models item has a "hint", e.g. the company's own model on
 *  a CPU server): its name and the hint, shown while the answer is awaited. */
export type SlowModel = { label: string; hint: string }

/** "Thinking…" under a sent question - or, while the answer streams, the steps so far (the last one is
 *  running); after 20 s and 60 s it says why it takes so long. With `model` (a slow model chosen by an
 *  administrator) its hint shows from the start (an answer can take minutes, so it never looks stuck) and the
 *  20 s "up to a minute" text is left out - it would be wrong. The browser never stops waiting by itself. */
export function Thinking({ text = 'Thinking… writing the SQL and checking it', steps = [], model }:
  { text?: string; steps?: string[]; model?: SlowModel }) {
  const [slow, setSlow] = useState(0)
  useEffect(() => {
    const first = window.setTimeout(() => setSlow(1), 20000)
    const second = window.setTimeout(() => setSlow(2), 60000)
    return () => { window.clearTimeout(first); window.clearTimeout(second) }
  }, [])
  const slowText = slow === 1 && !model ? 'Still working… the AI service is busy, so this can take up to a minute.'
    : slow === 2 ? <>Still working… the answer is saved as soon as it is ready - you can also find it in <Link to="/history">History</Link>.</>
    : null
  const modelNote = model && (
    <div data-slow-model="" className="border-t border-border pt-2 text-xs">
      <span className="font-medium text-heading">{model.label}</span>: {model.hint.replace(/[\s.…]+$/, '')}…
    </div>
  )
  if (steps.length) {
    // a small progress list: a green tick on a finished step, the dots on the running one
    // (the <li> keep the class names "done" / "now")
    return (
      <div className={cn(WAIT_BOX, 'flex w-[min(420px,100%)] flex-col gap-2')} role="status">
        <ol aria-label="Steps"
            className={cn('flex flex-col gap-2 [&>li]:flex [&>li]:items-center [&>li]:gap-2.5',
              '[&>li.done]:text-muted-foreground [&>li.now]:font-medium [&>li.now]:text-heading')}>
          {steps.map((label, i) => (i < steps.length - 1
            ? (
              <li key={i} className="done">
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-success-soft text-success" aria-hidden="true">
                  <Check className="size-3" strokeWidth={3} />
                </span>
                {label}
              </li>
            ) : (
              <li key={i} className="now" aria-current="step">
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-primary-soft" aria-hidden="true">
                  <Dots className="gap-[2px] [&>i]:size-1" />
                </span>
                {label}…
              </li>
            )))}
        </ol>
        {modelNote}
        {slowText && <div className="border-t border-border pt-2 text-xs">{slowText}</div>}
      </div>
    )
  }
  if (model) {
    return (
      <div className={cn(WAIT_BOX, 'flex w-[min(420px,100%)] flex-col gap-2')} role="status">
        <div className="inline-flex items-center gap-2.5"><Dots />{' '}{slowText ?? text}</div>
        {modelNote}
      </div>
    )
  }
  return (
    <div className={cn(WAIT_BOX, 'inline-flex items-center gap-2.5')} role="status">
      <Dots />{' '}
      {slowText ?? text}
    </div>
  )
}

/** The answer while it is being written (streamed), until the finished card takes its place. */
function LiveAnswer({ text }: { text: string }) {
  return (
    <Box className="live-answer px-5 py-4 max-[760px]:px-3.5" aria-live="polite" aria-busy="true">
      {/* pre-line: the answer's own line breaks show while it streams (a general answer's lists), as on the finished card */}
      <div className="answer text-[15px] leading-[1.65] whitespace-pre-line text-foreground [overflow-wrap:anywhere]">{text}<span className="caret" aria-hidden="true" /></div>
    </Box>
  )
}

/** What the streamed answer has shown so far: the steps that started, and the answer's text; `model` when the
 *  question was asked with a slow model (its hint shows while waiting). */
export type Live = { steps: string[]; text: string; model?: SlowModel }

export function scrollTo(el: HTMLElement | null, block: ScrollLogicalPosition) {
  // (jsdom has no scrollIntoView); at once when the user asked for less motion
  el?.scrollIntoView?.({ block, behavior: reducedMotion() ? 'auto' : 'smooth' })
}

/** The grow-with-the-text height of a question box (up to `most` px; past it the box scrolls). */
export function grow(el: HTMLTextAreaElement | null, extra = 0, most = 220) {
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight + extra, most)}px`
}

/** The question box under a conversation: at most 6 rows of 24 px and its 2 x 6 px padding. */
const SMALL_BOX_MOST = 6 * 24 + 12

/** A question bubble (on the right, in the brand colour); keeps the class "bubble". */
export function Bubble({ text }: { text: string }) {
  return (
    <div className={cn('bubble max-w-[min(720px,88%)] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-sm leading-normal',
      'whitespace-pre-wrap text-primary-foreground shadow-sm [overflow-wrap:anywhere] max-[700px]:max-w-full',
      // 12-Nov: text marked with the mouse was blue on the blue bubble - not to be seen. Marked text here is
      // the other way round: the bubble's text colour as the background, the bubble's colour as the text.
      'selection:bg-primary-foreground selection:text-primary')}>
      {text}
    </div>
  )
}

const HOVER_BUTTON = cn('opacity-0 transition-opacity group-hover/q:opacity-100 hover:bg-card hover:text-primary',
  'focus-visible:opacity-100 [@media(hover:none)]:opacity-100')

/** The copy button of a question: one click copies its whole text; a tick and "Copied" for 2 seconds say it worked. */
function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(false), 2000)
    return () => window.clearTimeout(timer)
  }, [copied])
  const copy = async () => {
    if (await copyText(text)) setCopied(true)
    else toast.error('The question could not be copied in this browser.')
  }
  return (
    <Button type="button" variant="ghost" size={copied ? 'sm' : 'icon-sm'} onClick={copy}
            title={copied ? 'Copied' : 'Copy this question'} aria-label={copied ? 'Copied' : 'Copy this question'}
            className={cn(HOVER_BUTTON, copied && 'gap-1 px-2 text-[11.5px] text-success opacity-100 hover:text-success')}>
      {copied ? <><Check aria-hidden="true" className="size-3.5" />Copied</> : <Copy aria-hidden="true" className="size-3.5" />}
    </Button>
  )
}

export function QuestionTime({ children }: { children: ReactNode }) {
  return <div className="mt-1 text-[11px] text-muted-foreground">{children}</div>
}

/** One question of a chat: its bubble (with the pencil when `onEdit` is given and it is editable), or the
 *  edit box while it is edited. */
export function QuestionBubble({ card, me, editable, onEdit }:
  { card: Card; me: Me; editable: boolean; onEdit?: (card: Card, text: string) => Promise<string> }) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(card.text)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const box = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    if (!editing) return
    grow(box.current, 2)
    box.current?.focus()
    box.current?.setSelectionRange(box.current.value.length, box.current.value.length)
  }, [editing])
  useEffect(() => { grow(box.current, 2) }, [text])

  function cancel() {
    if (sending) return
    setEditing(false)
    setText(card.text)
    setError('')
  }

  async function save() {
    if (!text.trim()) { box.current?.focus(); return }
    if (sending || !onEdit) return
    setSending(true)
    setError('')
    const problem = await onEdit(card, text.trim())
    setSending(false) // on success this bubble is replaced by the new question's
    if (problem) setError(problem)
  }

  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Escape') { event.stopPropagation(); cancel(); return }
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      save()
    }
  }

  return (
    <>
      <div className="group/q flex flex-col items-end">
        {!editing && (
          <div className="flex w-full items-center justify-end gap-1">
            <CopyButton text={card.text} />
            {editable && onEdit && (
              <Button type="button" variant="ghost" size="icon-sm" title="Edit this question" aria-label="Edit this question"
                      className={cn(HOVER_BUTTON, 'mr-1')}
                      onClick={() => setEditing(true)}>
                <Pencil aria-hidden="true" className="size-3.5" />
              </Button>
            )}
            <Bubble text={card.text} />
          </div>
        )}
        {editing && (
          <form className="w-[min(720px,100%)] rounded-2xl border border-primary bg-card px-3 py-2.5 shadow-md ring-3 ring-primary/10"
                onSubmit={(e) => { e.preventDefault(); save() }}>
            <Textarea ref={box} rows={2} maxLength={me.max_question_chars} required aria-label="Edit the question"
                      className="min-h-11 border-0! bg-transparent! px-0.5! py-1! shadow-none focus-visible:ring-0"
                      value={text} readOnly={sending} onChange={(e) => setText(e.target.value)} onKeyDown={onKey} />
            <div className="mt-1 flex flex-wrap items-center justify-end gap-2 border-t border-border pt-2">
              <span className="mr-auto text-[11.5px] text-muted-foreground">The new answer replaces this one here; the old version stays in History.</span>
              <Button type="button" variant="outline" size="sm" onClick={cancel} disabled={sending}>Cancel</Button>
              <Button type="submit" size="sm" disabled={sending}>
                {sending && <Spinner />}Save &amp; ask
              </Button>
            </div>
          </form>
        )}
        <QuestionTime>{card.created_text}{card.edited && ' · edited'}</QuestionTime>
      </div>
      {error && <div className="errbox" role="alert">{error}</div>}
      {sending && <Thinking text="Thinking… asking the edited question" />}
    </>
  )
}

/** The question being asked: its bubble, then the live steps ("Thinking…" before the first one) or the
 *  answer growing as it streams. */
export function PendingQuestion({ text, live, itemRef }:
  { text: string; live: Live | null; itemRef?: RefObject<HTMLDivElement | null> }) {
  return (
    <div className="chat-item" ref={itemRef}>
      <div className="flex flex-col items-end"><Bubble text={text} /></div>
      {live?.text ? <LiveAnswer text={live.text} /> : <Thinking steps={live?.steps} model={live?.model} />}
    </div>
  )
}

/** The chats of one page, newest first as the list comes: "ml" the ML Insights chats, '' the Assistant's own
 *  (every other). /ask opens the first of the Assistant's, /insights the first of the ML ones. */
export function chatsOf(chats: ChatSummary[], mode: AskMode): ChatSummary[] {
  return chats.filter((chat) => (chat.mode === 'ml') === (mode === 'ml'))
}

// ------------------------------------------------------------------------ the model choice (administrators)

/** Where the administrator's last model choice is kept in this browser. */
const MODEL_KEY = 'askModel'

/** The models list, asked for once per page load and then kept (null = it could not be read: no picker). */
let modelsLoad: Promise<ModelOption[] | null> | null = null

function loadModels(): Promise<ModelOption[] | null> {
  modelsLoad ??= api.models().then((reply) => {
    const list = Array.isArray(reply?.models) ? reply.models.filter((m) => m && typeof m.id === 'string') : []
    if (!list.length) return null
    // "Auto" is always there and first, even if the server's list left it out
    const auto = list.find((m) => m.id === 'auto') ?? { id: 'auto', label: 'Auto (recommended)', available: true }
    return [{ ...auto, available: true }, ...list.filter((m) => m.id !== 'auto')]
  }).catch(() => null)
  return modelsLoad
}

/** Forgets the kept models list (the tests start each test without it). */
export function forgetModels() {
  modelsLoad = null
}

function readModel(): string {
  try {
    return window.localStorage.getItem(MODEL_KEY) || 'auto'
  } catch {
    return 'auto' // no storage in this browser (private window ...): Auto
  }
}

function keepModel(id: string) {
  try {
    if (id === 'auto') window.localStorage.removeItem(MODEL_KEY)
    else window.localStorage.setItem(MODEL_KEY, id)
  } catch {
    // not kept - the choice still works until the page is left
  }
}

/** The model choice of the question box: `models` null = no picker (not an administrator, or the list could not
 *  be read); `model` the id to ask with ("auto" unless an administrator chose an available model). `current()`
 *  (23-Nov) gives the same id once the models list is read - for "Ask again" from History, which asks as soon as
 *  the page opens (before the list came), and for an edited question. */
export type ModelChoice = { models: ModelOption[] | null; model: string; choose: (id: string) => void
  current: () => Promise<string> }

/** The model choice for an administrator (`staff`); for everyone else no picker, no /api/models call, always Auto. */
export function useModelChoice(staff: boolean): ModelChoice {
  const [models, setModels] = useState<ModelOption[] | null>(null)
  const [chosen, setChosen] = useState(readModel)
  const latest = useRef(chosen) // the choice now, for current() called from an earlier render
  useEffect(() => {
    if (!staff) return
    let live = true
    loadModels().then((list) => { if (live) setModels(list) })
    return () => { live = false }
  }, [staff])
  const shown = staff ? models : null
  // a kept choice that is not in the list now, or not available today, asks with Auto
  const model = shown?.some((m) => m.id === chosen && m.available) ? chosen : 'auto'
  const choose = (id: string) => { setChosen(id); latest.current = id; keepModel(id) }
  const current = async () => {
    if (!staff) return 'auto'
    const list = await loadModels()
    return list?.some((m) => m.id === latest.current && m.available) ? latest.current : 'auto'
  }
  return { models: shown, model, choose, current }
}

/** The small model pill in the question box (administrators only): a quiet "Auto" with a chip icon; a model
 *  chosen by hand shows its name in the brand colour, so it is not forgotten. It is a real <select> (keyboard,
 *  screen reader) laid invisibly over the pill; models that cannot be used today are greyed out with the reason. */
function ModelPicker({ choice, big }: { choice: ModelChoice; big: boolean }) {
  const models = choice.models ?? []
  const forced = choice.model !== 'auto'
  const picked = forced ? models.find((m) => m.id === choice.model) : undefined
  const name = forced ? (picked?.label ?? choice.model) : 'Auto'
  return (
    <label data-model-picker=""
           title={picked?.hint ? `${picked.label}: ${picked.hint}` : 'Which AI model answers (administrators only)'}
           className={cn('relative inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full px-2.5 text-xs font-medium',
             'transition-colors focus-within:ring-2 focus-within:ring-primary/30',
             forced ? 'bg-primary-soft text-primary' : 'text-muted-foreground hover:bg-secondary hover:text-foreground',
             big ? 'h-10' : 'h-9')}>
      <Cpu aria-hidden="true" className="size-3.5 shrink-0" />
      <span className="max-w-[9rem] truncate max-[700px]:max-w-[5.5rem]">{name}</span>
      <ChevronDown aria-hidden="true" className="size-3 shrink-0 opacity-70" />
      <select aria-label="AI model" value={choice.model} onChange={(e) => choice.choose(e.target.value)}
              className="absolute! inset-0 m-0! h-full! w-full! cursor-pointer appearance-none p-0! opacity-0">
        {models.map((m) => (
          // greyed out: the label and why it cannot be used; a usable slow model: the label and its hint
          // (a native <option> cannot hold smaller text, so the hint follows the name - also as its tooltip)
          <option key={m.id} value={m.id} disabled={!m.available}
                  title={(m.available ? m.hint : m.note) || undefined}>
            {m.label}{!m.available && m.note ? ` - ${m.note}` : m.available && m.hint ? ` - ${m.hint}` : ''}
          </option>
        ))}
      </select>
    </label>
  )
}

// ------------------------------------------------------------------------ following the answer (auto-scroll)
// 23-Nov, like ChatGPT: when a question is sent the thread scrolls to it, and while the answer is written (the live
// steps, the growing text, then the finished card whose rows and chart come a moment later) the view follows the
// bottom. Scrolling up more than NEAR_BOTTOM px stops it (never against the user) and the round "Jump to latest"
// button shows; it - or scrolling back down by hand - turns following on again. The "Auto-scroll" switch in the
// question box turns following off (the button still shows when something new comes below); kept in this browser.

/** Where the "Auto-scroll" choice is kept in this browser: "off" (nothing kept = on). */
const FOLLOW_KEY = 'askAutoScroll'
/** At most this far (px) from the bottom counts as "at the bottom". */
const NEAR_BOTTOM = 80
/** After the answer came, its card still grows (the rows load, the chart draws): it is followed this long (ms) ... */
const SETTLE_MS = 6000
/** ... and at least this long after each time it grew. */
const GROW_MS = 2500

/** The kept "Auto-scroll" choice (on unless turned off; on when this browser has no storage). */
export function readAutoScroll(): boolean {
  try {
    return window.localStorage.getItem(FOLLOW_KEY) !== 'off'
  } catch {
    return true
  }
}

function keepAutoScroll(on: boolean) {
  try {
    if (on) window.localStorage.removeItem(FOLLOW_KEY)
    else window.localStorage.setItem(FOLLOW_KEY, 'off')
  } catch {
    // not kept - the choice still works until the page is left
  }
}

/** What scrolls the thread: its nearest parent with a scroll bar of its own (the Assistant's conversation on a
 *  computer), or null for the page itself (the Assistant on a phone, ML Insights). Asked again each time: the
 *  layout changes with the window's width. */
export function scrollParent(el: HTMLElement | null): HTMLElement | null {
  for (let up = el?.parentElement ?? null; up && up !== document.body && up !== document.documentElement; up = up.parentElement) {
    if (/(auto|scroll|overlay)/.test(window.getComputedStyle(up).overflowY)) return up
  }
  return null
}

type Place = { top: number; height: number; view: number }

function placeOf(box: HTMLElement | null): Place {
  if (box) return { top: box.scrollTop, height: box.scrollHeight, view: box.clientHeight }
  const page = document.scrollingElement ?? document.documentElement
  return { top: window.scrollY || page.scrollTop, height: page.scrollHeight, view: window.innerHeight }
}

const below = (place: Place) => place.height - place.top - place.view

/** The user asked for less motion (the system setting): scroll at once, not smoothly. */
export function reducedMotion(): boolean {
  try {
    return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  } catch {
    return false
  }
}

function scrollToEnd(box: HTMLElement | null) {
  const place = placeOf(box)
  const top = Math.max(0, place.height - place.view)
  const behavior: ScrollBehavior = reducedMotion() ? 'auto' : 'smooth'
  if (!box) window.scrollTo({ top, behavior })
  else if (typeof box.scrollTo === 'function') box.scrollTo({ top, behavior })
  else box.scrollTop = top
}

/** What a page gets from useFollow: `threadRef` goes on the thread (.thread); `showJump` / `jump` for the
 *  JumpButton; `autoScroll` / `setAutoScroll` for the switch (QuestionBox); `inSession()` is true while an answer
 *  is written and a few seconds after it came - the page's own "show the newest answer" scroll waits then. */
export type Follow = {
  threadRef: (el: HTMLElement | null) => void
  autoScroll: boolean
  setAutoScroll: (on: boolean) => void
  showJump: boolean
  jump: () => void
  inSession: () => boolean
}

/** Following the answer while it is written. `busy`: a question is being asked; `signal`: changes whenever the
 *  thread's content changes (a step, a piece of the text, the finished card - a ResizeObserver also sees what
 *  grows later, e.g. a chart); `chatKey`: the open chat - opening another one ends the following. */
export function useFollow(busy: boolean, signal: unknown, chatKey: unknown = null): Follow {
  const [autoScroll, setAuto] = useState(readAutoScroll)
  const [thread, setThread] = useState<HTMLElement | null>(null)
  const [atBottom, setAtBottom] = useState(true)
  const [following, setFollowingNow] = useState(true)
  const [hasNew, setHasNew] = useState(false) // something came below while the view did not follow
  // the same for the event handlers (they cannot wait for a render): `until` = followed till then after the answer
  const now = useRef({ el: null as HTMLElement | null, auto: autoScroll, following: true, busy: false,
                       until: 0, lastTop: 0, frame: 0 })

  const threadRef = useCallback((el: HTMLElement | null) => { now.current.el = el; setThread(el) }, [])
  const box = useCallback(() => scrollParent(now.current.el), [])
  const setFollowing = useCallback((on: boolean) => { now.current.following = on; setFollowingNow(on) }, [])
  const inSession = useCallback(() => now.current.busy || Date.now() < now.current.until, [])

  /** To the bottom, once per frame however many pieces came in it. */
  const stick = useCallback(() => {
    const st = now.current
    if (st.frame) return
    const go = () => { st.frame = 0; scrollToEnd(box()) }
    if (typeof window.requestAnimationFrame === 'function') st.frame = window.requestAnimationFrame(go)
    else go()
  }, [box])

  /** The thread's content changed: follow it, or say that something new is below. */
  const grew = useCallback(() => {
    const st = now.current
    if (!st.el || !inSession()) return
    if (!st.busy) st.until = Math.max(st.until, Date.now() + GROW_MS)
    if (st.auto && st.following) {
      stick()
      return
    }
    const near = below(placeOf(box())) <= NEAR_BOTTOM
    setAtBottom(near)
    if (!near) setHasNew(true)
  }, [box, inSession, stick])

  // a question sent: it comes into view (also with the switch off - the user's own action) and following starts
  useEffect(() => {
    const st = now.current
    const was = st.busy
    st.busy = busy
    if (busy && !was) {
      st.until = 0
      setFollowing(true)
      setHasNew(false)
      setAtBottom(true)
      stick()
    } else if (!busy && was) {
      st.until = Date.now() + SETTLE_MS
    }
  }, [busy, setFollowing, stick])

  useEffect(() => { grew() }, [signal, grew])

  // what grows after a render (the chart drawn, the rows loaded, the window made narrower)
  useEffect(() => {
    if (!thread || typeof ResizeObserver === 'undefined') return
    const watch = new ResizeObserver(() => grew())
    watch.observe(thread)
    return () => watch.disconnect()
  }, [thread, grew])

  // the user's scrolling: up and away from the bottom stops following; back at the bottom it goes on again.
  // (Scrolling down never stops it - the smooth scroll to the bottom goes down too.)
  useEffect(() => {
    const onScroll = (event: Event) => {
      const st = now.current
      if (!st.el) return
      const scroller = box()
      const target = event.target
      if (scroller ? target !== scroller
        : target !== document && target !== document.documentElement && target !== window) return
      const place = placeOf(scroller)
      const near = below(place) <= NEAR_BOTTOM
      const up = place.top < st.lastTop - 1
      st.lastTop = place.top
      setAtBottom(near)
      if (near) {
        setFollowing(true)
        setHasNew(false)
      } else if (up) {
        setFollowing(false)
      }
    }
    window.addEventListener('scroll', onScroll, { capture: true, passive: true })
    return () => window.removeEventListener('scroll', onScroll, { capture: true })
  }, [box, setFollowing])

  // another chat opened (not the one an answer just made): no following into it, no old "Jump" button
  const lastKey = useRef(chatKey)
  useEffect(() => {
    const before = lastKey.current
    lastKey.current = chatKey
    if (before === chatKey || before === null || before === undefined || now.current.busy) return
    now.current.until = 0
    setHasNew(false)
  }, [chatKey])

  useEffect(() => () => {
    const st = now.current
    if (st.frame && typeof window.cancelAnimationFrame === 'function') window.cancelAnimationFrame(st.frame)
    st.frame = 0
  }, [])

  const setAutoScroll = useCallback((on: boolean) => {
    now.current.auto = on
    setAuto(on)
    keepAutoScroll(on)
    if (on) { // turned on: following goes on if the view is at the bottom now
      const near = below(placeOf(box())) <= NEAR_BOTTOM
      setFollowing(near)
      setAtBottom(near)
    }
  }, [box, setFollowing])

  const jump = useCallback(() => {
    setFollowing(true)
    setHasNew(false)
    setAtBottom(true)
    scrollToEnd(box())
  }, [box, setFollowing])

  // the button: away from the bottom and not following - while the answer is written, or something new came below;
  // with the switch off only when something new came below
  const showJump = !atBottom && (autoScroll ? !following && (busy || hasNew) : hasNew)
  return { threadRef, autoScroll, setAutoScroll, showJump, jump, inSession }
}

/** The round "Jump to latest" button (a down arrow); the page places it (absolute / sticky) over the thread's
 *  bottom, never over the question box. */
export function JumpButton({ follow, className }: { follow: Follow; className?: string }) {
  if (!follow.showJump) return null
  return (
    <Button type="button" variant="outline" size="icon" onClick={follow.jump} aria-label="Jump to latest" title="Jump to latest"
            data-jump-latest=""
            className={cn('z-10 rounded-full shadow-lg shadow-shadow/15 hover:bg-secondary',
              'motion-safe:animate-in motion-safe:fade-in-0 motion-safe:zoom-in-90', className)}>
      <ArrowDown aria-hidden="true" className="size-4" />
    </Button>
  )
}

/** The small "Auto-scroll" switch in the question box (just left of the model pill): on = the thread follows the
 *  answer while it is written. A real switch (role="switch": Space / Enter, read out with its name); on a phone
 *  only the switch with a small icon shows. */
export function AutoScrollSwitch({ on, onChange, big = false }: { on: boolean; onChange: (on: boolean) => void; big?: boolean }) {
  return (
    <label data-auto-scroll=""
           title={on ? 'Auto-scroll on: the chat follows the answer while it is written'
             : 'Auto-scroll off: the chat stays where you are while the answer is written'}
           className={cn('inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full px-2 text-xs font-medium',
             'text-muted-foreground transition-colors hover:text-foreground', big ? 'h-10' : 'h-9')}>
      <span aria-hidden="true" className="max-[700px]:hidden">Auto-scroll</span>
      <ArrowDownToLine aria-hidden="true" className="hidden size-3.5 max-[700px]:block" />
      <Switch checked={on} onCheckedChange={onChange} aria-label="Auto-scroll"
              className="h-4 w-7 [&>span]:size-3 data-[state=checked]:[&>span]:translate-x-3" />
    </label>
  )
}

// ------------------------------------------------------------------------------------------- asking

/** Asking with the streamed answer. `mode` "ml" asks as an ML Insights chat (it matters for a new chat only:
 *  the server keeps an existing chat's own mode). `staff`: an administrator, who can choose the model
 *  (`choice`, for the QuestionBox; it goes with every question asked here). run() shows the question as
 *  pending until the answer (or the problem) is there; askLive() is the call that streams. */
export function useAsk(mode?: AskMode, staff = false) {
  const choice = useModelChoice(staff)
  const [pending, setPending] = useState<string | null>(null)
  const [live, setLive] = useState<Live | null>(null) // the streamed progress of the pending question
  const [error, setError] = useState('')

  /** Asks with the streamed answer, or the plain way when the stream cannot be used at all. */
  async function askLive(text: string, target: number | null): Promise<AskResponse> {
    // a slow model chosen by hand (its item has a "hint"): the wait says so (no time limit in the browser)
    const option = choice.models?.find((m) => m.id === choice.model)
    const model = option?.hint ? { label: option.label, hint: option.hint } : undefined
    setLive({ steps: [], text: '', model })
    try {
      return await api.askStream(text, target, (event) => {
        if (event.type === 'step') {
          setLive((old) => old && (old.steps[old.steps.length - 1] === event.label ? old
            : { ...old, steps: [...old.steps, event.label] }))
        } else if (event.type === 'token') {
          setLive((old) => old && { ...old, text: old.text + event.text })
        } else if (event.type === 'reset') {
          // the app's answer check sends the answer back once: the first text goes, the steps show the rewrite
          setLive((old) => old && { ...old, text: '' })
        }
      }, mode, choice.model)
    } catch (failure) {
      if (!(failure instanceof StreamUnavailable)) throw failure
      setLive({ steps: [], text: '', model }) // "Thinking…" (and a slow model's hint) while the plain call runs
      return api.ask(text, target, mode, choice.model)
    }
  }

  /** Runs one question: `onReply` gets the answer (in the same update as the end of "pending", so the
   *  page never shows a moment without both); `onFail` runs when it failed (not for a sign-in problem:
   *  the app then shows the Login page). */
  async function run(text: string, call: () => Promise<AskResponse>, onReply: (reply: AskResponse) => void, onFail?: () => void) {
    setPending(text)
    setError('')
    toast.dismiss()
    try {
      onReply(await call())
    } catch (failure) {
      if (failure instanceof AuthError) return
      setError(problemText(failure, 'The question could not be asked.'))
      onFail?.()
    } finally {
      setPending(null)
      setLive(null)
    }
  }

  return { pending, live, error, setError, run, askLive, choice }
}

/** The question box, like ChatGPT's (17-Nov): one rounded pill (a rounded box once it grows to more lines)
 *  with a thin line and a soft shadow, the text on one row in it (no border of its own; it grows with the
 *  text up to 6 rows, on the start screen up to 220 px, then it scrolls) and the round send button inside
 *  at the right - grey and off while the box is empty, in the brand colour with a white arrow when there is
 *  text, the spinner while the answer comes (there is no "stop" for a running question). The text and the
 *  button are lined up at the bottom: centred on one row, the button stays at the bottom when the box grows.
 *  Focus: a soft glow in the brand colour around the pill. `big` (the Assistant's start screen): the same
 *  pill a little bigger. `choice` (from useAsk): for an administrator the small model pill sits just left of
 *  the send button; nothing for everyone else. `follow` (from useFollow, 23-Nov): the small "Auto-scroll"
 *  switch, just left of the model pill (or of the send button). */
export function QuestionBox({ boxRef, value, onChange, onSend, pending, big = false, maxLength, error = '',
  formId = 'composer', boxId = 'q', label = 'Your question', placeholder, choice, follow }:
  { boxRef: RefObject<HTMLTextAreaElement | null>; value: string; onChange: (text: string) => void; onSend: () => void
    pending: boolean; big?: boolean; maxLength: number; error?: string; formId?: string; boxId?: string; label?: string
    placeholder: string; choice?: ModelChoice; follow?: Follow }) {
  const filled = value.trim() !== ''
  // the box grows with the text: big up to 220 px, small up to 6 rows
  useEffect(() => { grow(boxRef.current, 0, big ? 220 : SMALL_BOX_MOST) }, [value, big, boxRef])

  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      onSend()
    }
  }

  return (
    <form id={formId} onSubmit={(e) => { e.preventDefault(); onSend() }}>
      {error && <div className="errbox" role="alert" style={{ marginBottom: 10 }}>{error}</div>}
      <div data-question-box=""
           className={cn('flex items-end gap-2 rounded-[28px] border border-border bg-card',
             'transition-[border-color,box-shadow] duration-150',
             // the soft glow on focus (a box-shadow ring) - also shows when the box is reached with the keyboard
             'focus-within:border-primary/60 focus-within:ring-4 focus-within:ring-primary/15',
             big ? 'py-2 pr-2 pl-6 shadow-xl shadow-shadow/10 max-[700px]:pl-5'
               : 'py-2 pr-2 pl-5 shadow-lg shadow-shadow/[0.07] max-[700px]:pl-4')}>
        <Textarea id={boxId} ref={boxRef} rows={1} maxLength={maxLength} required aria-label={label}
                  className={cn('min-w-0 flex-1 rounded-none! border-0! bg-transparent! px-0! shadow-none!',
                    // a long placeholder stays on one row (cut with "…" on a phone), so the empty box is one row high
                    'focus-visible:ring-0 placeholder:truncate placeholder:text-muted-foreground/80',
                    big ? 'max-h-[220px]! min-h-10! py-2! text-[15px]!' : 'max-h-[156px]! min-h-9! py-1.5!')}
                  value={value} readOnly={pending} onChange={(e) => onChange(e.target.value)}
                  onKeyDown={onKey} placeholder={placeholder} />
        {follow && <AutoScrollSwitch on={follow.autoScroll} onChange={follow.setAutoScroll} big={big} />}
        {choice?.models && <ModelPicker choice={choice} big={big} />}
        <Button type="submit" size="icon" aria-label="Ask" title="Ask (Enter)" disabled={pending || !filled}
                className={cn('shrink-0 rounded-full', big ? 'size-10' : 'size-9',
                  // empty (or waiting for the answer): grey and off; with text: the brand colour (the Button's own)
                  !filled && 'bg-secondary text-muted-foreground shadow-none disabled:opacity-100')}>
          {pending ? <Spinner className="size-4" /> : <ArrowUp aria-hidden="true" className="size-[18px]" strokeWidth={2.4} />}
        </Button>
      </div>
    </form>
  )
}
