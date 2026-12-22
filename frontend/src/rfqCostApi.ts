// 22-Dec: the RFQ cost estimate popup's API call (read-only, no AI call) - the shared request helper of api.ts does the
// cookies, the 401 and turns a 400 / 404 / 503 into an ApiError with the server's message.
//   rfqCost: the RFQs of a Lifecycle scope (optionally one result: status=), one RFQ (rfq=) or one of its lines
//            (rfq= + rfq_line=), costed from the STEP files with the Cost Estimator's rule and model.
import { query, request } from './api'
import { type LifecycleScope, stageQuery } from './components/lifecycleData'
import type { RfqCostReply } from './rfqCostTypes'

export interface RfqCostView {
  status: string
  rfq: string
  line: number | null
}

export const rfqCostApi = {
  rfqCost: (scope: LifecycleScope, view: RfqCostView) =>
    request<RfqCostReply>('GET', `/api/lifecycle/v2/rfq-cost${query({
      ...stageQuery(scope), status: view.status, rfq: view.rfq, rfq_line: view.line == null ? '' : String(view.line),
    })}`),
}
