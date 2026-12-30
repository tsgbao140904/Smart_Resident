import React, { useEffect, useState } from 'react';
import { ScrollView, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { AlertBanner } from '../../src/components/ui';
import { useResidentAuth } from '../../src/providers/AuthProvider';
import { extractErrorMessage, mobileApi } from '../../src/services/apiClient';
import { COLORS, RADIUS, ui } from '../../src/theme/tokens';

export default function ProfileTab() {
  const { logout } = useResidentAuth();
  const router = useRouter();
  const qc = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['resident-profile-me'],
    queryFn: async () => (await mobileApi.get('/residents/me')).data,
  });

  const [phone, setPhone] = useState('');
  const [emergencyContact, setEmergencyContact] = useState('');
  const [reqReason, setReqReason] = useState('');
  const [curPwd, setCurPwd] = useState('');
  const [newPwd, setNewPwd] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (data?.profile) {
      setPhone(data.profile.phone || '');
      setEmergencyContact(data.profile.emergency_contact || '');
    }
  }, [data]);

  const selfUpdateMut = useMutation({
    mutationFn: async () => (await mobileApi.patch('/residents/me', { phone, emergency_contact: emergencyContact })).data,
    onSuccess: () => {
      setMsg('Đã cập nhật số điện thoại & liên hệ khẩn cấp.');
      setErr(null);
      void qc.invalidateQueries({ queryKey: ['resident-profile-me'] });
    },
    onError: (e) => setErr(extractErrorMessage(e)),
  });

  const reqUpdateMut = useMutation({
    mutationFn: async () =>
      (await mobileApi.post('/residents/me/update-requests', { requested_changes: { note: reqReason }, reason: reqReason })).data,
    onSuccess: () => {
      setReqReason('');
      setMsg('Đã gửi yêu cầu cập nhật hồ sơ tới Ban quản lý.');
      setErr(null);
      void qc.invalidateQueries({ queryKey: ['resident-profile-me'] });
    },
    onError: (e) => setErr(extractErrorMessage(e)),
  });

  const pwdMut = useMutation({
    mutationFn: async () => (await mobileApi.post('/auth/change-password', { current_password: curPwd, new_password: newPwd })).data,
    onSuccess: () => {
      setCurPwd('');
      setNewPwd('');
      setMsg('Đã đổi mật khẩu thành công.');
      setErr(null);
    },
    onError: (e) => setErr(extractErrorMessage(e)),
  });

  const handleLogout = async () => {
    await logout();
    router.replace('/login');
  };

  if (isLoading) {
    return (
      <View style={ui.content}>
        <Text style={{ color: COLORS.muted }}>Đang tải hồ sơ cư dân...</Text>
      </View>
    );
  }

  return (
    <ScrollView style={ui.screen} contentContainerStyle={ui.content}>
      {msg && <AlertBanner variant="success" message={msg} />}
      {err && <AlertBanner variant="error" message={err} />}

      <View style={ui.card}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12, marginBottom: 10 }}>
          <View
            style={{
              width: 48,
              height: 48,
              borderRadius: RADIUS.full,
              backgroundColor: COLORS.primarySoft,
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Text style={{ color: COLORS.primary, fontWeight: '800', fontSize: 18 }}>
              {(data?.profile?.full_name || 'C').slice(0, 1).toUpperCase()}
            </Text>
          </View>
          <View style={{ flex: 1 }}>
            <Text style={[ui.title, { marginBottom: 2 }]}>{data?.profile?.full_name}</Text>
            <Text style={{ fontSize: 13, color: COLORS.muted }}>
              Mã cư dân: {data?.profile?.resident_code} · Căn hộ {data?.apartment?.code} ({data?.apartment?.building_name})
            </Text>
          </View>
        </View>
        <Text style={{ fontSize: 13.5, color: COLORS.textSecondary, lineHeight: 20 }}>
          Diện tích: {data?.apartment?.area_sqm} m² · Loại cư trú: {data?.profile?.residency_type} · Ngày nhận nhà:{' '}
          {data?.profile?.move_in_date || '—'}
        </Text>

        <Text style={ui.label}>Số điện thoại</Text>
        <TextInput style={ui.input} value={phone} onChangeText={setPhone} />
        <Text style={ui.label}>Liên hệ khẩn cấp</Text>
        <TextInput style={ui.input} value={emergencyContact} onChangeText={setEmergencyContact} />
        <TouchableOpacity style={ui.btnPrimary} onPress={() => selfUpdateMut.mutate()}>
          <Text style={ui.btnPrimaryText}>Lưu thay đổi được phép</Text>
        </TouchableOpacity>
      </View>

      <View style={ui.card}>
        <Text style={ui.sectionTitle}>Thành viên hộ gia đình ({(data?.household_members || []).length})</Text>
        {(data?.household_members || []).map(
          (m: { id: number; full_name: string; relationship_to_head: string; phone?: string }, idx: number) => (
            <View
              key={m.id}
              style={{
                paddingVertical: 8,
                borderTopWidth: idx === 0 ? 0 : 1,
                borderTopColor: COLORS.border,
              }}
            >
              <Text style={{ fontWeight: '700', color: COLORS.text }}>
                {m.full_name} ({m.relationship_to_head})
              </Text>
              <Text style={{ color: COLORS.muted, fontSize: 13 }}>{m.phone || 'Chưa có SĐT'}</Text>
            </View>
          )
        )}

        <Text style={ui.label}>Yêu cầu Ban quản lý cập nhật thông tin hộ gia đình / cư trú</Text>
        <TextInput
          style={ui.input}
          placeholder="Mô tả thay đổi cần BQL xác nhận..."
          placeholderTextColor="#94A3B8"
          value={reqReason}
          onChangeText={setReqReason}
        />
        <TouchableOpacity
          style={[ui.btnSecondary, reqReason.trim().length < 5 && { opacity: 0.6 }]}
          disabled={reqReason.trim().length < 5}
          onPress={() => reqUpdateMut.mutate()}
        >
          <Text style={ui.btnSecondaryText}>Gửi yêu cầu cập nhật cho BQL</Text>
        </TouchableOpacity>
      </View>

      <View style={ui.card}>
        <Text style={ui.sectionTitle}>Bảo mật & Đổi mật khẩu</Text>
        <TextInput
          style={[ui.input, { marginBottom: 8 }]}
          secureTextEntry
          placeholder="Mật khẩu hiện tại"
          placeholderTextColor="#94A3B8"
          value={curPwd}
          onChangeText={setCurPwd}
        />
        <TextInput
          style={ui.input}
          secureTextEntry
          placeholder="Mật khẩu mới (tối thiểu 8 ký tự)"
          placeholderTextColor="#94A3B8"
          value={newPwd}
          onChangeText={setNewPwd}
        />
        <TouchableOpacity
          style={[ui.btnSecondary, (!curPwd || newPwd.length < 8) && { opacity: 0.6 }]}
          disabled={!curPwd || newPwd.length < 8}
          onPress={() => pwdMut.mutate()}
        >
          <Text style={ui.btnSecondaryText}>Đổi mật khẩu</Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={[ui.btnPrimary, { backgroundColor: COLORS.danger, marginTop: 16 }]}
          onPress={handleLogout}
          testID="logout-btn"
        >
          <Text style={ui.btnPrimaryText}>Đăng xuất an toàn</Text>
        </TouchableOpacity>
      </View>
    </ScrollView>
  );
}
