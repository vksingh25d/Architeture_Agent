import axios, { AxiosError } from 'axios';
import { useAuth } from '../store/auth';
import { acquireEntraToken, entraEnabled } from '../auth/msal';

export const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '/api/v1';

export const api = axios.create({ baseURL: API_BASE, timeout: 60_000 });

api.interceptors.request.use(async (config) => {
  const token = entraEnabled ? await acquireEntraToken() : useAuth.getState().token;
  if (token) config.headers.Authorization = `Bearer ${token}`;
  config.headers['x-correlation-id'] = crypto.randomUUID();
  return config;
});

api.interceptors.response.use(
  (r) => r,
  (error: AxiosError<any>) => {
    if (error.response?.status === 401 && !entraEnabled) useAuth.getState().logout();
    return Promise.reject(error);
  },
);

export function errorMessage(error: unknown): string {
  const e = error as AxiosError<any>;
  const body = e?.response?.data?.error;
  if (body?.message) {
    const id = e.response?.headers?.['x-correlation-id'];
    return id ? `${body.message} (ref ${String(id).slice(0, 8)})` : body.message;
  }
  return (e as Error)?.message ?? 'Unexpected error';
}

export async function download(path: string, fileName: string) {
  const r = await api.get(path, { responseType: 'blob' });
  const url = URL.createObjectURL(r.data);
  const a = document.createElement('a');
  a.href = url;
  a.download = fileName;
  a.click();
  URL.revokeObjectURL(url);
}
