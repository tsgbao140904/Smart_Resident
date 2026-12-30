import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { EmptyState, PageHeader, SuccessBanner } from '@/components/ui';
import { useAuth } from '@/features/auth/AuthContext';
import { api } from '@/services/apiClient';

export const NotificationsPage: React.FC = () => {
  const { user } = useAuth();
  const isManager = user?.role === 'manager' || user?.role === 'admin';
  const qc = useQueryClient();
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [scope, setScope] = useState<'all' | 'building'>('all');
  const [buildingId, setBuildingId] = useState('');
  const [msg, setMsg] = useState<string | null>(null);

  const { data: inbox } = useQuery({ queryKey: ['my-notifs'], queryFn: async () => (await api.get('/notifications')).data });
  const { data: sent } = useQuery({
    queryKey: ['sent-notifs'],
    queryFn: async () => (await api.get('/notifications/sent')).data,
    enabled: isManager,
  });
  const { data: blds } = useQuery({
    queryKey: ['buildings'],
    queryFn: async () => (await api.get('/buildings')).data,
    enabled: isManager,
  });

  const sendMut = useMutation({
    mutationFn: async () =>
      (await api.post('/notifications', { title, body, scope, building_id: scope === 'building' ? Number(buildingId) : undefined })).data,
    onSuccess: (d) => {
      setTitle('');
      setBody('');
      setMsg(`Đã phát hành thông báo tới ${d.recipient_count} người nhận.`);
      qc.invalidateQueries({ queryKey: ['sent-notifs'] });
    },
  });

  const readMut = useMutation({
    mutationFn: async (id: number) => (await api.post(`/notifications/${id}/read`)).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['my-notifs'] });
      qc.invalidateQueries({ queryKey: ['topbar-notifs'] });
    },
  });

  return (
    <div>
      <PageHeader
        title="Quản lý Thông báo"
        subtitle={
          isManager
            ? 'Soạn phát thông báo toàn chung cư / theo tòa nhà và theo dõi lượt đã đọc.'
            : 'Thông báo công việc và tin tức từ Ban quản lý tòa nhà.'
        }
      />
      {msg && <SuccessBanner message={msg} />}

      {isManager && (
        <div className="card">
          <h2>Soạn thông báo mới</h2>
          <div className="form-row">
            <input className="input" aria-label="Tiêu đề thông báo" placeholder="Tiêu đề thông báo" value={title} onChange={(e) => setTitle(e.target.value)} />
            <select className="select" aria-label="Phạm vi gửi thông báo" value={scope} onChange={(e) => setScope(e.target.value as 'all' | 'building')}>
              <option value="all">Toàn chung cư (trong phạm vi quản lý)</option>
              <option value="building">Theo tòa nhà cụ thể</option>
            </select>
            {scope === 'building' && (
              <select className="select" aria-label="Chọn tòa nhà nhận thông báo" value={buildingId} onChange={(e) => setBuildingId(e.target.value)}>
                <option value="">Chọn tòa nhà...</option>
                {(blds?.items || []).map((b: { id: number; name: string }) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            )}
          </div>
          <textarea className="textarea" aria-label="Nội dung thông báo" placeholder="Nội dung thông báo gửi cư dân..." value={body} onChange={(e) => setBody(e.target.value)} />
          <button type="button" className="btn btn-primary" style={{ marginTop: 10 }} disabled={!title || !body || sendMut.isPending} onClick={() => sendMut.mutate()}>
            Phát hành thông báo
          </button>
        </div>
      )}

      <div className="card">
        <h2>Hộp thư thông báo của tôi (Chưa đọc: {inbox?.unread_count || 0})</h2>
        {(inbox?.items || []).length === 0 ? (
          <EmptyState message="Không có thông báo nào." />
        ) : (
          (inbox?.items || []).map((n: { id: number; title: string; body: string; is_read: boolean; created_at: string }) => (
            <div
              key={n.id}
              style={{
                padding: 12,
                borderBottom: '1px solid var(--sr-border)',
                background: n.is_read ? 'var(--sr-surface)' : 'var(--sr-primary-soft)',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
                <strong>{n.title}</strong>
                {!n.is_read && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => readMut.mutate(n.id)}>
                    Đánh dấu đã đọc
                  </button>
                )}
              </div>
              <p style={{ margin: '5px 0' }}>{n.body}</p>
              <small className="tabular" style={{ color: 'var(--sr-text-muted)' }}>
                {new Date(n.created_at).toLocaleString('vi-VN')}
              </small>
            </div>
          ))
        )}
      </div>

      {isManager && (
        <div className="card">
          <h2>Lịch sử thông báo đã phát hành</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Tiêu đề</th>
                  <th scope="col">Phạm vi</th>
                  <th scope="col">Đã đọc / Tổng nhận</th>
                  <th scope="col">Thời gian</th>
                </tr>
              </thead>
              <tbody>
                {(sent?.items || []).map(
                  (s: { id: number; title: string; scope: string; read_count: number; recipient_count: number; created_at: string }) => (
                    <tr key={s.id}>
                      <td>
                        <strong>{s.title}</strong>
                      </td>
                      <td>
                        <span className="badge badge-blue">{s.scope}</span>
                      </td>
                      <td className="tabular">
                        {s.read_count} / {s.recipient_count}
                      </td>
                      <td className="tabular">{new Date(s.created_at).toLocaleString('vi-VN')}</td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
