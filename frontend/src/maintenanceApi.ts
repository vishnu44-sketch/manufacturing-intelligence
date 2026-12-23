// 09-Dec: the Machine Maintenance page's API calls (Predictive Maintenance; read-only, no AI call). The shared request
// helper of api.ts does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the
// server's message (problemText shows it).
// 22-Dec: the Alarms tab and the Turning centre section are gone from the page (the backend alarm / review endpoints
// stay, nothing here calls them); the Machines flow reads the machine types and a category's runs a page at a time.
import { query, request } from './api'
import type { CategoryKey, MachineRunsReply, MachinesReply, MaintenanceOverview, MaintenanceRunDetail, MaintenanceRuns } from './maintenanceTypes'

export const maintenanceApi = {
  // the machines, the products with runs and the model's results on the held-out runs
  overview: () => request<MaintenanceOverview>('GET', '/api/maintenance'),
  // the runs of one machine, or of one product (its SAP item code)
  runs: (by: { machine?: string; product?: string }) =>
    request<MaintenanceRuns>('GET', `/api/maintenance/runs${query({ machine: by.machine, product: by.product })}`),
  // one run with its readings (and the model's result for each) and its events
  run: (id: string) => request<MaintenanceRunDetail>('GET', `/api/maintenance/run${query({ id })}`),
  // 22-Dec: the machine types, their machines with their categories, and the newer vs older forecast per type
  machines: () => request<MachinesReply>('GET', '/api/maintenance/machines'),
  // 22-Dec: one machine's runs of one category, ranked: `limit` runs from `offset` (3 first, then 5 more a click)
  machineRuns: (id: string, category: CategoryKey, offset: number, limit: number) =>
    request<MachineRunsReply>('GET', `/api/maintenance/machine/runs${query({ id, category, offset: String(offset), limit: String(limit) })}`),
}
