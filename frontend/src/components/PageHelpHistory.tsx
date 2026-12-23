// 23-Dec: the page assistant's History (inside its panel, instead of the conversation): the person's saved chats, newest
// first - the first question, the page and when. A click opens one (PageHelpWidget.openChat), the bin deletes it. The
// Back arrow, Escape and the header are the widget's.
import { MessagesSquare, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Dots } from '@/components/ui/dots'
import { cn } from '@/lib/utils'
import { ApiError, AuthError } from '../api'
import { type PageChatDetail, type PageChatSaver, type PageChatSummary, pageChatsApi, pageName } from '../pageHelpChats'
import { whenText } from './catalogData'

export default function PageHelpHistory({ saver, currentKey, busy, onOpen, onCurrent, onDeleted }: {
  saver: PageChatSaver
  currentKey: string            // the chat in the panel ('' = not saved)
  busy: boolean                 // an answer is being written: the chat in the panel stays
  onOpen: (chat: PageChatDetail) => void
  onCurrent: () => void         // the chat in the panel was picked
  onDeleted: (key: string) => void
}) {
  const [chats, setChats] = useState<PageChatSummary[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [working, setWorking] = useState(0) // the chat being opened or deleted
  const root = useRef<HTMLDivElement>(null)
  const gone = useRef(false)
  useEffect(() => {
    gone.current = false
    return () => { gone.current = true }
  }, [])

  useEffect(() => {
    let old = false
    setFailed(false)
    saver.flush() // the newest answer first, so its chat is in the list
      .then(() => pageChatsApi.list())
      .then((reply) => { if (!old) setChats(reply.chats) })
      .catch((err) => { if (!old && !(err instanceof AuthError)) setFailed(true) })
    return () => { old = true }
  }, [saver, tries])

  function forget(chat: PageChatSummary) {
    const at = (chats ?? []).findIndex((c) => c.id === chat.id)
    setChats((now) => (now ?? []).filter((c) => c.id !== chat.id))
    // the focus goes on to the chat that takes its place, else to the list itself
    window.setTimeout(() => {
      const rows = root.current?.querySelectorAll<HTMLElement>('[data-help-chat] > button:first-child')
      const next = rows?.length ? rows[Math.min(at, rows.length - 1)] : root.current
      next?.focus()
    }, 0)
  }

  async function open(chat: PageChatSummary) {
    if (working) return
    if (chat.key === currentKey) return onCurrent()
    if (busy) return
    setError('')
    setWorking(chat.id)
    try {
      const found = await pageChatsApi.open(chat.id)
      if (!gone.current) onOpen(found)
    } catch (err) {
      if (err instanceof AuthError || gone.current) return
      const missing = err instanceof ApiError && err.status === 404
      if (missing) forget(chat)
      setError(missing ? 'That chat is no longer there.' : 'That chat could not be opened - please try again.')
    } finally {
      setWorking(0)
    }
  }

  async function remove(chat: PageChatSummary) {
    if (working || (busy && chat.key === currentKey)) return
    setError('')
    setWorking(chat.id)
    try {
      await saver.flush()
      saver.drop(chat.key) // never saved again after it is deleted
      await pageChatsApi.remove(chat.id).catch((err) => {
        if (!(err instanceof ApiError && err.status === 404)) throw err // deleted already: fine
      })
      onDeleted(chat.key)
      if (!gone.current) forget(chat)
    } catch (err) {
      if (!(err instanceof AuthError)) setError('That chat could not be deleted - please try again.')
    } finally {
      setWorking(0)
    }
  }

  return (
    <div ref={root} tabIndex={-1} className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto p-3 outline-none" data-page-help-history="">
      {busy && <p className="m-0 px-1 text-[12px] text-muted-foreground">An answer is being written - another chat can be opened when it is done.</p>}
      {error && <p role="alert" className="m-0 px-1 text-[12.5px] text-destructive">{error}</p>}
      {failed ? (
        <div role="alert" className="flex flex-col items-start gap-2 px-1 text-[12.5px] text-destructive">
          Your chats could not be read right now.
          <Button variant="outline" size="sm" onClick={() => setTries((n) => n + 1)}>Try again</Button>
        </div>
      ) : chats === null ? (
        <p role="status" className="m-0 flex items-center gap-2 px-1 text-[12.5px] text-muted-foreground"><Dots />Loading your chats…</p>
      ) : !chats.length ? (
        <div className="m-auto flex max-w-[240px] flex-col items-center gap-2 text-center text-[12.5px] text-muted-foreground">
          <MessagesSquare aria-hidden="true" className="size-6" />
          No saved chats yet - a chat is kept here after its first answer.
        </div>
      ) : (
        <ul aria-label="Saved chats" className="m-0 flex list-none flex-col gap-1 p-0">
          {chats.map((c) => {
            const current = c.key === currentKey
            return (
              <li key={c.id} data-help-chat="" className={cn('flex items-center gap-1 rounded-lg', current && 'bg-accent')}>
                <button type="button" onClick={() => void open(c)} disabled={busy && !current} aria-current={current ? 'true' : undefined}
                  className="flex min-w-0 flex-1 flex-col rounded-lg px-2 py-1.5 text-left hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-60">
                  <span className="line-clamp-2 text-[13px] leading-snug wrap-anywhere text-heading">{c.title}</span>
                  <span className="text-[11px] text-muted-foreground">{pageName(c.page, c.page_title)} · {whenText(c.updated_at)}</span>
                </button>
                <button type="button" onClick={() => void remove(c)} disabled={busy && current} aria-label={`Delete chat: ${c.title}`} title="Delete chat"
                  className="inline-flex size-7 flex-none items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-destructive focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-40">
                  <Trash2 aria-hidden="true" className="size-3.5" />
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
