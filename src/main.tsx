import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import OfflineStatus from './offline/OfflineStatus';
import './index.css';

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    void navigator.serviceWorker.register('/sw.js').catch(() => undefined);
  });
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <OfflineStatus />
    <App />
  </React.StrictMode>,
);
