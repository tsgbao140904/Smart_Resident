import React, { useEffect } from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import type { BottomTabBarProps } from '@react-navigation/bottom-tabs';
import { useQuery } from '@tanstack/react-query';
import { Tabs, useRouter } from 'expo-router';
import { useResidentAuth } from '../../src/providers/AuthProvider';
import { mobileApi } from '../../src/services/apiClient';
import { COLORS } from '../../src/theme/tokens';

/**
 * 5 clean primary bottom tabs aligned with Smart Residence Design System v2.0:
 * Trang chủ · Dịch vụ · Phản ánh · Thông báo · Cá nhân.
 * The `submit` route remains routable from Home & Incidents CTAs without crowding the bottom bar.
 */
const VISIBLE_TABS = ['index', 'services', 'incidents', 'notifications', 'profile'] as const;

const TAB_META: Record<string, { label: string; symbol: string }> = {
  index: { label: 'Trang chủ', symbol: '⌂' },
  services: { label: 'Dịch vụ', symbol: '◈' },
  incidents: { label: 'Phản ánh', symbol: '▤' },
  notifications: { label: 'Thông báo', symbol: '◉' },
  profile: { label: 'Cá nhân', symbol: '○' },
};

function ResidentTabBar({ state, navigation, insets }: BottomTabBarProps) {
  const { user } = useResidentAuth();
  const notifQ = useQuery({
    queryKey: ['mobile-tab-unread'],
    queryFn: async () => (await mobileApi.get('/notifications?unread_only=true&page_size=1')).data,
    enabled: !!user,
    staleTime: 30_000,
  });
  const unreadCount = Number(notifQ.data?.unread_count || 0);

  const visibleRoutes = state.routes.filter((r) => (VISIBLE_TABS as readonly string[]).includes(r.name));
  const activeRouteName = state.routes[state.index]?.name;

  return (
    <View style={[styles.bar, { paddingBottom: Math.max(insets?.bottom ?? 0, 8) }]}>
      {visibleRoutes.map((route) => {
        const isFocused = activeRouteName === route.name || (activeRouteName === 'submit' && route.name === 'incidents');
        const meta = TAB_META[route.name] || { label: route.name, symbol: '•' };
        const color = isFocused ? COLORS.primary : COLORS.muted;

        const onPress = () => {
          const event = navigation.emit({
            type: 'tabPress',
            target: route.key,
            canPreventDefault: true,
          });
          if (!isFocused && !event.defaultPrevented) {
            navigation.navigate(route.name, route.params);
          }
        };

        return (
          <TouchableOpacity
            key={route.key}
            accessibilityRole="tab"
            accessibilityState={isFocused ? { selected: true } : {}}
            accessibilityLabel={meta.label}
            onPress={onPress}
            style={styles.item}
            activeOpacity={0.75}
          >
            <View style={[styles.pill, isFocused && styles.pillActive]}>
              <Text style={[styles.symbol, { color }]}>{meta.symbol}</Text>
              {route.name === 'notifications' && unreadCount > 0 && (
                <View style={styles.badge}>
                  <Text style={styles.badgeText}>{unreadCount > 9 ? '9+' : unreadCount}</Text>
                </View>
              )}
            </View>
            <Text
              numberOfLines={1}
              style={[styles.label, { color, fontWeight: isFocused ? '700' : '600' }]}
            >
              {meta.label}
            </Text>
          </TouchableOpacity>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    width: '100%',
    minHeight: 64,
    flexShrink: 0,
    backgroundColor: COLORS.surface,
    borderTopWidth: 1,
    borderTopColor: COLORS.border,
    paddingTop: 6,
    paddingHorizontal: 4,
    zIndex: 50,
  },
  item: {
    flex: 1,
    minWidth: 0,
    minHeight: 48,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 2,
  },
  pill: {
    position: 'relative',
    width: 44,
    height: 28,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 2,
  },
  pillActive: {
    backgroundColor: COLORS.primarySoft,
  },
  symbol: {
    fontSize: 16,
    lineHeight: 19,
    fontWeight: '700',
  },
  label: {
    fontSize: 11,
    lineHeight: 14,
  },
  badge: {
    position: 'absolute',
    top: 0,
    right: 2,
    minWidth: 16,
    height: 16,
    borderRadius: 8,
    backgroundColor: COLORS.danger,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 3,
  },
  badgeText: {
    color: '#FFFFFF',
    fontSize: 9.5,
    fontWeight: '800',
  },
});

export default function ResidentTabsLayout() {
  const { user, loading } = useResidentAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && !user) {
      router.replace('/login');
    }
  }, [loading, user, router]);

  return (
    <Tabs
      tabBar={(props) => <ResidentTabBar {...props} />}
      screenOptions={{
        headerStyle: { backgroundColor: COLORS.primary },
        headerTintColor: '#FFFFFF',
        headerTitleStyle: { fontSize: 16, fontWeight: '700' },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Smart Residence' }} />
      <Tabs.Screen name="services" options={{ title: 'Dịch vụ cư dân' }} />
      <Tabs.Screen name="incidents" options={{ title: 'Phản ánh của tôi' }} />
      <Tabs.Screen name="notifications" options={{ title: 'Thông báo' }} />
      <Tabs.Screen name="profile" options={{ title: 'Cá nhân' }} />
      <Tabs.Screen name="submit" options={{ title: 'Gửi phản ánh', href: null }} />
    </Tabs>
  );
}
