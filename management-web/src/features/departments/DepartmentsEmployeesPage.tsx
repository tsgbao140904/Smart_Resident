import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { PageHeader, SuccessBanner } from '@/components/ui';
import { api } from '@/services/apiClient';

export const DepartmentsEmployeesPage: React.FC = () => {
  const qc = useQueryClient();
  const [dCode, setDCode] = useState('');
  const [dName, setDName] = useState('');
  const [dHotline, setDHotline] = useState('');
  const [msg, setMsg] = useState<string | null>(null);

  const { data: dData } = useQuery({ queryKey: ['departments'], queryFn: async () => (await api.get('/departments')).data });
  const { data: eData } = useQuery({ queryKey: ['employees'], queryFn: async () => (await api.get('/employees')).data });

  const createDeptMut = useMutation({
    mutationFn: async () => (await api.post('/departments', { code: dCode, name: dName, hotline: dHotline })).data,
    onSuccess: () => {
      setDCode('');
      setDName('');
      setDHotline('');
      setMsg('Đã thêm bộ phận nghiệp vụ mới thành công.');
      qc.invalidateQueries({ queryKey: ['departments'] });
    },
  });

  return (
    <div>
      <PageHeader
        title="Bộ phận xử lý"
        subtitle="Quản lý các bộ phận chuyên môn, tài khoản nhân viên cá nhân và khối lượng công việc được giao."
      />
      {msg && <SuccessBanner message={msg} />}

      <div className="card">
        <h2>Danh sách Bộ phận ({dData?.total || 0})</h2>
        <div className="form-row">
          <input className="input" aria-label="Mã bộ phận" placeholder="Mã bộ phận (VD: DEPT_LANDSCAPE)" value={dCode} onChange={(e) => setDCode(e.target.value)} />
          <input className="input" aria-label="Tên bộ phận" placeholder="Tên bộ phận nghiệp vụ" value={dName} onChange={(e) => setDName(e.target.value)} />
          <input className="input" aria-label="Đường dây nóng" placeholder="Hotline" value={dHotline} onChange={(e) => setDHotline(e.target.value)} />
          <button type="button" className="btn btn-primary" disabled={!dCode || !dName || createDeptMut.isPending} onClick={() => createDeptMut.mutate()}>
            + Thêm bộ phận
          </button>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Mã</th>
                <th scope="col">Tên bộ phận</th>
                <th scope="col">Chế độ điều phối</th>
                <th scope="col">Hotline</th>
                <th scope="col">Nhân sự</th>
                <th scope="col">CV đang mở</th>
              </tr>
            </thead>
            <tbody>
              {(dData?.items || []).map(
                (d: {
                  id: number;
                  code: string;
                  name: string;
                  ai_label?: string;
                  hotline?: string;
                  employee_count: number;
                  active_work_orders: number;
                }) => (
                  <tr key={d.id}>
                    <td>
                      <strong className="tabular">{d.code}</strong>
                    </td>
                    <td>{d.name}</td>
                    <td>
                      {d.ai_label ? (
                        <span className="badge badge-blue">Hỗ trợ tự động</span>
                      ) : (
                        <span className="badge badge-gray">Điều phối thủ công</span>
                      )}
                    </td>
                    <td className="tabular">{d.hotline || '—'}</td>
                    <td className="tabular">{d.employee_count}</td>
                    <td className="tabular">{d.active_work_orders}</td>
                  </tr>
                )
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h2>Danh sách Nhân viên ({eData?.total || 0})</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Mã NV</th>
                <th scope="col">Họ tên</th>
                <th scope="col">Bộ phận</th>
                <th scope="col">Chức danh</th>
                <th scope="col">Đang làm / Đã xong</th>
              </tr>
            </thead>
            <tbody>
              {(eData?.items || []).map(
                (e: {
                  id: number;
                  employee_code: string;
                  full_name: string;
                  department_name: string;
                  job_title: string;
                  active_work_orders: number;
                  completed_work_orders: number;
                }) => (
                  <tr key={e.id}>
                    <td>
                      <strong className="tabular">{e.employee_code}</strong>
                    </td>
                    <td>{e.full_name}</td>
                    <td>{e.department_name}</td>
                    <td>{e.job_title}</td>
                    <td className="tabular">
                      {e.active_work_orders} / {e.completed_work_orders}
                    </td>
                  </tr>
                )
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
