// 18-Dec: the page assistant's shared state (components/PageHelpWidget.tsx is the button and the chat panel).
// - PageHelpProvider (once, in App.tsx, around the signed-in pages): the context the page on screen published and the
//   panel's conversation. It stays while the panel is closed and is kept for this browser tab (sessionStorage, per
//   user), so a page reload keeps it too.
//   23-Dec owner: every chat belongs to ONE page. Moving to a different page of the app starts a new chat there (a new
//   selection, popup, step or product on the same page does not); an answer still being written is finished first, in
//   its own chat (PageHelpWidget.tsx). After each answer the chat is saved for the person (pageHelpChats.ts,
//   /api/page-help/chats) and listed in the panel's History.
//   Two conversations are kept: `main` (the robot's panel, saved in History) and `docked` (the Data Catalog's Chat tab,
//   which saves its own "Chats" list: CatalogChats.tsx) - so no chat is saved twice.
// - usePageHelpContext(page, context): a page tells the assistant what it shows - its title, the selection (product,
//   stage, machine ...), up to 12 short summary lines (KPI label: value, status) and its Past / Present / Future
//   analysis. Only what the page shows; trimContext keeps it under ~8 KB. Without the provider (a page rendered on its
//   own in a test) the hook does nothing. A page without the hook is sent as "other" with its title.
// - 19-Dec owner ("when I gave full screen that bot going hide - don't hide, stay on that page only"): in full screen
//   the assistant is drawn INSIDE the full-screen element, so it stays on screen. The browser's own full screen
//   (Fullscreen API) the widget follows by itself; a page's own full-screen layer (a fixed layer over the page, e.g. the
//   Knowledge graph when the browser refuses its full screen) tells it with usePageHelpHost. Only the place changes:
//   the conversation, the open panel and an answer being written stay.
import { type ReactNode, type RefObject, createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import type { PageHelpAnalysis, PageHelpContext, PageHelpPage, PageHelpLineage, PageHelpRecords } from './pageHelpApi'
import { type PageChatSaver, createSaver, savedForm } from './pageHelpChats'

/** The most JSON a page context may be (the server trims too). */
export const CONTEXT_LIMIT = 8000

/** One line of the panel: a greeting (with the page it is about), a question, an answer or a friendly error. */
export interface PageHelpMessage {
  id: number
  role: 'user' | 'assistant'
  kind: 'greeting' | 'question' | 'answer' | 'error'
  text: string
  title?: string // greeting: the page it is about
  mode?: 'page' | 'data' | 'trace'
  link?: string | null
  traceLink?: string | null // 19-Dec: a trace answer's "Open in Knowledge graph" (/graph?trace=...)
  rows?: { headers: string[]; rows: unknown[][] } | null
  records?: PageHelpRecords[] | null // 21-Dec: the catalog's failed records the answer used (the Chat tab's table)
  lineage?: PageHelpLineage | null // 22-Dec: the table whose column lineage the Chat tab draws under the answer
}

export interface PageHelpConversation {
  messages: PageHelpMessage[]
  suggestions: string[]
  chatId: number | null // the Assistant chat of an earlier hand-over
  startedKey: string // "<page>||<selection>" of the last greeting / chips (19-Dec: a greeting only for a new page)
  chat?: { key: string; page: PageHelpPage; title: string } // 23-Dec: what it is saved as (made with the first question)
  openedOn?: string // 23-Dec: a chat of another page, opened from History while this page (its key) was on screen
}

export const EMPTY_CONVERSATION: PageHelpConversation = { messages: [], suggestions: [], chatId: null, startedKey: '' }

interface Published {
  owner: object
  page: PageHelpPage
  context: PageHelpContext
  json: string
}

export interface PageHelpSlot {
  conversation: PageHelpConversation
  setConversation: (change: (c: PageHelpConversation) => PageHelpConversation) => void
  busy: boolean // a question or a greeting is on its way
  setBusy: (busy: boolean) => void
}

interface Store {
  published: Published | null
  main: PageHelpSlot   // the robot's panel
  docked: PageHelpSlot // the Data Catalog's Chat tab
  showSaved: (conversation: PageHelpConversation) => void // main: a chat that is saved already (not saved again)
  saver: PageChatSaver
  open: boolean
  setOpen: (open: boolean) => void
  host: HTMLElement | null // a page's own full-screen layer the assistant is drawn in (usePageHelpHost), or null
  dock: HTMLElement | null // 21-Dec: a page's chat area the assistant is drawn in full size, always open (usePageHelpDock)
}

interface Publisher {
  publish: (owner: object, page: PageHelpPage, json: string) => void
  unpublish: (owner: object) => void
  host: (owner: object, element: HTMLElement | null) => void
  dock: (owner: object, element: HTMLElement | null) => void
}

const StoreContext = createContext<Store | null>(null)
const PublisherContext = createContext<Publisher | null>(null)

const KEEP_MESSAGES = 40

// 19-Dec: the saved conversation carries this version. A save without it (or with another one, or one that does not
// parse) is removed on load and the robot starts fresh - so a save from before the "AI-only suggestions" change (old
// fixed chips such as "What does this path show?" and old-style answers) never comes back after a reload.
// BUMP THIS whenever the saved message / chip format (PageHelpMessage, PageHelpConversation) changes.
// 23-Dec: 3 = one chat per page (a version 2 save could hold questions of several pages).
export const STORAGE_VERSION = 3

function forget(place: string) {
  try {
    window.sessionStorage.removeItem(place)
  } catch {
    // storage blocked: nothing saved
  }
}

function readConversation(place: string): PageHelpConversation {
  try {
    const raw = window.sessionStorage.getItem(place)
    if (!raw) return EMPTY_CONVERSATION
    const saved = JSON.parse(raw) as Partial<PageHelpConversation> & { version?: unknown }
    if (!saved || typeof saved !== 'object' || saved.version !== STORAGE_VERSION) {
      forget(place) // an old-format save: dropped
      return EMPTY_CONVERSATION
    }
    return {
      messages: Array.isArray(saved.messages) ? saved.messages : [],
      suggestions: Array.isArray(saved.suggestions) ? saved.suggestions : [],
      chatId: typeof saved.chatId === 'number' ? saved.chatId : null,
      startedKey: typeof saved.startedKey === 'string' ? saved.startedKey : '',
      ...(saved.chat?.key ? { chat: saved.chat } : {}),
      ...(saved.openedOn ? { openedOn: saved.openedOn } : {}),
    }
  } catch {
    forget(place) // does not parse: dropped
    return EMPTY_CONVERSATION
  }
}

/** One conversation, kept for this browser tab under `place`. */
function useSlot(place: string): PageHelpSlot {
  const [conversation, setConversationState] = useState<PageHelpConversation>(() => readConversation(place))
  const [busy, setBusy] = useState(false)
  const setConversation = useCallback((change: (c: PageHelpConversation) => PageHelpConversation) => {
    setConversationState((c) => {
      const next = change(c)
      return next.messages.length > KEEP_MESSAGES ? { ...next, messages: next.messages.slice(-KEEP_MESSAGES) } : next
    })
  }, [])
  useEffect(() => {
    try {
      if (!conversation.messages.length && !conversation.startedKey) window.sessionStorage.removeItem(place)
      else window.sessionStorage.setItem(place, JSON.stringify({ version: STORAGE_VERSION, ...conversation }))
    } catch {
      // storage blocked: the conversation lasts until the page is loaded again
    }
  }, [conversation, place])
  return useMemo(() => ({ conversation, setConversation, busy, setBusy }), [conversation, setConversation, busy])
}

const savedText = (conversation: PageHelpConversation) => JSON.stringify(savedForm(conversation))

const cut = (text: unknown, most: number) => {
  const s = String(text ?? '').trim()
  return s.length > most ? `${s.slice(0, most - 1)}…` : s
}

/** The context as it is sent: short fields, at most 12 summary lines, and under CONTEXT_LIMIT as JSON (the analysis
 *  blocks go first, then the summary lines, when it is still too big). */
export function trimContext(context: PageHelpContext, limit = CONTEXT_LIMIT): PageHelpContext {
  const selection: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(context.selection ?? {}).slice(0, 12)) {
    if (value === undefined || value === null || value === '') continue
    if (typeof value === 'string') selection[key] = cut(value, 160)
    else if (typeof value === 'object') {
      const text = JSON.stringify(value)
      selection[key] = text.length <= 600 ? value : cut(text, 600) // a big object goes as shortened text
    } else selection[key] = value
  }
  const out: PageHelpContext = { title: cut(context.title, 120) }
  if (Object.keys(selection).length) out.selection = selection
  const summary = (context.summary ?? []).map((line) => cut(line, 180)).filter(Boolean).slice(0, 12)
  if (summary.length) out.summary = summary
  const analysis: PageHelpAnalysis[] = (context.analysis ?? []).map((a) => ({
    name: cut(a.name, 80), status: cut(a.status, 20), past: cut(a.past, 320), present: cut(a.present, 320),
    future: (a.future ?? []).map((d) => cut(d, 200)).filter(Boolean).slice(0, 3),
  }))
  if (analysis.length) out.analysis = analysis
  while (JSON.stringify(out).length > limit && out.analysis?.length) {
    out.analysis = out.analysis.slice(0, -1)
    if (!out.analysis.length) delete out.analysis
  }
  while (JSON.stringify(out).length > limit && out.summary?.length) {
    out.summary = out.summary.slice(0, -1)
    if (!out.summary.length) delete out.summary
  }
  return out
}

