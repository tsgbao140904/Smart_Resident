"""Authentication, Role-Based Access Control (RBAC), Resource-level Authorization & Audit helpers."""

from typing import Any, Dict, Iterable, List, Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_token
from app.db.session import get_db
from app.models.entities import (
    AuditLog,
    Employee,
    Incident,
    Notification,
    NotificationRecipient,
    Resident,
    User,
    WorkOrder,
)


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Chưa đăng nhập")
    payload = decode_token(credentials.credentials, expected_type="access")
    user_id = int(payload["sub"])
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tài khoản không tồn tại hoặc đã bị khóa")
    return user


def require_roles(*allowed_roles: str):
    def _dep(current_user: User = Depends(get_current_user)) -> User:
        role_code = current_user.role.code if current_user.role else ""
        if role_code not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền thực hiện chức năng này.",
            )
        return current_user
    return _dep


def get_manager_building_ids(user: User) -> Optional[List[int]]:
    """Returns allowed building IDs for Building Manager, or None for Admin (unrestricted)."""
    role = user.role.code
    if role == "admin":
        return None
    if role == "manager":
        return list(user.managed_building_ids or [])
    return []


def assert_building_scope(user: User, building_id: int) -> None:
    role = user.role.code
    if role == "admin":
        return
    if role == "manager":
        allowed = user.managed_building_ids or []
        if building_id not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn chỉ được truy cập dữ liệu thuộc tòa nhà trong phạm vi quản lý.",
            )
        return
    if role == "resident":
        if not user.resident or user.resident.apartment.building_id != building_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không thuộc phạm vi căn hộ của bạn.")
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền truy cập tòa nhà này.")


def assert_incident_access(user: User, incident: Incident, db: Session) -> None:
    """Strict Object-Level Authorization (OWASP API1 BOLA protection)."""
    role = user.role.code
    if role == "admin":
        return
    if role == "manager":
        assert_building_scope(user, incident.building_id)
        return
    if role == "resident":
        if not user.resident or incident.resident_id != user.resident.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn chỉ được xem phản ánh của chính mình.")
        return
    if role == "employee":
        if not user.employee:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tài khoản nhân viên chưa gắn bộ phận.")
        dept_id = user.employee.department_id
        # Employee can ONLY access incidents that have an active/assigned work order in their department!
        has_wo = (
            db.query(WorkOrder.id)
            .filter(WorkOrder.incident_id == incident.id, WorkOrder.department_id == dept_id)
            .first()
        )
        if not has_wo:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn chỉ được truy cập phản ánh liên quan đến công việc thuộc bộ phận mình.",
            )
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền truy cập phản ánh này.")


def assert_work_order_access(user: User, wo: WorkOrder) -> None:
    role = user.role.code
    if role == "admin":
        return
    if role == "manager":
        assert_building_scope(user, wo.incident.building_id)
        return
    if role == "employee":
        if not user.employee or wo.department_id != user.employee.department_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn chỉ được thao tác công việc thuộc bộ phận được phân công.",
            )
        if wo.assigned_employee_id is not None and wo.assigned_employee_id != user.employee.id:
            # Allow read within department, or restrict mutation cleanly in route handler
            pass
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền truy cập công việc này.")


def write_audit_log(
    db: Session,
    actor: Optional[User],
    action: str,
    entity_type: str,
    entity_id: Any = None,
    reason: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> AuditLog:
    ip = request.client.host if (request and request.client) else None
    merged_details = dict(details) if details is not None else {}
    req_id = getattr(request.state, "request_id", None) if request is not None else None
    if req_id and "request_id" not in merged_details:
        merged_details["request_id"] = req_id
    entry = AuditLog(
        actor_user_id=actor.id if actor else None,
        actor_role=actor.role.code if (actor and actor.role) else "system",
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        reason=reason,
        details=merged_details or None,
        ip_address=ip,
    )
    db.add(entry)
    return entry


def notify_users(
    db: Session,
    title: str,
    body: str,
    user_ids: Iterable[int],
    category: str = "incident_update",
    scope: str = "direct",
    building_id: Optional[int] = None,
    related_incident_id: Optional[int] = None,
    related_work_order_id: Optional[int] = None,
    created_by_user_id: Optional[int] = None,
) -> Notification:
    notif = Notification(
        title=title,
        body=body,
        category=category,
        scope=scope,
        building_id=building_id,
        related_incident_id=related_incident_id,
        related_work_order_id=related_work_order_id,
        created_by_user_id=created_by_user_id,
    )
    db.add(notif)
    db.flush()
    for uid in sorted(set(user_ids)):
        db.add(NotificationRecipient(notification_id=notif.id, user_id=uid, is_read=False))
    return notif


def get_managers_for_building(db: Session, building_id: int) -> List[int]:
    managers = (
        db.query(User)
        .filter(User.is_active.is_(True))
        .all()
    )
    ids = []
    for u in managers:
        if u.role and u.role.code == "manager" and building_id in (u.managed_building_ids or []):
            ids.append(u.id)
    return ids


def get_employees_for_department(db: Session, department_id: int) -> List[int]:
    emps = db.query(Employee).filter(Employee.department_id == department_id).all()
    return [e.user_id for e in emps if e.user and e.user.is_active]
