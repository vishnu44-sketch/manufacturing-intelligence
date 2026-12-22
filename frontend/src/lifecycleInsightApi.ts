// 22-Dec: the API calls of the Product Lifecycle page's machine and quality popups (read-only, no AI call). The shared
// request helper of api.ts does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError
// with the server's message.
//   machines: all machines, one machine, one run or one anomaly (alarm) - plant-wide, the page's date range only;
//   quality:  one stage's quality for the page's scope, drilled to a code and a record.
import { query, request } from './api'
import { type LifecycleScope, stageQuery } from './components/lifecycleData'
import type { MachineParams, MachinesReply, QualityReply } from './lifecycleInsightTypes'
import type { LifecycleStageKey } from './lifecycleTypes'

export const lifecycleInsightApi = {
  machines: (params: MachineParams, scope: Pick<LifecycleScope, 'from' | 'to'>) =>
    request<MachinesReply>('GET', `/api/lifecycle/v2/machines${query({
      machine: params.machine ?? '', run: params.run ?? '', alarm: params.alarm ?? '', from: scope.from, to: scope.to,
    })}`),
  quality: (stage: LifecycleStageKey, scope: LifecycleScope, code = '', record = '') =>
    request<QualityReply>('GET', `/api/lifecycle/v2/quality${query({ stage, ...stageQuery(scope), code, record })}`),
}
