import React from 'react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AppRoutes } from '@/app/App';
import { SlaCountdown } from '@/components/ui/SlaCountdown';
import { AuthProvider } from '@/features/auth/AuthContext';
import { API_BASE_URL, api } from '@/services/apiClient';

vi.mock('@/services/apiClient', async () => {
  const actual = await vi.importActual<typeof import('@/services/apiClient')>('@/services/apiClient');
  return {
    ...actual,
    api: {
      get: vi.fn(),
      post: vi.fn(),
      patch: vi.fn(),
      interceptors: { request: { use: vi.fn() }, response: { use: vi.fn() } },
    },
  };
});

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

describe('Smart Residence Management & Employee Web App', () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.clearAllMocks();
  });

  it('uses standardized /api base URL with zero /v1 prefix', () => {
    expect(API_BASE_URL.endsWith('/api')).toBe(true);
    expect(API_BASE_URL).not.toContain('/v1');
  });

  it('validates login form, toggles password visibility and logs in Building Manager to Dashboard', async () => {
    const user = userEvent.setup();
    vi.mocked(api.post).mockResolvedValueOnce({
      data: {
        access_token: 'tok-mgr',
        refresh_token: 'ref-mgr',
        user: { id: 1, username: 'manager_a', email: 'm@a.vn', full_name: 'Nguyễn Văn An', role: 'manager', role_name: 'Ban quản lý' },
      },
    });
    vi.mocked(api.get).mockImplementation(async (url: string) => {
      if (url.startsWith('/notifications')) return { data: { items: [], unread_count: 2 } };
      return {
        data: {
          kpi: {
            total_residents: 3, total_apartments: 5, apartments_by_status: { occupied: 3, vacant: 1 },
            new_incidents: 1, pending_manager_review: 2, in_progress_incidents: 1, total_incidents: 4,
            resolved_or_closed_incidents: 1, emergency_incidents: 1, overdue_incidents: 0,
            completed_work_orders: 1, total_work_orders: 3, resolution_rate: 0.25, avg_resolution_hours: 1.5,
          },
          ai_operations: { auto_routing_rate: 0.5, auto_routed_count: 2, manual_review_count: 2, manual_review_rate: 0.5, manager_override_count: 1 },
          breakdowns: { by_incident_type: { electricity: 2 }, by_priority: { high: 2 }, by_status: { pending_manager_review: 2 }, by_department: [] },
          recent_activities: [],
        },
      };
    });

    renderAt('/login');
    await user.click(screen.getByRole('button', { name: /^Đăng nhập$/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(/Vui lòng nhập đầy đủ/i);

    await user.type(screen.getByLabelText(/Tên đăng nhập/i), 'manager_a');
    await user.type(screen.getByLabelText(/^Mật khẩu$/i), 'Manager@123');
    await user.click(screen.getByRole('button', { name: /Hiện mật khẩu/i }));
    expect(screen.getByLabelText(/^Mật khẩu$/i)).toHaveAttribute('type', 'text');

    await user.click(screen.getByRole('button', { name: /^Đăng nhập$/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /^Tổng quan$/i })).toBeInTheDocument();
    });
  });

  it('blocks Department Employee from accessing Manager-only Residents page (403 guard)', async () => {
    sessionStorage.setItem('rms_access_token', 'tok-emp');
    vi.mocked(api.get).mockImplementation(async (url: string) => {
      if (url === '/auth/me') {
        return {
          data: {
            id: 5, username: 'emp_elec', email: 'e@a.vn', full_name: 'Trần Minh Đức', role: 'employee',
            employee: { id: 1, employee_code: 'NV-01', department_id: 1, department_name: 'Bộ phận Kỹ thuật Điện', job_title: 'KTV' },
          },
        };
      }
      return { data: { items: [], unread_count: 0 } };
    });

    renderAt('/residents');
    await waitFor(() => {
      expect(screen.getByText(/403 Forbidden/i)).toBeInTheDocument();
    });
  });

  it('renders AI Review Center cleanly with zero research terminology leaking to UI', async () => {
    const user = userEvent.setup();
    sessionStorage.setItem('rms_access_token', 'tok-mgr');
    vi.mocked(api.get).mockImplementation(async (url: string) => {
      if (url === '/auth/me') {
        return { data: { id: 1, username: 'manager_a', email: 'm@a.vn', full_name: 'Quản Lý', role: 'manager' } };
      }
      if (url.startsWith('/notifications')) {
        return { data: { items: [], unread_count: 0 } };
      }
      if (url.includes('review_queue=true')) {
        return {
          data: {
            items: [{
              id: 10, tracking_code: 'PA-2026-00010-ABCD', description: 'Đèn hỏng và ống nước rò rỉ',
              is_emergency: false, apartment_code: 'A-0501', routing_mode: 'manual_bql', effective_priority: 'high',
              latest_prediction: { ai_reason: 'multiple_incidents_detected', joint_confidence: 0.91, pred_multiplicity: 'multiple' },
            }],
          },
        };
      }
      if (url === '/departments') {
        return { data: { items: [{ id: 1, name: 'Bộ phận Kỹ thuật Điện' }, { id: 2, name: 'Bộ phận Cấp thoát nước' }] } };
      }
      if (url === '/incidents/10') {
        return {
          data: {
            id: 10, tracking_code: 'PA-2026-00010-ABCD', description: 'Đèn hỏng và ống nước rò rỉ',
            building_name: 'Tòa A', apartment_code: 'A-0501',
            predictions: [{
              ai_reason: 'multiple_incidents_detected', joint_confidence: 0.91, pred_multiplicity: 'multiple',
              pred_priority: 'high', expedited_emergency: false,
              calibrated_probabilities: { incident_types: { electricity: 0.98, water: 0.96 }, departments: { electrical: 0.97, plumbing: 0.95 } },
            }],
          },
        };
      }
      return { data: {} };
    });

    renderAt('/ai-review');
    await waitFor(() => expect(screen.getByText(/PA-2026-00010-ABCD/i)).toBeInTheDocument());
    await user.click(screen.getByText(/PA-2026-00010-ABCD/i));
    await waitFor(() => expect(screen.getByText(/Loại sự cố đề xuất/i)).toBeInTheDocument());
    expect(document.body.textContent).not.toMatch(/phobert|svm|tau_route|selective-routing|dataset-6000|AI Review Center|đa nhãn|Work Orders|Nền tảng Điều hành|Trung tâm Xem xét|Human-in-the-loop|Stage B|HRU|RSU|Macro-F1|Calibration|Logits/i);
  });

  it('renders SlaCountdown states accurately (active, overdue, completed, emergency)', () => {
    const nowIso = new Date().toISOString();
    const { rerender } = render(
      <SlaCountdown
        priority="emergency"
        status="in_progress"
        sla={{
          server_time: nowIso,
          sla_duration_hours: 2,
          sla_started_at: nowIso,
          due_at: new Date(Date.now() + 90 * 60 * 1000).toISOString(),
          sla_status: 'on_track',
          sla_label_vi: 'Còn 01 giờ 30 phút',
          is_emergency_urgent: true,
        }}
      />
    );
    expect(screen.getByText(/Sự cố khẩn cấp/i)).toBeInTheDocument();
    expect(screen.getByText(/Còn 01 giờ/i)).toBeInTheDocument();

    rerender(
      <SlaCountdown
        priority="high"
        status="completed"
        sla={{
          server_time: nowIso,
          sla_duration_hours: 8,
          sla_status: 'completed_on_time',
          sla_label_vi: 'Hoàn thành đúng hạn',
        }}
      />
    );
    expect(screen.getByText(/Hoàn thành đúng hạn/i)).toBeInTheDocument();

    rerender(
      <SlaCountdown
        priority="high"
        status="completed"
        sla={{
          server_time: nowIso,
          sla_duration_hours: 8,
          sla_status: 'completed_late',
          sla_label_vi: 'Hoàn thành trễ 01 giờ 20 phút',
        }}
      />
    );
    expect(screen.getByText(/Hoàn thành trễ 01 giờ 20 phút/i)).toBeInTheDocument();
  });
});
