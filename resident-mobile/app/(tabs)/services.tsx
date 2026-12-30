import React, { useState } from 'react';
import { ScrollView, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertBanner, EmptyCard, StatusPill } from '../../src/components/ui';
import { extractErrorMessage, mobileApi } from '../../src/services/apiClient';
import { COLORS, RADIUS, ui } from '../../src/theme/tokens';

export default function ServicesTab() {
  const qc = useQueryClient();
  const [category, setCategory] = useState('parking_card');
  const [title, setTitle] = useState('');
  const [desc, setDesc] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const catalogQ = useQuery({ queryKey: ['svc-catalog'], queryFn: async () => (await mobileApi.get('/services/catalog')).data });
  const mySvcQ = useQuery({ queryKey: ['my-services'], queryFn: async () => (await mobileApi.get('/services')).data });
  const deptQ = useQuery({ queryKey: ['dept-directory'], queryFn: async () => (await mobileApi.get('/departments')).data });

  const createMut = useMutation({
    mutationFn: async () => (await mobileApi.post('/services', { service_category: category, title, description: desc })).data,
    onSuccess: (d) => {
      setTitle('');
      setDesc('');
      setErr(null);
      setMsg(`Đã gửi yêu cầu dịch vụ ${d.request_code} tới Bộ phận Chăm sóc Cư dân.`);
      void qc.invalidateQueries({ queryKey: ['my-services'] });
    },
    onError: (e) => setErr(extractErrorMessage(e)),
  });

  const myServices = mySvcQ.data?.items || [];

  return (
    <ScrollView style={ui.screen} contentContainerStyle={ui.content}>
      <View style={ui.card}>
        <Text style={ui.title}>Dịch vụ Cư dân</Text>
        <Text style={ui.subtitle}>Gửi yêu cầu dịch vụ hành chính và tiện ích tòa nhà trực tiếp đến Ban quản lý.</Text>
        {msg && <AlertBanner variant="success" message={msg} />}
        {err && <AlertBanner variant="error" message={err} />}

        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: 8 }}>
          {(catalogQ.data?.items || []).map((c: { code: string; name: string }) => {
            const active = category === c.code;
            return (
              <TouchableOpacity
                key={c.code}
                onPress={() => setCategory(c.code)}
                style={{
                  paddingHorizontal: 14,
                  paddingVertical: 10,
                  borderRadius: RADIUS.md,
                  marginRight: 8,
                  backgroundColor: active ? COLORS.primary : COLORS.surfaceSubtle,
                  borderWidth: 1,
                  borderColor: active ? COLORS.primary : COLORS.border,
                }}
              >
                <Text style={{ color: active ? '#FFFFFF' : COLORS.textSecondary, fontSize: 13, fontWeight: '600' }}>
                  {c.name}
                </Text>
              </TouchableOpacity>
            );
          })}
        </ScrollView>

        <Text style={ui.label}>Tiêu đề yêu cầu</Text>
        <TextInput
          style={ui.input}
          placeholder="VD: Cấp thêm thẻ gửi xe máy"
          placeholderTextColor="#94A3B8"
          value={title}
          onChangeText={setTitle}
        />
        <Text style={ui.label}>Mô tả chi tiết</Text>
        <TextInput
          style={[ui.input, { minHeight: 84, textAlignVertical: 'top' }]}
          multiline
          placeholder="Nhập thông tin cần hỗ trợ..."
          placeholderTextColor="#94A3B8"
          value={desc}
          onChangeText={setDesc}
        />
        <TouchableOpacity
          style={[ui.btnPrimary, (title.trim().length < 3 || desc.trim().length < 5 || createMut.isPending) && { opacity: 0.6 }]}
          disabled={title.trim().length < 3 || desc.trim().length < 5 || createMut.isPending}
          onPress={() => createMut.mutate()}
        >
          <Text style={ui.btnPrimaryText}>{createMut.isPending ? 'Đang gửi...' : 'Gửi yêu cầu dịch vụ'}</Text>
        </TouchableOpacity>
      </View>

      <View style={ui.card}>
        <Text style={ui.sectionTitle}>Yêu cầu dịch vụ của tôi ({myServices.length})</Text>
        {myServices.length === 0 ? (
          <EmptyCard
            title="Chưa có yêu cầu dịch vụ"
            subtitle="Các yêu cầu cấp thẻ xe, đăng ký thi công hoặc tiện ích sẽ hiển thị tại đây."
            style={{ borderWidth: 0, paddingVertical: 12, marginBottom: 0 }}
          />
        ) : (
          myServices.map((s: { id: number; request_code: string; title: string; status: string }, idx: number) => (
            <View
              key={s.id}
              style={{
                paddingVertical: 10,
                borderTopWidth: idx === 0 ? 0 : 1,
                borderTopColor: COLORS.border,
                flexDirection: 'row',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 8,
              }}
            >
              <View style={{ flex: 1 }}>
                <Text style={{ fontWeight: '700', color: COLORS.text }}>{s.request_code}</Text>
                <Text style={{ color: COLORS.textSecondary, fontSize: 13.5, marginTop: 2 }}>{s.title}</Text>
              </View>
              <StatusPill status={s.status} />
            </View>
          ))
        )}
      </View>

      <View style={ui.card}>
        <Text style={ui.sectionTitle}>Danh bạ Bộ phận Hỗ trợ</Text>
        {(deptQ.data?.items || []).map((d: { id: number; name: string; hotline?: string; description?: string }, idx: number) => (
          <View
            key={d.id}
            style={{
              paddingVertical: 10,
              borderTopWidth: idx === 0 ? 0 : 1,
              borderTopColor: COLORS.border,
            }}
          >
            <Text style={{ fontWeight: '700', color: COLORS.text }}>{d.name}</Text>
            <Text style={{ color: COLORS.primary, fontWeight: '600', marginTop: 2 }}>
              Hotline: {d.hotline || 'Đang cập nhật'}
            </Text>
            {d.description && <Text style={{ color: COLORS.muted, fontSize: 12.5, marginTop: 2 }}>{d.description}</Text>}
          </View>
        ))}
      </View>
    </ScrollView>
  );
}
