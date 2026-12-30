import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { EmptyState, LoadingSkeleton, PageHeader, PaginationBar, SuccessBanner } from '@/components/ui';
import { api } from '@/services/apiClient';

export const ResidentsPage: React.FC = () => {
  const qc = useQueryClient();
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [form, setForm] = useState({
    username: '',
    email: '',
    phone: '',
    full_name: '',
    password: '',
    resident_code: '',
    apartment_id: '',
  });
  const [msg, setMsg] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ['residents', search, page],
    queryFn: async () => {
      const qs = new URLSearchParams({ page: String(page), page_size: '15' });
      if (search.trim()) qs.set('search', search.trim());
      return (await api.get(`/residents?${qs.toString()}`)).data;
    },
  });
  const { data: apts } = useQuery({
    queryKey: ['apartments-select'],
    queryFn: async () => (await api.get('/apartments?page_size=100')).data,
  });

  const createMut = useMutation({
    mutationFn: async () => (await api.post('/residents', { ...form, apartment_id: Number(form.apartment_id) })).data,
    onSuccess: () => {
      setForm({ username: '', email: '', phone: '', full_name: '', password: '', resident_code: '', apartment_id: '' });
      setMsg('Đã tạo hồ sơ cư dân mới thành công.');
      qc.invalidateQueries({ queryKey: ['residents'] });
    },
  });

  const statusMut = useMutation({
    mutationFn: async ({ id, status }: { id: number; status: string }) =>
      (await api.patch(`/residents/${id}`, { status, reason: `Cập nhật trạng thái ${status}` })).data,
    onSuccess: () => {
      setMsg('Đã cập nhật trạng thái cư trú.');
      qc.invalidateQueries({ queryKey: ['residents'] });
    },
  });

  const items = data?.items || [];

  return (
    <div>
      <PageHeader
        title="Quản lý Hồ sơ Cư dân & Hộ gia đình"
        subtitle="Quản lý danh sách cư dân, thông tin liên hệ và trạng thái cư trú theo căn hộ."
      />
      {msg && <SuccessBanner message={msg} />}

      <div className="card">
        <h2>Thêm hồ sơ cư dân mới</h2>
        <div className="form-row">
          <input className="input" aria-label="Mã cư dân" placeholder="Mã cư dân (CD-...)" value={form.resident_code} onChange={(e) => setForm({ ...form, resident_code: e.target.value })} />
          <input className="input" aria-label="Họ và tên cư dân" placeholder="Họ và tên" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          <input className="input" aria-label="Tên đăng nhập cư dân" placeholder="Tên đăng nhập" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
          <input className="input" aria-label="Email cư dân" placeholder="Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </div>
        <div className="form-row">
          <input className="input" aria-label="Số điện thoại cư dân" placeholder="Số điện thoại" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
          <input className="input" aria-label="Mật khẩu tài khoản" type="password" placeholder="Mật khẩu (>= 8 ký tự)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <select className="select" aria-label="Chọn căn hộ" value={form.apartment_id} onChange={(e) => setForm({ ...form, apartment_id: e.target.value })}>
            <option value="">Chọn căn hộ...</option>
            {(apts?.items || []).map((a: { id: number; code: string; building_name: string }) => (
              <option key={a.id} value={a.id}>
                {a.code} ({a.building_name})
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn-primary"
            disabled={!form.username || !form.email || !form.full_name || form.password.length < 8 || !form.apartment_id || createMut.isPending}
            onClick={() => createMut.mutate()}
          >
            + Tạo hồ sơ cư dân
          </button>
        </div>
      </div>

      <div className="card">
        <div className="toolbar">
          <input
            className="input"
            aria-label="Tìm kiếm cư dân"
            placeholder="Tìm tên, mã cư dân, căn hộ, SĐT..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
        {isLoading ? (
          <LoadingSkeleton rows={4} />
        ) : items.length === 0 ? (
          <EmptyState message="Không tìm thấy hồ sơ cư dân phù hợp." />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Mã CD</th>
                  <th scope="col">Họ tên / Tài khoản</th>
                  <th scope="col">Liên hệ</th>
                  <th scope="col">Căn hộ / Vai trò</th>
                  <th scope="col">Trạng thái cư trú</th>
                </tr>
              </thead>
              <tbody>
                {items.map(
                  (r: {
                    id: number;
                    resident_code: string;
                    full_name: string;
                    username: string;
                    email: string;
                    phone?: string;
                    apartment_code: string;
                    building_name: string;
                    residency_type: string;
                    status: string;
                  }) => (
                    <tr key={r.id}>
                      <td>
                        <strong className="tabular">{r.resident_code}</strong>
                      </td>
                      <td>
                        {r.full_name}
                        <br />
                        <small style={{ color: 'var(--sr-text-muted)' }}>@{r.username}</small>
                      </td>
                      <td>
                        {r.phone || '—'}
                        <br />
                        <small style={{ color: 'var(--sr-text-muted)' }}>{r.email}</small>
                      </td>
                      <td>
                        <strong>{r.apartment_code}</strong> ({r.building_name})
                        <br />
                        <small style={{ color: 'var(--sr-text-muted)' }}>{r.residency_type}</small>
                      </td>
                      <td>
                        <select
                          className="select"
                          aria-label={`Trạng thái cư trú ${r.resident_code}`}
                          style={{ width: 145 }}
                          value={r.status}
                          onChange={(e) => statusMut.mutate({ id: r.id, status: e.target.value })}
                        >
                          <option value="active">Đang cư trú</option>
                          <option value="moved_out">Đã chuyển đi</option>
                          <option value="suspended">Tạm khóa</option>
                        </select>
                      </td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          </div>
        )}
        <PaginationBar page={page} pageSize={15} total={data?.total || 0} unitLabel="cư dân" onPageChange={setPage} />
      </div>
    </div>
  );
};
