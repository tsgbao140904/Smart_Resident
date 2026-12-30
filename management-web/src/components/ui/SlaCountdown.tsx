import React, { useEffect, useMemo, useState } from 'react';
import { formatDurationVi, formatVnDateTime } from '@/utils/labels';

export interface SlaSnapshot {
  server_time?: string | null;
  sla_duration_hours?: number | null;
  sla_started_at?: string | null;
  due_at?: string | null;
  completed_at?: string | null;
  sla_status?: string | null;
  sla_label_vi?: string | null;
  remaining_seconds?: number | null;
  overdue_seconds?: number | null;
  is_overdue?: boolean;
  is_emergency_urgent?: boolean;
}

const WARN_SEC: Record<string, number> = {
  emergency: 30 * 60,
  high: 2 * 3600,
  medium: 4 * 3600,
  low: 6 * 3600,
};

interface Props {
  sla?: SlaSnapshot | null;
  priority?: string | null;
  status?: string | null;
  compact?: boolean;
}

export const SlaCountdown: React.FC<Props> = ({ sla, priority, status, compact = false }) => {
  // Capture server-client clock skew once per snapshot so device clock drift cannot break deadlines
  const clockOffsetMs = useMemo(() => {
    if (!sla?.server_time) return 0;
    const srv = Date.parse(sla.server_time);
    return Number.isFinite(srv) ? srv - Date.now() : 0;
  }, [sla?.server_time]);

  const [tick, setTick] = useState(0);

  const isTerminal =
    status === 'completed' ||
    status === 'resolved' ||
    status === 'closed' ||
    status === 'cancelled' ||
    sla?.sla_status === 'completed_on_time' ||
    sla?.sla_status === 'completed_late' ||
    sla?.sla_status === 'cancelled' ||
    sla?.sla_status === 'not_started';

  useEffect(() => {
    if (isTerminal || !sla?.due_at) return;
    const id = window.setInterval(() => setTick((t) => t + 1), 30_000);
    return () => window.clearInterval(id);
  }, [isTerminal, sla?.due_at]);

  if (!sla) {
    return <span className="badge badge-gray">Chưa có thông tin thời hạn</span>;
  }

  let effectiveStatus = sla.sla_status || 'not_started';
  let label = sla.sla_label_vi || 'Chưa bắt đầu tính thời hạn xử lý';

  if (!isTerminal && sla.due_at) {
    const dueMs = Date.parse(sla.due_at);
    const nowServerMs = Date.now() + clockOffsetMs + tick * 0;
    if (Number.isFinite(dueMs)) {
      const diffSec = Math.floor((dueMs - nowServerMs) / 1000);
      const warnSec = WARN_SEC[(priority || 'medium').toLowerCase()] ?? 4 * 3600;
      if (diffSec < 0) {
        effectiveStatus = 'overdue';
        label = `Quá hạn ${formatDurationVi(-diffSec)}`;
      } else if (diffSec === 0) {
        effectiveStatus = 'due_now';
        label = 'Đến hạn xử lý';
      } else if (diffSec <= warnSec) {
        effectiveStatus = 'due_soon';
        label = `Sắp đến hạn · Còn ${formatDurationVi(diffSec)}`;
      } else {
        effectiveStatus = 'on_track';
        label = `Còn ${formatDurationVi(diffSec)}`;
      }
    }
  }

  const badgeClass = (() => {
    switch (effectiveStatus) {
      case 'overdue':
      case 'completed_late':
        return 'badge badge-red';
      case 'due_soon':
      case 'due_now':
        return 'badge badge-amber';
      case 'on_track':
        return 'badge badge-blue';
      case 'completed_on_time':
        return 'badge badge-green';
      default:
        return 'badge badge-gray';
    }
  })();

  if (compact) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        {sla.is_emergency_urgent && !isTerminal && (
          <span className="badge badge-red">KHẨN CẤP · Xử lý ngay</span>
        )}
        <span className={`${badgeClass} tabular`}>{label}</span>
        {sla.due_at && (
          <small className="tabular" style={{ color: 'var(--sr-text-muted)', fontSize: 11.5 }}>
            Hạn: {formatVnDateTime(sla.due_at)} ({sla.sla_duration_hours || 24} giờ)
          </small>
        )}
      </div>
    );
  }

  return (
    <div
      style={{
        padding: '10px 12px',
        borderRadius: 8,
        border: '1px solid var(--sr-border)',
        background: effectiveStatus === 'overdue' ? '#FEF2F2' : 'var(--sr-surface-subtle)',
        fontSize: 12.5,
      }}
    >
      {sla.is_emergency_urgent && !isTerminal && (
        <div style={{ color: '#B91C1C', fontWeight: 700, marginBottom: 4 }}>
          Sự cố khẩn cấp — Cần xử lý ngay lập tức, không trì hoãn đến hết thời hạn.
        </div>
      )}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <span className={`${badgeClass} tabular`}>{label}</span>
        {sla.sla_duration_hours && (
          <span style={{ color: 'var(--sr-text-secondary)' }}>
            Thời hạn quy định: <strong>{sla.sla_duration_hours} giờ</strong>
          </span>
        )}
      </div>
      <div className="tabular" style={{ marginTop: 6, color: 'var(--sr-text-muted)', display: 'flex', gap: 14, flexWrap: 'wrap' }}>
        {sla.sla_started_at && <span>Bắt đầu: {formatVnDateTime(sla.sla_started_at)}</span>}
        {sla.due_at && <span>Hạn xử lý: {formatVnDateTime(sla.due_at)}</span>}
        {sla.completed_at && <span>Hoàn thành: {formatVnDateTime(sla.completed_at)}</span>}
      </div>
    </div>
  );
};
