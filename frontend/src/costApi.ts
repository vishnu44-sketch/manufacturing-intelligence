// 09-Dec: the Cost Estimator's calls (/api/cost/...), kept apart from api.ts. They use its request helper (session
// cookie, CSRF token, 401 -> Login page, ApiError with the server's message). The STEP upload is a multipart POST: the
// browser sets its Content-Type (with the boundary), the CSRF token goes in X-CSRFToken as with every POST.
import { ApiError, check, csrfToken, request } from './api'
import type {
  CostDrawing, CostEstimate, CostEstimateRequest, CostHistoryReply, CostMeshReply, CostOperationsReply, CostOptions,
  CostPartsReply, CostPump, CostPumpChoice, CostPumpModel, CostPumpPartReply, CostPumpShort, CostStepReply, CostTrialPrice,
} from './costTypes'

/** The biggest STEP file the server reads (20 MB): a bigger one is refused here, before it is sent. */
export const STEP_MAX_BYTES = 20 * 1024 * 1024
/** 23-Dec: a pump's part files chosen together: at most so many, and so big in all (the server's own limits). */
export const PUMP_MAX_FILES = 40
export const PUMP_MAX_BYTES = 60 * 1024 * 1024

/** Sends one STEP file (and the SAP item it is for, when chosen) and gives the geometry read from it. A 503 means the
 *  STEP reader is not running (the page then offers typed geometry); a 400 is not a STEP file or too big. */
async function uploadStep(file: File, productCode?: string): Promise<CostStepReply> {
  return postStep<CostStepReply>('/api/cost/step', file, productCode)
}

/** 22-Dec: sends an uploaded STEP file again for its 3D model (the design view). A 503 = the reader is not running
 *  and nothing else can be shown (the error carries the reason); a 400 = the file can't be read. */
async function meshOfFile(file: File, productCode?: string): Promise<CostMeshReply> {
  return postStep<CostMeshReply>('/api/cost/mesh', file, productCode)
}

async function postStep<T>(url: string, file: File, productCode?: string): Promise<T> {
  const form = new FormData()
  form.append('file', file)
  if (productCode) form.append('product_code', productCode)
  return postForm<T>(url, form)
}

/** 23-Dec: several part files as one pump. */
async function uploadPump(files: File[]): Promise<{ pump: CostPumpShort }> {
  const form = new FormData()
  for (const file of files) form.append('files', file)
  return postForm('/api/cost/pumps', form)
}

async function postForm<T>(url: string, form: FormData): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, {
      method: 'POST',
      credentials: 'include',
      headers: { Accept: 'application/json', 'X-CSRFToken': csrfToken() },
      body: form,
    })
  } catch {
    throw new ApiError(0, 'The server cannot be reached - check that Django is running.')
  }
  let data: unknown = null
  try {
    data = await response.json()
  } catch {
    data = null
  }
  check(response, data)
  return data as T
}

export const costApi = {
  parts: () => request<CostPartsReply>('GET', '/api/cost/parts'),
  options: () => request<CostOptions>('GET', '/api/cost/options'),
  estimate: (body: CostEstimateRequest) => request<CostEstimate>('POST', '/api/cost/estimate', body),
  step: uploadStep,
  history: () => request<CostHistoryReply>('GET', '/api/cost/history'),
  // 22-Dec: an SAP item's 2D drawing, and every part's operations and machines
  drawing: (partId: number) => request<CostDrawing>('GET', `/api/cost/drawing?part_id=${encodeURIComponent(partId)}`),
  operations: () => request<CostOperationsReply>('GET', '/api/cost/operations'),
  // 22-Dec: the design view's 3D model of an uploaded file (sent again)
  meshOfFile,
  // 23-Dec: whole pumps (each person's own)
  uploadPump,
  pumps: () => request<{ pumps: CostPumpShort[]; kept: number }>('GET', '/api/cost/pumps'),
  pump: (id: number) => request<CostPump>('GET', `/api/cost/pumps/${id}`),
  setPumps: (id: number, batch_qty: number) => request<CostPump>('POST', `/api/cost/pumps/${id}`, { batch_qty }),
  deletePump: (id: number) => request<{ deleted: boolean }>('DELETE', `/api/cost/pumps/${id}`),
  pumpDrawing: (id: number) => request<CostDrawing>('GET', `/api/cost/pumps/${id}/drawing`),
  pumpModel: (id: number) => request<CostPumpModel>('GET', `/api/cost/pumps/${id}/model`),
  pumpPictures: (id: number) => request<{ pictures: Record<string, string> }>('GET', `/api/cost/pumps/${id}/pictures`),
  pumpPrices: (id: number) => request<CostPump>('POST', `/api/cost/pumps/${id}/prices`),
  // 28-Dec: the pump worked out with prices that are only tried: the server stores nothing. part = that part's page too
  tryPrices: (id: number, prices: ({ seq: number } & CostTrialPrice)[], part?: number) =>
    request<CostPump & { part?: CostPumpPartReply }>('POST', `/api/cost/pumps/${id}/trial`, { prices, part }),
  pumpPart: (id: number, seq: number) => request<CostPumpPartReply>('GET', `/api/cost/pumps/${id}/parts/${seq}`),
  choosePart: (id: number, seq: number, choice: CostPumpChoice) =>
    request<CostPumpPartReply>('POST', `/api/cost/pumps/${id}/parts/${seq}`, choice),
  pumpPartMesh: (id: number, seq: number) => request<CostMeshReply>('GET', `/api/cost/pumps/${id}/parts/${seq}/mesh`),
}
