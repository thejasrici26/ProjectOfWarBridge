const DB_NAME = 'warbridge-offline';
const DB_VERSION = 1;

export type OfflineStatus = 'pending' | 'failed' | 'conflict' | 'submitted';

export type OfflineOperation = {
  id: string;
  accountKey: string;
  method: 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  path: string;
  body: Record<string, unknown>;
  createdAt: string;
  updatedAt: string;
  status: OfflineStatus;
  attempts: number;
  lastError?: string;
  serverConfirmation?: string;
  expectedServerVersion?: string;
};

let activeAccountKey = 'anonymous';

export function setActiveAccountKey(accountKey: string | null) {
  activeAccountKey = accountKey?.trim() || 'anonymous';
}

export function getActiveAccountKey() {
  return activeAccountKey;
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains('operations')) {
        const store = db.createObjectStore('operations', { keyPath: 'id' });
        store.createIndex('accountKey', 'accountKey');
        store.createIndex('status', 'status');
      }
      if (!db.objectStoreNames.contains('meta')) {
        db.createObjectStore('meta', { keyPath: 'key' });
      }
      if (!db.objectStoreNames.contains('records')) {
        db.createObjectStore('records', { keyPath: 'key' });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function transact<T>(storeName: 'operations' | 'meta' | 'records', mode: IDBTransactionMode, action: (store: IDBObjectStore) => IDBRequest | void): Promise<T> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, mode);
    const store = tx.objectStore(storeName);
    let request: IDBRequest | null = null;
    const result = action(store);
    if (result) request = result;
    tx.oncomplete = () => resolve((request?.result as T) ?? (undefined as T));
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}

export async function saveOperation(operation: OfflineOperation): Promise<void> {
  await transact('operations', 'readwrite', store => store.put(operation));
}

export async function getOperation(id: string): Promise<OfflineOperation | undefined> {
  return transact<OfflineOperation | undefined>('operations', 'readonly', store => store.get(id));
}

export async function getOperations(accountKey = activeAccountKey): Promise<OfflineOperation[]> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('operations', 'readonly');
    const request = tx.objectStore('operations').getAll();
    request.onsuccess = () => resolve((request.result as OfflineOperation[]).filter(item => item.accountKey === accountKey));
    request.onerror = () => reject(request.error);
  });
}

export async function updateOperation(operation: OfflineOperation): Promise<void> {
  await saveOperation(operation);
}

export async function deleteOperation(id: string): Promise<void> {
  await transact('operations', 'readwrite', store => store.delete(id));
}

export async function setMeta(key: string, value: unknown): Promise<void> {
  await transact('meta', 'readwrite', store => store.put({ key, value }));
}

export async function getMeta<T = unknown>(key: string): Promise<T | undefined> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('meta', 'readonly');
    const request = tx.objectStore('meta').get(key);
    request.onsuccess = () => resolve(request.result ? request.result.value as T : undefined);
    request.onerror = () => reject(request.error);
  });
}

export async function clearAccountData(accountKey: string): Promise<void> {
  const operations = await getOperations(accountKey);
  for (const operation of operations) await deleteOperation(operation.id);
}

export function createOperationId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID();
  return `wb-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}
