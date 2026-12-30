export interface AuthUser {
  id: number;
  username: string;
  email: string;
  phone?: string;
  full_name: string;
  role: 'manager' | 'employee' | 'admin' | 'resident';
  role_name?: string;
  managed_building_ids?: number[];
  employee?: {
    id: number;
    employee_code: string;
    department_id: number;
    department_name: string;
    department_ai_label?: string;
    job_title: string;
  };
}
