"""Authoritative Backend SLA Countdown & Deadline Evaluation Service (Mục 21–23).

Official SLA durations verified from existing business rules (`incidents.py`):
- emergency (Khẩn cấp)  : 2 giờ   (cảnh báo sắp đến hạn khi còn <= 30 phút)
- high      (Cao)       : 8 giờ   (cảnh báo sắp đến hạn khi còn <= 2 giờ)
- medium    (Trung bình): 24 giờ  (cảnh báo sắp đến hạn khi còn <= 4 giờ)
- low       (Thấp)      : 48 giờ  (cảnh báo sắp đến hạn khi còn <= 6 giờ)

Rules:
- All timestamps stored and evaluated in timezone-aware UTC; frontend displays in Asia/Ho_Chi_Minh (vi-VN).
- Clock NEVER resets on login, page refresh, employee reassignment, or department transfer.
- Priority change recalculates `due_at` from original `sla_started_at` (never from `now`) and logs prior breach state.
- Completion stops the clock permanently at `completed_at` / `resolved_at` (completed_on_time vs completed_late).
- Cancelled items stop counting down (`cancelled`).
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from app.core.security import utcnow


SLA_HOURS_BY_PRIORITY: Dict[str, int] = {
    "emergency": 2,
    "high": 8,
    "medium": 24,
    "low": 48,
}

SLA_WARN_SECONDS_BY_PRIORITY: Dict[str, int] = {
    "emergency": 30 * 60,     # 30 phút (25% của 2h)
    "high": 2 * 3600,         # 2 giờ (25% của 8h)
    "medium": 4 * 3600,       # 4 giờ
    "low": 6 * 3600,          # 6 giờ
}


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_sla_hours(priority: Optional[str]) -> int:
    return SLA_HOURS_BY_PRIORITY.get((priority or "medium").lower(), 24)


def compute_due_at(sla_started_at: datetime, priority: Optional[str], override_hours: Optional[int] = None) -> datetime:
    start_utc = ensure_utc(sla_started_at)
    assert start_utc is not None
    hrs = override_hours if (override_hours is not None and override_hours >= 1) else get_sla_hours(priority)
    return start_utc + timedelta(hours=hrs)


def format_duration_vi(total_seconds: int) -> str:
    sec = max(0, int(total_seconds))
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days > 0:
        return f"{days} ngày {hours:02d} giờ {minutes:02d} phút"
    if hours > 0:
        return f"{hours:02d} giờ {minutes:02d} phút"
    if minutes > 0:
        return f"{minutes:02d} phút"
    return "dưới 01 phút"


def compute_sla_snapshot(
    *,
    priority: Optional[str],
    sla_started_at: Optional[datetime],
    due_at: Optional[datetime],
    status: str,
    completed_at: Optional[datetime] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Compute authoritative SLA state using server UTC time (injectable `now` for deterministic tests)."""
    now_utc = ensure_utc(now) or utcnow()
    start_utc = ensure_utc(sla_started_at)
    due_utc = ensure_utc(due_at)
    comp_utc = ensure_utc(completed_at)
    prio = (priority or "medium").lower()
    sla_hours = get_sla_hours(prio)
    warn_sec = SLA_WARN_SECONDS_BY_PRIORITY.get(prio, 4 * 3600)

    base: Dict[str, Any] = {
        "server_time": now_utc.isoformat(),
        "sla_duration_hours": sla_hours,
        "sla_started_at": start_utc.isoformat() if start_utc else None,
        "due_at": due_utc.isoformat() if due_utc else None,
        "completed_at": comp_utc.isoformat() if comp_utc else None,
        "remaining_seconds": None,
        "overdue_seconds": None,
        "is_overdue": False,
        "is_emergency_urgent": False,
    }

    if status == "cancelled":
        return {
            **base,
            "sla_status": "cancelled",
            "sla_label_vi": "Đã hủy — dừng tính thời hạn",
        }

    if status in ("completed", "resolved", "closed"):
        if due_utc is None:
            return {
                **base,
                "sla_status": "completed_on_time",
                "sla_label_vi": "Đã hoàn thành",
            }
        finish_utc = comp_utc or now_utc
        delta = int((finish_utc - due_utc).total_seconds())
        if delta <= 0:
            return {
                **base,
                "sla_status": "completed_on_time",
                "sla_label_vi": "Hoàn thành đúng hạn",
                "remaining_seconds": -delta,
            }
        return {
            **base,
            "sla_status": "completed_late",
            "sla_label_vi": f"Hoàn thành trễ {format_duration_vi(delta)}",
            "overdue_seconds": delta,
        }

    if due_utc is None:
        return {
            **base,
            "sla_status": "not_started",
            "sla_label_vi": "Chưa bắt đầu tính thời hạn xử lý",
            "is_emergency_urgent": prio == "emergency",
        }

    diff_sec = int((due_utc - now_utc).total_seconds())
    is_em = prio == "emergency"
    if diff_sec < 0:
        ov = -diff_sec
        return {
            **base,
            "sla_status": "overdue",
            "sla_label_vi": f"Quá hạn {format_duration_vi(ov)}",
            "overdue_seconds": ov,
            "is_overdue": True,
            "is_emergency_urgent": is_em,
        }
    if diff_sec == 0:
        return {
            **base,
            "sla_status": "due_now",
            "sla_label_vi": "Đến hạn xử lý",
            "remaining_seconds": 0,
            "is_emergency_urgent": is_em,
        }
    if diff_sec <= warn_sec:
        return {
            **base,
            "sla_status": "due_soon",
            "sla_label_vi": f"Sắp đến hạn · Còn {format_duration_vi(diff_sec)}",
            "remaining_seconds": diff_sec,
            "is_emergency_urgent": is_em,
        }
    return {
        **base,
        "sla_status": "on_track",
        "sla_label_vi": f"Còn {format_duration_vi(diff_sec)}",
        "remaining_seconds": diff_sec,
        "is_emergency_urgent": is_em,
    }
