// 19-Dec (trace step 3): the Knowledge graph's trace calls (read-only, no AI call). The shared request helper of api.ts
// does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the server's words.
// Every call takes an AbortSignal: a slow trace (a busy work centre over a long period) is stopped when the user
// starts another one or presses Cancel.
//   trace: the whole trace of a start (every hop's count, its first page, the path, the summary);
//   page:  the next page of ONE hop (its expand values: ?hop=<name>&offset=N), PAGE_MORE at a time;
//   rank:  the suppliers / work centres / lots / defect codes / items linked to the most NCs or claims;
//   find:  the ids that start with the typed text (the search box's suggestions).
import { query, request } from './api'
import type { TraceDirection, TraceExpand, TraceFindReply, TraceMeasure, TraceRankKind, TraceRankReply, TraceReply } from './traceTypes'

export const PAGE_MORE = 25 // the items one "Show more" of a hop reads (the server gives at most 50)
export const RANK_PAGE = 10

export interface TraceAsk {
  start: string
  direction: TraceDirection
  from?: string
  to?: string
}

/** The address of a whole trace ('/api/graph/trace?start=claim%3ACLM-00683&direction=forward'). */
export function traceUrl(ask: TraceAsk): string {
  return `/api/graph/trace${query({ start: ask.start, direction: ask.direction, from: ask.from, to: ask.to })}`
}

/** The address of a hop's next page, from its expand values (limit: PAGE_MORE). */
export function pageUrl(expand: TraceExpand, limit = PAGE_MORE): string {
  return `/api/graph/trace${query({
    start: expand.start, direction: expand.direction, hop: expand.hop, offset: expand.offset ?? undefined, limit,
    from: expand.from ?? undefined, to: expand.to ?? undefined,
  })}`
}

export function rankUrl(ask: { kind: TraceRankKind; measure: TraceMeasure; from?: string; to?: string; offset?: number }): string {
  return `/api/graph/trace/rank${query({ kind: ask.kind, measure: ask.measure, from: ask.from, to: ask.to, offset: ask.offset || undefined })}`
}

export const findUrl = (q: string) => `/api/graph/trace/find${query({ q: q.trim() })}`

export const traceApi = {
  trace: (ask: TraceAsk, signal?: AbortSignal) => request<TraceReply>('GET', traceUrl(ask), undefined, signal),
  page: (expand: TraceExpand, signal?: AbortSignal) => request<TraceReply>('GET', pageUrl(expand), undefined, signal),
  rank: (ask: { kind: TraceRankKind; measure: TraceMeasure; from?: string; to?: string; offset?: number }, signal?: AbortSignal) =>
    request<TraceRankReply>('GET', rankUrl(ask), undefined, signal),
  find: (q: string, signal?: AbortSignal) => request<TraceFindReply>('GET', findUrl(q), undefined, signal),
}
