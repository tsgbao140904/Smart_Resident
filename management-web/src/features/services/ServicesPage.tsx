import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { EmptyState, LoadingSkeleton, PageHeader } from '@/components/ui';
import { api } from '@/services/apiClient';
import { STATUS_VI, statusBadgeClass } from '@/utils/labels';

export const ServicesPage: React.FC = () => {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ['services'], queryFn: async () => (await api.get('/services')).data });
  const updateMut = useMutation({
    mutationFn: async ({ id, status }: { id: number; status: string }) =>
      (await api.patch(`/services/${id}`, { status, resolution_note: `Cập nhật sang ${status}` })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['services'] }),
  });

  return (
    <div>
      <PageHeader
        title="Quản lý Dịch vụ Cư dân"
        subtitle="Tiếp nhận, phân công và theo dõi các yêu cầu dịch vụ hành chính, tiện ích của cư dân."
      />
      <div className="card">
        {isLoading ? (
          <LoadingSkeleton rows={4} />
        ) : (data?.items || []).length === 0 ? (
          <EmptyState message="Chưa có yêu cầu dịch vụ nào." />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Mã YC</th>
                  <th scope="col">Cư dân / Căn hộ</th>
                  <th scope="col">Danh mục & Nội dung</th>
                  <th scope="col">Trạng thái</th>
                  <th scope="col">Cập nhật</th>
                </tr>
              </thead>
              <tbody>
                {(data?.items || []).map(
                  (s: {
                    id: number;
                    request_code: string;
                    resident_name: string;
                    apartment_code: string;
                    service_category: string;
                    title: string;
                    description: string;
                    status: string;
                  }) => (
                    <tr key={s.id}>
                      <td>
                        <strong className="tabular">{s.request_code}</strong>
                      </td>
                      <td>
                        {s.resident_name} ({s.apartment_code})
                      </td>
                      <td>
                        <span className="badge badge-gray">{s.service_category}</span> <strong>{s.title}</strong>
                        <br />
                        <small style={{ color: 'var(--sr-text-muted)' }}>{s.description}</small>
                      </td>
                      <td>
                        <span className={statusBadgeClass(s.status)}>{STATUS_VI[s.status] || s.status}</span>
                      </td>
                      <td>
                        <select
                          className="select"
                          aria-label={`Trạng thái dịch vụ ${s.request_code}`}
                          style={{ width: 145 }}
                          value={s.status}
                          onChange={(e) => updateMut.mutate({ id: s.id, status: e.target.value })}
                        >
                          <option value="received">Tiếp nhận</option>
                          <option value="assigned">Đã phân công</option>
                          <option value="in_progress">Đang xử lý</option>
                          <option value="completed">Hoàn tất</option>
                          <option value="rejected">Từ chối</option>
                        </select>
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
