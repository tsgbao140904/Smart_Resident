import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { EmptyState, ErrorBanner, LoadingSkeleton, PageHeader, PaginationBar } from '@/components/ui';
import { api } from '@/services/apiClient';
import {
  INCIDENT_TYPE_VI,
  MULTIPLICITY_VI,
  PRIORITY_VI,
  ROUTING_MODE_VI,
  STATUS_VI,
  priorityBadgeClass,
  statusBadgeClass,
} from '@/utils/labels';

export const IncidentsPage: React.FC = () => {
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [priority, setPriority] = useState('');
  const [page, setPage] = useState(1);

  const { data, isLoading, error } = useQuery({
    queryKey: ['incidents', search, status, priority, page],
    queryFn: async () => {
      const params = new URLSearchParams({ page: String(page), page_size: '15' });
      if (search.trim()) params.set('search', search.trim());
      if (status) params.set('status', status);
      if (priority) params.set('priority', priority);
      return (await api.get(`/incidents?${params.toString()}`)).data;
    },
  });

  const items = data?.items || [];
  const total = data?.total || 0;

  return (
    <div>
      <PageHeader
        title="Quản lý phản ánh"
        subtitle="Theo dõi toàn bộ phản ánh của cư dân, trạng thái phân công, thời hạn xử lý và kết quả hoàn thành."
      />

      <div className="card">
        <div className="toolbar">
          <input
            className="input"
            aria-label="Tìm kiếm mã phản ánh hoặc nội dung"
            placeholder="Tìm mã phản ánh / nội dung..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
          <select
            className="select"
            aria-label="Lọc theo trạng thái"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Tất cả trạng thái</option>
            {Object.entries(STATUS_VI).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <select
            className="select"
            aria-label="Lọc theo mức độ ưu tiên"
            value={priority}
            onChange={(e) => {
              setPriority(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Tất cả mức ưu tiên</option>
            {Object.entries(PRIORITY_VI).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </div>

        {isLoading ? (
          <LoadingSkeleton rows={5} />
        ) : error ? (
          <ErrorBanner message="Không thể tải danh sách phản ánh. Vui lòng thử lại." />
        ) : items.length === 0 ? (
          <EmptyState message="Chưa có phản ánh phù hợp với bộ lọc hiện tại." />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Mã theo dõi</th>
                  <th scope="col">Cư dân / Căn hộ</th>
                  <th scope="col">Nội dung</th>
                  <th scope="col">Loại sự cố / Số lượng</th>
                  <th scope="col">Ưu tiên</th>
                  <th scope="col">Điều phối</th>
                  <th scope="col">Trạng thái</th>
                  <th scope="col">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {items.map(
                  (inc: {
                    id: number;
                    tracking_code: string;
                    resident_name: string;
                    apartment_code: string;
                    description: string;
                    effective_incident_types: string[];
                    effective_multiplicity: string;
                    effective_priority: string;
                    routing_mode: string;
                    status: string;
                    assigned_department_name?: string;
                  }) => (
                    <tr key={inc.id}>
                      <td>
                        <strong className="tabular">{inc.tracking_code}</strong>
                      </td>
                      <td>
                        {inc.resident_name}
                        <br />
                        <small style={{ color: 'var(--sr-text-muted)' }}>{inc.apartment_code}</small>
                      </td>
                      <td style={{ maxWidth: 300 }}>
                        {inc.description.slice(0, 95)}
                        {inc.description.length > 95 ? '...' : ''}
                      </td>
                      <td>
                        {(inc.effective_incident_types || []).map((t) => (
                          <span key={t} className="badge badge-blue" style={{ marginRight: 4, marginBottom: 3 }}>
                            {INCIDENT_TYPE_VI[t] || t}
                          </span>
                        ))}
                        <div>
                          <small style={{ color: 'var(--sr-text-muted)' }}>
                            {MULTIPLICITY_VI[inc.effective_multiplicity] || inc.effective_multiplicity || '—'}
                          </small>
                        </div>
                      </td>
                      <td>
                        <span className={priorityBadgeClass(inc.effective_priority)}>
                          {PRIORITY_VI[inc.effective_priority] || 'Chưa rõ'}
                        </span>
                      </td>
                      <td>
                        <span className="badge badge-purple">
                          {ROUTING_MODE_VI[inc.routing_mode] || inc.routing_mode}
                        </span>
                        {inc.assigned_department_name && (
                          <div>
                            <small style={{ color: 'var(--sr-text-muted)' }}>{inc.assigned_department_name}</small>
                          </div>
                        )}
                      </td>
                      <td>
                        <span className={statusBadgeClass(inc.status)}>{STATUS_VI[inc.status] || inc.status}</span>
                      </td>
                      <td>
                        <Link className="btn btn-secondary btn-sm" to={`/incidents/${inc.id}`}>
                          Chi tiết
                        </Link>
                      </td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          </div>
        )}

        <PaginationBar page={page} pageSize={15} total={total} unitLabel="phản ánh" onPageChange={setPage} />
      </div>
    </div>
  );
};
