// 18-Dec: the page assistant's calls (/api/page-help/..., portal) - the small chat panel at the bottom right of every
// signed-in page. Kept apart from api.ts; they use its request helper (session cookie, CSRF token, 401 -> Login page).
//   start: a greeting sentence about what the page shows (rule-based on the server, no AI call) - 19-Dec: no questions;
//   suggest (19-Dec owner: "only no hardcode - AI suggestion questions should come"): the chips' questions, written by
//          the AI for the page and the chat so far (one small call; [] when no AI model answered - never a fixed list);
//   ask:   a question about the page (answered from the page context) or a new data question (handed to the
//          Assistant; the reply then has a rows preview and a link to the full answer).
//   askStream (19-Dec): the same question, the answer streamed as Server-Sent Events (/api/page-help/ask/stream).
import { ApiError, StreamUnavailable, check, request, send } from './api'

/** The pages the server knows; any other page is "other" (with its title). */
export type PageHelpPage = 'home' | 'lifecycle' | 'graph' | 'ml-dashboard' | 'maintenance' | 'cost' | 'history' | 'catalog' | 'other'

/** One Past / Present / Future analysis block the page shows. */
export interface PageHelpAnalysis {
  name: string
  status: string
  past: string
  present: string
  future: string[]
}

/** What the page shows (only that; <= ~8 KB as JSON - see trimContext in pageHelp.tsx). */
export interface PageHelpContext {
  title: string
  selection?: Record<string, unknown>
  summary?: string[]
  analysis?: PageHelpAnalysis[]
}

export interface PageHelpTurn {
  role: 'user' | 'assistant'
  text: string
}

export interface PageHelpStartReply {
  greeting: string
  suggestions: string[] // 19-Dec: always [] (the chips come from suggest)
}

export interface PageHelpSuggestReply {
  suggestions: string[]
  tokens?: number
}

/** The suggest body: the page, what it shows, the chat so far (none for the opening chips) and, after a data answer,
 *  the column names of its rows. */
export interface PageHelpSuggestBody {
  page: PageHelpPage
  context: PageHelpContext
  history: PageHelpTurn[]
  columns?: string[]
}

/** 19-Dec (traceability step 4): what a trace answer followed (page_trace.py's block) - link = the Knowledge graph's
 *  trace view (/graph?trace=<start>&dir=<dir>, or the ranking /graph?trace=&rank=..&measure=..), null for an unknown id. */
export interface PageHelpTrace {
  kind: 'trace' | 'rank'
  start: string | null
  start_label: string
  direction: 'backward' | 'forward' | null
  rank: string | null
  measure: 'nc' | 'claim' | null
  period: { from: string | null; to: string | null } | null
  path: { step: number; hop: string; title: string; to: string; count: number }[]
  path_text: string
  link: string | null
  found: boolean
  as_of: string | null
}

export interface PageHelpAskReply {
  answer: string
  mode: 'page' | 'data' | 'trace'
  trace?: PageHelpTrace | null
  suggestions: string[]
  chat_id: number | null
  question_id: number | null
  link: string | null
  rows_preview: { headers: string[]; rows: unknown[][] } | null
  records?: PageHelpRecords[] // 21-Dec: the Data Catalog page only
  lineage?: PageHelpLineage | null // 22-Dec: the Data Catalog page only - the table a lineage question is about
  tokens: number
  error: string | null
}

/** 22-Dec: the table whose end-to-end column lineage the Chat tab draws under a lineage answer. */
export interface PageHelpLineage { fqn: string; name: string }

/** 21-Dec: the failed records of one catalog rule an answer used (portal/page_help.catalog_records). */
export interface PageHelpRecords { rule: string; fqn: string; table: string; columns: string[]; rows: string[][]; rows_kept: number }

export const pageHelpApi = {
  start: (page: PageHelpPage, context: PageHelpContext) =>
    request<PageHelpStartReply>('POST', '/api/page-help/start', { page, context }),
  suggest: (body: PageHelpSuggestBody) =>
    request<PageHelpSuggestReply>('POST', '/api/page-help/suggest', body),
  // 22-Dec: model = the AI model an administrator chose (the Data Catalog chat's model pill; 'auto' = the chain)
  ask: (body: { page: PageHelpPage; context: PageHelpContext; question: string; history: PageHelpTurn[]; chat_id: number | null; model?: string },
    signal?: AbortSignal) =>
    request<PageHelpAskReply>('POST', '/api/page-help/ask', body, signal),
}

