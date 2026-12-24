// 22-Dec: the replies of the Machines flow of Machine Maintenance (GET /api/maintenance/machines and
// /api/maintenance/machine/runs?id=..&category=..&offset=..&limit=..) and the overview the page reads first.
import type {
  ForecastSeries, MachineBlock, MachineCategory, MachineInfo, MachineRun, MachineRunsReply, MachinesReply, MaintenanceOverview,
} from '../maintenanceTypes'

export const MACHINES_OVERVIEW: MaintenanceOverview = {
  ready: true, simulated: true, run_at: '2026-12-09T10:30:00',
  machines: [
    { machine_id: 'MC01', machine_name: 'Turning centre L-01', machine_type: 'Turning centre', runs: 25, flagged_runs: 11, last_run_end: '2026-09-26T14:00:00', turning_centre: true },
    { machine_id: 'MC02', machine_name: 'Turning centre L-02', machine_type: 'Turning centre', runs: 27, flagged_runs: 14, last_run_end: '2026-10-21T14:00:00', turning_centre: true },
    { machine_id: 'MC03', machine_name: 'Machining Centre VMC-03', machine_type: 'Vertical machining centre', runs: 21, flagged_runs: 12, last_run_end: '2026-07-25T22:00:00', turning_centre: false },
    { machine_id: 'MC04', machine_name: 'Machining Centre VMC-04', machine_type: 'Vertical machining centre', runs: 25, flagged_runs: 13, last_run_end: '2026-10-26T22:00:00', turning_centre: false },
  ],
  products: [{ product_code: 'FG01484', product_description: 'Gear pump GP-120', runs: 3 }],
  model: { model: 'Random forest', test_runs: 4, accuracy_pct: 93.5, false_flag_pct: 2.1, faults: [] },
  error: null,
}

const cat = (key: MachineCategory['key'], failure: string, name: string, runs: number, readings: number): MachineCategory =>
  ({ key, failure_type: failure, name, runs, readings })

export const NORMAL_MC03 = cat('normal', 'No Failure', 'Normal', 2, 96)
export const POWER_MC03 = cat('power', 'Power Failure', 'Power', 9, 31)

// 24-Dec: 14-day blocks, their first and last day; the history ends with DAYS[3], the forecast crosses the year end
const DAYS: [string, string][] = [['2026-10-12', '2026-10-25'], ['2026-10-26', '2026-11-08'], ['2026-11-09', '2026-11-22'],
  ['2026-11-23', '2026-12-06'], ['2026-12-07', '2026-12-20'], ['2026-12-21', '2027-01-03']]
const day = (i: number) => ({ period: DAYS[i][0], to: DAYS[i][1] })

/** A machine's runs and flagged runs per 14 days (the tile's sparkline). */
const blocks = (runs: number[], flagged: number[]): MachineBlock[] =>
  runs.map((n, i) => ({ ...day(i), runs: n, flagged_runs: flagged[i] }))

const BLOCKS: Record<string, MachineBlock[]> = {
  MC01: blocks([1, 2, 1, 2], [0, 1, 1, 0]), MC02: blocks([2, 2, 1, 1], [2, 1, 0, 1]),
  MC03: blocks([1, 2, 2, 1], [1, 2, 1, 0]), MC04: blocks([2, 1, 2, 1], [1, 0, 1, 1]),
}

const machine = (id: string, name: string, type: 'turning' | 'machining', runs: number, flagged: number,
  age: 'newer' | 'older', categories: MachineCategory[]): MachineInfo => ({
  machine_id: id, machine_name: name, machine_type: type === 'turning' ? 'Turning centre' : 'Vertical machining centre',
  type_key: type, runs, flagged_runs: flagged, flagged_readings: flagged * 3, first_run: '2024-05-13T06:00:00',
  last_run: '2026-08-26T14:00:00', age, label: `${id} (${age})`, categories, blocks: BLOCKS[id],
})

