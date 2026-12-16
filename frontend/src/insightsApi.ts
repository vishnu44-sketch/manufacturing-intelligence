// 16-Dec: the Manufacturing insights page's API calls (read-only, no AI call; portal/thread_metrics_api.py and
// portal/assumptions_api.py). The shared request helper of api.ts does the cookies, the 401 (the Login page) and turns
// a 400 / 404 / 503 into an ApiError with the server's message (problemText shows it).
import { query, request } from './api'
import type { AssumptionsRegister, ThreadCost, ThreadMakeOrBuy, ThreadMetrics } from './insightsTypes'

export const insightsApi = {
  // the dashboard metrics, each with its formula, source tables, refresh point and REAL / SYNTHETIC
  metrics: (product = '', from = '', to = '') =>
    request<ThreadMetrics>('GET', `/api/thread/metrics${query({ product, from, to })}`),
  // planned and actual cost by element of every product, one product, one order or one pump (serial)
  cost: (pick: { product?: string; order?: string; serial?: string } = {}) =>
    request<ThreadCost>('GET', `/api/thread/cost${query({ product: pick.product, order: pick.order, serial: pick.serial })}`),
  // in-house against an ASSUMED buy option per machined component
  makeOrBuy: (item = '', product = '') =>
    request<ThreadMakeOrBuy>('GET', `/api/thread/make-or-buy${query({ item, product })}`),
  // the project assumptions register (area, status and a search are filtered by the server; the module is not)
  assumptions: (area = '', status = '', q = '') =>
    request<AssumptionsRegister>('GET', `/api/thread/assumptions${query({ area, status, q })}`),
}
