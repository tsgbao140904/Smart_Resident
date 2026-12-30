import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { EmptyState, ErrorBanner, LoadingSkeleton, PageHeader, SuccessBanner } from '@/components/ui';
import { api } from '@/services/apiClient';
import {
  AI_REASON_VI,
  DEPT_AI_LABEL_VI,
  INCIDENT_TYPE_VI,
  MULTIPLICITY_VI,
  PRIORITY_VI,
  SLA_HOURS_BY_PRIORITY,
  priorityBadgeClass,
} from '@/utils/labels';

interface DraftWO {
  department_id: number;
  title: string;
  priority: 'low' | 'medium' | 'high' | 'emergency';
  due_hours: number;
}

export const AiReviewCenterPage: React.FC = () => {
  const qc = useQueryClient();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [action, setAction] = useState<'confirm_and_assign' | 'override_and_assign' | 'request_info' | 'close_invalid'>('confirm_and_assign');
  const [reason, setReason] = useState('');
  const [infoMsg, setInfoMsg] = useState('');
  const [selectedTypes, setSelectedTypes] = useState<string[]>([]);
  const [priority, setPriority] = useState<'low' | 'medium' | 'high' | 'emergency'>('medium');
  const [multiplicity, setMultiplicity] = useState<'single' | 'multiple' | 'insufficient' | 'none'>('single');
  const [drafts, setDrafts] = useState<DraftWO[]>([]);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; msg: string } | null>(null);

  const { data: queueData, isLoading } = useQuery({
    queryKey: ['ai-review-queue'],
    queryFn: async () => (await api.get('/incidents?review_queue=true&page_size=50')).data,
  });

  const { data: deptData } = useQuery({
    queryKey: ['departments'],
    queryFn: async () => (await api.get('/departments')).data,
  });

  const { data: detail } = useQuery({
    queryKey: ['incident-detail', selectedId],
    queryFn: async () => (await api.get(`/incidents/${selectedId}`)).data,
    enabled: selectedId !== null,
  });

  const depts: Array<{ id: number; name: string; ai_label?: string }> = deptData?.items || [];

  const handleSelect = (inc: {
    id: number;
    effective_incident_types?: string[];
    effective_priority?: string;
    effective_multiplicity?: string;
    title?: string;
  }) => {
    setSelectedId(inc.id);
    setFeedback(null);
    setReason('');
    setInfoMsg('');
    setSelectedTypes(inc.effective_incident_types || []);
    setPriority((inc.effective_priority as 'low' | 'medium' | 'high' | 'emergency') || 'medium');
    setMultiplicity((inc.effective_multiplicity as 'single' | 'multiple' | 'insufficient' | 'none') || 'single');
    if (depts.length > 0) {
      const p0 = (inc.effective_priority as 'low' | 'medium' | 'high' | 'emergency') || 'medium';
      setDrafts([
        {
          department_id: depts[0].id,
          title: inc.title || 'Xử lý sự cố cư dân',
          priority: p0,
          due_hours: SLA_HOURS_BY_PRIORITY[p0] || 24,
        },
      ]);
    }
  };

  const reviewMut = useMutation({
    mutationFn: async () => {
      if (!selectedId) throw new Error('Chưa chọn phản ánh.');
      return (
        await api.post(`/incidents/${selectedId}/review`, {
          action,
          reason,
          incident_types: selectedTypes,
          priority,
          multiplicity,
          work_orders: action === 'confirm_and_assign' || action === 'override_and_assign' ? drafts : [],
          info_request_message: action === 'request_info' ? infoMsg || reason : undefined,
        })
      ).data;
    },
    onSuccess: () => {
      setFeedback({ type: 'success', msg: 'Đã lưu quyết định phân công của Ban quản lý thành công.' });
      setSelectedId(null);
      qc.invalidateQueries({ queryKey: ['ai-review-queue'] });
      qc.invalidateQueries({ queryKey: ['incidents'] });
      qc.invalidateQueries({ queryKey: ['analytics-dashboard'] });
    },
    onError: (err: unknown) => {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || 'Lỗi khi lưu quyết định.';
      setFeedback({ type: 'error', msg });
    },
  });

  const pred = detail?.predictions?.[detail.predictions.length - 1];
  const items = queueData?.items || [];

  return (
    <div>
      <PageHeader
        title="Xem xét phản ánh"
        subtitle="Kiểm tra, xác nhận và phân công công việc cho các phản ánh cần Ban quản lý xem xét."
      />

      {feedback && (feedback.type === 'success' ? <SuccessBanner message={feedback.msg} /> : <ErrorBanner message={feedback.msg} />)}

      <div className="grid-2" style={{ gridTemplateColumns: 'minmax(300px, 1fr) minmax(420px, 1.45fr)' }}>
        <div className="card">
          <div className="card-header">
            <h2>Hàng đợi chờ xem xét ({items.length})</h2>
          </div>
          {isLoading ? (
            <LoadingSkeleton rows={4} />
          ) : items.length === 0 ? (
            <EmptyState message="Không có phản ánh nào đang chờ Ban quản lý xem xét." />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {items.map(
                (inc: {
                  id: number;
                  tracking_code: string;
                  description: string;
                  is_emergency: boolean | null;
                  apartment_code: string;
                  routing_mode: string;
                  effective_priority?: string;
                  latest_prediction?: { ai_reason: string; joint_confidence: number; pred_multiplicity: string };
                }) => (
                  <button
                    key={inc.id}
                    type="button"
                    className="queue-card"
                    onClick={() => handleSelect(inc)}
                    style={{
                      textAlign: 'left',
                      padding: 13,
                      borderRadius: 10,
                      border: selectedId === inc.id ? '2px solid var(--sr-primary)' : '1px solid var(--sr-border)',
                      background: selectedId === inc.id ? 'var(--sr-primary-soft)' : 'var(--sr-surface)',
                      cursor: 'pointer',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 5, gap: 6 }}>
                      <strong className="tabular" style={{ fontSize: 13.5, color: 'var(--sr-text)' }}>
                        {inc.tracking_code} · {inc.apartment_code}
                      </strong>
                      {inc.is_emergency ? (
                        <span className="badge badge-red">KHẨN CẤP</span>
                      ) : inc.is_emergency === null ? (
                        <span className="badge badge-amber">Cần xác minh gấp</span>
                      ) : (
                        <span className={priorityBadgeClass(inc.effective_priority)}>
                          {PRIORITY_VI[inc.effective_priority || ''] || 'Chưa rõ'}
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: 13, color: 'var(--sr-text-secondary)', marginBottom: 6 }}>
                      {inc.description.slice(0, 120)}
                      {inc.description.length > 120 ? '...' : ''}
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--sr-text-muted)' }}>
                      {AI_REASON_VI[inc.latest_prediction?.ai_reason || inc.routing_mode] || 'Phản ánh cần được Ban quản lý xem xét'}
                    </div>
                  </button>
                )
              )}
            </div>
          )}
        </div>

        <div className="card">
          <h2>Gợi ý phân loại & Quyết định phân công</h2>
          {!detail ? (
            <EmptyState message="Chọn một phản ánh ở danh sách bên trái để xem nội dung chi tiết và phân công bộ phận xử lý." />
          ) : (
            <div>
              <div className="alert alert-info">
                <strong className="tabular">Mã phản ánh: {detail.tracking_code}</strong>
                <div style={{ fontSize: 13, marginTop: 4, color: 'var(--sr-text-secondary)' }}>
                  Người gửi: <strong>{detail.resident_name || '—'}</strong> · Vị trí: {detail.building_name || '—'} · Căn hộ {detail.apartment_code || '—'}
                  {detail.floor_label ? ` · ${detail.floor_label}` : ''}
                  {detail.location_detail ? ` · ${detail.location_detail}` : ''}
                </div>
                <p style={{ margin: '8px 0 0', color: 'var(--sr-text)' }}>{detail.description}</p>
                {Array.isArray(detail.attachments) && detail.attachments.length > 0 && (
                  <div style={{ marginTop: 10, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {detail.attachments.map((att: { id: number; url?: string; file_url?: string; file_name?: string }) => (
                      <a
                        key={att.id}
                        href={att.url || att.file_url || '#'}
                        target="_blank"
                        rel="noreferrer"
                        className="badge badge-blue"
                        style={{ textDecoration: 'none' }}
                      >
                        Ảnh đính kèm: {att.file_name || `#${att.id}`}
                      </a>
                    ))}
                  </div>
                )}
              </div>

              {pred ? (
                <div style={{ marginBottom: 16, padding: 14, background: 'var(--sr-surface-subtle)', borderRadius: 10, border: '1px solid var(--sr-border)' }}>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
                    <span className="badge badge-amber">
                      Lý do cần xem xét: {AI_REASON_VI[pred.ai_reason] || 'Phản ánh cần được Ban quản lý xem xét'}
                    </span>
                    {pred.pred_multiplicity === 'single' && (
                      <span className="badge badge-gray tabular">
                        Độ tin cậy: {(pred.joint_confidence * 100).toFixed(1)}%
                      </span>
                    )}
                    {pred.expedited_emergency && (
                      <span className="badge badge-red">Cảnh báo khẩn cấp — Ưu tiên xử lý ngay</span>
                    )}
                  </div>
                  <div className="form-row">
                    <div>
                      <strong style={{ fontSize: 12.5, display: 'block', marginBottom: 6 }}>Loại sự cố đề xuất</strong>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                        {Object.entries(pred.calibrated_probabilities.incident_types || {})
                          .filter(([, v]) => Number(v) >= 0.35)
                          .sort((a, b) => Number(b[1]) - Number(a[1]))
                          .map(([k]) => (
                            <span key={k} className="badge badge-blue">{INCIDENT_TYPE_VI[k] || k}</span>
                          ))}
                        {Object.entries(pred.calibrated_probabilities.incident_types || {}).filter(([, v]) => Number(v) >= 0.35).length === 0 && (
                          <span className="badge badge-gray">Chưa xác định rõ</span>
                        )}
                      </div>
                    </div>
                    <div>
                      <strong style={{ fontSize: 12.5, display: 'block', marginBottom: 6 }}>Bộ phận đề xuất</strong>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                        {Object.entries(pred.calibrated_probabilities.departments || {})
                          .filter(([, v]) => Number(v) >= 0.35)
                          .sort((a, b) => Number(b[1]) - Number(a[1]))
                          .map(([k]) => (
                            <span key={k} className="badge badge-green">{DEPT_AI_LABEL_VI[k] || k}</span>
                          ))}
                        {Object.entries(pred.calibrated_probabilities.departments || {}).filter(([, v]) => Number(v) >= 0.35).length === 0 && (
                          <span className="badge badge-gray">Ban quản lý chỉ định</span>
                        )}
                      </div>
                    </div>
                  </div>
                  <div style={{ fontSize: 13, marginTop: 10, color: 'var(--sr-text-secondary)' }}>
                    Số lượng sự cố đề xuất: <strong>{MULTIPLICITY_VI[pred.pred_multiplicity] || pred.pred_multiplicity}</strong> · Mức độ ưu tiên đề xuất:{' '}
                    <strong>{PRIORITY_VI[pred.pred_priority] || pred.pred_priority}</strong>
                  </div>
                </div>
              ) : (
                <div className="alert alert-warning">
                  Chưa có gợi ý phân loại tự động cho phản ánh này; vui lòng đọc nội dung và phân công trực tiếp.
                </div>
              )}

              <div className="form-row">
                <div className="form-group">
                  <label htmlFor="review-action">Hành động Ban quản lý</label>
                  <select id="review-action" className="select" value={action} onChange={(e) => setAction(e.target.value as typeof action)}>
                    <option value="confirm_and_assign">Xác nhận và phân công công việc</option>
                    <option value="override_and_assign">Điều chỉnh và phân tách công việc</option>
                    <option value="request_info">Yêu cầu cư dân bổ sung thông tin</option>
                    <option value="close_invalid">Đóng phản ánh (không hợp lệ / ngoài phạm vi)</option>
                  </select>
                </div>
                <div className="form-group">
                  <label htmlFor="review-priority">Mức độ ưu tiên thực tế</label>
                  <select id="review-priority" className="select" value={priority} onChange={(e) => setPriority(e.target.value as typeof priority)}>
                    <option value="low">Thấp</option>
                    <option value="medium">Trung bình</option>
                    <option value="high">Cao</option>
                    <option value="emergency">Khẩn cấp</option>
                  </select>
                </div>
                <div className="form-group">
                  <label htmlFor="review-multiplicity">Phân loại số lượng sự cố</label>
                  <select id="review-multiplicity" className="select" value={multiplicity} onChange={(e) => setMultiplicity(e.target.value as typeof multiplicity)}>
                    <option value="single">Một sự cố</option>
                    <option value="multiple">Nhiều sự cố độc lập</option>
                    <option value="insufficient">Thiếu thông tin</option>
                    <option value="none">Không có sự cố / Ngoài phạm vi</option>
                  </select>
                </div>
              </div>

              <div className="form-group">
                <label>Loại sự cố</label>
                <div style={{ fontSize: 12, color: 'var(--sr-text-muted)', marginBottom: 6 }}>
                  Chọn tất cả loại sự cố phù hợp
                </div>
                <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
                  {Object.entries(INCIDENT_TYPE_VI).map(([k, lbl]) => (
                    <label key={k} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13.5, color: 'var(--sr-text)' }}>
                      <input
                        type="checkbox"
                        checked={selectedTypes.includes(k)}
                        onChange={(e) =>
                          setSelectedTypes((prev) => (e.target.checked ? [...prev, k] : prev.filter((x) => x !== k)))
                        }
                      />
                      {lbl}
                    </label>
                  ))}
                </div>
              </div>

              {(action === 'confirm_and_assign' || action === 'override_and_assign') && (
                <div style={{ marginBottom: 12 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                    <strong style={{ fontSize: 13.5 }}>Danh sách công việc tạo từ phản ánh này ({drafts.length})</strong>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() =>
                        setDrafts((d) => [
                          ...d,
                          {
                            department_id: depts[0]?.id || 1,
                            title: `Hạng mục xử lý #${d.length + 1}`,
                            priority,
                            due_hours: SLA_HOURS_BY_PRIORITY[priority] || 24,
                          },
                        ])
                      }
                    >
                      + Thêm công việc
                    </button>
                  </div>
                  {drafts.map((dr, idx) => (
                    <div key={idx} className="form-row" style={{ padding: 10, background: 'var(--sr-surface-subtle)', border: '1px solid var(--sr-border)', borderRadius: 8, marginBottom: 8 }}>
                      <select
                        className="select"
                        aria-label="Bộ phận phụ trách"
                        value={dr.department_id}
                        onChange={(e) => setDrafts((list) => list.map((x, i) => (i === idx ? { ...x, department_id: Number(e.target.value) } : x)))}
                      >
                        {depts.map((dp) => (
                          <option key={dp.id} value={dp.id}>
                            {dp.name}
                          </option>
                        ))}
                      </select>
                      <input
                        className="input"
                        aria-label="Tiêu đề công việc"
                        value={dr.title}
                        onChange={(e) => setDrafts((list) => list.map((x, i) => (i === idx ? { ...x, title: e.target.value } : x)))}
                        placeholder="Tiêu đề công việc"
                      />
                      <div style={{ display: 'flex', gap: 6 }}>
                        <select
                          className="select"
                          aria-label="Mức ưu tiên công việc"
                          value={dr.priority}
                          onChange={(e) => {
                            const np = e.target.value as DraftWO['priority'];
                            setDrafts((list) =>
                              list.map((x, i) => (i === idx ? { ...x, priority: np, due_hours: SLA_HOURS_BY_PRIORITY[np] || 24 } : x))
                            );
                          }}
                        >
                          <option value="low">Thấp</option>
                          <option value="medium">Trung bình</option>
                          <option value="high">Cao</option>
                          <option value="emergency">Khẩn cấp</option>
                        </select>
                        {drafts.length > 1 && (
                          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setDrafts((list) => list.filter((_, i) => i !== idx))}>
                            Xóa
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {action === 'request_info' && (
                <div className="form-group">
                  <label htmlFor="review-info-msg">Nội dung yêu cầu cư dân bổ sung</label>
                  <textarea
                    id="review-info-msg"
                    className="textarea"
                    value={infoMsg}
                    onChange={(e) => setInfoMsg(e.target.value)}
                    placeholder="Vui lòng mô tả rõ vị trí và hiện trạng thiết bị..."
                  />
                </div>
              )}

              <div className="form-group">
                <label htmlFor="review-reason">Lý do quyết định / điều chỉnh (bắt buộc lưu nhật ký)</label>
                <input
                  id="review-reason"
                  className="input"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Ghi rõ căn cứ xác nhận hoặc điều chỉnh..."
                />
              </div>

              <button
                type="button"
                className="btn btn-primary"
                disabled={reviewMut.isPending || reason.trim().length < 3}
                onClick={() => reviewMut.mutate()}
              >
                {reviewMut.isPending ? 'Đang xử lý...' : 'Xác nhận quyết định Ban quản lý'}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
