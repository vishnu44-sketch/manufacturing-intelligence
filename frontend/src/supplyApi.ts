// 15-Dec: the Supply page's API calls (read-only, no AI call; portal/supply_api.py). The shared request helper of
// api.ts does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the server's
// message (problemText shows it).
import { query, request } from './api'
import type { SupplyExamples, SupplyLot, SupplyOrders, SupplyOverview } from './supplyTypes'

export interface SupplyOrderQuery {
  path?: string
  status?: string
  q?: string
}

export const supplyApi = {
  // per path: counts, quantities, rejections, losses; vendor-held stock; invoices; the checks
  overview: () => request<SupplyOverview>('GET', '/api/supply'),
  // PO lines and outside-processing orders, newest first (the server keeps the list bounded)
  orders: (f: SupplyOrderQuery = {}) =>
    request<SupplyOrders>('GET', `/api/supply/orders${query({ path: f.path, status: f.status, q: f.q })}`),
  // the whole chain of one supplier lot, or of one outside-processing order (also an open one)
  lot: (f: { lot?: string; osp?: string }) => request<SupplyLot>('GET', `/api/supply/lot${query({ lot: f.lot, osp: f.osp })}`),
  // one complete transaction per path, and one open outside-processing order per outside path
  examples: () => request<SupplyExamples>('GET', '/api/supply/examples'),
}
