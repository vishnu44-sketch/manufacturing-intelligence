// 15-Dec: the Bill of materials page's API calls (read-only, no AI call; portal/bom_api.py). The shared request helper
// of api.ts does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the server's
// message (problemText shows it).
import { query, request } from './api'
import type { BomChanges, BomProducts, BomReply } from './bomTypes'

/** What the BOM is worked out for: a product on a date for a quantity, or a finished-product order. */
export interface BomQuery {
  product?: string
  date?: string
  qty?: string
  order?: string
}

export const bomApi = {
  // the finished products with their family and revision counts (q: part of a code, description or family name)
  products: (q = '') => request<BomProducts>('GET', `/api/bom/products${query({ q: q.trim() })}`),
  // one product (or one order): the three counts, the trees, revisions, map, explosion, requirements and checks.
  // With an order the server takes the product, quantity and date from the order, so only the order is sent.
  bom: (f: BomQuery) => request<BomReply>('GET', `/api/bom${f.order
    ? query({ order: f.order })
    : query({ product: f.product, date: f.date, qty: f.qty })}`),
  // the engineering changes with the BOM revisions they release or propose
  changes: (change = '') => request<BomChanges>('GET', `/api/bom/changes${query({ change })}`),
}
