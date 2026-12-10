import { joinApiUrl, resolveApiBaseUrl } from './apiBaseUrl'
import { createOperationId, getActiveAccountKey, saveOperation, setActiveAccountKey } from './offline/offlineStore'

let csrfToken: string | null = null
let sessionToken: string | null = (() => {
  try {
    return window.sessionStorage.getItem('warbridge_session_token')
  } catch {
    return null
  }
})()

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const headers: Record<string, string> = { ...extra }
  if (sessionToken) headers.Authorization = `Bearer ${sessionToken}`
  return headers
}

const API_BASE_URL = resolveApiBaseUrl(import.meta.env.VITE_API_BASE_URL)
const apiUrl = (path: string) => joinApiUrl(API_BASE_URL, path)

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
    this.name = 'ApiError'
  }
}

async function ensureCsrf() {
  if (!csrfToken) {
    const response = await fetch(apiUrl('/api/csrf'), { credentials: 'include' })
    if (!response.ok) throw new Error('Could not initialize the API session')
    const data = await response.json() as { csrfToken: string }
    csrfToken = data.csrfToken
  }
  return csrfToken
}

async function readResponse(response: Response) {
  const data = await response.json().catch(() => ({ error: 'Unexpected server response' }))
  if (!response.ok) throw new ApiError(data.error || 'Request failed', response.status)
  return data
}

async function queueMutation(method: 'POST' | 'PATCH' | 'PUT' | 'DELETE', path: string, body: Record<string, unknown> = {}) {
  const operationId = createOperationId()
  const now = new Date().toISOString()
  await saveOperation({
    id: operationId,
    accountKey: getActiveAccountKey(),
    method,
    path,
    body: { ...body, offline_operation_id: operationId },
    createdAt: now,
    updatedAt: now,
    status: 'pending',
    attempts: 0,
  })
  window.dispatchEvent(new CustomEvent('warbridge:offline-operation-saved', { detail: { operationId } }))
  return { ok: true, offlineQueued: true, operationId }
}

export const api = {
  async get<T>(path: string): Promise<T> {
    const response = await fetch(apiUrl(path), { credentials: 'include', headers: authHeaders() })
    return readResponse(response) as Promise<T>
  },
  async post<T = unknown>(path: string, body: Record<string, unknown> = {}): Promise<T> {
    if (!navigator.onLine) return queueMutation('POST', path, body) as Promise<T>
    const token = await ensureCsrf()
    const response = await fetch(apiUrl(path), {
      method: 'POST', credentials: 'include',
      headers: authHeaders({ 'Content-Type': 'application/json', 'X-CSRF-Token': token }),
      body: JSON.stringify(body),
    })
    return readResponse(response) as Promise<T>
  },
  async patch<T = unknown>(path: string, body: Record<string, unknown>): Promise<T> {
    if (!navigator.onLine) return queueMutation('PATCH', path, body) as Promise<T>
    const token = await ensureCsrf()
    const response = await fetch(apiUrl(path), {
      method: 'PATCH', credentials: 'include',
      headers: authHeaders({ 'Content-Type': 'application/json', 'X-CSRF-Token': token }),
      body: JSON.stringify(body),
    })
    return readResponse(response) as Promise<T>
  },
  async resetCsrf() {
    csrfToken = null
    await ensureCsrf()
  },
  setCsrfToken(token: string) { csrfToken = token },
  setSessionToken(token: string | null) {
    sessionToken = token
    try {
      if (token) window.sessionStorage.setItem('warbridge_session_token', token)
      else window.sessionStorage.removeItem('warbridge_session_token')
    } catch {}
  },
  setAccountKey(accountKey: string | null) { setActiveAccountKey(accountKey) },
}
