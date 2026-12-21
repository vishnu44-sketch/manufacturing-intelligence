// 19-Dec: the Product Lifecycle page's API calls (read-only, no AI call). The shared request helper of api.ts does the
// cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the server's message.
//   overview: the 11 stage nodes and the decision summary of a scope (all / product / customer order, a date range);
//   stage:    one stage's popup - <= 3 KPIs, one chart, the three statements, ML, the drill targets, the AI context;
//   drill:    one drill direction of a stage (down with more items, up from a production order / serial / lot);
//   search:   the picker (products and sales order lines; the old endpoint, unchanged).
import { query, request } from './api'
import { type LifecycleScope, overviewQuery, stageQuery } from './components/lifecycleData'
import type { LifecycleDrillReply, LifecycleOverview, LifecycleSearch, LifecycleStageKey, LifecycleStageReply } from './lifecycleTypes'

export const lifecycleApi = {
  search: (q = '') => request<LifecycleSearch>('GET', `/api/lifecycle/search${query({ q: q.trim() })}`),
  overview: (scope: LifecycleScope) =>
    request<LifecycleOverview>('GET', `/api/lifecycle/v2/overview${query(overviewQuery(scope))}`),
  stage: (stage: LifecycleStageKey, scope: LifecycleScope) =>
    request<LifecycleStageReply>('GET', `/api/lifecycle/v2/stage${query({ stage, ...stageQuery(scope) })}`),
  drill: (stage: LifecycleStageKey, dir: 'down' | 'up' | 'across' | 'through', scope: LifecycleScope, limit?: number) =>
    request<LifecycleDrillReply>('GET', `/api/lifecycle/v2/drill${query({ stage, dir, ...stageQuery(scope), limit })}`),
}
