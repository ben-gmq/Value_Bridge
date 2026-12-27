import axios from 'axios';

const TOKEN_KEY = 'vb.token';

export const tokenStore = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set: (t) => { try { localStorage.setItem(TOKEN_KEY, t); return true; } catch { return false; } },
  clear: () => { try { localStorage.removeItem(TOKEN_KEY); } catch { /* private mode */ } },
};

export const http = axios.create({ baseURL: '/' });

http.interceptors.request.use((cfg) => {
  const token = tokenStore.get();
  if (token) cfg.headers.Authorization = `Bearer ${token}`;
  return cfg;
});

http.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err.response?.status === 401 && !err.config?.url?.endsWith('/auth/login')) {
      tokenStore.clear();
      if (window.location.pathname !== '/login') window.location.assign('/login');
    }
    return Promise.reject(err);
  },
);

export const errorText = (err, fallback = 'Something went wrong.') =>
  err?.response?.data?.detail && typeof err.response.data.detail === 'string'
    ? err.response.data.detail
    : fallback;

export const isConflict = (err) => err?.response?.status === 409;

export const isStale = (err) => err?.response?.status === 409
  && err.response.headers?.['x-vb-error'] === 'STALE';

export const errorKind = (err) => (err?.response?.status === 409 ? err.response.headers?.['x-vb-error'] ?? null : null);
