import { PublicClientApplication, type Configuration } from '@azure/msal-browser';

const clientId = import.meta.env.VITE_ENTRA_CLIENT_ID as string | undefined;
const tenantId = import.meta.env.VITE_ENTRA_TENANT_ID as string | undefined;
const scope = import.meta.env.VITE_ENTRA_API_SCOPE as string | undefined;

/** Entra ID sign-in is used only when configured; otherwise the app runs in DEMO login mode. */
export const entraEnabled = Boolean(clientId && tenantId && scope);

const config: Configuration = {
  auth: { clientId: clientId ?? 'demo', authority: `https://login.microsoftonline.com/${tenantId ?? 'common'}`, redirectUri: window.location.origin },
  cache: { cacheLocation: 'sessionStorage' },
};

export const msal = entraEnabled ? new PublicClientApplication(config) : null;
export const loginRequest = { scopes: scope ? [scope] : [] };

export async function acquireEntraToken(): Promise<string | null> {
  if (!msal) return null;
  const account = msal.getActiveAccount() ?? msal.getAllAccounts()[0];
  if (!account) return null;
  try {
    return (await msal.acquireTokenSilent({ ...loginRequest, account })).accessToken;
  } catch {
    await msal.acquireTokenRedirect(loginRequest);
    return null;
  }
}
