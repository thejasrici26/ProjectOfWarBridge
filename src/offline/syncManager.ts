import { joinApiUrl, resolveApiBaseUrl } from '../apiBaseUrl';
import {
  deleteOperation,
  getMeta,
  getOperations,
  setMeta,
  updateOperation,
  getActiveAccountKey,
  type OfflineOperation,
} from './offlineStore';

const API_BASE_URL = resolveApiBaseUrl(import.meta.env.VITE_API_BASE_URL);

function getSessionToken(): string | null {
  try { return window.sessionStorage.getItem('warbridge_session_token'); } catch { return null; }
}

async function ensureCsrf(): Promise<string | null> {
  try {
    const response = await fetch(joinApiUrl(API_BASE_URL, '/api/csrf'), { credentials: 'include' });
    if (!response.ok) return null;
    const data = await response.json() as { csrfToken?: string };
    return data.csrfToken || null;
  } catch {
    return null;
  }
}

export async function retryFailedOperation(id: string): Promise<void> {
  const operations = await getOperations();
  const operation = operations.find(item => item.id === id);
  if (!operation) return;
  operation.status = 'pending';
  operation.updatedAt = new Date().toISOString();
  await updateOperation(operation);
  await synchronizePendingOperations(true);
}

export async function retryAllPendingOperations(): Promise<{ pending: number; submitted: number }> {
  return synchronizePendingOperations(true);
}

export async function synchronizePendingOperations(force = false): Promise<{ pending: number; submitted: number }> {
  if (!force && !navigator.onLine) {
    const operations = await getOperations();
    return { pending: operations.filter(item => item.status !== 'submitted').length, submitted: 0 };
  }

  const operations = await getOperations();
  let submitted = 0;
  const csrf = await ensureCsrf();
  const token = getSessionToken();

  for (const operation of operations) {
    if (operation.status === 'submitted') continue;

    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (csrf) headers['X-CSRF-Token'] = csrf;
      if (token) headers.Authorization = `Bearer ${token}`;
      headers['X-WarBridge-Operation-ID'] = operation.id;

      const body = { ...operation.body, offline_operation_id: operation.id };
      const response = await fetch(joinApiUrl(API_BASE_URL, operation.path), {
        method: operation.method,
        credentials: 'include',
        headers,
        body: JSON.stringify(body),
      });

      if (response.status === 401 || response.status === 403) {
        operation.status = 'failed';
        operation.attempts += 1;
        operation.lastError = 'Authentication or authorization failed. Sign in again before retrying.';
        operation.updatedAt = new Date().toISOString();
        await updateOperation(operation);
        continue;
      }

      if (response.status === 409 || response.status === 412 || response.status === 428) {
        operation.status = 'conflict';
        operation.attempts += 1;
        operation.lastError = 'The server record changed after this operation was saved. Resolve it before retrying.';
        operation.updatedAt = new Date().toISOString();
        await updateOperation(operation);
        continue;
      }

      if (!response.ok) {
        const data = await response.json().catch(() => ({ error: 'Synchronization failed' })) as { error?: string };
        operation.status = 'failed';
        operation.attempts += 1;
        operation.lastError = data.error || `Server returned HTTP ${response.status}`;
        operation.updatedAt = new Date().toISOString();
        await updateOperation(operation);
        continue;
      }

      await deleteOperation(operation.id);
      submitted += 1;
    } catch (error) {
      operation.status = 'pending';
      operation.attempts += 1;
      operation.lastError = error instanceof Error ? error.message : 'Network interrupted';
      operation.updatedAt = new Date().toISOString();
      await updateOperation(operation);
    }
  }

  const confirmedAt = submitted > 0 ? new Date().toISOString() : await getMeta<string>('lastSuccessfulSync');
  if (confirmedAt) await setMeta('lastSuccessfulSync', confirmedAt);
  window.dispatchEvent(new CustomEvent('warbridge:offline-sync-updated'));

  const remaining = await getOperations(getActiveAccountKey());
  return { pending: remaining.filter(item => item.status !== 'submitted').length, submitted };
}

export async function getOfflineSyncSummary() {
  const operations = await getOperations();
  const lastSync = await getMeta<string>('lastSuccessfulSync');
  return {
    operations,
    pending: operations.filter(item => item.status === 'pending' || item.status === 'failed' || item.status === 'conflict').length,
    lastSync: lastSync || null,
  };
}