/** One event of the streamed ask (besides "done" / "error", which end it). */
export type PageHelpStreamEvent =
  | { type: 'token'; text: string }   // a piece of the answer as it is written
  | { type: 'status'; text: string }  // "Checking the database..." while the Assistant looks it up
  | { type: 'reset' }                 // the text so far is taken back

const SSE_TYPE = 'text/event-stream'
const STREAM_LOST = 'The connection was lost while the answer was being written - please ask again.'
export const STREAM_STALLED = 'The answer stopped coming - please ask again.'
/** 19-Dec: a stream that sends nothing for this long is given up (the panel must never stay busy for ever: a proxy or
 *  a server that keeps the connection open without a word). A hand-over to the Assistant sends its status at once. */
export const STREAM_IDLE_MS = 180_000

type AskBody = Parameters<typeof pageHelpApi.ask>[0]

/** The question with the answer streamed: onEvent gets each piece / status as it comes; the promise gives the same
 *  reply as pageHelpApi.ask (its answer is the cleaned final text). A refused question (400, 404, 429 ...) and a
 *  sign-in problem fail as ask does; an "error" event fails as an ApiError with its status; StreamUnavailable when
 *  no event came back at all (the caller then asks the plain way). 19-Dec: the stream is always let go at the end
 *  (done, error, a broken stream: reader.cancel), and nothing for idleMs = STREAM_STALLED (an ApiError 0). */
export async function askStream(body: AskBody, onEvent: (event: PageHelpStreamEvent) => void,
  idleMs = STREAM_IDLE_MS, signal?: AbortSignal): Promise<PageHelpAskReply> {
  let response: Response
  try {
    response = await send('POST', '/api/page-help/ask/stream', body, SSE_TYPE, signal)
  } catch {
    throw new StreamUnavailable('The stream could not be opened.')
  }
  const type = response.headers.get('Content-Type') ?? ''
  if (!type.includes(SSE_TYPE) || !response.body) {
    // 404: a server without the stream route answers {"detail": "Not found."} - the same reply as a chat that is not
    // the user's own, so both go the plain way (that one then fails with the same 404; it is checked before any AI call)
    if (type.includes('application/json') && ![404, 405].includes(response.status)) {
      let data: unknown = null
      try {
        data = await response.json()
      } catch {
        data = null
      }
      check(response, data) // the question's own problem (400, 401, 403, 429): shown as with ask
    }
    throw new StreamUnavailable(`The stream answered ${response.status} ${type}.`)
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let seen = false
  const handle = (block: string): PageHelpAskReply | null => {
    const data = block.split('\n').filter((line) => line.startsWith('data:')).map((line) => line.slice(5).trimStart()).join('\n')
    if (!data) return null
    let event: { type: string; [key: string]: unknown }
    try {
      event = JSON.parse(data)
    } catch {
      return null // not one of our events
    }
    seen = true
    if (event.type === 'done') {
      const { type: _done, ...reply } = event
      void _done
      return reply as unknown as PageHelpAskReply
    }
    if (event.type === 'error') throw new ApiError(Number(event.status) || 503, String(event.message ?? ''))
    if (event.type === 'token' || event.type === 'status' || event.type === 'reset') onEvent(event as PageHelpStreamEvent)
    return null
  }
  let stalled = false
  let timer = 0
  const wait = () => {
    window.clearTimeout(timer)
    timer = window.setTimeout(() => { stalled = true; reader.cancel().catch(() => {}) }, idleMs)
  }
  try {
    for (;;) {
      let chunk: ReadableStreamReadResult<Uint8Array>
      wait()
      try {
        chunk = await reader.read()
      } catch {
        if (stalled) throw new ApiError(0, STREAM_STALLED)
        if (!seen) throw new StreamUnavailable('The stream broke before it started.')
        throw new ApiError(0, STREAM_LOST)
      }
      if (stalled) throw new ApiError(0, STREAM_STALLED)
      buffer += chunk.done ? decoder.decode() : decoder.decode(chunk.value, { stream: true })
      const blocks = buffer.replace(/\r\n/g, '\n').split('\n\n')
      buffer = chunk.done ? '' : blocks.pop() ?? ''
      for (const block of blocks) {
        const reply = handle(block)
        if (reply) return reply
      }
      if (chunk.done) break
    }
    if (!seen) throw new StreamUnavailable('The stream sent nothing.')
    throw new ApiError(0, STREAM_LOST)
  } finally {
    window.clearTimeout(timer)
    reader.cancel().catch(() => {}) // the connection is let go (a finished stream: nothing happens)
  }
}
