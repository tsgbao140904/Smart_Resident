/** Centralized Vietnamese labels, SLA rules & Asia/Ho_Chi_Minh formatters (Mục 12, 14, 20, 21) */

export const SLA_HOURS_BY_PRIORITY: Record<string, number> = {
  emergency: 2,
  high: 8,
  medium: 24,
  low: 48,
};

export const SLA_STATUS_FILTER_OPTIONS = [
  { value: '', label: 'Tất cả thời hạn' },
  { value: 'on_track', label: 'Chưa đến hạn' },
  { value: 'due_soon', label: 'Sắp đến hạn' },
  { value: 'overdue', label: 'Quá hạn' },
  { value: 'completed_on_time', label: 'Hoàn thành đúng hạn' },
  { value: 'completed_late', label: 'Hoàn thành trễ hạn' },
];

export const INCIDENT_TYPE_VI: Record<string, string> = {
  electricity: 'Điện',
  water: 'Nước',
  elevator: 'Thang máy',
  sanitation: 'Vệ sinh',
};

export const PRIORITY_VI: Record<string, string> = {
  low: 'Thấp',
  medium: 'Trung bình',
  high: 'Cao',
  emergency: 'Khẩn cấp',
};

export const MULTIPLICITY_VI: Record<string, string> = {
  single: 'Một sự cố',
  multiple: 'Nhiều sự cố độc lập',
  insufficient: 'Thiếu thông tin',
  none: 'Không có sự cố / Ngoài phạm vi',
};

export const DEPT_AI_LABEL_VI: Record<string, string> = {
  electrical: 'Kỹ thuật Điện',
  plumbing: 'Cấp thoát nước',
  elevator_vendor: 'Bảo trì Thang máy',
  janitorial: 'Vệ sinh Môi trường',
  site_operations: 'Vận hành Tòa nhà',
  safety_response: 'An ninh & PCCC',
};

export const ROUTING_MODE_VI: Record<string, string> = {
  auto_route: 'Tự động phân công',
  manual_bql: 'Chờ Ban quản lý xem xét',
  ai_unavailable: 'Chờ kiểm tra thủ công',
  pending: 'Đang tiếp nhận',
};

export const AI_REASON_VI: Record<string, string> = {
  single_incident_high_confidence: 'Một sự cố rõ ràng — đủ điều kiện phân công tự động',
  single_incident_subgroup_verified: 'Một sự cố rõ ràng — đủ điều kiện phân công tự động',
  accepted_single_high_confidence: 'Một sự cố rõ ràng — đủ điều kiện phân công tự động',
  multi_incident_mandatory_manual: 'Phát hiện nhiều sự cố độc lập — cần Ban quản lý phân tách và phân công',
  multi_incident_policy: 'Phát hiện nhiều sự cố độc lập — cần Ban quản lý phân tách và phân công',
  multiple_incidents_detected: 'Phát hiện nhiều sự cố độc lập — cần Ban quản lý phân tách và phân công',
  insufficient_or_oos_manual: 'Nội dung chưa đủ thông tin hoặc ngoài phạm vi sự cố kỹ thuật',
  insufficient_info_policy: 'Nội dung chưa đủ thông tin — cần xác minh thêm',
  out_of_scope_policy: 'Ngoài phạm vi sự cố kỹ thuật tòa nhà',
  empty_department_manual: 'Chưa xác định rõ bộ phận phụ trách phù hợp',
  layer1_evidence_or_relation_multi_reject: 'Có dấu hiệu nhiều sự cố — chuyển Ban quản lý xem xét',
  layer2_cross_head_disagreement_reject: 'Thông tin sự cố và bộ phận chưa thống nhất — cần Ban quản lý kiểm tra',
  cross_head_disagreement_reject: 'Thông tin sự cố và bộ phận chưa thống nhất — cần Ban quản lý kiểm tra',
  layer3_high_entropy_reject: 'Nội dung phản ánh chưa đủ rõ ràng — cần Ban quản lý xác nhận',
  layer4_ood_shift_reject: 'Tình huống ít gặp — chuyển Ban quản lý kiểm tra trực tiếp',
  layer5_subgroup_learned_risk_reject: 'Chưa đủ độ chắc chắn để tự động phân công — cần Ban quản lý xác nhận',
  layer6_conformal_ambiguous_set_reject: 'Có nhiều khả năng phân loại — cần Ban quản lý lựa chọn',
  low_confidence_reject: 'Độ chắc chắn chưa cao — cần Ban quản lý xác nhận',
  input_exceeds_max_tokens_manual: 'Nội dung phản ánh dài — chuyển Ban quản lý đọc trực tiếp',
  ai_unavailable: 'Hệ thống phân loại tự động tạm gián đoạn — chuyển kiểm tra thủ công',
  manual_bql: 'Chuyển Ban quản lý xem xét điều phối',
};

export const STATUS_VI: Record<string, string> = {
  received: 'Đã tiếp nhận',
  pending_classification: 'Chờ phân loại',
  classified: 'Đã phân loại',
  pending_manager_review: 'Chờ xem xét',
  assigned: 'Đã phân công',
  accepted: 'Nhân viên đã tiếp nhận',
  in_progress: 'Đang xử lý',
  waiting_for_info: 'Chờ bổ sung thông tin',
  transfer_requested: 'Yêu cầu điều chuyển',
  resolved: 'Đã hoàn thành',
  completed: 'Đã hoàn thành',
  closed: 'Đã đóng',
  cancelled: 'Đã hủy',
  reopen_requested: 'Yêu cầu kiểm tra lại',
};

export function formatDurationVi(totalSeconds: number): string {
  const sec = Math.max(0, Math.floor(totalSeconds));
  const days = Math.floor(sec / 86400);
  const hours = Math.floor((sec % 86400) / 3600);
  const mins = Math.floor((sec % 3600) / 60);
  const hh = String(hours).padStart(2, '0');
  const mm = String(mins).padStart(2, '0');
  if (days > 0) return `${days} ngày ${hh} giờ ${mm} phút`;
  if (hours > 0) return `${hh} giờ ${mm} phút`;
  if (mins > 0) return `${mm} phút`;
  return 'dưới 01 phút';
}

export function formatVnDateTime(iso?: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  const parts = new Intl.DateTimeFormat('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value || '';
  return `${get('hour')}:${get('minute')} ngày ${get('day')}/${get('month')}/${get('year')}`;
}

export function priorityBadgeClass(priority?: string | null): string {
  switch (priority) {
    case 'emergency': return 'badge badge-red';
    case 'high': return 'badge badge-amber';
    case 'medium': return 'badge badge-blue';
    case 'low': return 'badge badge-green';
    default: return 'badge badge-gray';
  }
}

export function statusBadgeClass(st?: string | null): string {
  switch (st) {
    case 'pending_manager_review':
    case 'waiting_for_info':
    case 'transfer_requested':
    case 'reopen_requested':
      return 'badge badge-amber';
    case 'resolved':
    case 'completed':
    case 'closed':
      return 'badge badge-green';
    case 'assigned':
    case 'accepted':
    case 'in_progress':
      return 'badge badge-blue';
    default:
      return 'badge badge-gray';
  }
}
