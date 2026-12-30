import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download } from 'lucide-react';
import { EmptyState, KpiCard, LoadingSkeleton, PageHeader } from '@/components/ui';
import { api } from '@/services/apiClient';

export const AnalyticsPage: React.FC = () => {
  const { data: op, isLoading } = useQuery({
    queryKey: ['analytics-dashboard'],
    queryFn: async () => (await api.get('/analytics/dashboard')).data,
  });

  const downloadExport = async (fmt: 'csv' | 'xlsx') => {
    const resp = await api.get(`/analytics/export?fmt=${fmt}`, { responseType: 'blob' });
    const url = URL.createObjectURL(resp.data);
    const a = document.createElement('a');
    a.href = url;
    a.download = `bao_cao_phan_anh.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const deptRows = op?.breakdowns?.by_department || [];
  const bldgEntries = Object.entries(op?.breakdowns?.by_building || {});

  return (
    <div>
      <PageHeader
        title="Thống kê & Báo cáo Vận hành"
        subtitle="Báo cáo tổng hợp tình hình tiếp nhận, xử lý phản ánh và hiệu suất các bộ phận theo thời gian thực."
        actions={
          <>
            <button type="button" className="btn btn-primary" onClick={() => downloadExport('csv')}>
              <Download size={15} aria-hidden="true" /> Xuất CSV
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => downloadExport('xlsx')}>
              <Download size={15} aria-hidden="true" /> Xuất Excel (.xlsx)
            </button>
          </>
        }
      />

      {isLoading || !op ? (
        <LoadingSkeleton rows={4} />
      ) : (
        <div className="grid-4">
          <KpiCard label="Tỷ lệ giải quyết phản ánh" value={`${(op.kpi.resolution_rate * 100).toFixed(1)}%`} />
          <KpiCard label="Tỷ lệ tự động định tuyến" value={`${(op.ai_operations.auto_routing_rate * 100).toFixed(1)}%`} />
          <KpiCard label="Tỷ lệ chuyển xử lý thủ công" value={`${((op.ai_operations.manual_review_rate || 0) * 100).toFixed(1)}%`} />
          <KpiCard label="Thời gian xử lý trung bình" value={`${op.kpi.avg_resolution_hours ?? '—'} giờ`} />
        </div>
      )}

      <div className="card">
        <h2>Khối lượng và tiến độ công việc theo Bộ phận</h2>
        {deptRows.length === 0 ? (
          <EmptyState message="Chưa có dữ liệu thống kê theo bộ phận." />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Bộ phận phụ trách</th>
                  <th scope="col">Tổng công việc</th>
                  <th scope="col">Đang xử lý</th>
                  <th scope="col">Đã hoàn thành</th>
                  <th scope="col">Tỷ lệ hoàn thành</th>
                </tr>
              </thead>
              <tbody>
                {deptRows.map(
                  (d: {
                    department_id: number;
                    department_name: string;
                    total_work_orders: number;
                    open_work_orders: number;
                    completed_work_orders: number;
                  }) => {
                    const pct = d.total_work_orders > 0 ? ((d.completed_work_orders / d.total_work_orders) * 100).toFixed(1) : '0.0';
                    return (
                      <tr key={d.department_id}>
                        <td>
                          <strong>{d.department_name}</strong>
                        </td>
                        <td className="tabular">{d.total_work_orders}</td>
                        <td className="tabular">{d.open_work_orders}</td>
                        <td className="tabular">{d.completed_work_orders}</td>
                        <td>
                          <span className="badge badge-green tabular">{pct}%</span>
                        </td>
                      </tr>
                    );
                  }
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <h2>Phân bố phản ánh theo Tòa nhà & Hoạt động điều phối</h2>
        <div className="grid-2" style={{ marginBottom: 0 }}>
          <div>
            {bldgEntries.length === 0 ? (
              <p style={{ color: 'var(--sr-text-muted)', fontSize: 13 }}>Chưa có phản ánh theo tòa nhà.</p>
            ) : (
              <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13.5 }}>
                {bldgEntries.map(([bName, cnt]) => (
                  <li key={bName} style={{ marginBottom: 6 }}>
                    <strong>{bName}:</strong> <span className="tabular">{String(cnt)}</span> phản ánh
                  </li>
                ))}
              </ul>
            )}
          </div>
          {op && (
            <div style={{ fontSize: 13.5 }}>
              <p style={{ margin: '0 0 6px' }}>
                Phân công tự động: <strong className="tabular">{op.ai_operations.auto_routed_count}</strong> phản ánh
              </p>
              <p style={{ margin: '0 0 6px' }}>
                Chuyển Ban quản lý xem xét: <strong className="tabular">{op.ai_operations.manual_review_count}</strong> phản ánh
              </p>
              <p style={{ margin: '0 0 6px' }}>
                Số lần BQL điều chỉnh quyết định phân công:{' '}
                <strong className="tabular">{op.ai_operations.manager_override_count}</strong> lượt (
                {((op.ai_operations.manager_override_rate || 0) * 100).toFixed(1)}%)
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
