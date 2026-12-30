import axios from 'axios';

export const API_BASE_URL =
  (import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL ||
  'http://127.0.0.1:8000/api';

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
});

const ACCESS_KEY = 'rms_access_token';
const REFRESH_KEY = 'rms_refresh_token';

export function getStoredTokens() {
  return {
    accessToken: sessionStorage.getItem(ACCESS_KEY),
    refreshToken: sessionStorage.getItem(REFRESH_KEY),
  };
}

export function setStoredTokens(accessToken: string, refreshToken: string) {
  sessionStorage.setItem(ACCESS_KEY, accessToken);
  sessionStorage.setItem(REFRESH_KEY, refreshToken);
}

export function clearStoredTokens() {
  sessionStorage.removeItem(ACCESS_KEY);
  sessionStorage.removeItem(REFRESH_KEY);
}

api.interceptors.request.use((config) => {
  const { accessToken } = getStoredTokens();
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  return config;
});

api.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config;
    if (error.response?.status === 401 && !original?._retry) {
      const { refreshToken } = getStoredTokens();
      if (refreshToken && !String(original.url || '').includes('/auth/')) {
        original._retry = true;
        try {
          const r = await axios.post(`${API_BASE_URL}/auth/refresh`, { refresh_token: refreshToken });
          setStoredTokens(r.data.access_token, r.data.refresh_token);
          original.headers.Authorization = `Bearer ${r.data.access_token}`;
          return api(original);
        } catch {
          clearStoredTokens();
        }
      }
    }
    return Promise.reject(error);
  }
);
