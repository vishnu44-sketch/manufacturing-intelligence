// 18-Dec: the page assistant - a round robot button at the bottom right of every signed-in page (not on the Login page,
// not on the Assistant's own chat pages) that opens a small chat panel about the page on screen.
// - On opening a page for the first time it asks /api/page-help/start: a greeting sentence about what the page shows.
//   19-Dec owner: ONE greeting per page - a click on the page (a stage, a card, a product) adds no message, and the
//   next question uses the newest selection.
// - 19-Dec owner ("I told before only - no hardcode, AI suggestion questions should come"): EVERY chip is the AI's
//   (/api/page-help/suggest, one small call; loadChips). The opening chips come after the greeting (a small "…"
//   placeholder while they are written); after an answer the chips are its own AI follow-ups (the done reply), and
//   when it brought none - and after every data answer - suggest is asked once with the chat so far (a data answer:
//   its start and its column names). A click on the page while only the greeting is shown asks suggest for the new
//   selection (after CHIPS_WAIT_MS, so quick clicks make one call; cached per page + selection, so clicking back and
//   forth makes none); after an answer its follow-ups stay. No AI chips (a failure, 429, nothing answerable): no chips
//   and no error line - never a fixed list.
// - A question goes to /api/page-help/ask with the page's context (pageHelp.tsx), the last 6 turns and the Assistant
//   chat of an earlier hand-over. A page answer comes from what the page shows; a data answer comes from the Assistant
//   and shows its first rows as a short list (no table) and "Open in Assistant". 19-Dec (traceability step 4): a
//   trace answer (mode "trace": the page assistant followed the digital thread) has "Open in Knowledge graph ›" -
//   the trace view of its start (/graph?trace=<start>&dir=<dir>, or the ranking), only a /graph link is followed.
// - 19-Dec: the answer streams in word by word (Server-Sent Events, askStream): the typing dots until the first word;
//   "Checking the database..." while a question handed to the Assistant has no word yet. The final, cleaned answer
//   then takes the streamed text's place. No stream (an old server, a proxy): the plain ask.
// - 19-Dec owner ("when I start a conversation the questions are not going, it is staying, and follow-up questions are
//   not coming"): the chips are drawn in the conversation, right under the newest greeting / answer, with a caption
//   ("Suggested questions" under the greeting, "Follow-up questions" under an answer) - not in a fixed place over the
//   question box, where new ones looked like the old ones staying. A question takes them away (also from the old
//   message), the new ones come under its answer; after a failed question the chips before it come back.
// - Enter sends, Shift+Enter is a new line, Escape closes; the question is cut at the user's max_question_chars.
// - The conversation stays when the panel is closed and while moving between pages; "New conversation" clears it.
// - 19-Dec owner ("when I gave full screen that bot going hide - don't hide, stay on that page only"): the browser's
//   full screen shows only the full-screen element and what is inside it, so in full screen the button and the panel
//   are drawn INSIDE that element (a portal; 'fullscreenchange', also the older webkit name), and inside a page's own
//   full-screen layer (usePageHelpHost: the Knowledge graph's fixed layer when the browser refuses its full screen),
//   so they stay on top of it - at the same bottom-right place, in the same theme (the colours come from <html>).
//   All the state lives here and in the provider, above the portal: only the place changes, the open panel, the
//   messages, the question being typed and an answer being written stay; the focus comes back to the box / button.
//   Escape in the panel closes only the panel (a page's own full screen stays); the browser's own Escape still leaves
//   its full screen (it is not stopped here).
// 18-Dec owner rule: no demo / simulated / synthetic words in any text shown (cleanText on every server text); 19-Dec
// owner decision: on the Product Lifecycle only, the basis words (Real / Simulated / Estimated / Predicted / Missing)
// stay in answers and chips (cleanFor).
// Tailwind + shadcn/ui theme colours only, so it follows the light and the dark theme.
import { ArrowDown, ArrowUp, Bot, Check, Cog, Copy, Download, ExternalLink, Minus, Pencil, RefreshCw, RotateCcw, Square, X } from 'lucide-react'
import { type KeyboardEvent, lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Dots } from '@/components/ui/dots'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import { copyText } from '@/lib/clipboard'
import { cn } from '@/lib/utils'
import { ApiError, AuthError, StreamUnavailable } from '../api'
import { type PageHelpMessage, EMPTY_CONVERSATION, usePageHelpQuestion, usePageHelpStore } from '../pageHelp'
import { type PageHelpAskReply, type PageHelpContext, type PageHelpRecords, type PageHelpPage, type PageHelpStreamEvent, type PageHelpTurn, askStream, pageHelpApi } from '../pageHelpApi'
import { Link } from '../router'
import { ModelPicker, useModelChoice } from './AskThread'
import type { Me } from '../types'
import { cleanText } from '@/lib/cleanText'

