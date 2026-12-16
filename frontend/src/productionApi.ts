// 14-Dec: the Production page's API calls (read-only, no AI call; portal/production_api.py). The shared request
// helper of api.ts does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the
// server's message (problemText shows it). The filters go as ?product= &from= &to= &level= (the server checks them).
import { query, request } from './api'
import type {
  LotKind, ProductionAffected, ProductionCost, ProductionLots, ProductionMaterial, ProductionOrderBom, ProductionOverview,
  ProductionQuality, ProductionSerial, ProductionSerials, ProductionTime, ProductionTrace, ProductionYield,
} from './productionTypes'

/** The filters of the address, as the API takes them ('' = not set). */
export interface ProductionQuery {
  product?: string
  from?: string
  to?: string
  level?: string
}

/** 15-Dec: the filters of the serials list ('' = not set). */
export interface SerialQuery {
  product?: string
  order?: string
  status?: string
  q?: string
}

const filtered = (path: string, f: ProductionQuery = {}) =>
  `${path}${query({ product: f.product, from: f.from, to: f.to, level: f.level })}`

export const productionApi = {
  // the tiles, the levels, the reconciliation checks and the filter choices
  overview: (f?: ProductionQuery) => request<ProductionOverview>('GET', filtered('/api/production', f)),
  material: (f?: ProductionQuery) => request<ProductionMaterial>('GET', filtered('/api/production/material-variance', f)),
  yields: (f?: ProductionQuery) => request<ProductionYield>('GET', filtered('/api/production/yield', f)),
  times: (f?: ProductionQuery) => request<ProductionTime>('GET', filtered('/api/production/time', f)),
  quality: (f?: ProductionQuery) => request<ProductionQuality>('GET', filtered('/api/production/quality', f)),
  cost: (f?: ProductionQuery) => request<ProductionCost>('GET', filtered('/api/production/cost', f)),
  // the finished lots and the supplier lots to pick from (q: part of a lot number or item code)
  lots: (kind: LotKind | '' = '', q = '') => request<ProductionLots>('GET', `/api/production/lots${query({ kind, q })}`),
  // one lot's thread: a finished / made lot down its order tree, a supplier lot up to where it was used
  trace: (lot: string) => request<ProductionTrace>('GET', `/api/production/trace${query({ lot })}`),
  // 15-Dec: one order's frozen BOM against its issues; the pumps (serials); one pump; a lot forwards to the pumps
  order: (order: string) => request<ProductionOrderBom>('GET', `/api/production/order${query({ order })}`),
  serials: (f: SerialQuery = {}) =>
    request<ProductionSerials>('GET', `/api/production/serials${query({ product: f.product, order: f.order, status: f.status, q: f.q })}`),
  serial: (serial: string) => request<ProductionSerial>('GET', `/api/production/serial${query({ serial })}`),
  affected: (lot: string) => request<ProductionAffected>('GET', `/api/production/affected${query({ lot })}`),
}
