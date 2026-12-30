import React, { useRef, useState } from 'react';
import { Image, Platform, ScrollView, Text, TextInput, TouchableOpacity, View } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { AlertBanner, StatusPill } from '../../src/components/ui';
import { useResidentAuth } from '../../src/providers/AuthProvider';
import { extractErrorMessage, mobileApi } from '../../src/services/apiClient';
import { COLORS, RADIUS, ui } from '../../src/theme/tokens';

function makeIdempotencyKey(): string {
  return `mob-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

/**
 * Natural Vietnamese Incident Submission Screen:
 * Intentionally does NOT force residents to select incident_type or department manually;
 * backend classification and selective routing handle intake automatically.
 */
export default function SubmitIncidentTab() {
  const { user } = useResidentAuth();
  const qc = useQueryClient();
  const router = useRouter();

  const [description, setDescription] = useState('');
  const [floorLabel, setFloorLabel] = useState(user?.resident?.floor_label || '');
  const [locationDetail, setLocationDetail] = useState('');
  const [imageAsset, setImageAsset] = useState<{ uri: string; mimeType?: string; fileName?: string } | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<{
    id: number;
    tracking_code: string;
    status: string;
    assigned_department_name?: string;
  } | null>(null);

  const draftKeyRef = useRef<string>(makeIdempotencyKey());

  const pickFromGallery = async () => {
    const res = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ImagePicker.MediaTypeOptions.Images,
      quality: 0.75,
    });
    if (!res.canceled && res.assets?.[0]) {
      setImageAsset({
        uri: res.assets[0].uri,
        mimeType: res.assets[0].mimeType || 'image/jpeg',
        fileName: res.assets[0].fileName || 'evidence.jpg',
      });
    }
  };

  const takePhoto = async () => {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (perm.status !== 'granted') {
      setError('Cần cấp quyền máy ảnh để chụp ảnh hiện trường.');
      return;
    }
    const res = await ImagePicker.launchCameraAsync({ quality: 0.75 });
    if (!res.canceled && res.assets?.[0]) {
      setImageAsset({
        uri: res.assets[0].uri,
        mimeType: res.assets[0].mimeType || 'image/jpeg',
        fileName: res.assets[0].fileName || 'camera.jpg',
      });
    }
  };

  const handleSubmit = async () => {
    setError(null);
    setReceipt(null);
    const trimmed = description.trim();
    if (trimmed.length < 5) {
      setError('Vui lòng mô tả sự cố tối thiểu 5 ký tự bằng tiếng Việt tự nhiên.');
      return;
    }
    if (submitting) return;
    setSubmitting(true);
    try {
      const resp = await mobileApi.post(
        '/incidents',
        {
          description: trimmed,
          floor_label: floorLabel.trim() || undefined,
          location_detail: locationDetail.trim() || undefined,
        },
        { headers: { 'Idempotency-Key': draftKeyRef.current } }
      );
      const created = resp.data;

      if (imageAsset) {
        const fd = new FormData();
        const fileName = imageAsset.fileName || 'evidence.jpg';
        if (Platform.OS === 'web') {
          const blob = await (await fetch(imageAsset.uri)).blob();
          const webFile = new File([blob], fileName, { type: blob.type || imageAsset.mimeType || 'image/jpeg' });
          fd.append('file', webFile);
          fd.append('attachment_kind', 'resident_evidence');
          await mobileApi.post(`/incidents/${created.id}/attachments`, fd);
        } else {
          fd.append('file', {
            uri: imageAsset.uri,
            type: imageAsset.mimeType || 'image/jpeg',
            name: fileName,
          } as unknown as Blob);
          fd.append('attachment_kind', 'resident_evidence');
          await mobileApi.post(`/incidents/${created.id}/attachments`, fd, {
            headers: { 'Content-Type': 'multipart/form-data' },
          });
        }
      }

      setReceipt(created);
      setDescription('');
      setLocationDetail('');
      setImageAsset(null);
      draftKeyRef.current = makeIdempotencyKey();
      void qc.invalidateQueries({ queryKey: ['mobile-home-incidents'] });
      void qc.invalidateQueries({ queryKey: ['mobile-incidents'] });
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ScrollView style={ui.screen} contentContainerStyle={ui.content}>
      <View style={ui.card}>
        <Text style={ui.title}>Gửi phản ánh cư dân</Text>
        <Text style={ui.subtitle}>
          Mô tả sự cố bằng tiếng Việt tự nhiên — hệ thống sẽ tự động tiếp nhận và điều phối đến bộ phận phụ trách phù hợp.
        </Text>

        {error && <AlertBanner variant="error" message={error} />}
        {receipt && (
          <View style={ui.successBox}>
            <Text style={[ui.successText, { fontWeight: '700', marginBottom: 4 }]}>
              Phản ánh của bạn đã được tiếp nhận.
            </Text>
            <Text style={ui.successText}>Mã theo dõi: {receipt.tracking_code}</Text>
            <View style={{ marginVertical: 6 }}>
              <StatusPill status={receipt.status} />
            </View>
            {receipt.assigned_department_name && (
              <Text style={ui.successText}>Bộ phận phụ trách: {receipt.assigned_department_name}</Text>
            )}
            <TouchableOpacity style={ui.btnSecondary} onPress={() => router.push(`/incident/${receipt.id}`)}>
              <Text style={ui.btnSecondaryText}>Xem chi tiết & theo dõi tiến độ</Text>
            </TouchableOpacity>
          </View>
        )}

        <View
          style={{
            backgroundColor: COLORS.surfaceSubtle,
            padding: 12,
            borderRadius: RADIUS.md,
            marginBottom: 6,
          }}
        >
          <Text style={{ fontSize: 12, color: COLORS.muted, fontWeight: '600' }}>Tòa nhà & Căn hộ</Text>
          <Text style={{ fontSize: 14.5, fontWeight: '700', color: COLORS.text, marginTop: 2 }}>
            {user?.resident?.building_name || 'Chung cư'} · Căn hộ {user?.resident?.apartment_code || '—'}
          </Text>
        </View>

        <Text style={ui.label}>Tầng / Khu vực</Text>
        <TextInput
          style={ui.input}
          placeholder="VD: Tầng 5, Sảnh chính, Tầng hầm B1"
          placeholderTextColor="#94A3B8"
          value={floorLabel}
          onChangeText={setFloorLabel}
        />

        <Text style={ui.label}>Vị trí chi tiết (không bắt buộc)</Text>
        <TextInput
          style={ui.input}
          placeholder="VD: Hành lang trước cửa căn A-0501"
          placeholderTextColor="#94A3B8"
          value={locationDetail}
          onChangeText={setLocationDetail}
        />

        <Text style={ui.label}>Nội dung phản ánh *</Text>
        <TextInput
          style={[ui.input, { minHeight: 118, textAlignVertical: 'top' }]}
          multiline
          placeholder="Mô tả rõ tình trạng sự cố đang gặp phải..."
          placeholderTextColor="#94A3B8"
          value={description}
          onChangeText={setDescription}
          testID="incident-description-input"
        />

        <Text style={ui.label}>Hình ảnh hiện trường (tối đa 5 MB)</Text>
        <View style={{ flexDirection: 'row', gap: 10 }}>
          <TouchableOpacity style={[ui.btnSecondary, { flex: 1 }]} onPress={pickFromGallery}>
            <Text style={ui.btnSecondaryText}>Chọn ảnh</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[ui.btnSecondary, { flex: 1 }]} onPress={takePhoto}>
            <Text style={ui.btnSecondaryText}>Chụp ảnh</Text>
          </TouchableOpacity>
        </View>
        {imageAsset && (
          <View style={{ marginTop: 12 }}>
            <Image
              source={{ uri: imageAsset.uri }}
              style={{ width: '100%', height: 180, borderRadius: RADIUS.md }}
              resizeMode="cover"
            />
            <TouchableOpacity onPress={() => setImageAsset(null)} style={{ marginTop: 6, paddingVertical: 6 }}>
              <Text style={{ color: COLORS.danger, fontSize: 13.5, fontWeight: '600' }}>Xóa ảnh đã chọn</Text>
            </TouchableOpacity>
          </View>
        )}

        <TouchableOpacity
          style={[ui.btnPrimary, submitting && { opacity: 0.65 }]}
          disabled={submitting}
          onPress={handleSubmit}
          testID="incident-submit-btn"
        >
          <Text style={ui.btnPrimaryText}>{submitting ? 'Đang gửi phản ánh...' : 'Gửi phản ánh'}</Text>
        </TouchableOpacity>
      </View>
    </ScrollView>
  );
}