// 22-Dec: the Data Catalog Chat tab's lineage drawing - loaded only when an answer has one
const ChatLineage = lazy(() => import('./ChatLineage'))

export const BUTTON_NAME = 'Ask about this page'

/** The wait after a click on the page before the opening chips are asked again (quick clicks: one call). */
export const CHIPS_WAIT_MS = 800
/** How much of an answer the suggest call gets (a data answer: its start is enough). */
const SUGGEST_ANSWER_CHARS = 400

let lastId = 0
/** A new message id (unique in this tab, also after a reload: it starts from the time). */
function newId(): number {
  lastId = Math.max(lastId + 1, Date.now())
  return lastId
}

const ICON_BUTTON = 'inline-flex size-8 flex-none items-center justify-center rounded-full text-muted-foreground transition-colors '
  + 'hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'

// 19-Dec: the AI ends a page reply with "FOLLOW_UPS: q1 | q2 | q3" - the server takes it off (the chips are the done
// reply's suggestions); defensively it is never shown here either, nor its start while an answer is streaming.
const FOLLOW_UPS = /\**[ \t]*\bFOLLOW[ _-]?UPS\b[ \t]*\**[ \t]*:[\s\S]*$/i
const FOLLOW_UPS_START = /(^|\n)[ \t*]*FOLLOW(?:[ _-]?(?:U|UP|UPS)?)?[ \t*]*$/

// 19-Dec owner decision: the Product Lifecycle shows a basis label on every KPI and chart (Real / Simulated / Estimated /
// Predicted / Missing), so there the assistant's answers, streamed words, chips and follow-ups keep those words - only
// demo / synthetic wording goes (the server's page_help.BASIS_PAGES / no_demo_words(text, page)). Every other page,
// the greeting, a data answer of the Assistant, its rows, errors and status lines: cleanText as before.
const BASIS_PAGES: ReadonlySet<PageHelpPage> = new Set<PageHelpPage>(['lifecycle'])
const BASIS_WORD = String.raw`\b(?:demos?|synthetic(?:ally)?)\b`

/** One line for a basis page: cleanText for demo / synthetic only ("(synthetic item)" goes, "(simulated records)" stays). */
function cleanBasisLine(text: string): string {
  if (!text) return ''
  return text
    .replace(new RegExp(String.raw`\s*\((?:[^()]*${BASIS_WORD}[^()]*)\)`, 'gi'), '')
    .replace(new RegExp(String.raw`${BASIS_WORD}\s+(?:data\s+)?`, 'gi'), '')
    .replace(new RegExp(BASIS_WORD, 'gi'), '')
    .replace(/\s{2,}/g, ' ')
    .replace(/\s+([.,;:])/g, '$1')
    .trim()
}

/** Server text as shown on that page: no FOLLOW_UPS line, no demo words (a basis page keeps its basis words), line by
 *  line (the "- " bullets keep their lines). */
function cleanFor(page: PageHelpPage, text: string | null | undefined): string {
  const shown = String(text ?? '').replace(FOLLOW_UPS, '').replace(FOLLOW_UPS_START, '$1')
  const line = BASIS_PAGES.has(page) ? cleanBasisLine : cleanText
  return shown.split('\n').map((l) => line(l)).join('\n').trim()
}

/** Server text as shown on every page: no demo / simulated / synthetic words (the greeting, a data answer, errors). */
function clean(text: string | null | undefined): string {
  return cleanFor('other', text)
}

type FullscreenDocument = Document & { webkitFullscreenElement?: Element | null }

/** The element the browser shows in full screen now (also the older webkit name), or null. */
function fullscreenNow(): Element | null {
  const doc = document as FullscreenDocument
  return doc.fullscreenElement ?? doc.webkitFullscreenElement ?? null
}

// elements whose children are not shown cannot hold the assistant
const NO_CHILDREN = new Set(['VIDEO', 'CANVAS', 'IMG', 'IFRAME'])

/** The element in the browser's full screen that the assistant can be drawn in, or null. */
function fullscreenHostNow(): HTMLElement | null {
  const el = fullscreenNow()
  return el instanceof HTMLElement && !NO_CHILDREN.has(el.tagName) ? el : null
}

/** The browser's full-screen element the assistant is drawn in, following 'fullscreenchange'; null outside it. */
function useFullscreenHost(): HTMLElement | null {
  const [host, setHost] = useState(fullscreenHostNow)
  useEffect(() => {
    const changed = () => setHost(fullscreenHostNow())
    changed()
    document.addEventListener('fullscreenchange', changed)
    document.addEventListener('webkitfullscreenchange', changed)
    return () => {
      document.removeEventListener('fullscreenchange', changed)
      document.removeEventListener('webkitfullscreenchange', changed)
    }
  }, [])
  return host
}

