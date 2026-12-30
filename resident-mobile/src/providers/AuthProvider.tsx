import React, { createContext, useContext, useEffect, useState } from 'react';
import { Platform } from 'react-native';
import * as Notifications from 'expo-notifications';
import { mobileApi } from '../services/apiClient';
import { clearTokens, loadTokens, saveTokens } from '../storage/secureStorage';
import type { ResidentUser } from '../types/models';

export type { ResidentUser };

interface AuthCtx {
  user: ResidentUser | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthCtx>({
  user: null,
  loading: true,
  login: async () => {},
  logout: async () => {},
  refreshProfile: async () => {},
});

async function registerPushIfSupported() {
  if (Platform.OS === 'web') return;
  try {
    const perm = await Notifications.requestPermissionsAsync();
    if (perm.status === 'granted') {
      const tok = await Notifications.getExpoPushTokenAsync();
      if (tok?.data) {
        await mobileApi.post('/auth/push-token', { expo_push_token: tok.data });
      }
    }
  } catch {
    // In-app notifications continue working independently of Push Notification availability.
  }
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<ResidentUser | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshProfile = async () => {
    const res = await mobileApi.get('/auth/me');
    setUser(res.data);
  };

  useEffect(() => {
    (async () => {
      const { accessToken } = await loadTokens();
      if (!accessToken) {
        setLoading(false);
        return;
      }
      try {
        await refreshProfile();
      } catch {
        await clearTokens();
        setUser(null);
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const login = async (username: string, password: string) => {
    const res = await mobileApi.post('/auth/login', { username, password });
    const u: ResidentUser = res.data.user;
    if (u.role !== 'resident') {
      throw new Error('Ứng dụng này chỉ dành cho cư dân. Ban quản lý và nhân viên vui lòng dùng Web quản trị.');
    }
    await saveTokens(res.data.access_token, res.data.refresh_token);
    setUser(u);
    void registerPushIfSupported();
  };

  const logout = async () => {
    const { refreshToken } = await loadTokens();
    try {
      if (refreshToken) {
        await mobileApi.post('/auth/logout', { refresh_token: refreshToken });
      }
    } catch {
      // Ignore network error on logout
    } finally {
      await clearTokens();
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, refreshProfile }}>
      {children}
    </AuthContext.Provider>
  );
};

export function useResidentAuth() {
  return useContext(AuthContext);
}
