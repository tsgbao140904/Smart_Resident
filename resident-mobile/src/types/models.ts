export interface ResidentUser {
  id: number;
  username: string;
  email: string;
  phone?: string;
  full_name: string;
  role: string;
  resident?: {
    id: number;
    resident_code: string;
    apartment_id: number;
    apartment_code: string;
    building_id: number;
    building_name: string;
    floor_label: string;
    residency_type: string;
    emergency_contact?: string;
    status: string;
  };
}

export interface IncidentSummary {
  id: number;
  tracking_code: string;
  description: string;
  status: string;
  assigned_department_name?: string;
  created_at: string;
}

export interface NotificationItem {
  id: number;
  title: string;
  body: string;
  is_read: boolean;
  related_incident_id?: number;
  created_at: string;
}