/** A friendly line for a failed call. */
export function failText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return 'Daily limit reached - please try again tomorrow.'
    if (error.status === 503) return 'The assistant is not available right now - please try again in a little while.'
    if (error.status === 400) return 'That question could not be read - please shorten it or ask it another way.'
    if (error.status === 0) return 'The server cannot be reached right now - please try again.'
  }
  return 'Something went wrong - please try again.'
}

function cellText(value: unknown): string {
  if (value === null || value === undefined || value === '') return '-'
  if (typeof value === 'number') return value.toLocaleString('en-IN', { maximumFractionDigits: 2 })
  return clean(String(value))
}

/** An answer: paragraphs and "- " bullets. */
function AnswerText({ text }: { text: string }) {
  const blocks: { bullets: boolean; lines: string[] }[] = []
  for (const line of text.split('\n').map((l) => l.trim()).filter(Boolean)) {
    const bullet = /^[-•*]\s+/.test(line)
    const body = line.replace(/^[-•*]\s+/, '')
    const last = blocks[blocks.length - 1]
    if (last && last.bullets === bullet && bullet) last.lines.push(body)
    else blocks.push({ bullets: bullet, lines: [body] })
  }
  return (
    <div className="flex flex-col gap-1.5">
      {blocks.map((b, i) => b.bullets ? (
        <ul key={i} className="m-0 flex list-disc flex-col gap-0.5 pl-4">
          {b.lines.map((l, j) => <li key={j}>{l}</li>)}
        </ul>
      ) : <p key={i} className="m-0">{b.lines[0]}</p>)}
    </div>
  )
}

function RowsPreview({ rows }: { rows: NonNullable<PageHelpMessage['rows']> }) {
  const shown = rows.rows.slice(0, 5)
  if (!shown.length) return null
  return (
    <ul aria-label="First rows" data-rows-preview=""
      className="m-0 mt-1.5 flex flex-col gap-1 rounded-lg border border-border bg-card p-2 text-[12px] leading-snug">
      {shown.map((row, i) => (
        <li key={i} className="line-clamp-2 min-w-0 text-foreground">
          {row.map((value, j) => (
            <span key={j}>
              {j > 0 && <span className="text-muted-foreground"> · </span>}
              {rows.headers[j] && <span className="text-muted-foreground">{clean(rows.headers[j])}: </span>}
              <span className="font-medium text-heading">{cellText(value)}</span>
            </span>
          ))}
        </li>
      ))}
    </ul>
  )
}

const ACTION = 'inline-flex size-6 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-40'

/** 21-Dec: Copy under a question / an answer (every page); shows "Copied" for a moment. */
function CopyButton({ text, what }: { text: string; what: string }) {
  const [copied, setCopied] = useState(false)
  async function copy() {
    if (await copyText(text)) {
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    }
  }
  const name = copied ? 'Copied' : `Copy ${what}`
  return (
    <button type="button" className={ACTION} onClick={() => void copy()} aria-label={name} title={name}>
      {copied ? <Check aria-hidden="true" className="size-3.5" /> : <Copy aria-hidden="true" className="size-3.5" />}
    </button>
  )
}

