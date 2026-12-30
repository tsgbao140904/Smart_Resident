import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { LoadingSkeleton, PageHeader } from '@/components/ui';
import { api } from '@/services/apiClient';

export const AuditLogsPage: React.FC = () => {
  const [entityType, setEntityType] = useState('');
  const { data, isLoading } = useQuery({
    queryKey: ['audit-logs', entityType],
    queryFn: async () => (await api.get(`/audit-logs${entityType ? `?entity_type=${entityType}` : ''}`)).data,
  });

  return (
    <div>
      <PageHeader
        title="Nhật ký hoạt động"
        subtitle="Ghi nhận đầy đủ các thao tác nghiệp vụ, phân công và cập nhật trạng thái trong hệ thống."
      />
      <div className="card">
        <div className="toolbar">
          <select className="select" aria-label="Lọc theo loại đối tượng nhật ký" value={entityType} onChange={(e) => setEntityType(e.target.value)}>
            <option value="">Tất cả đối tượng</option>
            <option value="incident">Phản ánh</option>
            <option value="work_order">Công việc</option>
            <option value="resident">Cư dân</option>
            <option value="user">Tài khoản</option>
            <option value="notification">Thông báo</option>
          </select>
        </div>
        {isLoading ? (
          <LoadingSkeleton rows={5} />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Thời gian</th>
                  <th scope="col">Vai trò / User ID</th>
                  <th scope="col">Hành động</th>
                  <th scope="col">Đối tượng</th>
                  <th scope="col">Lý do</th>
                </tr>
              </thead>
              <tbody>
                {(data?.items || []).map(
                  (a: {
                    id: number;
                    created_at: string;
                    actor_role: string;
                    actor_user_id?: number;
                    action: string;
                    entity_type: string;
                    entity_id?: string;
                    reason?: string;
                  }) => (
                    <tr key={a.id}>
                      <td className="tabular">{new Date(a.created_at).toLocaleString('vi-VN')}</td>
                      <td>
                        <span className="badge badge-gray">{a.actor_role}</span> #{a.actor_user_id ?? 'sys'}
                      </td>
                      <td>
                        <code>{a.action}</code>
                      </td>
                      <td className="tabular">
                        {a.entity_type} #{a.entity_id || '—'}
                      </td>
                      <td>{a.reason || '—'}</td>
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
