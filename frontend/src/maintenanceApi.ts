// 09-Dec: the Machine Health page's API calls (Predictive Maintenance; read-only, no AI call). The shared request
// helper of api.ts does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the
// server's message (problemText shows it).
import { query, request } from './api'
import type { MaintenanceOverview, MaintenanceRunDetail, MaintenanceRuns } from './maintenanceTypes'

export const maintenanceApi = {
  // the machines, the products with runs and the model's results on the held-out runs
  overview: () => request<MaintenanceOverview>('GET', '/api/maintenance'),
  // the runs of one machine, or of one product (its SAP item code)
  runs: (by: { machine?: string; product?: string }) =>
    request<MaintenanceRuns>('GET', `/api/maintenance/runs${query({ machine: by.machine, product: by.product })}`),
  // one run with its readings (and the model's result for each) and its events
  run: (id: string) => request<MaintenanceRunDetail>('GET', `/api/maintenance/run${query({ id })}`),
}
