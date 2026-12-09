// 09-Dec: the Cost Estimator's calls (/api/cost/...), kept apart from api.ts. They use its request helper (session
// cookie, CSRF token, 401 -> Login page, ApiError with the server's message). The STEP upload is a multipart POST: the
// browser sets its Content-Type (with the boundary), the CSRF token goes in X-CSRFToken as with every POST.
import { ApiError, check, csrfToken, request } from './api'
import type {
  CostEstimate, CostEstimateRequest, CostHistoryReply, CostOptions, CostPartsReply, CostStepReply,
} from './costTypes'

/** The biggest STEP file the server reads (20 MB): a bigger one is refused here, before it is sent. */
export const STEP_MAX_BYTES = 20 * 1024 * 1024

/** Sends one STEP file (and the SAP item it is for, when chosen) and gives the geometry read from it. A 503 means the
 *  STEP reader is not running (the page then offers typed geometry); a 400 is not a STEP file or too big. */
async function uploadStep(file: File, productCode?: string): Promise<CostStepReply> {
  const form = new FormData()
  form.append('file', file)
  if (productCode) form.append('product_code', productCode)
  let response: Response
  try {
    response = await fetch('/api/cost/step', {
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
  return data as CostStepReply
}

export const costApi = {
  parts: () => request<CostPartsReply>('GET', '/api/cost/parts'),
  options: () => request<CostOptions>('GET', '/api/cost/options'),
  estimate: (body: CostEstimateRequest) => request<CostEstimate>('POST', '/api/cost/estimate', body),
  step: uploadStep,
  history: () => request<CostHistoryReply>('GET', '/api/cost/history'),
}
