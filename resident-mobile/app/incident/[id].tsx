import React, { useState } from 'react';
import { ScrollView, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { useLocalSearchParams } from 'expo-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertBanner, StatusPill } from '../../src/components/ui';
import { extractErrorMessage, mobileApi } from '../../src/services/apiClient';
import { COLORS, RADIUS, ui } from '../../src/theme/tokens';

export default function IncidentDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const qc = useQueryClient();

  const [comment, setComment] = useState('');
  const [supplement, setSupplement] = useState('');
  const [reopenReason, setReopenReason] = useState('');
  const [rating, setRating] = useState(5);
  const [fbComment, setFbComment] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const { data: inc, isLoading } = useQuery({
    queryKey: ['mobile-incident-detail', id],
    queryFn: async () => (await mobileApi.get(`/incidents/${id}`)).data,
  });

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['mobile-incident-detail', id] });
    void qc.invalidateQueries({ queryKey: ['mobile-incidents'] });
  };

  const commentMut = useMutation({
    mutationFn: async () => (await mobileApi.post(`/incidents/${id}/comments`, { content: comment })).data,
    onSuccess: () => {
      setComment('');
      setMsg('Đã gửi trao đổi.');
      setErr(null);
      refresh();
    },
    onError: (e) => setErr(extractErrorMessage(e)),
  });

  const supplementMut = useMutation({
    mutationFn: async () => (await mobileApi.post(`/incidents/${id}/supplement`, { additional_info: supplement })).data,
    onSuccess: () => {
      setSupplement('');
      setMsg('Đã gửi thông tin bổ sung tới Ban quản lý.');
      setErr(null);
      refresh();
    },
    onError: (e) => setErr(extractErrorMessage(e)),
  });

  const reopenMut = useMutation({
    mutationFn: async () => (await mobileApi.post(`/incidents/${id}/reopen`, { reason: reopenReason })).data,
    onSuccess: () => {
      setReopenReason('');
      setMsg('Đã gửi yêu cầu kiểm tra lại.');
      setErr(null);
      refresh();
    },
    onError: (e) => setErr(extractErrorMessage(e)),
  });

  const feedbackMut = useMutation({
    mutationFn: async () => (await mobileApi.post(`/incidents/${id}/feedback`, { rating, comment: fbComment })).data,
    onSuccess: () => {
      setMsg('Cảm ơn bạn đã đánh giá chất lượng xử lý!');
      setErr(null);
      refresh();
    },
    onError: (e) => setErr(extractErrorMessage(e)),
  });

  if (isLoading) {
    return (
      <View style={ui.content}>
        <Text style={{ color: COLORS.muted }}>Đang tải chi tiết phản ánh...</Text>
      </View>
    );
  }
  if (!inc) {
    return (
      <View style={ui.content}>
        <Text style={{ color: COLORS.muted }}>Không tìm thấy phản ánh.</Text>
      </View>
    );
  }

  return (
    <ScrollView style={ui.screen} contentContainerStyle={ui.content}>
      {msg && <AlertBanner variant="success" message={msg} />}
      {err && <AlertBanner variant="error" message={err} />}

      <View style={ui.card}>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
          <Text style={[ui.title, { marginBottom: 0 }]}>{inc.tracking_code}</Text>
          <StatusPill status={inc.status} />
        </View>
        <Text style={{ fontSize: 15, color: COLORS.text, marginTop: 10, lineHeight: 22 }}>{inc.description}</Text>
        <Text style={{ fontSize: 13, color: COLORS.muted, marginTop: 10 }}>
          Bộ phận phụ trách: {inc.assigned_department_name || 'Ban quản lý đang xem xét'} · Minh chứng đính kèm:{' '}
          {(inc.attachments || []).length} tệp
        </Text>
        {inc.sla && (
          <View
            style={{
              marginTop: 10,
              padding: 10,
              borderRadius: RADIUS.sm,
              backgroundColor: inc.sla.is_overdue ? '#FEF2F2' : COLORS.surfaceSubtle,
              borderWidth: 1,
              borderColor: inc.sla.is_overdue ? '#FCA5A5' : COLORS.border,
            }}
          >
            <Text style={{ fontSize: 13, fontWeight: '700', color: inc.sla.is_overdue ? '#B91C1C' : COLORS.primary }}>
              Thời hạn xử lý: {inc.sla.sla_label_vi || 'Đang cập nhật'}
            </Text>
            {inc.sla.due_at && (
              <Text style={{ fontSize: 12, color: COLORS.muted, marginTop: 3 }}>
                Hạn dự kiến: {new Date(inc.sla.due_at).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })}
                {inc.sla.sla_duration_hours ? ` (${inc.sla.sla_duration_hours} giờ)` : ''}
              </Text>
            )}
          </View>
        )}
      </View>

      {(inc.work_orders || []).length > 0 && (
        <View style={ui.card}>
          <Text style={ui.sectionTitle}>Công việc đang xử lý ({inc.work_orders.length})</Text>
          {inc.work_orders.map(
            (
              w: {
                id: number;
                work_order_code: string;
                department_name?: string;
                title: string;
                status: string;
                sla?: { sla_label_vi?: string; due_at?: string; is_overdue?: boolean };
              },
              idx: number
            ) => (
              <View
                key={w.id}
                style={{
                  paddingVertical: 8,
                  borderTopWidth: idx === 0 ? 0 : 1,
                  borderTopColor: COLORS.border,
                }}
              >
                <Text style={{ fontWeight: '700', color: COLORS.text }}>{w.title}</Text>
                <Text style={{ fontSize: 12.5, color: COLORS.muted, marginTop: 2 }}>
                  {w.department_name || 'Bộ phận phụ trách'} · {w.sla?.sla_label_vi || 'Đang theo dõi thời hạn'}
                </Text>
              </View>
            )
          )}
        </View>
      )}

      {inc.status === 'waiting_for_info' && (
        <View style={[ui.card, { borderColor: COLORS.warning }]}>
          <Text style={ui.sectionTitle}>Bổ sung thông tin theo yêu cầu Ban quản lý</Text>
          <TextInput
            style={[ui.input, { minHeight: 80, textAlignVertical: 'top' }]}
            multiline
            placeholder="Nhập thông tin bổ sung..."
            placeholderTextColor="#94A3B8"
            value={supplement}
            onChangeText={setSupplement}
          />
          <TouchableOpacity
            style={[ui.btnPrimary, supplement.trim().length < 3 && { opacity: 0.6 }]}
            disabled={supplement.trim().length < 3}
            onPress={() => supplementMut.mutate()}
          >
            <Text style={ui.btnPrimaryText}>Gửi thông tin bổ sung</Text>
          </TouchableOpacity>
        </View>
      )}

      {inc.status === 'resolved' && !inc.feedback && (
        <View style={[ui.card, { borderColor: COLORS.success }]}>
          <Text style={ui.sectionTitle}>Đánh giá kết quả xử lý</Text>
          <View style={{ flexDirection: 'row', gap: 8, marginBottom: 10 }}>
            {[1, 2, 3, 4, 5].map((s) => (
              <TouchableOpacity
                key={s}
                onPress={() => setRating(s)}
                style={{
                  flex: 1,
                  minHeight: 44,
                  alignItems: 'center',
                  justifyContent: 'center',
                  borderRadius: RADIUS.sm,
                  backgroundColor: rating >= s ? '#F59E0B' : COLORS.surfaceSubtle,
                }}
              >
                <Text style={{ fontWeight: '700', color: rating >= s ? '#FFFFFF' : COLORS.text }}>{s} ★</Text>
              </TouchableOpacity>
            ))}
          </View>
          <TextInput
            style={ui.input}
            placeholder="Nhận xét về chất lượng xử lý..."
            placeholderTextColor="#94A3B8"
            value={fbComment}
            onChangeText={setFbComment}
          />
          <TouchableOpacity style={ui.btnPrimary} onPress={() => feedbackMut.mutate()}>
            <Text style={ui.btnPrimaryText}>Gửi đánh giá & Xác nhận đóng</Text>
          </TouchableOpacity>
        </View>
      )}

      {(inc.status === 'resolved' || inc.status === 'closed') && (
        <View style={ui.card}>
          <Text style={ui.sectionTitle}>Yêu cầu kiểm tra lại</Text>
          <TextInput
            style={ui.input}
            placeholder="Nếu sự cố vẫn tái diễn, nhập lý do kiểm tra lại..."
            placeholderTextColor="#94A3B8"
            value={reopenReason}
            onChangeText={setReopenReason}
          />
          <TouchableOpacity
            style={[ui.btnSecondary, reopenReason.trim().length < 5 && { opacity: 0.6 }]}
            disabled={reopenReason.trim().length < 5}
            onPress={() => reopenMut.mutate()}
          >
            <Text style={ui.btnSecondaryText}>Gửi yêu cầu kiểm tra lại</Text>
          </TouchableOpacity>
        </View>
      )}

      <View style={ui.card}>
        <Text style={ui.sectionTitle}>Tiến trình xử lý</Text>
        {(inc.timeline || []).map(
          (t: { id: number; to_status_label_vi: string; note?: string; created_at: string }, idx: number) => (
            <View
              key={t.id}
              style={{
                paddingVertical: 8,
                borderTopWidth: idx === 0 ? 0 : 1,
                borderTopColor: COLORS.border,
              }}
            >
              <Text style={{ fontWeight: '700', color: COLORS.text }}>{t.to_status_label_vi}</Text>
              {t.note && <Text style={{ color: COLORS.muted, fontSize: 13, marginTop: 2 }}>{t.note}</Text>}
              <Text style={{ color: '#64748B', fontSize: 11.5, marginTop: 2 }}>
                {new Date(t.created_at).toLocaleString('vi-VN')}
              </Text>
            </View>
          )
        )}
      </View>

      <View style={ui.card}>
        <Text style={ui.sectionTitle}>Trao đổi ({(inc.comments || []).length})</Text>
        {(inc.comments || []).map((c: { id: number; author_name: string; content: string }, idx: number) => (
          <View
            key={c.id}
            style={{
              paddingVertical: 8,
              borderTopWidth: idx === 0 ? 0 : 1,
              borderTopColor: COLORS.border,
            }}
          >
            <Text style={{ fontWeight: '700', color: COLORS.text }}>{c.author_name}</Text>
            <Text style={{ color: COLORS.textSecondary, marginTop: 2 }}>{c.content}</Text>
          </View>
        ))}
        <TextInput
          style={[ui.input, { marginTop: 10 }]}
          placeholder="Nhắn tin trao đổi với bộ phận phụ trách..."
          placeholderTextColor="#94A3B8"
          value={comment}
          onChangeText={setComment}
        />
        <TouchableOpacity
          style={[ui.btnPrimary, !comment.trim() && { opacity: 0.6 }]}
          disabled={!comment.trim()}
          onPress={() => commentMut.mutate()}
        >
          <Text style={ui.btnPrimaryText}>Gửi tin nhắn</Text>
        </TouchableOpacity>
      </View>
    </ScrollView>
  );
}
