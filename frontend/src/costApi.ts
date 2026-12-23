// 09-Dec: the Cost Estimator's calls (/api/cost/...), kept apart from api.ts. They use its request helper (session
// cookie, CSRF token, 401 -> Login page, ApiError with the server's message). The STEP upload is a multipart POST: the
// browser sets its Content-Type (with the boundary), the CSRF token goes in X-CSRFToken as with every POST.
import { ApiError, check, csrfToken, request } from './api'
import type {
  CostDrawing, CostEstimate, CostEstimateRequest, CostHistoryReply, CostMeshReply, CostOperationsReply, CostOptions,
  CostPartsReply, CostStepReply,
} from './costTypes'

/** The biggest STEP file the server reads (20 MB): a bigger one is refused here, before it is sent. */
export const STEP_MAX_BYTES = 20 * 1024 * 1024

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
}
