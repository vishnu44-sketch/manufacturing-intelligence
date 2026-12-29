// 28-Dec: the Part prices of the Cost Estimator (/cost/prices, staff): every price the costs use, its market reading and
// its earlier prices. The whole list is read once (about 50 rows); the page searches and filters it itself.
import { query, request } from './api'

export type PriceGroup = 'bought' | 'material_rate' | 'machine_rate' | 'material'
export type PriceStatus = 'market' | 'confirmed' | 'to_confirm'

export interface PriceListRow {
  id: number // only unique inside its group
  group: PriceGroup
  plain_name: string // what the page shows, with one short line; the stored name and size are its technical details
  plain_note: string
  name: string
  specification: string
  unit: string // "INR/piece", "INR/kg", "INR/hour"
  price: number // the price every cost uses now
  market_price: number | null // the reading from the web, only to compare; low / high / sources belong to it
  low: number | null
  high: number | null
  status: PriceStatus
  status_name: string
  price_date: string | null // free text
  read_on: string | null
  source: { title: string; url: string } | null
  sources: { title: string; url: string; price: string; note: string }[]
  hint: string
  note: string
  updated_by: string
  updated_at: string | null // sent back with a change: a 409 = somebody else was first
  changed: boolean
  used_in: number | null
}
export interface PriceListReply {
  groups: { key: PriceGroup; name: string; count: number }[]
  rows: PriceListRow[]
  counts: { all: number; market: number; confirmed: number; to_confirm: number }
}
export interface PriceChange {
  id: number
  changed_at: string
  by: string
  old_price: number
  new_price: number
  old_status: PriceStatus
  old_status_name: string
  new_status: PriceStatus
  new_status_name: string
  note: string
}
export interface PriceDetail { row: PriceListRow; history: PriceChange[] }
export interface PriceSave { updated_at: string | null; price?: number; confirmed?: boolean; note?: string }

const at = (row: Pick<PriceListRow, 'group' | 'id'>) => `/api/cost/price-list/${row.group}/${row.id}`

/** The page's address; name = the search it opens with, group = the group. */
export const priceListPath = (name = '', group: PriceGroup | '' = '') => `/cost/prices${query({ q: name, group })}`

/** The address that opens one row: its group with its id. */
export const priceRowPath = (row: Pick<PriceListRow, 'group' | 'id'>) => `/cost/prices${query({ group: `${row.group}:${row.id}` })}`

export const priceListApi = {
  list: () => request<PriceListReply>('GET', '/api/cost/price-list'),
  one: (row: Pick<PriceListRow, 'group' | 'id'>) => request<PriceDetail>('GET', at(row)),
  save: (row: Pick<PriceListRow, 'group' | 'id'>, change: PriceSave) => request<PriceDetail>('POST', at(row), change),
}
