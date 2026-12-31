import { MsalProvider } from '@azure/msal-react';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import { msal } from './auth/msal';
import './index.css';

async function start() {
  if (msal) {
    await msal.initialize();
    const result = await msal.handleRedirectPromise();
    if (result?.account) msal.setActiveAccount(result.account);
  }
  createRoot(document.getElementById('root')!).render(
    <StrictMode>{msal ? <MsalProvider instance={msal}><App /></MsalProvider> : <App />}</StrictMode>,
  );
}

void start();
