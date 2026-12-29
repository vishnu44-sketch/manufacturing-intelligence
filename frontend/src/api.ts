// Talking to the Django JSON API (/api/...): the session cookie goes with every call, and every POST
// carries the CSRF token (Django's cookie) in the X-CSRFToken header. A 401 means "not signed in":
// the app then shows its Login page. A 403 on a staff page means "no access".
import type {
  AiChartReply, AskResponse, AuditData, AuditFilters, ChatDetail, CrossSellLookup, ChatList, ForecastCategories, SalesCategories, Suggestions, ChatSummary, DataTables, DocumentsData, EditResponse,
  GraphBrowseReply, GraphExplainReply, GraphLifecycleReply, GraphNodeReply, GraphSearchReply, GraphSimilarReply, GraphTypesReply, HistoryPage, HomeData, InsightsData, Me, ModelList, PeopleList, PersonReply, Rows, SavedAnswer, SqlResult, SqlSavedList, SqlSavedQuery, SqlSchema,
  StreamEvent, SystemData,
} from './types'

// this app's own cookie name (nopsite/settings.py CSRF_COOKIE_NAME), then Django's default
const CSRF_COOKIES = ['ask_csrftoken', 'csrftoken']

export class AuthError extends Error {}

export class ApiError extends Error {
  status: number
  errors: Record<string, string[]> // field -> messages (a form that did not pass its checks)
  constructor(status: number, message: string, errors: Record<string, string[]> = {}) {
    super(message)
    this.status = status
    this.errors = errors
  }
}

let lastToken = '' // the token the API last sent (used when the cookie cannot be read)
let onUnauthorized: (() => void) | null = null

/** The app sets this: it is called on every 401 (show the Login page). */
export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler
}

function readCookie(name: string): string {
  for (const part of document.cookie ? document.cookie.split('; ') : []) {
    const at = part.indexOf('=')
    if (part.slice(0, at) === name) return decodeURIComponent(part.slice(at + 1))
  }
  return ''
}

export function csrfToken(): string {
  for (const name of CSRF_COOKIES) {
    const value = readCookie(name)
    if (value) return value
  }
  return lastToken
}

const UNREACHABLE = 'The server cannot be reached - check that Django is running.'