export function PageHelpProvider({ user, children }: { user: string; children: ReactNode }) {
  const [published, setPublished] = useState<Published | null>(null)
  const main = useSlot(`mi.pageHelp.${user}`)
  const docked = useSlot(`mi.pageHelpDock.${user}`)
  const [open, setOpen] = useState(false)
  const [host, setHost] = useState<{ owner: object; element: HTMLElement } | null>(null)
  const [dock, setDock] = useState<{ owner: object; element: HTMLElement } | null>(null)
  const [question, setQuestion] = useState<PageHelpQuestion | null>(null) // 19-Dec: usePageHelpAsk

  // 23-Dec: the robot's chat is saved after each answer (not while one is being written). What the browser tab kept was
  // saved before the reload - but not a question whose answer the reload cut off
  const [saver] = useState(() => createSaver(user))
  const lastSaved = useRef<string | null>(null)
  if (lastSaved.current === null) {
    lastSaved.current = main.conversation.messages.at(-1)?.kind === 'question' ? '' : savedText(main.conversation)
  }
  useEffect(() => {
    void saver.flush() // what an earlier load could not save
    return () => saver.stop()
  }, [saver])
  const { conversation, busy, setConversation } = main
  useEffect(() => {
    if (busy) return
    const chat = savedForm(conversation)
    if (!chat || JSON.stringify(chat) === lastSaved.current) return
    lastSaved.current = JSON.stringify(chat)
    saver.put(chat)
  }, [conversation, busy, saver])
  const showSaved = useCallback((c: PageHelpConversation) => {
    lastSaved.current = savedText(c)
    setConversation(() => c)
  }, [setConversation])

  const publisher = useMemo<Publisher>(() => ({
    publish: (owner, page, json) => setPublished((prev) => (
      prev && prev.owner === owner && prev.page === page && prev.json === json
        ? prev : { owner, page, json, context: JSON.parse(json) as PageHelpContext })),
    unpublish: (owner) => setPublished((prev) => (prev && prev.owner === owner ? null : prev)),
    host: (owner, element) => setHost((prev) => {
      if (element) return prev && prev.owner === owner && prev.element === element ? prev : { owner, element }
      return prev && prev.owner === owner ? null : prev
    }),
    dock: (owner, element) => setDock((prev) => {
      if (element) return prev && prev.owner === owner && prev.element === element ? prev : { owner, element }
      return prev && prev.owner === owner ? null : prev
    }),
  }), [])

  const hostElement = host?.element ?? null
  const dockElement = dock?.element ?? null
  const store = useMemo<Store>(() => ({ published, main, docked, showSaved, saver, open, setOpen, host: hostElement, dock: dockElement }),
    [published, main, docked, showSaved, saver, open, hostElement, dockElement])

  return (
    <PublisherContext.Provider value={publisher}>
      <StoreContext.Provider value={store}>
        <AskContext.Provider value={{ question, setQuestion, setOpen }}>{children}</AskContext.Provider>
      </StoreContext.Provider>
    </PublisherContext.Provider>
  )
}

