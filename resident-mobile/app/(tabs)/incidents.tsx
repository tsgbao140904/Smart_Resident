import React, { useState } from 'react';
import { RefreshControl, ScrollView, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { AlertBanner, EmptyCard, StatusPill } from '../../src/components/ui';
import { mobileApi } from '../../src/services/apiClient';
import { COLORS, RADIUS, STATUS_VI, ui } from '../../src/theme/tokens';
import type { IncidentSummary } from '../../src/types/models';

const STATUS_CHIPS = ['', 'pending_manager_review', 'assigned', 'in_progress', 'waiting_for_info', 'resolved', 'closed'];

export default function IncidentsListTab() {
  const router = useRouter();
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');

  const { data, isLoading, error, isRefetching, refetch } = useQuery({
    queryKey: ['mobile-incidents', search, status],
    queryFn: async () => {
      const qs = new URLSearchParams({ page_size: '50' });
      if (search.trim()) qs.set('search', search.trim());
      if (status) qs.set('status', status);
      return (await mobileApi.get(`/incidents?${qs.toString()}`)).data;
    },
  });

  const items: IncidentSummary[] = data?.items || [];

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.content}
      refreshControl={<RefreshControl refreshing={isRefetching} onRefresh={() => void refetch()} />}
    >
      <TouchableOpacity
        style={[ui.btnPrimary, { marginTop: 0, marginBottom: 12 }]}
        onPress={() => router.push('/(tabs)/submit')}
        testID="incidents-new-cta"
      >
        <Text style={ui.btnPrimaryText}>+ Gửi phản ánh sự cố mới</Text>
      </TouchableOpacity>

      <View style={ui.card}>
        <TextInput
          style={ui.input}
          placeholder="Tìm theo mã theo dõi hoặc nội dung..."
          placeholderTextColor="#94A3B8"
          value={search}
          onChangeText={setSearch}
        />
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginTop: 10 }}>
          {STATUS_CHIPS.map((st) => {
            const active = status === st;
            return (
              <TouchableOpacity
                key={st || 'all'}
                onPress={() => setStatus(st)}
                style={{
                  paddingHorizontal: 14,
                  paddingVertical: 8,
                  minHeight: 36,
                  justifyContent: 'center',
                  borderRadius: RADIUS.full,
                  marginRight: 8,
                  backgroundColor: active ? COLORS.primary : COLORS.surfaceSubtle,
                  borderWidth: 1,
                  borderColor: active ? COLORS.primary : COLORS.border,
                }}
              >
                <Text style={{ color: active ? '#FFFFFF' : COLORS.textSecondary, fontSize: 12.5, fontWeight: '600' }}>
                  {st ? STATUS_VI[st] || st : 'Tất cả'}
                </Text>
              </TouchableOpacity>
            );
          })}
        </ScrollView>
      </View>

      {isLoading ? (
        <View style={ui.card}>
          <Text style={{ color: COLORS.muted }}>Đang tải danh sách phản ánh...</Text>
        </View>
      ) : error ? (
        <AlertBanner variant="error" message="Không thể tải phản ánh. Kéo xuống để thử lại." />
      ) : items.length === 0 ? (
        <EmptyCard
          title="Chưa có phản ánh phù hợp"
          subtitle="Nhấn nút Gửi phản ánh sự cố mới ở trên để báo cáo sự cố tại căn hộ hoặc khu vực chung."
        />
      ) : (
        items.map((inc) => (
          <TouchableOpacity key={inc.id} style={ui.card} onPress={() => router.push(`/incident/${inc.id}`)}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 6 }}>
              <Text style={{ fontWeight: '800', color: COLORS.text, fontSize: 15 }}>{inc.tracking_code}</Text>
              <StatusPill status={inc.status} />
            </View>
            <Text style={{ color: COLORS.text, marginVertical: 4, lineHeight: 20 }}>{inc.description}</Text>
            <Text style={{ fontSize: 12.5, color: COLORS.muted, marginTop: 6 }}>
              Bộ phận: {inc.assigned_department_name || 'Ban quản lý đang điều phối'} ·{' '}
              {new Date(inc.created_at).toLocaleString('vi-VN')}
            </Text>
          </TouchableOpacity>
        ))
      )}
    </ScrollView>
  );
}
