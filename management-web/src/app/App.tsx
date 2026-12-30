import React from 'react';
import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AppShell } from '@/components/layouts/AppShell';
import { AuthProvider, useAuth } from '@/features/auth/AuthContext';
import { LoginPage } from '@/features/auth/LoginPage';
import { DashboardPage } from '@/features/dashboard/DashboardPage';
import { EmployeeDashboardPage } from '@/features/dashboard/EmployeeDashboardPage';
import { AiReviewCenterPage } from '@/features/incidents/AiReviewCenterPage';
import { IncidentsPage } from '@/features/incidents/IncidentsPage';
import { IncidentDetailPage } from '@/features/incidents/IncidentDetailPage';
import { WorkOrdersPage } from '@/features/work-orders/WorkOrdersPage';
import { BuildingsApartmentsPage } from '@/features/buildings/BuildingsApartmentsPage';
import { ResidentsPage } from '@/features/residents/ResidentsPage';
import { DepartmentsEmployeesPage } from '@/features/departments/DepartmentsEmployeesPage';
import { NotificationsPage } from '@/features/notifications/NotificationsPage';
import { ServicesPage } from '@/features/services/ServicesPage';
import { AnalyticsPage } from '@/features/analytics/AnalyticsPage';
import { AuditLogsPage } from '@/features/audit-logs/AuditLogsPage';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});

const RequireAuth: React.FC<{ roles?: string[]; children: React.ReactNode }> = ({ roles, children }) => {
  const { user, loading } = useAuth();
  if (loading) return <div style={{ padding: 40, textAlign: 'center' }}>Đang khôi phục phiên đăng nhập...</div>;
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) {
    return (
      <div className="page-body">
        <div className="alert alert-error" role="alert">
          <strong>403 Forbidden — Không có quyền truy cập.</strong> Bạn không có quyền mở trang chức năng này.
        </div>
        <Link to={user.role === 'employee' ? '/employee' : '/'} className="btn btn-secondary">
          ← Quay về trang chính
        </Link>
      </div>
    );
  }
  return <>{children}</>;
};

export const AppRoutes: React.FC = () => (
  <Routes>
    <Route path="/login" element={<LoginPage />} />
    <Route
      element={
        <RequireAuth>
          <AppShell />
        </RequireAuth>
      }
    >
      <Route path="/" element={<RequireAuth roles={['manager', 'admin']}><DashboardPage /></RequireAuth>} />
      <Route path="/employee" element={<RequireAuth roles={['employee']}><EmployeeDashboardPage /></RequireAuth>} />
      <Route path="/ai-review" element={<RequireAuth roles={['manager', 'admin']}><AiReviewCenterPage /></RequireAuth>} />
      <Route path="/incidents" element={<RequireAuth roles={['manager', 'admin']}><IncidentsPage /></RequireAuth>} />
      <Route path="/incidents/:id" element={<RequireAuth roles={['manager', 'admin', 'employee']}><IncidentDetailPage /></RequireAuth>} />
      <Route path="/work-orders" element={<RequireAuth roles={['manager', 'admin', 'employee']}><WorkOrdersPage /></RequireAuth>} />
      <Route path="/buildings" element={<RequireAuth roles={['manager', 'admin']}><BuildingsApartmentsPage /></RequireAuth>} />
      <Route path="/residents" element={<RequireAuth roles={['manager', 'admin']}><ResidentsPage /></RequireAuth>} />
      <Route path="/departments" element={<RequireAuth roles={['manager', 'admin']}><DepartmentsEmployeesPage /></RequireAuth>} />
      <Route path="/notifications" element={<RequireAuth roles={['manager', 'admin', 'employee']}><NotificationsPage /></RequireAuth>} />
      <Route path="/services" element={<RequireAuth roles={['manager', 'admin']}><ServicesPage /></RequireAuth>} />
      <Route path="/analytics" element={<RequireAuth roles={['manager', 'admin']}><AnalyticsPage /></RequireAuth>} />
      <Route path="/audit-logs" element={<RequireAuth roles={['manager', 'admin']}><AuditLogsPage /></RequireAuth>} />
    </Route>
    <Route path="*" element={<Navigate to="/login" replace />} />
  </Routes>
);

export const App: React.FC = () => (
  <QueryClientProvider client={queryClient}>
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  </QueryClientProvider>
);

export default App;
