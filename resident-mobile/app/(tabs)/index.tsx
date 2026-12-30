import React from 'react';
import { RefreshControl, ScrollView, Text, TouchableOpacity, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { EmptyCard, SectionHeader, StatusPill } from '../../src/components/ui';
import { useResidentAuth } from '../../src/providers/AuthProvider';
import { mobileApi } from '../../src/services/apiClient';
import { COLORS, RADIUS, ui } from '../../src/theme/tokens';
import type { IncidentSummary, NotificationItem } from '../../src/types/models';

export default function HomeTab() {
  const { user } = useResidentAuth();
  const router = useRouter();

  const incQuery = useQuery({
    queryKey: ['mobile-home-incidents'],
    queryFn: async () => (await mobileApi.get('/incidents?page_size=5')).data,
    enabled: !!user,
  });
  const notifQuery = useQuery({
    queryKey: ['mobile-home-notifs'],
    queryFn: async () => (await mobileApi.get('/notifications?page_size=3')).data,
    enabled: !!user,
  });

  const refreshing = incQuery.isRefetching || notifQuery.isRefetching;
  const onRefresh = () => {
    void incQuery.refetch();
    void notifQuery.refetch();
  };

  const activeIncidents: IncidentSummary[] = (incQuery.data?.items || []).filter(
    (i: IncidentSummary) => i.status !== 'closed'
  );
  const unreadCount = Number(notifQuery.data?.unread_count || 0);

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.content}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
    >
      {/* Hero Residence Card */}
      <View
        style={[
          ui.card,
          {
            backgroundColor: COLORS.primary,
            borderColor: COLORS.primaryDark,
            padding: 20,
          },
        ]}
      >
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <View style={{ flex: 1 }}>
            <Text style={{ color: '#DBEAFE', fontSize: 13, fontWeight: '600' }}>Xin chào cư dân</Text>
            <Text style={{ color: '#FFFFFF', fontSize: 21, fontWeight: '800', marginTop: 2 }}>
              {user?.full_name || 'Cư dân'}
            </Text>
          </View>
          <View
            style={{
              backgroundColor: 'rgba(255,255,255,0.16)',
              paddingHorizontal: 10,
              paddingVertical: 5,
              borderRadius: RADIUS.full,
            }}
          >
            <Text style={{ color: '#FFFFFF', fontSize: 12, fontWeight: '700' }}>
              {user?.resident?.apartment_code || 'Căn hộ'}
            </Text>
          </View>
        </View>
        <Text style={{ color: '#E0F2FE', fontSize: 13.5, marginTop: 8 }}>
          {user?.resident?.building_name || 'Smart Residence'} · {user?.resident?.floor_label || 'Khu căn hộ'}
        </Text>

        <TouchableOpacity
          style={{
            backgroundColor: '#FFFFFF',
            borderRadius: RADIUS.md,
            minHeight: 48,
            paddingVertical: 12,
            alignItems: 'center',
            justifyContent: 'center',
            marginTop: 16,
          }}
          onPress={() => router.push('/(tabs)/submit')}
          testID="home-submit-cta"
        >
          <Text style={{ color: COLORS.primary, fontWeight: '800', fontSize: 15 }}>+ Gửi phản ánh sự cố</Text>
        </TouchableOpacity>
      </View>

      {/* Quick Action Row */}
      <View style={{ flexDirection: 'row', gap: 10, marginBottom: 12 }}>
        <TouchableOpacity
          style={[ui.card, { flex: 1, marginBottom: 0, padding: 14 }]}
          onPress={() => router.push('/(tabs)/incidents')}
        >
          <Text style={{ fontSize: 12, color: COLORS.muted, fontWeight: '600' }}>Đang theo dõi</Text>
          <Text style={{ fontSize: 22, fontWeight: '800', color: COLORS.primary, marginTop: 4 }}>
            {activeIncidents.length}
          </Text>
          <Text style={{ fontSize: 12, color: COLORS.textSecondary, marginTop: 2 }}>Phản ánh mở</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[ui.card, { flex: 1, marginBottom: 0, padding: 14 }]}
          onPress={() => router.push('/(tabs)/notifications')}
        >
          <Text style={{ fontSize: 12, color: COLORS.muted, fontWeight: '600' }}>Thông báo mới</Text>
          <Text style={{ fontSize: 22, fontWeight: '800', color: unreadCount > 0 ? COLORS.accent : COLORS.text, marginTop: 4 }}>
            {unreadCount}
          </Text>
          <Text style={{ fontSize: 12, color: COLORS.textSecondary, marginTop: 2 }}>Chưa đọc</Text>
        </TouchableOpacity>
      </View>

      {/* Active Incidents */}
      <View style={ui.card}>
        <SectionHeader
          title={`Phản ánh đang theo dõi (${activeIncidents.length})`}
          actionLabel="Xem tất cả"
          onAction={() => router.push('/(tabs)/incidents')}
        />
        {incQuery.isLoading ? (
          <Text style={{ color: COLORS.muted }}>Đang tải danh sách phản ánh...</Text>
        ) : activeIncidents.length === 0 ? (
          <EmptyCard
            title="Chưa có phản ánh đang mở"
            subtitle="Khi bạn gửi phản ánh mới, tiến độ xử lý sẽ hiển thị trực tiếp tại đây."
            style={{ borderWidth: 0, paddingVertical: 12, marginBottom: 0 }}
          />
        ) : (
          activeIncidents.map((inc, idx) => (
            <TouchableOpacity
              key={inc.id}
              style={{
                paddingVertical: 12,
                borderTopWidth: idx === 0 ? 0 : 1,
                borderTopColor: COLORS.border,
              }}
              onPress={() => router.push(`/incident/${inc.id}`)}
            >
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <Text style={{ fontWeight: '700', color: COLORS.text }}>{inc.tracking_code}</Text>
                <StatusPill status={inc.status} />
              </View>
              <Text numberOfLines={2} style={{ color: COLORS.textSecondary, marginTop: 6, lineHeight: 20 }}>
                {inc.description}
              </Text>
            </TouchableOpacity>
          ))
        )}
      </View>

      {/* Notifications */}
      <View style={ui.card}>
        <SectionHeader
          title={`Thông báo gần đây`}
          actionLabel="Xem hết"
          onAction={() => router.push('/(tabs)/notifications')}
        />
        {(notifQuery.data?.items || []).length === 0 ? (
          <Text style={{ color: COLORS.muted }}>Chưa có thông báo mới.</Text>
        ) : (
          (notifQuery.data?.items || []).map((n: NotificationItem, idx: number) => (
            <TouchableOpacity
              key={n.id}
              style={{
                paddingVertical: 10,
                borderTopWidth: idx === 0 ? 0 : 1,
                borderTopColor: COLORS.border,
              }}
              onPress={() => router.push('/(tabs)/notifications')}
            >
              <Text style={{ fontWeight: '700', color: COLORS.text }}>{n.title}</Text>
              <Text numberOfLines={2} style={{ color: COLORS.muted, fontSize: 13, marginTop: 2, lineHeight: 19 }}>
                {n.body}
              </Text>
            </TouchableOpacity>
          ))
        )}
      </View>

      {/* Hotline & Quick Service */}
      <View style={ui.card}>
        <Text style={ui.sectionTitle}>Hỗ trợ & Dịch vụ tòa nhà</Text>
        <Text style={{ color: COLORS.muted, fontSize: 13.5, lineHeight: 20, marginBottom: 8 }}>
          Hotline Ban quản lý & An ninh 24/7: 1900-1006 · Kỹ thuật & Vận hành: 1900-1005
        </Text>
        <TouchableOpacity style={ui.btnSecondary} onPress={() => router.push('/(tabs)/services')}>
          <Text style={ui.btnSecondaryText}>Mở Dịch vụ Cư dân & Danh bạ Bộ phận</Text>
        </TouchableOpacity>
      </View>
    </ScrollView>
  );
}
