// 09-Dec: the Machine Health page's API calls (Predictive Maintenance; read-only, no AI call). The shared request
// helper of api.ts does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the
// server's message (problemText shows it).
// 15-Dec: the Isolation Forest's alarms and the technician's review of one (a JSON POST with the CSRF token, as every
// POST of the app; any signed-in user).
import { query, request } from './api'
import type {
  AlarmFilter, MaintenanceAlarms, MaintenanceOverview, MaintenanceReviewBody, MaintenanceReviewReply, MaintenanceRunDetail,
  MaintenanceRuns,
} from './maintenanceTypes'

export const maintenanceApi = {
  // the machines, the products with runs and the model's results on the held-out runs
  overview: () => request<MaintenanceOverview>('GET', '/api/maintenance'),
  // the runs of one machine, or of one product (its SAP item code)
  runs: (by: { machine?: string; product?: string }) =>
    request<MaintenanceRuns>('GET', `/api/maintenance/runs${query({ machine: by.machine, product: by.product })}`),
  // one run with its readings (and the model's result for each) and its events
  run: (id: string) => request<MaintenanceRunDetail>('GET', `/api/maintenance/run${query({ id })}`),
  // the alarms (open = no review yet, reviewed, all), of every machine or of one
  alarms: (by: { status: AlarmFilter; machine?: string }) =>
    request<MaintenanceAlarms>('GET', `/api/maintenance/alarms${query({ status: by.status, machine: by.machine })}`),
  // a technician's review of an alarm: a confirmed fault with its cause, or a false alarm (a new one replaces the old)
  review: (body: MaintenanceReviewBody) => request<MaintenanceReviewReply>('POST', '/api/maintenance/review', body),
}
