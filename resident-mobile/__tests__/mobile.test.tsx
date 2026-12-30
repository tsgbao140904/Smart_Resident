import React from 'react';
import { fireEvent, render, waitFor } from '@testing-library/react-native';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { API_BASE_URL, mobileApi } from '../src/services/apiClient';
import { AuthProvider } from '../src/providers/AuthProvider';
import LoginScreen from '../app/login';
import SubmitIncidentTab from '../app/(tabs)/submit';
import NotificationsTab from '../app/(tabs)/notifications';

jest.mock('../src/services/apiClient', () => ({
  API_BASE_URL: 'http://127.0.0.1:8000/api',
  mobileApi: {
    get: jest.fn(),
    post: jest.fn(),
    patch: jest.fn(),
  },
  extractErrorMessage: (e: Error) => e?.message || 'Lỗi mạng',
}));

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>{ui}</AuthProvider>
    </QueryClientProvider>
  );
}

describe('Smart Residence Resident Mobile App (React Native + Expo)', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('uses standardized /api base URL without /v1', () => {
    expect(API_BASE_URL).toMatch(/\/api$/);
    expect(API_BASE_URL).not.toContain('/v1');
  });

  it('validates login fields, toggles password visibility and authenticates resident securely', async () => {
    (mobileApi.post as jest.Mock).mockResolvedValueOnce({
      data: {
        access_token: 'acc-1',
        refresh_token: 'ref-1',
        user: { id: 4, username: 'resident_a1', full_name: 'Nguyễn Minh Anh', role: 'resident' },
      },
    });

    const { getByTestId, findByText, queryByText } = wrap(<LoginScreen />);
    expect(queryByText(/dataset-6000|PhoBERT|tau_route|Resident@123/i)).toBeNull();

    fireEvent.press(getByTestId('login-submit'));
    expect(await findByText(/Vui lòng nhập đầy đủ/i)).toBeTruthy();

    fireEvent.press(getByTestId('login-toggle-password'));
    expect(await findByText('Ẩn')).toBeTruthy();

    fireEvent.changeText(getByTestId('login-username'), 'resident_a1');
    fireEvent.changeText(getByTestId('login-password'), 'Resident@123');
    fireEvent.press(getByTestId('login-submit'));

    await waitFor(() =>
      expect(mobileApi.post).toHaveBeenCalledWith('/auth/login', {
        username: 'resident_a1',
        password: 'Resident@123',
      })
    );
  });

  it('submits natural Vietnamese incident with Idempotency-Key and receives tracking code (no forced category picker)', async () => {
    (mobileApi.post as jest.Mock).mockResolvedValueOnce({
      data: {
        id: 12,
        tracking_code: 'PA-2026-00012',
        status: 'assigned',
        assigned_department_name: 'Bộ phận Kỹ thuật Điện',
      },
    });

    const { getByTestId, findByText } = wrap(<SubmitIncidentTab />);
    fireEvent.changeText(getByTestId('incident-description-input'), 'abc');
    fireEvent.press(getByTestId('incident-submit-btn'));
    expect(await findByText(/tối thiểu 5 ký tự/i)).toBeTruthy();

    fireEvent.changeText(
      getByTestId('incident-description-input'),
      'Đèn hành lang tầng 5 bị chập tắt hoàn toàn từ tối qua.'
    );
    fireEvent.press(getByTestId('incident-submit-btn'));

    expect(await findByText(/PA-2026-00012/)).toBeTruthy();
    const callHeaders = (mobileApi.post as jest.Mock).mock.calls[0][2]?.headers;
    expect(callHeaders['Idempotency-Key']).toMatch(/^mob-/);
  });

  it('handles network loss gracefully without crashing and renders in-app notifications', async () => {
    (mobileApi.post as jest.Mock).mockRejectedValueOnce(new Error('Network Error'));
    const { getByTestId, findByText } = wrap(<SubmitIncidentTab />);
    fireEvent.changeText(getByTestId('incident-description-input'), 'Ống nước bồn rửa bị rò rỉ nước ra sàn.');
    fireEvent.press(getByTestId('incident-submit-btn'));
    expect(await findByText(/Network Error/i)).toBeTruthy();

    (mobileApi.get as jest.Mock).mockResolvedValueOnce({
      data: {
        unread_count: 1,
        items: [
          {
            id: 1,
            title: 'Cập nhật phản ánh PA-2026-00012',
            body: 'Đã chuyển đến Bộ phận Kỹ thuật Điện.',
            is_read: false,
            created_at: new Date().toISOString(),
          },
        ],
      },
    });
    const notifView = wrap(<NotificationsTab />);
    expect(await notifView.findByText(/Cập nhật phản ánh PA-2026-00012/)).toBeTruthy();
  });
});
