import React from 'react';
import { RefreshControl, ScrollView, Text, TouchableOpacity, View } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { EmptyCard } from '../../src/components/ui';
import { mobileApi } from '../../src/services/apiClient';
import { COLORS, ui } from '../../src/theme/tokens';
import type { NotificationItem } from '../../src/types/models';

export default function NotificationsTab() {
  const qc = useQueryClient();
  const router = useRouter();
  const { data, isLoading, isRefetching, refetch } = useQuery({
    queryKey: ['mobile-notifications'],
    queryFn: async () => (await mobileApi.get('/notifications')).data,
  });

  const readMut = useMutation({
    mutationFn: async (id: number) => (await mobileApi.post(`/notifications/${id}/read`)).data,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['mobile-notifications'] });
      void qc.invalidateQueries({ queryKey: ['mobile-home-notifs'] });
      void qc.invalidateQueries({ queryKey: ['mobile-tab-unread'] });
    },
  });

  const items: NotificationItem[] = data?.items || [];

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.content}
      refreshControl={<RefreshControl refreshing={isRefetching} onRefresh={() => void refetch()} />}
    >
      <Text style={ui.subtitle}>
        Cập nhật từ Ban quản lý và tiến độ xử lý phản ánh của bạn · Chưa đọc: {data?.unread_count || 0}
      </Text>
      {isLoading ? (
        <View style={ui.card}>
          <Text style={{ color: COLORS.muted }}>Đang tải thông báo...</Text>
        </View>
      ) : items.length === 0 ? (
        <EmptyCard title="Chưa có thông báo nào" subtitle="Các thông báo mới từ Ban quản lý sẽ hiển thị tại đây." />
      ) : (
        items.map((n) => (
          <View
            key={n.id}
            style={[
              ui.card,
              !n.is_read && { backgroundColor: COLORS.primarySoft, borderColor: '#BFDBFE' },
            ]}
          >
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
              <Text style={{ fontWeight: '700', color: COLORS.text, fontSize: 15, flex: 1 }}>{n.title}</Text>
              {!n.is_read && (
                <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: COLORS.primary, marginTop: 6 }} />
              )}
            </View>
            <Text style={{ color: COLORS.textSecondary, marginVertical: 6, lineHeight: 20 }}>{n.body}</Text>
            <Text style={{ fontSize: 12, color: COLORS.muted }}>{new Date(n.created_at).toLocaleString('vi-VN')}</Text>
            <View style={{ flexDirection: 'row', gap: 8, marginTop: 10 }}>
              {!n.is_read && (
                <TouchableOpacity
                  style={[ui.btnSecondary, { flex: 1, marginTop: 0 }]}
                  onPress={() => readMut.mutate(n.id)}
                >
                  <Text style={ui.btnSecondaryText}>Đánh dấu đã đọc</Text>
                </TouchableOpacity>
              )}
              {n.related_incident_id && (
                <TouchableOpacity
                  style={[ui.btnPrimary, { flex: 1, marginTop: 0 }]}
                  onPress={() => router.push(`/incident/${n.related_incident_id}`)}
                >
                  <Text style={ui.btnPrimaryText}>Xem phản ánh</Text>
                </TouchableOpacity>
              )}
            </View>
          </View>
        ))
      )}
    </ScrollView>
  );
}
