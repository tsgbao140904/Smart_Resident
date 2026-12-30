import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { EmptyState, ErrorBanner, LoadingSkeleton, PageHeader } from '@/components/ui';
import { SlaCountdown, type SlaSnapshot } from '@/components/ui/SlaCountdown';
import { api } from '@/services/apiClient';
import { PRIORITY_VI, ROUTING_MODE_VI, STATUS_VI, formatVnDateTime, priorityBadgeClass, statusBadgeClass } from '@/utils/labels';

export const IncidentDetailPage: React.FC = () => {
  const { id } = useParams();
  const qc = useQueryClient();
  const [comment, setComment] = useState('');
  const [isInternal, setIsInternal] = useState(false);

  const { data: inc, isLoading, error } = useQuery({
    queryKey: ['incident-detail', id],
    queryFn: async () => (await api.get(`/incidents/${id}`)).data,
  });

  const commentMut = useMutation({
    mutationFn: async () => (await api.post(`/incidents/${id}/comments`, { content: comment, is_internal: isInternal })).data,
    onSuccess: () => {
      setComment('');
      qc.invalidateQueries({ queryKey: ['incident-detail', id] });
    },
  });

  if (isLoading) return <LoadingSkeleton rows={5} />;
  if (error || !inc) return <ErrorBanner message="Không tìm thấy phản ánh hoặc bạn không có quyền xem." />;

  return (
    <div>
      <PageHeader
        title={`Chi tiết phản ánh ${inc.tracking_code}`}
        subtitle={`${inc.building_name} · Căn hộ ${inc.apartment_code} · Cư dân: ${inc.resident_name}`}
        actions={
          <Link to="/incidents" className="btn btn-secondary">
            ← Quay lại danh sách
          </Link>
        }
      />

      <div className="grid-2">
        <div className="card">
          <h2>Nội dung & Trạng thái xử lý</h2>
          <p style={{ marginTop: 0 }}>{inc.description}</p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 10 }}>
            <span className={statusBadgeClass(inc.status)}>{STATUS_VI[inc.status] || inc.status}</span>
            <span className={priorityBadgeClass(inc.effective_priority)}>
              {PRIORITY_VI[inc.effective_priority] || 'Chưa rõ'}
            </span>
            <span className="badge badge-purple">Điều phối: {ROUTING_MODE_VI[inc.routing_mode] || inc.routing_mode}</span>
            {inc.assigned_department_name && <span className="badge badge-blue">Bộ phận: {inc.assigned_department_name}</span>}
          </div>

          <div style={{ marginTop: 12 }}>
            <SlaCountdown sla={inc.sla} priority={inc.effective_priority} status={inc.status} />
          </div>

          <h3 style={{ marginTop: 18 }}>Công việc liên quan ({(inc.work_orders || []).length})</h3>
          {(inc.work_orders || []).length === 0 ? (
            <EmptyState message="Chưa có công việc nào được phân công." />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {inc.work_orders.map(
                (w: {
                  id: number;
                  work_order_code: string;
                  department_name: string;
                  assigned_employee_name?: string;
                  status: string;
                  priority: string;
                  title: string;
                  sla?: SlaSnapshot;
                }) => (
                  <div key={w.id} style={{ padding: 10, border: '1px solid var(--sr-border)', borderRadius: 8 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
                      <span>
                        <strong className="tabular">{w.work_order_code}</strong> ({w.department_name}) — {w.title}
                        {w.assigned_employee_name ? ` · Phụ trách: ${w.assigned_employee_name}` : ''}
                      </span>
                      <span className={statusBadgeClass(w.status)}>{STATUS_VI[w.status] || w.status}</span>
                    </div>
                    <SlaCountdown sla={w.sla} priority={w.priority} status={w.status} />
                  </div>
                )
              )}
            </div>
          )}
        </div>

        <div className="card">
          <h2>Lịch sử xử lý</h2>
          <ul style={{ paddingLeft: 18, margin: 0, fontSize: 13.5 }}>
            {(inc.timeline || []).map(
              (t: { id: number; to_status_label_vi: string; note?: string; created_at: string }) => (
                <li key={t.id} style={{ marginBottom: 10 }}>
                  <strong>{t.to_status_label_vi}</strong> — {t.note || 'Cập nhật trạng thái'}
                  <br />
                  <small className="tabular" style={{ color: 'var(--sr-text-muted)' }}>
                    {formatVnDateTime(t.created_at)}
                  </small>
                </li>
              )
            )}
          </ul>
        </div>
      </div>

      <div className="card">
        <h2>Trao đổi xử lý ({(inc.comments || []).length})</h2>
        {(inc.comments || []).length === 0 ? (
          <EmptyState message="Chưa có trao đổi nào trên phản ánh này." />
        ) : (
          (inc.comments || []).map(
            (c: {
              id: number;
              author_name: string;
              author_role: string;
              content: string;
              is_internal: boolean;
              created_at: string;
            }) => (
              <div key={c.id} style={{ padding: '10px 0', borderBottom: '1px solid var(--sr-border)' }}>
                <strong>{c.author_name}</strong> <span className="badge badge-gray">{c.author_role}</span>{' '}
                {c.is_internal && <span className="badge badge-amber">Nội bộ</span>}
                <p style={{ margin: '5px 0' }}>{c.content}</p>
                <small className="tabular" style={{ color: 'var(--sr-text-muted)' }}>
                  {new Date(c.created_at).toLocaleString('vi-VN')}
                </small>
              </div>
            )
          )
        )}
        <div style={{ marginTop: 14 }}>
          <label htmlFor="incident-comment" className="sr-only" style={{ display: 'block', fontSize: 12.5, fontWeight: 600, marginBottom: 6 }}>
            Nội dung trao đổi
          </label>
          <textarea
            id="incident-comment"
            className="textarea"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Nhập nội dung phản hồi cho cư dân hoặc ghi chú nội bộ..."
          />
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginTop: 10 }}>
            <label style={{ fontSize: 13, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <input type="checkbox" checked={isInternal} onChange={(e) => setIsInternal(e.target.checked)} />
              Ghi chú nội bộ (ẩn với cư dân)
            </label>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!comment.trim() || commentMut.isPending}
              onClick={() => commentMut.mutate()}
            >
              {commentMut.isPending ? 'Đang gửi...' : 'Gửi trao đổi'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
