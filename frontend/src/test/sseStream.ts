// 19-Dec: a fake Server-Sent Events reply for fakeFetch (the page assistant's /api/page-help/ask/stream): a
// text/event-stream Response whose body is a ReadableStream the test feeds event by event. Each send() is cut in two
// chunks in the middle of an event, so the reader has to keep the half event until the rest comes. Once the reader
// lets the stream go (after its done / error event), more events / end() are left out, as on a closed connection.
import type { Reply } from './fakeFetch'

export type SseEvent = { type: string; [key: string]: unknown }

export const SSE_HEADERS = { 'Content-Type': 'text/event-stream' }

/** One event as the server writes it. */
export function sseText(event: SseEvent): string {
  return `data: ${JSON.stringify(event)}\n\n`
}

/** A stream the test feeds: reply goes into fakeFetch; send() writes events (split mid-event), end() closes it. */
export function sseStream() {
  let feed!: ReadableStreamDefaultController<Uint8Array>
  const encoder = new TextEncoder()
  let closed = false
  let cancelled = false // 19-Dec: the reader lets the stream go after its done / error event (reader.cancel)
  const body = new ReadableStream<Uint8Array>({ start(c) { feed = c }, cancel() { cancelled = true } })
  const write = (text: string) => { if (!closed && !cancelled) feed.enqueue(encoder.encode(text)) }
  return {
    reply: { body, headers: SSE_HEADERS } as Reply,
    /** True once the reader let the stream go. */
    get cancelled() { return cancelled },
    /** The events, cut in two chunks inside the first event (after its first few characters). */
    send(...events: SseEvent[]) {
      const text = events.map(sseText).join('')
      const cut = Math.min(9, Math.floor(text.length / 2))
      write(text.slice(0, cut))
      write(text.slice(cut))
    },
    /** Any text as it is (e.g. a half event). */
    raw: write,
    end() {
      if (!closed && !cancelled) feed.close()
      closed = true
    },
  }
}

/** A finished stream: all the events, sent in chunks of `size` characters (cut anywhere, also inside an event). */
export function sseReply(events: SseEvent[], size = 7): Reply {
  const text = events.map(sseText).join('')
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      for (let at = 0; at < text.length; at += size) c.enqueue(encoder.encode(text.slice(at, at + size)))
      c.close()
    },
  })
  return { body, headers: SSE_HEADERS }
}
