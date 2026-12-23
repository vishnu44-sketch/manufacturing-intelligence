// 21-Dec: the Data Catalog Chat tab's "Chats" list - New chat, the person's saved chats (newest first; a click opens
// one again with its AI chips), and Delete. The chat itself is the page assistant drawn in the page (usePageHelpDock);
// this list saves its conversation (/api/catalog/chats/save) a moment after each answer - only the part since the
// Data Catalog's greeting. Kept apart from the Assistant's chats and (23-Dec) from the robot's: the docked chat has its
// own conversation (Store.docked), so it is saved only here and never in the robot's History.
import { MessageSquarePlus, MessagesSquare, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { catalogApi } from '../catalogApi'
import type { CatalogChatMessage, CatalogChatSummary } from '../catalogTypes'
import { EMPTY_CONVERSATION, type PageHelpMessage, usePageHelpStore } from '../pageHelp'
import { whenText } from './catalogData'

export const CATALOG_TITLE = 'Data Catalog'
const SAVE_WAIT_MS = 600
const CURRENT_KEY = 'mi-catalog-chat-id'

/** The part of the conversation that belongs to the Data Catalog: from its newest greeting on, without error lines. */
export function catalogPart(messages: PageHelpMessage[]): CatalogChatMessage[] {
  let start = -1
  messages.forEach((m, i) => { if (m.kind === 'greeting' && m.title === CATALOG_TITLE) start = i })
  if (start < 0) return []
  return messages.slice(start)
    .filter((m): m is PageHelpMessage & { kind: CatalogChatMessage['kind'] } => m.kind !== 'error')
    .map((m) => ({ role: m.role, kind: m.kind, text: m.text, ...(m.kind === 'answer' && m.lineage ? { lineage: m.lineage } : {}) }))
}

function readCurrent(): number | null {
  try {
    return Number(window.sessionStorage.getItem(CURRENT_KEY)) || null
  } catch {
    return null
  }
}

function keepCurrent(id: number | null) {
  try {
    if (id) window.sessionStorage.setItem(CURRENT_KEY, String(id))
    else window.sessionStorage.removeItem(CURRENT_KEY)
  } catch {
    // storage blocked: the open chat is forgotten on a reload
  }
}

export default function CatalogChats({ startedKey }: { startedKey: string }) {
  const store = usePageHelpStore()?.docked
  const [chats, setChats] = useState<CatalogChatSummary[] | null>(null)
  const [current, setCurrentState] = useState<number | null>(readCurrent)
  const [error, setError] = useState('')
  const currentRef = useRef(current)
  const lastSaved = useRef('')

  function setCurrent(id: number | null) {
    currentRef.current = id
    keepCurrent(id)
    setCurrentState(id)
  }

  useEffect(() => {
    let gone = false
    catalogApi.chats()
      .then((reply) => { if (!gone) setChats(reply.chats) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'Your chats could not be read.')) })
    return () => { gone = true }
  }, [])

  // save the open chat a moment after each answer (not while one is being written)
  const conversation = store?.conversation ?? EMPTY_CONVERSATION
  const busy = !!store?.busy
  const part = catalogPart(conversation.messages)
  const signature = JSON.stringify([part, conversation.suggestions])
  useEffect(() => {
    if (busy || !part.some((m) => m.kind === 'question') || signature === lastSaved.current) return
    const wait = window.setTimeout(() => {
      lastSaved.current = signature
      catalogApi.saveChat(currentRef.current, part, conversation.suggestions)
        .then((row) => {
          setCurrent(row.id)
          setChats((now) => [row, ...(now ?? []).filter((c) => c.id !== row.id)])
        })
        .catch(() => { lastSaved.current = '' }) // tried again after the next answer
    }, SAVE_WAIT_MS)
    return () => window.clearTimeout(wait)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the signature holds the part and the chips
  }, [signature, busy])

  // an emptied chat (New chat): the next answer starts a new saved chat
  const empty = conversation.messages.length === 0
  useEffect(() => {
    if (empty && currentRef.current) {
      setCurrent(null)
      lastSaved.current = ''
    }
  }, [empty])

  if (!store) return null
  const { setConversation } = store

  function newChat() {
    setCurrent(null)
    lastSaved.current = ''
    setConversation(() => EMPTY_CONVERSATION) // the assistant greets again and the AI writes new chips
  }

  async function open(id: number) {
    if (busy || id === current) return
    setError('')
    try {
      const chat = await catalogApi.chat(id)
      const messages: PageHelpMessage[] = chat.messages.map((m, i) => ({
        id: -(i + 1), role: m.role, kind: m.kind, text: m.text, ...(m.lineage?.fqn ? { lineage: m.lineage } : {}),
        ...(m.kind === 'greeting' ? { title: CATALOG_TITLE } : {}), ...(m.kind === 'answer' ? { mode: 'page' as const } : {}),
      }))
      lastSaved.current = JSON.stringify([catalogPart(messages), chat.suggestions])
      setCurrent(id)
      setConversation(() => ({ messages, suggestions: chat.suggestions, chatId: null, startedKey }))
    } catch (err) {
      if (!(err instanceof AuthError)) setError(problemText(err, 'That chat could not be opened.'))
    }
  }

  async function remove(id: number) {
    setError('')
    try {
      await catalogApi.deleteChat(id)
      setChats((now) => (now ?? []).filter((c) => c.id !== id))
      if (id === current) newChat()
    } catch (err) {
      if (!(err instanceof AuthError)) setError(problemText(err, 'That chat could not be deleted.'))
    }
  }

  return (
    <Card className="flex min-h-0 flex-col gap-2 px-3 py-3" aria-label="Chats" role="region">
      <Button onClick={newChat} disabled={busy} className="w-full justify-start">
        <MessageSquarePlus aria-hidden="true" />New chat
      </Button>
      <h2 className="m-0 mt-1 px-1 text-[10.5px] font-semibold tracking-[.08em] text-muted-foreground uppercase">Chats</h2>
      {error && <p role="alert" className="m-0 px-1 text-[12.5px] text-destructive">{error}</p>}
      {chats === null && !error ? <p className="m-0 px-1 text-[12.5px] text-muted-foreground">Loading…</p>
        : chats && !chats.length ? (
          <p className="m-0 px-1 text-[12.5px] text-muted-foreground">No saved chats yet - your chats are kept here after the first answer.</p>
        ) : (
          <ul className="m-0 flex min-h-0 list-none flex-col gap-1 overflow-y-auto p-0">
            {(chats ?? []).map((c) => (
              <li key={c.id} className={cn('group flex items-center gap-1 rounded-lg', c.id === current && 'bg-accent')}>
                <button type="button" onClick={() => void open(c.id)} disabled={busy} aria-current={c.id === current ? 'true' : undefined}
                  className="flex min-w-0 flex-1 items-start gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-60">
                  <MessagesSquare aria-hidden="true" className="mt-0.5 size-4 flex-none text-muted-foreground" />
                  <span className="flex min-w-0 flex-col">
                    <span className="truncate text-[13px] text-heading">{c.title}</span>
                    <span className="text-[11px] text-muted-foreground">{whenText(c.updated_at)} · {c.questions} {c.questions === 1 ? 'question' : 'questions'}</span>
                  </span>
                </button>
                <button type="button" onClick={() => void remove(c.id)} disabled={busy} aria-label={`Delete chat: ${c.title}`} title="Delete chat"
                  className="inline-flex size-7 flex-none items-center justify-center rounded-md text-muted-foreground opacity-60 hover:bg-accent hover:text-destructive hover:opacity-100 focus-visible:opacity-100">
                  <Trash2 aria-hidden="true" className="size-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
    </Card>
  )
}
