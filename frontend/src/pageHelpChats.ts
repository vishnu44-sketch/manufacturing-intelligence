// 23-Dec: the page assistant's saved chats ("History" in its panel): the calls (/api/page-help/chats..., portal/
// page_chats_api.py), the pages' names and addresses, and the saver that keeps a chat after each answer.
import { ApiError, AuthError, request } from './api'
import type { PageHelpConversation } from './pageHelp'
import type { PageHelpLineage, PageHelpPage } from './pageHelpApi'

export interface PageChatMessage {
  role?: 'user' | 'assistant'
  kind: 'greeting' | 'question' | 'answer'
  text: string
  mode?: 'page' | 'data' | 'trace'
  link?: string
  trace_link?: string
  lineage?: PageHelpLineage
}
export interface PageChatSummary { id: number; key: string; page: PageHelpPage; page_title: string; title: string; updated_at: string }
export interface PageChatDetail extends PageChatSummary { messages: PageChatMessage[]; suggestions: string[]; chat_id: number | null }
export interface PageChatSave {
  key: string
  page: PageHelpPage
  page_title: string
  messages: PageChatMessage[]
  suggestions: string[]
  chat_id: number | null
}

export const pageChatsApi = {
  list: () => request<{ chats: PageChatSummary[] }>('GET', '/api/page-help/chats'),
  open: (id: number) => request<PageChatDetail>('GET', `/api/page-help/chats/${id}`),
  save: (chat: PageChatSave) => request<PageChatSummary>('POST', '/api/page-help/chats/save', chat),
  remove: (id: number) => request<{ deleted: boolean }>('POST', `/api/page-help/chats/${id}/delete`, {}),
}

/** The app's pages that tell the assistant what they show: name (as in the menu) and address. */
const PAGES: Record<Exclude<PageHelpPage, 'other'>, { name: string; path: string }> = {
  home: { name: 'Home', path: '/' },
  lifecycle: { name: 'Product Lifecycle', path: '/lifecycle' },
  graph: { name: 'Knowledge graph', path: '/graph' },
  'ml-dashboard': { name: 'ML Dashboard', path: '/ml-dashboard' },
  maintenance: { name: 'Machine Maintenance', path: '/maintenance' },
  cost: { name: 'Cost Estimator', path: '/cost' },
  history: { name: 'History', path: '/history' },
  catalog: { name: 'Data Catalog', path: '/catalog' },
}
/** The other pages ("other" with their title): their address, and who may open them. */
const OTHER_PATHS: Record<string, { path: string; staff?: boolean }> = {
  History: { path: '/history' },
  Users: { path: '/users', staff: true }, Documents: { path: '/documents', staff: true }, Data: { path: '/data', staff: true },
  SQL: { path: '/sql', staff: true }, 'Audit log': { path: '/audit', staff: true }, System: { path: '/system', staff: true },
}

export function pageName(page: PageHelpPage, title: string): string {
  return page === 'other' ? title || 'Another page' : PAGES[page]?.name ?? (title || 'Another page')
}

/** Where a chat's page is; null when it cannot be opened (an unknown page, an administrators' page for others). */
export function pagePath(page: PageHelpPage, title: string, staff: boolean): string | null {
  if (page !== 'other') return PAGES[page]?.path ?? null
  const found = OTHER_PATHS[title]
  return found && (staff || !found.staff) ? found.path : null
}

/** Which page of the app it is: the same key = the same page, whatever is selected on it. */
export function pageKeyOf(page: PageHelpPage, title: string): string {
  return page === 'other' ? `other|${title}` : page
}

/** A page that has not told what it shows yet (still loading) is known by its title. */
export function pageOfTitle(title: string): PageHelpPage {
  const found = Object.entries(PAGES).find(([page, info]) => page !== 'history' && info.name === title)
  return found ? (found[0] as PageHelpPage) : 'other'
}

/** The page a conversation belongs to (of its greeting); '' for an empty one. */
export function conversationPage(conversation: PageHelpConversation): string {
  return conversation.startedKey.split('||')[0]
}

/** A new chat's own name. Not crypto.randomUUID: the office address is plain http, where browsers do not have it. */
export function newChatKey(): string {
  return [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, '0')).join('')
}

const TEXT_CHARS = 6000 // the server cuts there too

/** The conversation as it is saved: its lines without errors, table rows or records; null before the first question. */
export function savedForm(conversation: PageHelpConversation): PageChatSave | null {
  const { chat, messages } = conversation
  if (!chat || !messages.some((m) => m.kind === 'question')) return null
  const lines: PageChatMessage[] = []
  for (const m of messages) {
    if (m.kind === 'error') continue
    lines.push({
      kind: m.kind, text: m.text.slice(0, TEXT_CHARS),
      ...(m.kind === 'answer' && m.mode ? { mode: m.mode } : {}),
      ...(m.link ? { link: m.link } : {}), ...(m.traceLink ? { trace_link: m.traceLink } : {}),
      ...(m.lineage ? { lineage: m.lineage } : {}),
    })
  }
  return { key: chat.key, page: chat.page, page_title: chat.title, messages: lines, suggestions: conversation.suggestions, chat_id: conversation.chatId }
}

export interface PageChatSaver {
  put: (chat: PageChatSave) => void
  flush: () => Promise<void> // resolves when everything waiting was tried
  drop: (key: string) => void
  stop: () => void
}

const RETRY_MS = 30_000

/** Saves chats one after another. What is not saved yet is also kept in the browser tab, so a reload or a server that
 *  is away for a moment loses nothing: it is tried again after RETRY_MS, with the next save and on the next load. */
export function createSaver(user: string): PageChatSaver {
  const store = `mi.pageHelpUnsaved.${user}`
  let waiting: Record<string, PageChatSave> = {}
  let running: Promise<void> | null = null
  let timer = 0
  try {
    const kept = JSON.parse(window.sessionStorage.getItem(store) ?? '{}') as unknown
    if (kept && typeof kept === 'object' && !Array.isArray(kept)) waiting = kept as Record<string, PageChatSave>
  } catch {
    // nothing readable: nothing waiting
  }
  function keep() {
    try {
      if (Object.keys(waiting).length) window.sessionStorage.setItem(store, JSON.stringify(waiting))
      else window.sessionStorage.removeItem(store)
    } catch {
      // storage blocked or full: kept in memory only
    }
  }
  async function run() {
    for (;;) {
      const key = Object.keys(waiting)[0]
      if (!key) return
      const chat = waiting[key]
      try {
        await pageChatsApi.save(chat)
      } catch (err) {
        // refused for good (400 / 404 / 413): given up; anything else (no connection, the server restarting): later
        if (!(err instanceof ApiError && [400, 404, 413].includes(err.status))) {
          if (!(err instanceof AuthError)) timer = window.setTimeout(() => void flush(), RETRY_MS)
          return
        }
      }
      if (waiting[key] === chat) delete waiting[key] // a newer version meanwhile: saved in the next round
      keep()
    }
  }
  function flush(): Promise<void> {
    window.clearTimeout(timer)
    running ??= run().finally(() => { running = null })
    return running
  }
  return {
    put(chat) {
      waiting[chat.key] = chat
      keep()
      void flush()
    },
    flush,
    drop(key) {
      delete waiting[key]
      keep()
    },
    stop: () => window.clearTimeout(timer),
  }
}