// 19-Dec: exported for the page assistant's streamed ask (pageHelpApi.ts). signal (19-Dec, the Knowledge graph's trace):
// a call the page no longer waits for (another trace started, Cancel) is stopped - its own AbortError is thrown then,
// never the "cannot be reached" text.
export async function send(method: 'GET' | 'POST' | 'DELETE', url: string, body?: unknown, accept = 'application/json',
  signal?: AbortSignal): Promise<Response> {
  const headers: Record<string, string> = { Accept: accept }
  if (method !== 'GET') {
    headers['Content-Type'] = 'application/json'
    headers['X-CSRFToken'] = csrfToken()
  }
  try {
    return await fetch(url, {
      method,
      credentials: 'include',
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      ...(signal ? { signal } : {}),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError(0, UNREACHABLE)
  }
}

/** Throws AuthError on a 401 (after telling the app) and ApiError on any other failure.
 *  09-Dec: exported, for the Cost Estimator's STEP upload (costApi.ts, a multipart POST). */
export function check(response: Response, data: unknown) {
  if (response.status === 401) {
    onUnauthorized?.()
    throw new AuthError('Please sign in.')
  }
  if (!response.ok) {
    const fields = data && typeof data === 'object' ? (data as { detail?: unknown; errors?: unknown }) : {}
    const detail = fields.detail ? String(fields.detail) : ''
    const errors = fields.errors && typeof fields.errors === 'object' ? (fields.errors as Record<string, string[]>) : {}
    throw new ApiError(response.status, detail || `The server answered ${response.status}.`, errors)
  }
}

// 09-Dec: exported, so a page can keep its own API calls in its own file (costApi.ts)
export async function request<T>(method: 'GET' | 'POST' | 'DELETE', url: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await send(method, url, body, 'application/json', signal)
  let data: unknown = null
  try {
    data = await response.json()
  } catch {
    data = null // e.g. an HTML error page
  }
  if (data && typeof data === 'object' && 'csrfToken' in data) {
    lastToken = String((data as { csrfToken: unknown }).csrfToken)
  }
  check(response, data)
  return data as T
}

/** Makes sure the CSRF cookie is there before the first POST (Django sets it with the page too). */
export async function ensureCsrf(): Promise<void> {
  if (!csrfToken()) await request('GET', '/api/csrf')
}

/** A query string from the filled-in values ('' when none): {page: 2} -> '?page=2'. */
export function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

/** 10-Dec: a query string with step=... added once per step, after the other values
 *  ('?fy=2627&limit=25&step=customer%3A16&step=sales_person%3A5'). */
export function withSteps(text: string, steps: string[]): string {
  if (!steps.length) return text
  const search = new URLSearchParams()
  for (const step of steps) search.append('step', step)
  return `${text || '?'}${text ? '&' : ''}${search.toString()}`
}

/** Downloads a file (the Excel of an answer) and saves it under the server's file name. With a body it is
 *  a POST (with the CSRF token), e.g. the Excel of a query on the SQL page. A failure (e.g. MySQL is down)
 *  becomes an ApiError with the server's friendly message. */
export async function download(url: string, body?: unknown): Promise<void> {
  const response = await send(body === undefined ? 'GET' : 'POST', url, body, '*/*')
  if (!response.ok) {
    let data: unknown = null
    try {
      data = await response.json()
    } catch {
      data = null
    }
    check(response, data)
  }
  const blob = await response.blob()
  const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') ?? '')?.[1] ?? 'download.xlsx'
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = name
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

/** The streamed answer could not be used at all - nothing came back (e.g. a proxy, or a server without
 *  /api/ask/stream). The question is then asked the plain way (api.ask). */
export class StreamUnavailable extends Error {}

const STREAM_TYPE = 'application/x-ndjson'
const STREAM_LOST = 'The connection was lost while the answer was being written. It is saved - you can find it in History.'

/** The body of a question, with "model" only when an administrator chose one (none or "auto" = the server picks;
 *  the server ignores it for other users). 09-Dec: no "mode" any more - the Assistant answers ML questions too
 *  (the server keeps an existing chat's own mode, so an old ML Insights chat still gets the ML help). */
export function askBody(question: string, chatId: number | null, model?: string) {
  return { question, chat_id: chatId, ...modelPart(model) }
}

/** "model" for a request body: only when an administrator chose one (none or "auto" = the server picks). */
export function modelPart(model?: string): { model?: string } {
  return model && model !== 'auto' ? { model } : {}
}

/** Asks with the answer streamed (/api/ask/stream): onEvent gets each step and each piece of the answer as it
 *  comes, and the promise gives the same reply as api.ask. A refused question (400, 404 ...) and a sign-in
 *  problem fail as api.ask does; StreamUnavailable when no event came back at all. */
export async function askStream(question: string, chatId: number | null,
  onEvent: (event: StreamEvent) => void, model?: string): Promise<AskResponse> {
  let response: Response
  try {
    response = await send('POST', '/api/ask/stream', askBody(question, chatId, model), STREAM_TYPE)
  } catch {
    throw new StreamUnavailable('The stream could not be opened.')
  }
  const type = response.headers.get('Content-Type') ?? ''
  if (!type.includes(STREAM_TYPE) || !response.body) {
    if (type.includes('application/json') && ![404, 405].includes(response.status)) {
      let data: unknown = null
      try {
        data = await response.json()
      } catch {
        data = null
      }
      check(response, data) // the question's own problem (400, 401, 403 ...): shown as with api.ask
    }
    throw new StreamUnavailable(`The stream answered ${response.status} ${type}.`)
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let seen = false
  const handle = (line: string): AskResponse | null => {
    if (!line.trim()) return null
    let event: StreamEvent
    try {
      event = JSON.parse(line) as StreamEvent
    } catch {
      return null // not one of our lines
    }
    seen = true
    if (event.type === 'done') return { chat: event.chat, card: event.card }
    if (event.type === 'error') throw new ApiError(500, event.message)
    onEvent(event)
    return null
  }
  for (;;) {
    let chunk: ReadableStreamReadResult<Uint8Array>
    try {
      chunk = await reader.read()
    } catch {
      if (!seen) throw new StreamUnavailable('The stream broke before it started.')
      throw new ApiError(0, STREAM_LOST)
    }
    buffer += chunk.done ? decoder.decode() : decoder.decode(chunk.value, { stream: true })
    const lines = buffer.split('\n')
    buffer = chunk.done ? '' : lines.pop() ?? ''
    for (const line of lines) {
      const reply = handle(line)
      if (reply) return reply
    }
    if (chunk.done) break
  }
  if (!seen) throw new StreamUnavailable('The stream sent nothing.')
  throw new ApiError(0, STREAM_LOST)
}

export const api = {
  me: () => request<Me>('GET', '/api/me'),
  // the Home page: the 4 headline numbers, the KPI cards and the user's recent questions (read-only, no AI call)
  home: () => request<HomeData>('GET', '/api/home'),
  // the System page (staff): the connections, the main tables and the AI model (read-only, no AI call)
  system: () => request<SystemData>('GET', '/api/system'),
  login: async (username: string, password: string) => {
    await ensureCsrf()
    return request<{ username: string; is_staff: boolean }>('POST', '/api/login', { username, password })
  },
  logout: () => request<{ ok: boolean }>('POST', '/api/logout', {}),
  // chats
  chats: () => request<ChatList>('GET', '/api/chats'),
  chat: (id: number) => request<ChatDetail>('GET', `/api/chats/${id}`),
  renameChat: (id: number, title: string) =>
    request<{ chat: ChatSummary }>('POST', `/api/chats/${id}/rename`, { title }),
  removeChat: (id: number) => request<{ chat: ChatSummary; message: string }>('POST', `/api/chats/${id}/remove`, {}),
  restoreChat: (id: number) => request<{ chat: ChatSummary }>('POST', `/api/chats/${id}/restore`, {}),
  deleteChat: (id: number) => request<{ deleted: number; message: string }>('POST', `/api/chats/${id}/delete`, {}),
  // questions
  ask: (question: string, chatId: number | null, model?: string) =>
    request<AskResponse>('POST', '/api/ask', askBody(question, chatId, model)),
  askStream,
  // the AI models an administrator can choose for a question (staff only)
  models: () => request<ModelList>('GET', '/api/models'),
  // 23-Nov: "Ask again" and an edited question go with the model chosen in the question box, as a new question does
  askAgain: (id: number, model?: string) =>
    request<AskResponse>('POST', `/api/questions/${id}/again`, modelPart(model)),
  edit: (id: number, question: string, model?: string) =>
    request<EditResponse>('POST', `/api/questions/${id}/edit`, { question, ...modelPart(model) }),
  question: (id: number) => request<SavedAnswer>('GET', `/api/questions/${id}`),
  rows: (url: string) => request<Rows>('GET', url),
  // a chart the app cannot draw itself (a sankey, a gauge ...), made by the AI from the rows - uses AI tokens
  aiChart: (id: number, kind: string) => request<AiChartReply>('POST', `/api/questions/${id}/chart`, { kind }),
  // the other pages
  // 09-Dec: all the user's questions in one list (no ?mode= switch any more)
  history: (page: number) =>
    request<HistoryPage>('GET', `/api/history${query({ page: page > 1 ? page : undefined })}`),
  documents: (params: { source?: string; find?: string; q?: string }) =>
    request<DocumentsData>('GET', `/api/documents${query(params)}`),
  data: () => request<DataTables>('GET', '/api/data'),
  audit: (params: Partial<AuditFilters> & { page?: number }) =>
    request<AuditData>('GET', `/api/audit${query(params)}`),
  // Insights: the saved results of the machine-learning models (read-only, no AI call)
  insights: () => request<InsightsData>('GET', '/api/insights'),
  // 25-Nov: the top 5 cross-sell suggestions of one product code (read-only, no AI call)
  crossSell: (code: string) => request<CrossSellLookup>('GET', `/api/insights${query({ cross_sell: code })}`),
  // 09-Dec: the top product categories of each forecast month (the hover lines of a forecast chart)
  forecastCategories: () => request<ForecastCategories>('GET', '/api/insights?forecast_categories=1'),
  salesCategories: () => request<SalesCategories>('GET', '/api/insights?sales_categories=1'), // 10-Dec
  // 10-Dec: the AI's questions - to ask next under an answer (kept with it), and the day's for the start screens
  followups: (id: number) => request<{ followups: string[] }>('POST', `/api/questions/${id}/followups`, {}),
  suggestions: () => request<Suggestions>('GET', '/api/suggestions'),
  // the Knowledge graph (read-only, no AI call)
  // page: the next hits of the same search ("Show more": offset = the hits shown already, limit 1..10, at most 50)
  graphSearch: (q: string, types = '', page: { offset?: number; limit?: number } = {}) =>
    request<GraphSearchReply>('GET', `/api/graph/search${query({ q, types, offset: page.offset, limit: page.limit })}`),
  // 22-Dec, the 3D view's Show connections: everything linked to one card, each group in order of its link's amount
  // page: the next cards of one group (band, offset), or the connections whose name or code holds q (every group);
  // 23-Dec category (with the band of the products): only the products of that category
  // (only: the cards the user came through - just the connections related to all of them)
  graphConnections: (type: string, id: string, limit: number, page: { band?: string; offset?: number; q?: string; category?: string; only?: string[] } = {}) =>
    request<GraphNodeReply>('GET', `/api/graph/node${query({ type, id, limit, connections: 1, band: page.band, offset: page.offset, q: page.q, category: page.category })}${
      (page.only ?? []).map((step) => `&${new URLSearchParams({ only: step }).toString()}`).join('')}`),
  // 10-Dec: the path as a filter - every step (a node id) narrows the next level (?step=customer:16&step=...)
  graphPath: (steps: string[], fy: string, limit?: number) =>
    request<GraphNodeReply>('GET', `/api/graph/path${withSteps(query({ fy, limit }), steps)}`),
  // 17-Dec: the guided Lifecycle mode - the top card and ONLY its next stage, filtered by every step before it
  // (?step=customer:14&step=rfq:RFQ-2425-002078&...; the steps follow the fixed order, else a 400)
  // page: more of the next band (offset, limit 1..50) and q, a part of a name to find in it
  graphLifecycle: (steps: string[], page: { offset?: number; limit?: number; q?: string } = {}) =>
    request<GraphLifecycleReply>('GET', `/api/graph/lifecycle${withSteps(query({ q: page.q, offset: page.offset, limit: page.limit }), steps)}`),
  // 17-Dec: which of these cards (up to 50 ids 'product:879') reach a bill of materials - the search and the Browse
  // lists leave out the others
  graphHasBom: (ids: string[]) => {
    const search = new URLSearchParams()
    for (const id of ids) search.append('id', id)
    return request<{ has_bom: Record<string, boolean> }>('GET', `/api/graph/lifecycle/has_bom?${search.toString()}`)
  },
  graphSimilar: (customerId: string, fy: string, limit?: number) =>
    request<GraphSimilarReply>('GET', `/api/graph/similar${query({ customer_id: customerId, fy, limit })}`),
  // 09-Dec: the Browse start page (the lists, with how many and their net sales) and one page of a list, the
  // biggest first (q: a part of the name; parent: a node id the list is opened within, e.g. 'category:Gear pumps')
  graphTypes: (fy: string) => request<GraphTypesReply>('GET', `/api/graph/types${query({ fy })}`),
  // 10-Dec: steps = the path the list is opened within (instead of parent): only that combination's items
  graphBrowse: (params: { type: string; fy?: string; q?: string; parent?: string; offset?: number; limit?: number; steps?: string[] }) =>
    request<GraphBrowseReply>('GET', `/api/graph/browse${withSteps(query({ type: params.type, fy: params.fy, q: params.q,
      parent: params.parent, offset: params.offset, limit: params.limit }), params.steps ?? [])}`),
  // "Explain this": the AI writes a few sentences about one node from the server's facts - uses AI tokens
  graphExplain: (type: string, id: string, fy: string) =>
    request<GraphExplainReply>('POST', '/api/graph/explain', { type, id, fy }),
  // the SQL page (staff): the ss_gold tables and columns, one read-only SELECT, and its rows as Excel
  sqlSchema: () => request<SqlSchema>('GET', '/api/sql/schema'),
  sql: (sql: string) => request<SqlResult>('POST', '/api/sql', { sql }),
  sqlExcel: (sql: string) => download('/api/sql/excel', { sql }),
  // the saved queries: mine and the ones other administrators shared; only the owner can change one
  sqlSaved: () => request<SqlSavedList>('GET', '/api/sql/saved'),
  sqlSave: (fields: { name: string; sql: string; shared?: boolean }) =>
    request<{ query: SqlSavedQuery }>('POST', '/api/sql/saved', fields),
  sqlChangeSaved: (id: number, fields: { name?: string; sql?: string; shared?: boolean }) =>
    request<{ query: SqlSavedQuery }>('POST', `/api/sql/saved/${id}`, fields),
  sqlDeleteSaved: (id: number) => request<{ deleted: number }>('POST', `/api/sql/saved/${id}/delete`, {}),
  people: () => request<PeopleList>('GET', '/api/users'),
  addPerson: (fields: Record<string, string | boolean>) => request<PersonReply>('POST', '/api/users', fields),
  changePerson: (id: number, fields: Record<string, string | boolean>) =>
    request<PersonReply>('POST', `/api/users/${id}`, fields),
  setActive: (id: number, active: boolean) => request<PersonReply>('POST', `/api/users/${id}/active`, { active }),
  setPassword: (id: number, password1: string, password2: string) =>
    request<PersonReply>('POST', `/api/users/${id}/password`, { password1, password2 }),
}

/** A friendly text for any failure of an API call. */
export function problemText(error: unknown, fallback = 'Something went wrong - please try again.'): string {
  return error instanceof ApiError && error.message ? error.message : fallback
}
