import { useEffect, useState } from 'react';
import { deleteOperation, getOfflineSyncSummary, getOperations, setActiveAccountKey } from './offlineStore';
import { retryAllPendingOperations, retryFailedOperation } from './syncManager';
import './offline.css';

export default function OfflineStatus() {
  const [online, setOnline] = useState(navigator.onLine);
  const [pending, setPending] = useState(0);
  const [lastSync, setLastSync] = useState<string | null>(null);
  const [operations, setOperations] = useState<Awaited<ReturnType<typeof getOperations>>>([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const refresh = async () => {
    try {
      const me = await fetch('/api/auth/me', { credentials: 'include' }).then(r => r.ok ? r.json() : { user: null }).catch(() => ({ user: null })) as { user?: { id: number } | null };
      setActiveAccountKey(me.user ? `user:${me.user.id}` : 'anonymous');
      const summary = await getOfflineSyncSummary();
      setPending(summary.pending);
      setLastSync(summary.lastSync);
      setOperations(summary.operations);
    } catch {
      setPending(0);
    }
  };

  useEffect(() => {
    void refresh();
    const handleOnline = () => { setOnline(true); void retryAllPendingOperations().finally(refresh); };
    const handleOffline = () => setOnline(false);
    const handleSync = () => void refresh();
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    window.addEventListener('warbridge:offline-sync-updated', handleSync);
    const timer = window.setInterval(() => void refresh(), 30000);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
      window.removeEventListener('warbridge:offline-sync-updated', handleSync);
      window.clearInterval(timer);
    };
  }, []);

  const manualSync = async () => {
    setBusy(true);
    await retryAllPendingOperations();
    await refresh();
    setBusy(false);
  };

  const discard = async (id: string) => {
    await deleteOperation(id);
    await refresh();
  };

  return <div className="offline-status-root">
    <button type="button" className="offline-status-button" onClick={() => setOpen(value => !value)} aria-expanded={open}>
      <span className={online ? 'offline-dot online' : 'offline-dot'} />
      {online ? 'Online' : 'Offline'} · {pending} pending
    </button>
    {open && <section className="offline-panel" aria-label="Offline synchronization status">
      <div className="offline-panel-heading">
        <strong>Synchronization</strong>
        <button type="button" className="outline-button" disabled={busy || !online} onClick={() => void manualSync()}>{busy ? 'Syncing…' : 'Retry Sync'}</button>
      </div>
      <p>{pending} record(s) pending. Last successful sync: {lastSync ? new Date(lastSync).toLocaleString() : 'Never'}.</p>
      {operations.length === 0 ? <p className="offline-empty">No saved offline operations.</p> : <div className="offline-operation-list">
        {operations.map(operation => <article className="offline-operation" key={operation.id}>
          <div><strong>{operation.path}</strong><span className={`offline-state ${operation.status}`}>{operation.status}</span></div>
          <small>{new Date(operation.createdAt).toLocaleString()} · attempts: {operation.attempts}</small>
          {operation.lastError && <p>{operation.lastError}</p>}
          <div className="button-row">
            {operation.status !== 'submitted' && <button type="button" className="outline-button" disabled={!online || busy} onClick={() => void retryFailedOperation(operation.id)}>Retry</button>}
            {(operation.status === 'failed' || operation.status === 'conflict') && <button type="button" className="reject-button" onClick={() => void discard(operation.id)}>Discard</button>}
          </div>
        </article>)}
      </div>}
    </section>}
  </div>;
}