/** The page assistant's state (the widget); null outside PageHelpProvider. */
export function usePageHelpStore(): Store | null {
  return useContext(StoreContext)
}

/** A page publishes what it shows to the page assistant (see the file note). The context may be rebuilt on every
 *  render: it is compared as JSON. */
export function usePageHelpContext(page: PageHelpPage, context: PageHelpContext) {
  const publisher = useContext(PublisherContext)
  const [owner] = useState(() => ({}))
  const json = JSON.stringify(trimContext(context))
  useEffect(() => {
    publisher?.publish(owner, page, json)
  }, [publisher, owner, page, json])
  useEffect(() => () => publisher?.unpublish(owner), [publisher, owner])
}

/** 19-Dec: a page's own full-screen layer (see the file note): while `active`, the page assistant is drawn inside the
 *  element of `ref`, so it stays on top of it. Not needed for the browser's own full screen (the widget follows
 *  fullscreenchange itself). Without the provider it does nothing. */
export function usePageHelpHost(ref: RefObject<HTMLElement | null>, active: boolean) {
  const publisher = useContext(PublisherContext)
  const [owner] = useState(() => ({}))
  // after every render: the element can only be read once it is drawn (an unchanged one changes nothing)
  useEffect(() => {
    publisher?.host(owner, active ? ref.current : null)
  })
  useEffect(() => () => publisher?.host(owner, null), [publisher, owner])
}

