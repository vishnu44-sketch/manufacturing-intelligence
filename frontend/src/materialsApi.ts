// 10-Dec: the Material planning page's API calls (read-only, no AI call). The shared request helper of api.ts does
// the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the server's message
// (problemText shows it). The scenario is always sent, so the address says which forecast the plan is for.
import { query, request } from './api'
import type { MaterialItemDetail, MaterialPlan, MaterialScenario } from './materialsTypes'

export const materialsApi = {
  // the plan: the summary, the pilot products and the components, most urgent first
  plan: (scenario: MaterialScenario) => request<MaterialPlan>('GET', `/api/materials${query({ scenario })}`),
  // one component with its months and the finished products that drive its requirement
  item: (item: string, scenario: MaterialScenario) =>
    request<MaterialItemDetail>('GET', `/api/materials${query({ item, scenario })}`),
}