export const MC01 = machine('MC01', 'Turning centre L-01', 'turning', 25, 11, 'newer', [
  cat('normal', 'No Failure', 'Normal', 14, 672), cat('overstrain', 'Overstrain Failure', 'Overstrain', 4, 26),
  cat('power', 'Power Failure', 'Power', 3, 17),
])
export const MC02 = machine('MC02', 'Turning centre L-02', 'turning', 27, 14, 'older', [cat('normal', 'No Failure', 'Normal', 13, 624)])
// MC03: the fault types ordered by their runs; tool wear has no run, so it is not sent
export const MC03 = machine('MC03', 'Machining Centre VMC-03', 'machining', 21, 12, 'older', [
  NORMAL_MC03, POWER_MC03, cat('heat_dissipation', 'Heat Dissipation Failure', 'Heat dissipation', 3, 16),
  cat('overstrain', 'Overstrain Failure', 'Overstrain', 1, 12),
])
export const MC04 = machine('MC04', 'Machining Centre VMC-04', 'machining', 25, 13, 'newer', [cat('normal', 'No Failure', 'Normal', 12, 576)])

const series = (id: string, label: string, age: 'newer' | 'older', rates: (number | null)[], ahead: number): ForecastSeries => ({
  machine_id: id, label, age,
  history: rates.map((rate, i) => ({ ...day(i), readings: rate === null ? 0 : 48, flagged: rate ?? 0, rate_pct: rate })),
  forecast: [4, 5].map((i) => ({ ...day(i), rate_pct: ahead })),
})

export const MACHINES: MachinesReply = {
  ready: true,
  types: [
    { key: 'turning', name: 'Turning centre', runs: 52, flagged_runs: 25, machines: [MC01, MC02],
      forecast: { period: '14 days', method: 'average of the last year', horizon: 2, as_of: '2026-12-06', average_blocks: 26, series: [
        series('MC01', 'MC01 (newer)', 'newer', [2.1, 0, 8.3, 4.2], 4.7), series('MC02', 'MC02 (older)', 'older', [4.9, null, 0, 6.3], 2.7)] } },
    { key: 'machining', name: 'Machining Centre', runs: 46, flagged_runs: 25, machines: [MC03, MC04],
      // only MC03 has readings: its line alone
      forecast: { period: '14 days', method: 'average of the last year', horizon: 2, as_of: '2026-12-06', average_blocks: 26, series: [
        series('MC03', 'MC03 (older)', 'older', [3, 6, 9, 0], 12)] } },
  ],
  error: null,
}

const run = (n: number, flagged: number, p: number | null, part: MachineRun['part'] = { code: `MC-HS-${n}`, name: `Machined housing ${n}` }): MachineRun => ({
  run_id: `R${String(n).padStart(4, '0')}`, run_start: `2026-0${1 + (n % 8)}-1${n % 10}T06:00:00`,
  run_end: `2026-0${1 + (n % 8)}-1${n % 10}T14:00:00`, readings: 48, flagged, max_probability: p, in_test: false, part,
  product_code: 'FG01484',
})

/** MC03's 9 power runs, ranked (the most flagged first). */
export const POWER_RUNS: MachineRun[] = [
  run(6, 9, 0.99), run(12, 7, 0.97), run(31, 5, 0.95), run(40, 4, 0.9), run(41, 3, 0.88), run(44, 3, 0.8),
  run(50, 2, 0.7), run(52, 1, 0.6, null), run(57, 1, 0.55),
]

const page = (category: MachineCategory, runs: MachineRun[], offset: number, limit: number): MachineRunsReply => ({
  machine: { ...MC03, categories: undefined, blocks: undefined }, category, runs: runs.slice(offset, offset + limit), offset, limit,
  total: runs.length, error: null,
})

export const RUNS_URL = (id: string, category: string, offset: number, limit: number) =>
  `/api/maintenance/machine/runs?id=${id}&category=${category}&offset=${offset}&limit=${limit}`

export const MACHINE_RUN_REPLIES = {
  [RUNS_URL('MC03', 'power', 0, 3)]: { body: page(POWER_MC03, POWER_RUNS, 0, 3) },
  [RUNS_URL('MC03', 'power', 3, 5)]: { body: page(POWER_MC03, POWER_RUNS, 3, 5) },
  [RUNS_URL('MC03', 'power', 8, 5)]: { body: page(POWER_MC03, POWER_RUNS, 8, 5) },
  [RUNS_URL('MC03', 'normal', 0, 3)]: { body: page(NORMAL_MC03, [run(19, 0, 0.04), run(15, 0, 0.03)], 0, 3) },
}
