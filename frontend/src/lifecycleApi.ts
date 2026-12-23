// 19-Dec: the Product Lifecycle page's API calls (read-only, no AI call). The shared request helper of api.ts does the
// cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the server's message.
//   overview: the 11 stage nodes and the decision summary of a scope (all / product / customer order, a date range);
//   stage:    one stage's popup - <= 3 KPIs, one chart, the three statements, ML, the drill targets, the AI context;
//   drill:    where "Zoom out" goes from a production order / serial / lot;
//   pumps:    the short "Select product" list and the pump the page opens with (23-Dec);
//   search:   the picker (products and sales order lines; the old endpoint, unchanged).
import { query, request } from './api'
import { type LifecycleScope, overviewQuery, stageQuery } from './components/lifecycleData'
import type { LifecycleDrillReply, LifecycleOverview, LifecyclePumpsReply, LifecycleSearch, LifecycleStageKey, LifecycleStageReply } from './lifecycleTypes'

export const lifecycleApi = {
  search: (q = '') => request<LifecycleSearch>('GET', `/api/lifecycle/search${query({ q: q.trim() })}`),
  pumps: () => request<LifecyclePumpsReply>('GET', '/api/lifecycle/v2/pumps'),
  overview: (scope: LifecycleScope, full = false) =>
    request<LifecycleOverview>('GET', `/api/lifecycle/v2/overview${query({ ...overviewQuery(scope), ...(full ? { full: '1' } : {}) })}`),
  stage: (stage: LifecycleStageKey, scope: LifecycleScope) =>
    request<LifecycleStageReply>('GET', `/api/lifecycle/v2/stage${query({ stage, ...stageQuery(scope) })}`),
  drill: (stage: LifecycleStageKey, dir: 'up', scope: LifecycleScope) =>
    request<LifecycleDrillReply>('GET', `/api/lifecycle/v2/drill${query({ stage, dir, ...stageQuery(scope) })}`),
}
