import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { AlertTriangle, Building2, CheckCircle2, ClipboardCheck, FileWarning, Sparkles } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { EmptyState, ErrorBanner, KpiCard, LoadingSkeleton, PageHeader } from '@/components/ui';
import { api } from '@/services/apiClient';
import { INCIDENT_TYPE_VI, PRIORITY_VI, STATUS_VI, statusBadgeClass } from '@/utils/labels';

const COLORS = ['#1d4ed8', '#15803d', '#b45309', '#b91c1c', '#6d28d9', '#0891b2'];

export const DashboardPage: React.FC = () => {
  const { data, isLoading, error } = useQuery({
    queryKey: ['analytics-dashboard'],
    queryFn: async () => (await api.get('/analytics/dashboard')).data,
  });

  if (isLoading) return <LoadingSkeleton rows={6} />;
  if (error || !data) return <ErrorBanner message="Không thể tải số liệu vận hành. Vui lòng thử lại sau." />;

  const { kpi, ai_operations, breakdowns, recent_activities } = data;
  const occupiedCount = kpi.apartments_by_status?.occupied || 0;
  const occupancyRate = kpi.total_apartments > 0 ? (occupiedCount / kpi.total_apartments) * 100 : 0;
  const woCompletionRate = kpi.total_work_orders > 0 ? (kpi.completed_work_orders / kpi.total_work_orders) * 100 : 0;

  const typeChart = Object.entries(breakdowns.by_incident_type || {}).map(([k, v]) => ({
    name: INCIDENT_TYPE_VI[k] || k,
    count: Number(v),
  }));
  const deptChart = (breakdowns.by_department || []).map(
    (d: { department_name: string; total_work_orders: number; completed_work_orders: number }) => ({
      name: d.department_name.replace('Bộ phận ', '').replace('Đơn vị ', ''),
      tong: d.total_work_orders,
      hoanThanh: d.completed_work_orders,
    })
  );
  const prioChart = Object.entries(breakdowns.by_priority || {}).map(([k, v]) => ({
    name: PRIORITY_VI[k] || k,
    value: Number(v),
  }));

  return (
    <div>
      <PageHeader
        title="Tổng quan"
        subtitle="Theo dõi tình hình cư dân, căn hộ, phản ánh sự cố và tiến độ xử lý công việc của các bộ phận."
        actions={
          <>
            <Link to="/ai-review" className="btn btn-primary">
              <Sparkles size={15} aria-hidden="true" /> Xem xét phản ánh ({kpi.pending_manager_review})
            </Link>
            <Link to="/analytics" className="btn btn-secondary">
              Thống kê
            </Link>
          </>
        }
      />

      <div className="grid-4">
        <KpiCard
          label="Cư dân / Căn hộ"
          value={`${kpi.total_residents} / ${kpi.total_apartments}`}
          sub={`Tỷ lệ sử dụng: ${occupancyRate.toFixed(1)}% · Đang ở: ${occupiedCount} · Trống: ${kpi.apartments_by_status?.vacant || 0}`}
          icon={<Building2 size={17} />}
        />
        <KpiCard
          label="Phản ánh mới / Chờ xem xét"
          value={`${kpi.new_incidents} / ${kpi.pending_manager_review}`}
          sub={`Tổng: ${kpi.total_incidents} · Đang xử lý: ${kpi.in_progress_incidents}`}
          icon={<FileWarning size={17} />}
        />
        <KpiCard
          label="Khẩn cấp / Quá hạn"
          value={`${kpi.emergency_incidents} / ${kpi.overdue_incidents}`}
          sub={`Thời gian xử lý TB: ${kpi.avg_resolution_hours ?? '—'} giờ`}
          accentColor={kpi.emergency_incidents > 0 ? 'var(--sr-danger)' : undefined}
          icon={<AlertTriangle size={17} />}
        />
        <KpiCard
          label="Tỷ lệ tự động phân công"
          value={`${(ai_operations.auto_routing_rate * 100).toFixed(1)}%`}
          sub={`Tự động: ${ai_operations.auto_routed_count} · Chờ xem xét: ${ai_operations.manual_review_count} · Điều chỉnh: ${ai_operations.manager_override_count || 0}`}
          icon={<Sparkles size={17} />}
        />
      </div>

      <div className="grid-4">
        <KpiCard
          label="Công việc hoàn thành"
          value={`${kpi.completed_work_orders} / ${kpi.total_work_orders}`}
          sub={`Tỷ lệ hoàn thành công việc: ${woCompletionRate.toFixed(1)}%`}
          accentColor="var(--sr-success)"
          icon={<CheckCircle2 size={17} />}
        />
        <KpiCard
          label="Tỷ lệ giải quyết phản ánh"
          value={`${(kpi.resolution_rate * 100).toFixed(1)}%`}
          sub={`Đã hoàn thành / đóng: ${kpi.resolved_or_closed_incidents}`}
          icon={<ClipboardCheck size={17} />}
        />
        <KpiCard
          label="Tỷ lệ chờ Ban quản lý xem xét"
          value={`${((ai_operations.manual_review_rate || 0) * 100).toFixed(1)}%`}
          sub={`Đã được Ban quản lý xem xét: ${ai_operations.manager_review_count || 0}`}
        />
        <KpiCard
          label="Điều chỉnh quyết định phân công"
          value={ai_operations.manager_override_count || 0}
          sub={`Tỷ lệ điều chỉnh: ${((ai_operations.manager_override_rate || 0) * 100).toFixed(1)}%`}
        />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <h2>Khối lượng Công việc theo Bộ phận (Đơn vị: lệnh)</h2>
          </div>
          {deptChart.length === 0 ? (
            <EmptyState message="Chưa có dữ liệu công việc." />
          ) : (
            <div style={{ width: '100%', height: 260 }}>
              <ResponsiveContainer>
                <BarChart data={deptChart}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="tong" name="Tổng công việc" fill="#1d4ed8" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="hoanThanh" name="Hoàn thành" fill="#15803d" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <h2>Phân bố Loại sự cố & Mức độ ưu tiên (Đơn vị: phản ánh)</h2>
          </div>
          {typeChart.length === 0 && prioChart.length === 0 ? (
            <EmptyState message="Chưa có phản ánh nào trong hệ thống." />
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, height: 260 }}>
              <ResponsiveContainer>
                <BarChart data={typeChart}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} />
                  <Tooltip />
                  <Bar dataKey="count" name="Số phản ánh" fill="#6d28d9" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
              <ResponsiveContainer>
                <PieChart>
                  <Pie data={prioChart} dataKey="value" nameKey="name" outerRadius={72} label>
                    {prioChart.map((_, idx) => (
                      <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h2>Trạng thái phản ánh hiện tại</h2>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {Object.entries(breakdowns.by_status || {}).map(([st, cnt]) => (
              <span key={st} className={statusBadgeClass(st)} style={{ padding: '5px 11px', fontSize: 12.5 }}>
                {STATUS_VI[st] || st}: <strong className="tabular">{String(cnt)}</strong>
              </span>
            ))}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <h2>Hoạt động gần đây</h2>
            <Link to="/incidents" style={{ fontSize: 13, color: 'var(--sr-primary)', fontWeight: 600, textDecoration: 'none' }}>
              Xem tất cả →
            </Link>
          </div>
          {!recent_activities || recent_activities.length === 0 ? (
            <EmptyState message="Chưa có hoạt động gần đây." />
          ) : (
            <ul style={{ margin: 0, padding: 0, listStyle: 'none', display: 'grid', gap: 10 }}>
              {recent_activities.map(
                (a: { id: number; tracking_code: string; apartment_code?: string; status: string; created_at: string; title: string }) => (
                  <li
                    key={a.id}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 10,
                      paddingBottom: 8,
                      borderBottom: '1px solid var(--sr-border)',
                      fontSize: 13,
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <Link to={`/incidents/${a.id}`} className="tabular" style={{ fontWeight: 700, color: 'var(--sr-primary)', textDecoration: 'none' }}>
                        {a.tracking_code}
                      </Link>
                      {a.apartment_code ? ` · ${a.apartment_code}` : ''} — {a.title}
                    </div>
                    <span className={statusBadgeClass(a.status)}>{STATUS_VI[a.status] || a.status}</span>
                  </li>
                )
              )}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
};
