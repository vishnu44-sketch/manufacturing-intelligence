// 28-Dec: the Price list's replies for its tests: a bearing at its market price, a motor to be confirmed, a material staff
// confirmed, a machine rate without a market reading. server() keeps the prices as the real one does (409, history).
import type { PriceChange, PriceDetail, PriceListReply, PriceListRow, PriceSave } from '../priceListApi'
import type { Replies } from './fakeFetch'

export const BEARING: PriceListRow = {
  id: 25, group: 'bought', plain_name: 'Ball bearing 6206', plain_note: 'Lets the shaft turn smoothly', name: 'Deep-groove ball bearing 6206', specification: '30 x 62 x 16 mm', unit: 'INR/piece',
  price: 421, market_price: 421, low: 414, high: 790, status: 'market', status_name: 'Market price', price_date: 'list 2026-05-23',
  read_on: '2026-12-23', source: { title: 'Bearing shop', url: 'https://example.com/6206' },
  sources: [{ title: 'Bearing shop', url: 'https://example.com/6206', price: 'Rs 421', note: '' }],
  hint: '', note: '', updated_by: '', updated_at: null, changed: false, used_in: 2,
}
export const MOTOR: PriceListRow = {
  ...BEARING, id: 7, plain_name: 'Electric motor 7.5 kW, 4-pole', plain_note: 'About 1,450 turns a minute', name: 'Electric motor 7.5 kW 4-pole', specification: 'IE3, foot mounted', price: 52738, market_price: 52738,
  low: 41000, high: 61000, status: 'to_confirm', status_name: 'To be confirmed',
}
export const IRON: PriceListRow = {
  ...BEARING, id: 25, group: 'material_rate', plain_name: 'Grey cast iron (FC200)', plain_note: 'Casings and rotors', name: 'FC200 casting', specification: 'Grey cast iron', unit: 'INR/kg', price: 84,
  market_price: 80, low: 70, high: 115, status: 'confirmed', status_name: 'Confirmed price', source: null, changed: true,
  updated_by: 'Asha Rao', updated_at: '2026-12-27T10:05:11+05:30',
}
export const LATHE: PriceListRow = {
  ...BEARING, id: 3, group: 'machine_rate', plain_name: 'Turning (CNC lathe)', plain_note: 'For shafts', name: 'CNC turning', specification: 'Shaft: turning', unit: 'INR/hour', price: 600, market_price: null,
  low: null, high: null, status: 'to_confirm', status_name: 'To be confirmed', source: null, sources: [], price_date: null, read_on: null,
}
export const LIST: PriceListReply = {
  groups: [{ key: 'bought', name: 'Parts we buy', count: 2 }, { key: 'material_rate', name: 'Materials (per kg)', count: 1 },
    { key: 'machine_rate', name: 'Machine work (per hour)', count: 1 }],
  rows: [BEARING, MOTOR, IRON, LATHE], counts: { all: 4, market: 1, confirmed: 1, to_confirm: 2 },
}
export const URL_OF = (row: PriceListRow) => `/api/cost/price-list/${row.group}/${row.id}`
const NAME = { market: 'Market price', confirmed: 'Confirmed price', to_confirm: 'To be confirmed' }

/** The bearing's page as the server keeps it; other() = somebody else saves a price. */
export function server() {
  const state: PriceDetail = { row: BEARING, history: [] }
  const write = (change: Omit<PriceSave, 'updated_at'>, by: string) => {
    const old = state.row
    const price = change.price ?? old.price
    const status = change.confirmed ? 'confirmed' as const : price === old.market_price ? 'market' as const : 'to_confirm' as const
    const at = `2026-12-28T18:0${state.history.length}:00+05:30`
    const line: PriceChange = {
      id: state.history.length + 1, changed_at: at, by, old_price: old.price, new_price: price, old_status: old.status,
      old_status_name: old.status_name, new_status: status, new_status_name: NAME[status], note: change.note ?? '',
    }
    state.row = { ...old, price, status, status_name: NAME[status], updated_at: at, updated_by: by, note: line.note, changed: price !== old.market_price }
    state.history = [line, ...state.history]
  }
  const replies: Replies = {
    '/api/cost/price-list': () => ({ body: { ...LIST, rows: LIST.rows.map((r) => (r === BEARING ? state.row : r)) } }),
    [URL_OF(BEARING)]: (init) => {
      if (init?.method === 'POST') {
        const { updated_at, ...change } = JSON.parse(String(init.body)) as PriceSave
        if (updated_at !== state.row.updated_at) return { status: 409, body: { detail: 'Somebody else changed this price. Reload it and try again.' } }
        write(change, 'Boss')
      }
      return { body: { ...state } }
    },
  }
  return { replies, other: (price: number) => write({ price }, 'Ravi') }
}