/** 21-Dec (the Data Catalog's Chat tab): the failed records an answer used - a small table and the Excel file. */
function RecordsTable({ records }: { records: PageHelpRecords }) {
  const excel = `/api/catalog/records.xlsx?rule=${encodeURIComponent(records.fqn)}`
  return (
    <div className="mt-2 flex flex-col gap-1.5" data-help-records={records.rule}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-muted-foreground">
        <span><span className="font-semibold text-heading">{records.rule}</span> · {records.table} · showing {records.rows.length} of {records.rows_kept}</span>
        <a href={excel} download className="inline-flex items-center gap-1 font-semibold text-primary! hover:underline" data-help-excel="">
          <Download aria-hidden="true" className="size-3.5" />Download Excel
        </a>
      </div>
      <div className="max-h-64 overflow-auto rounded-lg border border-border bg-card">
        <Table className="text-[12px]">
          <TableHeader>
            <TableRow>{records.columns.map((c) => <TableHead key={c} className="h-8 px-2 whitespace-nowrap">{c}</TableHead>)}</TableRow>
          </TableHeader>
          <TableBody>
            {records.rows.map((row, i) => (
              <TableRow key={i}>{row.map((cell, j) => <TableCell key={j} className="px-2 py-1 whitespace-nowrap">{cell || '-'}</TableCell>)}</TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}

function Message({ message, onLink, docked = false, busy = false, onEdit, onAgain }:
  { message: PageHelpMessage; onLink: () => void; docked?: boolean; busy?: boolean; onEdit?: () => void; onAgain?: () => void }) {
  if (message.role === 'user') {
    return (
      <li className="group flex flex-col items-end gap-0.5" data-help-message="question">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-primary px-3 py-2 text-[13px] leading-relaxed whitespace-pre-wrap text-primary-foreground">
          {message.text}
        </div>
        <div className="flex gap-0.5">
          <CopyButton text={message.text} what="question" />
          {docked && onEdit && (
            <button type="button" className={ACTION} onClick={onEdit} disabled={busy} aria-label="Edit this question" title="Edit this question">
              <Pencil aria-hidden="true" className="size-3.5" />
            </button>
          )}
        </div>
      </li>
    )
  }
  if (message.kind === 'error') {
    return (
      <li className="rounded-lg border border-destructive/20 bg-danger-soft px-3 py-2 text-[12.5px] leading-snug text-destructive"
        role="alert" data-help-message="error">
        {message.text}
      </li>
    )
  }
  const link = message.link && message.link.startsWith('/') ? message.link : null
  const traceLink = message.traceLink && message.traceLink.startsWith('/graph?') ? message.traceLink : null
  return (
    <li className="flex flex-col gap-1" data-help-message={message.kind} data-mode={message.mode ?? ''}>
      {message.kind === 'greeting' && message.title && (
        <span className="text-[10.5px] font-semibold tracking-[.08em] text-muted-foreground uppercase">{message.title}</span>
      )}
      <div className="max-w-[92%] rounded-2xl rounded-bl-md bg-muted px-3 py-2 text-[13px] leading-relaxed text-foreground">
        <AnswerText text={message.text} />
        {message.rows && <RowsPreview rows={message.rows} />}
        {docked && message.records?.map((r) => <RecordsTable key={r.fqn} records={r} />)}
        {link && (
          <Link to={link} onClick={onLink} data-help-link=""
            className="mt-1.5 inline-flex items-center gap-1 text-[12.5px] font-semibold text-primary! hover:underline">
            Open in Assistant<ExternalLink aria-hidden="true" className="size-3.5" />
          </Link>
        )}
        {traceLink && (
          <Link to={traceLink} onClick={onLink} data-help-trace-link=""
            className="mt-1.5 inline-flex items-center gap-1 text-[12.5px] font-semibold text-primary! hover:underline">
            Open in Knowledge graph<span aria-hidden="true">›</span>
          </Link>
        )}
      </div>
      {docked && message.lineage && (
        <Suspense fallback={<Dots />}>
          <ChatLineage fqn={message.lineage.fqn} name={message.lineage.name} />
        </Suspense>
      )}
      {message.kind === 'answer' && (
        <div className="flex gap-0.5">
          <CopyButton text={message.text} what="answer" />
          {docked && onAgain && (
            <button type="button" className={ACTION} onClick={onAgain} disabled={busy} aria-label="Ask again" title="Ask again">
              <RefreshCw aria-hidden="true" className="size-3.5" />
            </button>
          )}
        </div>
      )}
    </li>
  )
}

export default function PageHelpWidget({ me, title, hidden = false }: { me: Me; title: string; hidden?: boolean }) {
  const store = usePageHelpStore()
  const [text, setText] = useState('')
  // the answer being streamed: its text so far, the status line shown until its first word, and the page it was asked
  // on (its words are cleaned for that page - the user may move on while it is written)
  const [live, setLive] = useState<{ text: string; status: string; page: PageHelpPage } | null>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLOListElement>(null)
  const root = useRef<HTMLDivElement>(null)
  const stopper = useRef<AbortController | null>(null) // 21-Dec: the question on its way (Stop, the Chat tab)
  const [atEnd, setAtEnd] = useState(true)             // 21-Dec: the list is scrolled to its end (Jump to latest)

  // 19-Dec: where it is drawn - inside the browser's full-screen element, else inside a page's own full-screen layer,
  // else in its own place (see the file note)
  const fullscreen = useFullscreenHost()
  // 21-Dec: a page's chat area (usePageHelpDock - the Data Catalog's Chat tab): drawn there full size, always open
  const dock = fullscreen ? null : store?.dock ?? null
  const host = fullscreen ?? dock ?? store?.host ?? null

  const published = store?.published ?? null
  const page: PageHelpPage = published ? published.page : 'other'
  const context: PageHelpContext = published ? { ...published.context, title: published.context.title || title } : { title }
  // the page part (a greeting when it changes) and the selection part (only new chips when it changes)
  const pageKey = page === 'other' ? `other|${context.title}` : page
  const key = `${pageKey}||${JSON.stringify(context.selection ?? {})}`
  // the newest page and context, for the calls that start after a short wait
  const latest = useRef({ page, context })
  latest.current = { page, context }

  const open = !!store?.open || !!dock
  // 22-Dec owner: the docked chat (Data Catalog) has the Assistant's model pill - administrators pick the AI model
  const modelChoice = useModelChoice(!!dock && me.is_staff)
  const conversation = store?.conversation ?? EMPTY_CONVERSATION
  const busy = !!store?.busy
  const shownMessages = useRef(conversation.messages)
  shownMessages.current = conversation.messages

  // 19-Dec: the AI's chips (suggest) - the call being made (a newer one, a question or "New conversation" makes an
  // older one's answer count for nothing), and the opening chips per page + selection already written
  const [suggesting, setSuggesting] = useState(false)
  const chipsRun = useRef(0)
  const openingChips = useRef(new Map<string, string[]>())

  /** The AI's chips for this page and chat (see the file note). cacheKey: the opening chips of that page + selection. */
  function loadChips(p: PageHelpPage, c: PageHelpContext, history: PageHelpTurn[], columns?: string[], cacheKey?: string) {
    if (!store) return
    const { setConversation } = store
    const cached = cacheKey ? openingChips.current.get(cacheKey) : undefined
    const run = ++chipsRun.current
    if (cached) {
      setSuggesting(false)
      setConversation((conv) => ({ ...conv, suggestions: cached }))
      return
    }
    setSuggesting(true)
    setConversation((conv) => ({ ...conv, suggestions: [] }))
    pageHelpApi.suggest({ page: p, context: c, history, ...(columns?.length ? { columns } : {}) })
      .then((reply) => {
        if (run !== chipsRun.current) return
        const chips = (reply.suggestions ?? []).map((s) => cleanFor(p, s)).filter(Boolean).slice(0, 3)
        if (cacheKey && chips.length) openingChips.current.set(cacheKey, chips)
        setConversation((conv) => ({ ...conv, suggestions: chips }))
      })
      .catch(() => {})   // no AI chips (429, not available ...): no chips, no error line - never a fixed list
      .finally(() => { if (run === chipsRun.current) setSuggesting(false) })
  }

  /** A call for chips that is on its way counts for nothing any more (a question, "New conversation"). */
  function stopChips() {
    chipsRun.current += 1
    setSuggesting(false)
  }

  // on opening: a greeting when the PAGE changed since the last one (a short wait lets a page that has just opened
  // publish its context first), then the AI's opening chips; when only the selection changed: no message - new AI
  // chips only while the greeting is the last word (after CHIPS_WAIT_MS, so quick clicks through cards make one call),
  // an answer's follow-ups stay. Never /start just to change chips.
  const startedKey = conversation.startedKey
  // 21-Dec: the newest startedKey - a saved chat opened during the short wait below must not get a greeting
  const startedNow = useRef(startedKey)
  startedNow.current = startedKey
  // (not while an answer is being written: a new page's greeting waits for it, so it cannot end the busy state early)
  useEffect(() => {
    if (!store || hidden || !open || busy || key === startedKey) return
    const { setConversation, setBusy } = store
    const newPage = startedKey.split('||')[0] !== pageKey
    const wait = window.setTimeout(() => {
      if (startedNow.current === key) return // already started meanwhile (a saved chat was opened)
      const { page: p, context: c } = latest.current
      setConversation((conv) => ({ ...conv, startedKey: key }))
      if (!newPage) {
        const last = [...shownMessages.current].reverse().find((m) => m.role === 'assistant')
        if (last?.kind === 'greeting') loadChips(p, c, [], undefined, key)
        return
      }
      stopChips()
      setBusy(true)
      pageHelpApi.start(p, c)
        .then((reply) => {
          setConversation((conv) => ({
            ...conv,
            messages: [...conv.messages, { id: newId(), role: 'assistant', kind: 'greeting', text: clean(reply.greeting), title: clean(c.title) }],
            suggestions: [],
          }))
          loadChips(p, c, [], undefined, key)
        })
        .catch((err) => {
          if (err instanceof AuthError) return
          setConversation((conv) => ({ ...conv, suggestions: [], messages: [...conv.messages, { id: newId(), role: 'assistant', kind: 'error', text: failText(err) }] }))
        })
        .finally(() => setBusy(false))
    }, newPage ? 150 : CHIPS_WAIT_MS)
    return () => window.clearTimeout(wait)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- store's setters are stable; latest holds the context
  }, [open, hidden, busy, key, startedKey])

  // 19-Dec: a question a page asked for the user (usePageHelpAsk - the Lifecycle popup's "Ask AI about this"): asked
  // once the panel is open and this page's greeting is there
  const asked = usePageHelpQuestion()
  const waiting = asked?.question ?? null
  useEffect(() => {
    if (!waiting || !store || hidden || !open || busy || key !== startedKey) return
    asked?.take(waiting.id)
    void ask(waiting.text)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- ask is this render's; asked changes with waiting
  }, [waiting, open, hidden, busy, key, startedKey])

  // focus the question box on opening; the newest line comes into view
  useEffect(() => { if (open && !hidden) box.current?.focus() }, [open, hidden])
  const count = conversation.messages.length
  useEffect(() => {
    const el = list.current
    if (el) el.scrollTop = el.scrollHeight
  }, [count, busy, open, live?.text.length, live?.status, host, conversation.suggestions.length, suggesting])

  // 19-Dec: moving into / out of full screen draws the button and the panel anew in the other place: when the focus
  // was in them, it comes back (the question box of an open panel, else the button)
  const focusInside = useRef(false)
  useEffect(() => {
    const moved = (event: FocusEvent) => { focusInside.current = !!root.current?.contains(event.target as Node) }
    document.addEventListener('focusin', moved)
    return () => document.removeEventListener('focusin', moved)
  }, [])
  const shownIn = useRef(host)
  useLayoutEffect(() => {
    if (shownIn.current === host) return
    shownIn.current = host
    if (focusInside.current) (open ? box.current : button.current)?.focus()
  }, [host, open])

  if (!store || hidden) return null
  const { setConversation, setOpen, setBusy } = store
  const max = me.max_question_chars

  function close() {
    if (dock) return // the page's chat area stays
    setOpen(false)
    button.current?.focus()
  }

  async function ask(question: string) {
    const q = question.trim().slice(0, max)
    if (!q || busy) return
    const history: PageHelpTurn[] = conversation.messages
      .filter((m) => m.kind === 'question' || m.kind === 'answer')
      .slice(dock ? -10 : -6) // 21-Dec: the Chat tab remembers more of the chat (follow-up questions)
      .map((m) => ({ role: m.role, text: m.text }))
    const chatId = conversation.chatId
    const before = conversation.suggestions // they come back when the question fails
    stopChips()
    setText('')
    setConversation((conv) => ({ ...conv, suggestions: [], messages: [...conv.messages, { id: newId(), role: 'user', kind: 'question', text: q }] }))
    setBusy(true)
    setLive({ text: '', status: '', page })
    const stop = new AbortController()
    stopper.current = stop
    const body = { page, context, question: q, history, chat_id: chatId, ...(dock ? { model: modelChoice.model } : {}) }
    const onEvent = (event: PageHelpStreamEvent) => setLive((now) => {
      const was = now ?? { text: '', status: '', page }
      if (event.type === 'token') return { ...was, text: was.text + event.text, status: '' }
      if (event.type === 'status') return { ...was, status: event.text }
      return { ...was, text: '' } // reset
    })
    try {
      let reply: PageHelpAskReply
      try {
        reply = await askStream(body, onEvent, undefined, stop.signal)
      } catch (err) {
        if (!(err instanceof StreamUnavailable) || stop.signal.aborted) throw err
        reply = await pageHelpApi.ask(body, stop.signal)
      }
      if (reply.error && !reply.answer) {
        setConversation((conv) => ({ ...conv, suggestions: before, messages: [...conv.messages, { id: newId(), role: 'assistant', kind: 'error', text: clean(reply.error) }] }))
      } else {
        // a data answer is the Assistant's (scrubbed on every page, also by the server); a page answer keeps its basis words
        const shown = reply.mode === 'data' ? clean(reply.answer) : cleanFor(page, reply.answer)
        const chips = (reply.suggestions ?? []).map((s) => cleanFor(page, s)).filter(Boolean).slice(0, 3)
        setConversation((conv) => ({
          ...conv,
          chatId: reply.chat_id ?? conv.chatId,
          suggestions: chips,
          messages: [...conv.messages, {
            id: newId(), role: 'assistant', kind: 'answer', text: shown, mode: reply.mode,
            link: reply.mode === 'data' ? reply.link : null,
            rows: reply.mode === 'data' && reply.rows_preview ? reply.rows_preview : null,
            traceLink: reply.mode === 'trace' ? reply.trace?.link ?? null : null,
            records: reply.records?.length ? reply.records : null,
            lineage: reply.lineage?.fqn ? reply.lineage : null,
          }],
        }))
        // no AI follow-ups with the answer (a data answer never has them): the AI writes them once for this chat
        if (!chips.length) {
          const turns: PageHelpTurn[] = [...history, { role: 'user', text: q }, { role: 'assistant', text: shown.slice(0, SUGGEST_ANSWER_CHARS) }]
          loadChips(page, context, turns.slice(-6), reply.mode === 'data' ? reply.rows_preview?.headers : undefined)
        }
      }
    } catch (err) {
      if (stop.signal.aborted) {
        setConversation((conv) => ({ ...conv, suggestions: before, messages: [...conv.messages, { id: newId(), role: 'assistant', kind: 'error', text: 'Stopped - ask again when you are ready.' }] }))
      } else if (!(err instanceof AuthError)) {
        setConversation((conv) => ({ ...conv, suggestions: before, messages: [...conv.messages, { id: newId(), role: 'assistant', kind: 'error', text: failText(err) }] }))
      }
    } finally {
      if (stopper.current === stop) stopper.current = null
      setLive(null)
      setBusy(false)
    }
  }

  function onBoxKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void ask(text)
    }
  }

  const near = text.length >= max * 0.8
  // 21-Dec (the Chat tab): "Ask again" sits under the newest answer and asks its question once more
  const lastAnswer = conversation.messages.map((m) => m.kind).lastIndexOf('answer')
  const lastQuestion = [...conversation.messages.slice(0, Math.max(lastAnswer, 0))].reverse().find((m) => m.kind === 'question')?.text ?? ''
  // the chips' caption: under an answer they are its follow-ups, else (the greeting) suggestions
  const lastKind = [...conversation.messages].reverse().find((m) => m.role === 'assistant')?.kind
  const chipsCaption = lastKind === 'answer' ? 'Follow-up questions' : 'Suggested questions'
  // display: contents - no box of its own (in a full-screen grid it takes no cell); the button and the panel are fixed
  const widget = (
    <div ref={root} className="ui-scope contents" data-page-help="" data-page-help-place={host ? 'full-screen' : 'page'}>
      {open && (
        <div role={dock ? 'region' : 'dialog'} aria-label={dock ? 'Chat' : 'Page assistant'} data-page-help-panel=""
          onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); close() } }}
          data-page-help-docked={dock ? '' : undefined}
          className={cn(
            'flex flex-col overflow-hidden rounded-2xl border border-border bg-card text-foreground',
            dock ? 'h-full w-full' : cn(
              'fixed right-5 bottom-24 z-50 h-[520px] max-h-[calc(100vh-8rem)] w-[380px]',
              'shadow-[0_18px_50px_-12px_color-mix(in_srgb,var(--shadow-c)_40%,transparent)]',
              'max-[520px]:right-2 max-[520px]:left-2 max-[520px]:bottom-22 max-[520px]:w-auto'))}>
          <header className="flex flex-none items-center gap-2.5 border-b border-border bg-primary-soft px-3 py-2.5">
            <span className="relative inline-flex size-9 flex-none items-center justify-center rounded-full bg-primary text-primary-foreground">
              <Bot aria-hidden="true" className="size-5" />
              <Cog aria-hidden="true" className="absolute -right-0.5 -bottom-0.5 size-3.5 rounded-full bg-card p-px text-primary" />
            </span>
            <div className="flex min-w-0 flex-1 flex-col leading-tight">
              <h2 className="m-0 text-[14px] font-semibold text-heading">{dock ? 'Chat' : 'Page assistant'}</h2>
              <span className="truncate text-[11.5px] text-muted-foreground" data-page-help-title="">{context.title}</span>
            </div>
            <button type="button" className={ICON_BUTTON} aria-label="New conversation" title="New conversation" disabled={busy}
              onClick={() => { stopChips(); setConversation(() => EMPTY_CONVERSATION) }}>
              <RotateCcw aria-hidden="true" className="size-4" />
            </button>
            {!dock && (
              <>
                <button type="button" className={ICON_BUTTON} aria-label="Minimise" title="Minimise" onClick={close}>
                  <Minus aria-hidden="true" className="size-4" />
                </button>
                <button type="button" className={ICON_BUTTON} aria-label="Close" title="Close" onClick={close}>
                  <X aria-hidden="true" className="size-4" />
                </button>
              </>
            )}
          </header>

          <div className="relative flex min-h-0 flex-1 flex-col">
          <ol ref={list} role="log" aria-label="Conversation" aria-live="polite"
            onScroll={(e) => { const el = e.currentTarget; setAtEnd(el.scrollHeight - el.scrollTop - el.clientHeight < 40) }}
            className="m-0 flex min-h-0 flex-1 list-none flex-col gap-2.5 overflow-y-auto p-3">
            {conversation.messages.map((m, i) => (
              <Message key={m.id} message={m} onLink={() => setOpen(false)} docked={!!dock} busy={busy}
                onEdit={m.kind === 'question' ? () => { setText(m.text); box.current?.focus() } : undefined}
                onAgain={m.kind === 'answer' && i === lastAnswer && lastQuestion ? () => void ask(lastQuestion) : undefined} />
            ))}
            {busy && live?.text ? (
              <li className="flex flex-col gap-1" data-help-message="answer" data-streaming="">
                <div className="max-w-[92%] rounded-2xl rounded-bl-md bg-muted px-3 py-2 text-[13px] leading-relaxed text-foreground">
                  <AnswerText text={cleanFor(live.page, live.text)} />
                </div>
              </li>
            ) : busy && (
              <li className="flex items-center gap-2 self-start rounded-2xl rounded-bl-md bg-muted px-3 py-2.5" role="status" data-typing="">
                {live?.status
                  ? <><span className="text-[12.5px] text-muted-foreground" data-help-status="">{clean(live.status)}</span><Dots /></>
                  : <><Dots /><span className="sr-only">Thinking…</span></>}
              </li>
            )}
            {!busy && !!conversation.suggestions.length && (
              <li className="flex flex-col gap-1.5" data-help-chips={lastKind === 'answer' ? 'follow-ups' : 'suggestions'}>
                <span className="text-[10.5px] font-semibold tracking-[.08em] text-muted-foreground uppercase" aria-hidden="true">{chipsCaption}</span>
                <div className="flex flex-wrap gap-1.5" aria-label="Suggested questions" role="group">
                  {conversation.suggestions.map((s) => (
                    <button key={s} type="button" onClick={() => void ask(s)} data-suggestion=""
                      className="rounded-full border border-border bg-card px-2.5 py-1 text-left text-[12px] leading-snug text-primary transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring">
                      {s}
                    </button>
                  ))}
                </div>
              </li>
            )}
            {suggesting && !conversation.suggestions.length && (
              <li className="flex flex-wrap gap-1.5" role="status" data-help-chips-loading="">
                <span className="rounded-full border border-dashed border-border bg-card px-2.5 py-1 text-[12px] leading-snug text-muted-foreground" aria-hidden="true">…</span>
                <span className="sr-only">Writing questions you could ask…</span>
              </li>
            )}
          </ol>
          {dock && !atEnd && (
            <button type="button" aria-label="Jump to latest" title="Jump to latest"
              onClick={() => { const el = list.current; if (el) el.scrollTop = el.scrollHeight; setAtEnd(true) }}
              className="absolute right-4 bottom-3 inline-flex size-8 items-center justify-center rounded-full border border-border bg-card text-foreground shadow-sm hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring">
              <ArrowDown aria-hidden="true" className="size-4" />
            </button>
          )}
          </div>

          <div className="flex flex-none flex-col gap-2 border-t border-border p-2.5">
            <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); void ask(text) }}>
              <div className="flex min-w-0 flex-1 flex-col">
                <Textarea ref={box} rows={2} maxLength={max} aria-label="Your question about this page"
                  placeholder="Ask about this page…" value={text} className="min-h-0 text-[13px]!"
                  onChange={(e) => setText(e.target.value.slice(0, max))} onKeyDown={onBoxKey} />
                {near && <span className="self-end pt-0.5 text-[10.5px] text-muted-foreground" data-count="">{text.length}/{max}</span>}
              </div>
              {dock && modelChoice.models && <ModelPicker choice={modelChoice} big={false} />}
              {dock && busy ? (
                <button type="button" aria-label="Stop" title="Stop" onClick={() => stopper.current?.abort()}
                  className="inline-flex size-9 flex-none items-center justify-center rounded-full bg-foreground text-background focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
                  <Square aria-hidden="true" className="size-3.5 fill-current" />
                </button>
              ) : <button type="submit" aria-label="Send" title="Send" disabled={busy || !text.trim()}
                className="inline-flex size-9 flex-none items-center justify-center rounded-full bg-primary text-primary-foreground transition-opacity disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
                <ArrowUp aria-hidden="true" className="size-4" />
              </button>}
            </form>
          </div>
        </div>
      )}

      {!dock && <button ref={button} type="button" aria-label={BUTTON_NAME} title={BUTTON_NAME} aria-expanded={open}
        aria-haspopup="dialog" data-page-help-button="" onClick={() => setOpen(!open)}
        className={cn(
          'fixed right-5 bottom-5 z-50 inline-flex size-14 items-center justify-center rounded-full bg-primary text-primary-foreground',
          'shadow-[0_12px_28px_-10px_color-mix(in_srgb,var(--brand)_80%,transparent)] transition-transform hover:scale-105',
          'focus-visible:outline-3 focus-visible:outline-offset-3 focus-visible:outline-ring max-[520px]:right-3 max-[520px]:bottom-3')}>
        <Bot aria-hidden="true" className="size-7" strokeWidth={1.8} />
        <Cog aria-hidden="true" className="absolute right-2 bottom-2 size-4 rounded-full bg-card p-px text-primary" strokeWidth={2.2} />
      </button>}
    </div>
  )
  return host ? createPortal(widget, host) : widget
}
