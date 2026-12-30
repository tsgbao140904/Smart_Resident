import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { EmptyState, LoadingSkeleton, PageHeader, SuccessBanner } from '@/components/ui';
import { SlaCountdown, type SlaSnapshot } from '@/components/ui/SlaCountdown';
import { useAuth } from '@/features/auth/AuthContext';
import { api } from '@/services/apiClient';
import {
  PRIORITY_VI,
  SLA_STATUS_FILTER_OPTIONS,
  STATUS_VI,
  priorityBadgeClass,
  statusBadgeClass,
} from '@/utils/labels';

export const WorkOrdersPage: React.FC = () => {
  const { user } = useAuth();
  const isManager = user?.role === 'manager' || user?.role === 'admin';
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState('');
  const [slaFilter, setSlaFilter] = useState('');
  const [resolutionText, setResolutionText] = useState<Record<number, string>>({});
  const [transferNote, setTransferNote] = useState<Record<number, string>>({});
  const [transferDept, setTransferDept] = useState<Record<number, number>>({});
  const [msg, setMsg] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ['work-orders', statusFilter, slaFilter],
    queryFn: async () => {
      const params = new URLSearchParams();
      if (statusFilter) params.set('status', statusFilter);
      if (slaFilter) params.set('sla_status', slaFilter);
      const qs = params.toString() ? `?${params.toString()}` : '';
      return (await api.get(`/work-orders${qs}`)).data;
    },
  });

  const { data: deptData } = useQuery({
    queryKey: ['departments'],
    queryFn: async () => (await api.get('/departments')).data,
  });

  const updateMut = useMutation({
    mutationFn: async ({ id, body }: { id: number; body: Record<string, unknown> }) => (await api.patch(`/work-orders/${id}`, body)).data,
    onSuccess: () => {
      setMsg('Đã cập nhật trạng thái công việc thành công.');
      qc.invalidateQueries({ queryKey: ['work-orders'] });
      qc.invalidateQueries({ queryKey: ['employee-stats'] });
      qc.invalidateQueries({ queryKey: ['analytics-dashboard'] });
    },
  });

  const uploadPhotoMut = useMutation({
    mutationFn: async ({ incidentId, woId, kind, file }: { incidentId: number; woId: number; kind: string; file: File }) => {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('attachment_kind', kind);
      fd.append('work_order_id', String(woId));
      return (await api.post(`/incidents/${incidentId}/attachments`, fd)).data;
    },
    onSuccess: () => setMsg('Đã tải lên hình ảnh minh chứng công việc thành công.'),
  });

  const items = data?.items || [];
  const depts: Array<{ id: number; name: string }> = deptData?.items || [];

  return (
    <div>
      <PageHeader
        title={isManager ? 'Quản lý công việc' : 'Công việc của bộ phận'}
        subtitle={
          isManager
            ? 'Theo dõi tiến độ, hạn xử lý, phê duyệt điều chuyển bộ phận và kiểm tra hoàn thành công việc.'
            : 'Tiếp nhận, theo dõi thời hạn xử lý, cập nhật tiến độ và báo cáo hoàn thành công việc.'
        }
      />

      {msg && <SuccessBanner message={msg} />}

      <div className="card">
        <div className="toolbar">
          <select className="select" aria-label="Lọc trạng thái công việc" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">Tất cả trạng thái</option>
            <option value="assigned">Đã phân công</option>
            <option value="accepted">Nhân viên đã tiếp nhận</option>
            <option value="in_progress">Đang xử lý</option>
            <option value="transfer_requested">Yêu cầu điều chuyển</option>
            <option value="completed">Đã hoàn thành</option>
          </select>
          <select className="select" aria-label="Lọc theo thời hạn xử lý" value={slaFilter} onChange={(e) => setSlaFilter(e.target.value)}>
            {SLA_STATUS_FILTER_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        {isLoading ? (
          <LoadingSkeleton rows={5} />
        ) : items.length === 0 ? (
          <EmptyState message="Chưa có công việc nào trong bộ lọc hiện tại." />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Mã công việc / Phản ánh</th>
                  <th scope="col">Vị trí & Mô tả</th>
                  <th scope="col">Bộ phận / Người phụ trách</th>
                  <th scope="col">Mức độ ưu tiên</th>
                  <th scope="col">Hạn xử lý & Đếm ngược</th>
                  <th scope="col">Trạng thái</th>
                  <th scope="col">Thao tác xử lý</th>
                </tr>
              </thead>
              <tbody>
                {items.map(
                  (w: {
                    id: number;
                    work_order_code: string;
                    incident_id: number;
                    incident_tracking_code: string;
                    title: string;
                    building_name: string;
                    apartment_code: string;
                    department_name: string;
                    assigned_employee_name?: string;
                    priority: string;
                    status: string;
                    is_overdue: boolean;
                    sla?: SlaSnapshot;
                  }) => (
                    <tr key={w.id}>
                      <td>
                        <strong className="tabular">{w.work_order_code}</strong>
                        <br />
                        <small className="tabular" style={{ color: 'var(--sr-text-muted)' }}>
                          {w.incident_tracking_code}
                        </small>
                      </td>
                      <td>
                        <strong>{w.title}</strong>
                        <br />
                        <small style={{ color: 'var(--sr-text-muted)' }}>
                          {w.building_name} · {w.apartment_code}
                        </small>
                      </td>
                      <td>
                        {w.department_name}
                        <br />
                        <small style={{ color: 'var(--sr-text-muted)' }}>
                          {w.assigned_employee_name || 'Chưa chỉ định cá nhân'}
                        </small>
                      </td>
                      <td>
                        <span className={priorityBadgeClass(w.priority)}>{PRIORITY_VI[w.priority] || w.priority}</span>
                      </td>
                      <td style={{ minWidth: 190 }}>
                        <SlaCountdown sla={w.sla} priority={w.priority} status={w.status} compact />
                      </td>
                      <td>
                        <span className={statusBadgeClass(w.status)}>{STATUS_VI[w.status] || w.status}</span>
                      </td>
                      <td style={{ minWidth: 260 }}>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          {w.status === 'assigned' && (
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() => updateMut.mutate({ id: w.id, body: { status: 'accepted' } })}
                            >
                              Tiếp nhận
                            </button>
                          )}
                          {(w.status === 'assigned' || w.status === 'accepted') && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => updateMut.mutate({ id: w.id, body: { status: 'in_progress' } })}
                            >
                              Bắt đầu xử lý
                            </button>
                          )}
                        </div>
                        {w.status === 'in_progress' && (
                          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 4 }}>
                            <input
                              className="input"
                              aria-label="Mô tả kết quả xử lý"
                              placeholder="Kết quả xử lý..."
                              value={resolutionText[w.id] || ''}
                              onChange={(e) => setResolutionText((p) => ({ ...p, [w.id]: e.target.value }))}
                            />
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                              <button
                                type="button"
                                className="btn btn-success btn-sm"
                                onClick={() =>
                                  updateMut.mutate({
                                    id: w.id,
                                    body: { status: 'completed', resolution_summary: resolutionText[w.id] || 'Đã xử lý hoàn tất.' },
                                  })
                                }
                              >
                                Báo cáo hoàn thành
                              </button>
                              <label className="btn btn-secondary btn-sm" style={{ cursor: 'pointer' }}>
                                Ảnh sau xử lý
                                <input
                                  type="file"
                                  accept="image/png,image/jpeg,image/webp"
                                  style={{ display: 'none' }}
                                  onChange={(e) => {
                                    const f = e.target.files?.[0];
                                    if (f) uploadPhotoMut.mutate({ incidentId: w.incident_id, woId: w.id, kind: 'after_work', file: f });
                                  }}
                                />
                              </label>
                            </div>
                          </div>
                        )}
                        {!isManager && ['assigned', 'accepted', 'in_progress'].includes(w.status) && (
                          <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                            <input
                              className="input"
                              aria-label="Lý do đề nghị điều chuyển"
                              placeholder="Lý do điều chuyển..."
                              value={transferNote[w.id] || ''}
                              onChange={(e) => setTransferNote((p) => ({ ...p, [w.id]: e.target.value }))}
                            />
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() =>
                                updateMut.mutate({
                                  id: w.id,
                                  body: { status: 'transfer_requested', note: transferNote[w.id] || 'Đề nghị chuyển bộ phận phù hợp' },
                                })
                              }
                            >
                              Xin chuyển
                            </button>
                          </div>
                        )}
                        {isManager && w.status === 'transfer_requested' && (
                          <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                            <select
                              className="select"
                              aria-label="Chọn bộ phận điều chuyển"
                              value={transferDept[w.id] || depts[0]?.id || 1}
                              onChange={(e) => setTransferDept((p) => ({ ...p, [w.id]: Number(e.target.value) }))}
                            >
                              {depts.map((d) => (
                                <option key={d.id} value={d.id}>
                                  {d.name}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() =>
                                updateMut.mutate({
                                  id: w.id,
                                  body: { department_id: transferDept[w.id] || depts[0]?.id, note: 'BQL duyệt điều chuyển bộ phận' },
                                })
                              }
                            >
                              Duyệt chuyển
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
