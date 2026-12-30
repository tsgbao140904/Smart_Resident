import React, { useEffect } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';
import { useRouter } from 'expo-router';
import { useResidentAuth } from '../src/providers/AuthProvider';
import { COLORS } from '../src/theme/tokens';

/** Splash Screen — restores secure session and redirects cleanly. */
export default function SplashScreen() {
  const { user, loading } = useResidentAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading) {
      router.replace(user ? '/(tabs)' : '/login');
    }
  }, [loading, user, router]);

  return (
    <View style={{ flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: COLORS.primary, padding: 24 }}>
      <View
        style={{
          width: 64,
          height: 64,
          borderRadius: 18,
          backgroundColor: 'rgba(255,255,255,0.16)',
          alignItems: 'center',
          justifyContent: 'center',
          marginBottom: 16,
        }}
      >
        <Text style={{ color: '#FFFFFF', fontSize: 26, fontWeight: '800' }}>SR</Text>
      </View>
      <Text style={{ color: '#FFFFFF', fontSize: 24, fontWeight: '800', marginBottom: 6 }}>Smart Residence</Text>
      <Text style={{ color: '#DBEAFE', fontSize: 14, marginBottom: 24 }}>Ứng dụng Cư dân Chung cư Thông minh</Text>
      <ActivityIndicator size="large" color="#FFFFFF" />
    </View>
  );
}
