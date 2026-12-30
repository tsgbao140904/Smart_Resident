import axios from 'axios';
import { clearTokens, loadTokens, saveTokens } from '../storage/secureStorage';

export const API_BASE_URL =
  process.env.EXPO_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8000/api';

export const mobileApi = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
});

mobileApi.interceptors.request.use(async (config) => {
  const { accessToken } = await loadTokens();
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  return config;
});

mobileApi.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config;
    if (error.response?.status === 401 && original && !original._retry) {
      const { refreshToken } = await loadTokens();
      if (refreshToken && !String(original.url || '').includes('/auth/')) {
        original._retry = true;
        try {
          const r = await axios.post(`${API_BASE_URL}/auth/refresh`, { refresh_token: refreshToken });
          await saveTokens(r.data.access_token, r.data.refresh_token);
          original.headers.Authorization = `Bearer ${r.data.access_token}`;
          return mobileApi(original);
        } catch {
          await clearTokens();
        }
      }
    }
    return Promise.reject(error);
  }
);

export function extractErrorMessage(
  err: unknown,
  fallback = 'Không thể kết nối máy chủ. Vui lòng kiểm tra mạng.'
): string {
  const e = err as { response?: { data?: { detail?: unknown } }; message?: string };
  const detail = e?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const msgs = detail
      .map((item: unknown) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object' && 'msg' in item) {
          const obj = item as { loc?: unknown[]; msg?: string };
          const field = Array.isArray(obj.loc) ? obj.loc[obj.loc.length - 1] : '';
          return field ? `${String(field)}: ${String(obj.msg)}` : String(obj.msg);
        }
        return JSON.stringify(item);
      })
      .filter(Boolean);
    if (msgs.length > 0) return msgs.join(' | ');
  }
  if (detail && typeof detail === 'object') {
    return JSON.stringify(detail);
  }
  if (e?.message?.toLowerCase().includes('network')) {
    return 'Mất kết nối mạng. Nội dung của bạn vẫn được giữ nguyên để gửi lại.';
  }
  return e?.message || fallback;
}