/** 21-Dec (the Data Catalog's Chat tab): while `active`, the page assistant is drawn INSIDE the element of `ref`, full
 *  size and always open (no robot button, no minimise) - the same greeting and AI chips as the robot's panel; 23-Dec: with
 *  its own conversation (Store.docked), New chat and saved chats (CatalogChats.tsx). Without the provider it does nothing. */
export function usePageHelpDock(ref: RefObject<HTMLElement | null>, active: boolean) {
  const publisher = useContext(PublisherContext)
  const [owner] = useState(() => ({}))
  useEffect(() => {
    publisher?.dock(owner, active ? ref.current : null)
  })
  useEffect(() => () => publisher?.dock(owner, null), [publisher, owner])
}

// 19-Dec (Product Lifecycle, "Ask AI about this"): a page asks the page assistant a question for the user - the panel
// opens and the widget asks it once its greeting is there (null: only opens the panel). Without the provider: null.
export interface PageHelpQuestion {
  id: number
  text: string
}

const AskContext = createContext<{
  question: PageHelpQuestion | null
  setQuestion: (q: PageHelpQuestion | null | ((now: PageHelpQuestion | null) => PageHelpQuestion | null)) => void
  setOpen: (open: boolean) => void
} | null>(null)

let lastQuestion = 0

/** Ask the page assistant (see above); null outside PageHelpProvider. */
export function usePageHelpAsk(): ((question: string | null) => void) | null {
  const ctx = useContext(AskContext)
  return useMemo(() => (ctx ? (question: string | null) => {
    const text = (question ?? '').trim()
    if (text) ctx.setQuestion({ id: ++lastQuestion, text })
    ctx.setOpen(true)
  } : null), [ctx])
}

/** The widget's side: the question waiting to be asked, and take() once it is asked. */
export function usePageHelpQuestion(): { question: PageHelpQuestion | null; take: (id: number) => void } | null {
  const ctx = useContext(AskContext)
  return useMemo(() => (ctx ? {
    question: ctx.question,
    take: (id: number) => ctx.setQuestion((now) => (now && now.id === id ? null : now)),
  } : null), [ctx])
}
