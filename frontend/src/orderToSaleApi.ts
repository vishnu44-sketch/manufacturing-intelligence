// 16-Dec: the Order to sale page's API calls (read-only, no AI call; portal/order_to_sale_api.py). The shared request
// helper of api.ts does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the
// server's message (problemText shows it).
import { query, request } from './api'
import type { OtsCapacity, OtsMaintenance, OtsOrderView, OtsOrders, OtsOverview } from './orderToSaleTypes'

/** The filters of the orders list ('' = not set). */
export interface OtsOrderQuery {
  product?: string
  customer?: string
  from?: string
  to?: string
  status?: string
  q?: string
}

/** Which order to open: a sales order line, an SO number (with its financial year) or an invoice. */
export interface OtsOrderPick {
  line?: string
  so?: string
  fy?: string
  invoice?: string
}

export const orderToSaleApi = {
  // the handoff chain with its live gate checks, the roles, the KPIs, the calibration and the real-data notes
  overview: () => request<OtsOverview>('GET', '/api/order-to-sale'),
  orders: (f: OtsOrderQuery = {}) => request<OtsOrders>('GET', `/api/order-to-sale/orders${query({
    product: f.product, customer: f.customer, from: f.from, to: f.to, status: f.status, q: f.q,
  })}`),
  order: (p: OtsOrderPick) =>
    request<OtsOrderView>('GET', `/api/order-to-sale/order${query({ line: p.line, so: p.so, fy: p.fy, invoice: p.invoice })}`),
  example: () => request<OtsOrderView>('GET', '/api/order-to-sale/example'),
  maintenance: (machine = '') => request<OtsMaintenance>('GET', `/api/order-to-sale/maintenance${query({ machine })}`),
  capacity: (month = '', workCentre = '') =>
    request<OtsCapacity>('GET', `/api/order-to-sale/capacity${query({ month, work_centre: workCentre })}`),
}
