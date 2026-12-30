import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { LoadingSkeleton, PageHeader, SuccessBanner } from '@/components/ui';
import { api } from '@/services/apiClient';

export const BuildingsApartmentsPage: React.FC = () => {
  const qc = useQueryClient();
  const [bCode, setBCode] = useState('');
  const [bName, setBName] = useState('');
  const [bAddr, setBAddr] = useState('');
  const [msg, setMsg] = useState<string | null>(null);

  const { data: bData } = useQuery({ queryKey: ['buildings'], queryFn: async () => (await api.get('/buildings')).data });
  const { data: aData, isLoading } = useQuery({
    queryKey: ['apartments'],
    queryFn: async () => (await api.get('/apartments?page_size=100')).data,
  });

  const createBldMut = useMutation({
    mutationFn: async () => (await api.post('/buildings', { code: bCode, name: bName, address: bAddr, total_floors: 12 })).data,
    onSuccess: () => {
      setBCode('');
      setBName('');
      setBAddr('');
      setMsg('Đã thêm tòa nhà mới thành công.');
      qc.invalidateQueries({ queryKey: ['buildings'] });
    },
  });

  const updateAptMut = useMutation({
    mutationFn: async ({ id, occupancy_status }: { id: number; occupancy_status: string }) =>
      (await api.patch(`/apartments/${id}`, { occupancy_status })).data,
    onSuccess: () => {
      setMsg('Đã cập nhật trạng thái sử dụng căn hộ.');
      qc.invalidateQueries({ queryKey: ['apartments'] });
    },
  });

  return (
    <div>
      <PageHeader
        title="Quản lý căn hộ"
        subtitle="Danh sách tòa nhà, tầng, căn hộ, chủ hộ, người thuê và tình trạng sử dụng."
      />
      {msg && <SuccessBanner message={msg} />}

      <div className="card">
        <h2>Thêm tòa nhà mới</h2>
        <div className="form-row">
          <input className="input" aria-label="Mã tòa nhà" placeholder="Mã tòa (VD: TOA-C)" value={bCode} onChange={(e) => setBCode(e.target.value)} />
          <input className="input" aria-label="Tên tòa nhà" placeholder="Tên tòa nhà" value={bName} onChange={(e) => setBName(e.target.value)} />
          <input className="input" aria-label="Địa chỉ tòa nhà" placeholder="Địa chỉ" value={bAddr} onChange={(e) => setBAddr(e.target.value)} />
          <button
            type="button"
            className="btn btn-primary"
            disabled={!bCode || !bName || !bAddr || createBldMut.isPending}
            onClick={() => createBldMut.mutate()}
          >
            + Thêm tòa nhà
          </button>
        </div>
      </div>

      <div className="grid-4">
        {(bData?.items || []).map(
          (b: { id: number; code: string; name: string; address: string; apartment_count: number; total_floors: number }) => (
            <div key={b.id} className="card" style={{ marginBottom: 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <strong>{b.name}</strong>
                <span className="badge badge-blue">{b.code}</span>
              </div>
              <p style={{ fontSize: 13, color: 'var(--sr-text-muted)', margin: '8px 0' }}>{b.address}</p>
              <small className="tabular" style={{ color: 'var(--sr-text-secondary)' }}>
                {b.total_floors} tầng · {b.apartment_count} căn hộ
              </small>
            </div>
          )
        )}
      </div>

      <div className="card">
        <h2>Danh sách căn hộ ({aData?.total || 0})</h2>
        {isLoading ? (
          <LoadingSkeleton rows={4} />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Mã căn hộ</th>
                  <th scope="col">Tòa / Tầng</th>
                  <th scope="col">Diện tích</th>
                  <th scope="col">Chủ hộ / Người thuê</th>
                  <th scope="col">Trạng thái sử dụng</th>
                </tr>
              </thead>
              <tbody>
                {(aData?.items || []).map(
                  (a: {
                    id: number;
                    code: string;
                    building_name: string;
                    floor_label: string;
                    area_sqm: number;
                    bedrooms: number;
                    owner_name?: string;
                    tenant_name?: string;
                    occupancy_status: string;
                  }) => (
                    <tr key={a.id}>
                      <td>
                        <strong className="tabular">{a.code}</strong>
                      </td>
                      <td>
                        {a.building_name} · {a.floor_label}
                      </td>
                      <td className="tabular">
                        {a.area_sqm} m² ({a.bedrooms} PN)
                      </td>
                      <td>
                        Chủ: {a.owner_name || '—'}
                        {a.tenant_name ? ` · Thuê: ${a.tenant_name}` : ''}
                      </td>
                      <td>
                        <select
                          className="select"
                          aria-label={`Trạng thái căn hộ ${a.code}`}
                          style={{ width: 150 }}
                          value={a.occupancy_status}
                          onChange={(e) => updateAptMut.mutate({ id: a.id, occupancy_status: e.target.value })}
                        >
                          <option value="occupied">Đang ở</option>
                          <option value="vacant">Trống</option>
                          <option value="maintenance">Bảo trì</option>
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
