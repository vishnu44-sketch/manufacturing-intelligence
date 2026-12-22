// 22-Dec: the API call of the Product Lifecycle page's customer ML popups (read-only, no AI call): one model's view
// for the page's scope (all / product / customer order) and the popup's own drill values (segment / item / rule /
// customer). The shared request helper of api.ts does the cookies, the 401 and the 400 / 404 / 503 messages.
import { query, request } from './api'
import { type LifecycleScope, overviewQuery } from './components/lifecycleData'
import type { CustomerMlModel, CustomerMlParams, CustomerMlReply } from './customerMlTypes'

export const customerMlApi = {
  view: (model: CustomerMlModel, scope: LifecycleScope, params: CustomerMlParams = {}) =>
    request<CustomerMlReply>('GET', `/api/lifecycle/v2/ml/${model}${query({ ...overviewQuery(scope), ...params })}`),
}
