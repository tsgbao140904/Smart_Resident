import React, { useState } from 'react';
import { ScrollView, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { useRouter } from 'expo-router';
import { AlertBanner, BrandEmblem } from '../src/components/ui';
import { useResidentAuth } from '../src/providers/AuthProvider';
import { extractErrorMessage, mobileApi } from '../src/services/apiClient';
import { COLORS, ui } from '../src/theme/tokens';

export default function LoginScreen() {
  const { login } = useResidentAuth();
  const router = useRouter();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [recoverMode, setRecoverMode] = useState(false);

  const handleLogin = async () => {
    setError(null);
    setInfo(null);
    if (!username.trim() || !password) {
      setError('Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu.');
      return;
    }
    setSubmitting(true);
    try {
      await login(username.trim(), password);
      router.replace('/(tabs)');
    } catch (err) {
      setError(extractErrorMessage(err, 'Đăng nhập thất bại.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleRecover = async () => {
    setError(null);
    setInfo(null);
    if (!username.trim()) {
      setError('Vui lòng nhập tên đăng nhập hoặc email để gửi yêu cầu khôi phục.');
      return;
    }
    setSubmitting(true);
    try {
      const r = await mobileApi.post('/auth/recover', { username_or_email: username.trim() });
      setInfo(r.data.message);
      setRecoverMode(false);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={{
        padding: 20,
        paddingTop: 56,
        paddingBottom: 36,
        width: '100%',
        maxWidth: 460,
        alignSelf: 'center',
      }}
    >
      <View style={{ alignItems: 'center', marginBottom: 20 }}>
        <BrandEmblem size={56} />
        <Text style={[ui.title, { color: COLORS.primary, marginTop: 12, fontSize: 22 }]}>Smart Residence</Text>
        <Text style={{ fontSize: 13.5, color: COLORS.muted, textAlign: 'center', lineHeight: 20 }}>
          Cổng tiện ích & phản ánh cư dân chung cư
        </Text>
      </View>

      <View style={ui.card}>
        <Text style={ui.sectionTitle}>{recoverMode ? 'Khôi phục tài khoản' : 'Đăng nhập cư dân'}</Text>
        <Text style={ui.subtitle}>
          {recoverMode
            ? 'Nhập tên đăng nhập hoặc email đã đăng ký để gửi yêu cầu hỗ trợ đến Ban quản lý.'
            : 'Đăng nhập để gửi phản ánh sự cố, theo dõi tiến độ xử lý và sử dụng dịch vụ tại tòa nhà.'}
        </Text>

        {error && <AlertBanner variant="error" message={error} />}
        {info && <AlertBanner variant="success" message={info} />}

        <Text style={ui.label}>Tên đăng nhập hoặc Email</Text>
        <TextInput
          style={ui.input}
          placeholder="Nhập tên đăng nhập hoặc email"
          placeholderTextColor="#94A3B8"
          autoCapitalize="none"
          autoCorrect={false}
          value={username}
          onChangeText={setUsername}
          testID="login-username"
        />

        {!recoverMode && (
          <>
            <Text style={ui.label}>Mật khẩu</Text>
            <View style={{ position: 'relative', justifyContent: 'center' }}>
              <TextInput
                style={[ui.input, { paddingRight: 64 }]}
                placeholder="Nhập mật khẩu"
                placeholderTextColor="#94A3B8"
                secureTextEntry={!showPassword}
                value={password}
                onChangeText={setPassword}
                testID="login-password"
              />
              <TouchableOpacity
                onPress={() => setShowPassword((prev) => !prev)}
                accessibilityLabel={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                testID="login-toggle-password"
                style={{ position: 'absolute', right: 12, paddingVertical: 8, paddingHorizontal: 6 }}
              >
                <Text style={{ color: COLORS.primary, fontSize: 13, fontWeight: '700' }}>
                  {showPassword ? 'Ẩn' : 'Hiện'}
                </Text>
              </TouchableOpacity>
            </View>
          </>
        )}

        <TouchableOpacity
          style={[ui.btnPrimary, submitting && { opacity: 0.65 }]}
          disabled={submitting}
          onPress={recoverMode ? handleRecover : handleLogin}
          testID="login-submit"
        >
          <Text style={ui.btnPrimaryText}>
            {submitting ? 'Đang xử lý...' : recoverMode ? 'Gửi yêu cầu khôi phục' : 'Đăng nhập'}
          </Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={ui.btnSecondary}
          onPress={() => {
            setRecoverMode((prev) => !prev);
            setError(null);
            setInfo(null);
          }}
        >
          <Text style={ui.btnSecondaryText}>
            {recoverMode ? 'Quay lại đăng nhập' : 'Quên mật khẩu / Khôi phục tài khoản'}
          </Text>
        </TouchableOpacity>

        <Text style={{ marginTop: 16, fontSize: 12.5, color: COLORS.muted, textAlign: 'center', lineHeight: 18 }}>
          Liên hệ Ban quản lý tòa nhà nếu bạn cần cấp mới hoặc hỗ trợ tài khoản cư dân.
        </Text>
      </View>
    </ScrollView>
  );
}
