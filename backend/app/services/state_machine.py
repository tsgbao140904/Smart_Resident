"""Strict Incident Lifecycle State Machine & Multi-Work-Order Completion Invariant."""

from fastapi import HTTPException, status


INCIDENT_STATES = (
    "received",                # Tiếp nhận
    "pending_classification",  # Chờ phân loại
    "classified",              # Đã phân loại
    "pending_manager_review",  # Chờ Ban quản lý xem xét
    "assigned",                # Đã phân công
    "in_progress",             # Đang xử lý
    "waiting_for_info",        # Chờ bổ sung thông tin
    "resolved",                # Hoàn thành xử lý
    "closed",                  # Đóng phản ánh
    "reopen_requested",        # Yêu cầu kiểm tra lại
)

INCIDENT_STATE_LABELS_VI = {
    "received": "Tiếp nhận",
    "pending_classification": "Chờ phân loại",
    "classified": "Đã phân loại",
    "pending_manager_review": "Chờ Ban quản lý xem xét",
    "assigned": "Đã phân công",
    "in_progress": "Đang xử lý",
    "waiting_for_info": "Chờ bổ sung thông tin",
    "resolved": "Hoàn thành xử lý",
    "closed": "Đóng phản ánh",
    "reopen_requested": "Yêu cầu kiểm tra lại",
}

ALLOWED_INCIDENT_TRANSITIONS = {
    "received": {"pending_classification", "pending_manager_review"},
    "pending_classification": {"classified", "pending_manager_review"},
    "classified": {"assigned", "pending_manager_review"},
    "pending_manager_review": {"assigned", "waiting_for_info", "closed"},
    "waiting_for_info": {"pending_manager_review", "assigned", "in_progress", "closed"},
    "assigned": {"in_progress", "pending_manager_review", "waiting_for_info"},
    "in_progress": {"resolved", "waiting_for_info", "assigned", "pending_manager_review"},
    "resolved": {"closed", "reopen_requested"},
    "reopen_requested": {"pending_manager_review", "assigned", "in_progress"},
    "closed": {"reopen_requested"},
}

WORK_ORDER_STATES = (
    "assigned",            # Đã phân công
    "accepted",            # Đã tiếp nhận
    "in_progress",         # Đang xử lý
    "transfer_requested",  # Yêu cầu điều chuyển
    "completed",           # Hoàn thành
    "cancelled",           # Đã hủy
)

ALLOWED_WORK_ORDER_TRANSITIONS = {
    "assigned": {"accepted", "in_progress", "transfer_requested", "cancelled"},
    "accepted": {"in_progress", "transfer_requested", "cancelled"},
    "in_progress": {"completed", "transfer_requested", "cancelled"},
    "transfer_requested": {"assigned", "accepted", "in_progress", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


def assert_incident_transition(current_status: str, target_status: str) -> None:
    if target_status == current_status:
        return
    allowed = ALLOWED_INCIDENT_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Chuyển trạng thái phản ánh không hợp lệ: '{current_status}' -> '{target_status}'.",
        )


def assert_work_order_transition(current_status: str, target_status: str) -> None:
    if target_status == current_status:
        return
    allowed = ALLOWED_WORK_ORDER_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Chuyển trạng thái công việc không hợp lệ: '{current_status}' -> '{target_status}'.",
        )


def compute_incident_status_from_work_orders(current_incident_status: str, work_order_statuses: list[str]) -> str:
    """Multi-Work-Order invariant: an incident is 'resolved' ONLY when all active (non-cancelled) work orders complete."""
    active = [s for s in work_order_statuses if s != "cancelled"]
    if not active:
        return current_incident_status
    if all(s == "completed" for s in active):
        return "resolved"
    if any(s in ("in_progress", "accepted", "completed") for s in active):
        return "in_progress"
    return "assigned"
