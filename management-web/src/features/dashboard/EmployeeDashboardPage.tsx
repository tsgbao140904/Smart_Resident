import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Activity, AlertTriangle, CheckCircle2, ClipboardCheck } from 'lucide-react';
import { ErrorBanner, KpiCard, LoadingSkeleton, PageHeader } from '@/components/ui';
import { api } from '@/services/apiClient';

export const EmployeeDashboardPage: React.FC = () => {
  const { data: stats, isLoading, error } = useQuery({
    queryKey: ['employee-stats'],
    queryFn: async () => (await api.get('/work-orders/my-stats')).data,
  });

  if (isLoading) return <LoadingSkeleton rows={4} />;
  if (error) return <ErrorBanner message="Không thể tải thống kê công việc cá nhân." />;

  return (
    <div>
      <PageHeader
        title="Bảng điều khiển Nhân viên Bộ phận"
        subtitle={`${stats?.department_name || 'Bộ phận kỹ thuật'} · Mã nhân viên: ${stats?.employee_code || '—'}`}
        actions={
          <Link to="/work-orders" className="btn btn-primary">
            Mở danh sách công việc
          </Link>
        }
      />
      <div className="grid-4">
        <KpiCard
          label="Công việc bộ phận (Chưa nhận)"
          value={`${stats?.department_total || 0} (${stats?.department_unassigned || 0})`}
          icon={<ClipboardCheck size={17} />}
        />
        <KpiCard
          label="Đang thực hiện (Cá nhân)"
          value={stats?.in_progress || 0}
          icon={<Activity size={17} />}
        />
        <KpiCard
          label="Đã hoàn thành"
          value={stats?.completed || 0}
          accentColor="var(--sr-success)"
          icon={<CheckCircle2 size={17} />}
        />
        <KpiCard
          label="Khẩn cấp đang mở"
          value={stats?.emergency_open || 0}
          accentColor="var(--sr-danger)"
          icon={<AlertTriangle size={17} />}
        />
      </div>
    </div>
  );
};
