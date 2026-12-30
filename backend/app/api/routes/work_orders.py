"""Work Order Management & Department Employee Execution endpoints (/api/work-orders)."""

import uuid
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.deps import (
    assert_building_scope,
    assert_work_order_access,
    get_current_user,
    get_employees_for_department,
    get_manager_building_ids,
    get_managers_for_building,
    notify_users,
    require_roles,
    write_audit_log,
)
from app.core.security import utcnow
from app.db.session import get_db
from app.models.entities import (
    Department,
    Employee,
    Incident,
    StatusHistory,
    User,
    WorkAssignment,
    WorkOrder,
)
from app.schemas.dto import WorkOrderCreate, WorkOrderUpdate
from app.services.sla import compute_due_at, compute_sla_snapshot, get_sla_hours
from app.services.state_machine import (
    assert_work_order_transition,
    compute_incident_status_from_work_orders,
)


router = APIRouter(tags=["Work Orders"])


def _serialize_wo(wo: WorkOrder, now=None) -> dict:
    inc = wo.incident
    sla = compute_sla_snapshot(
        priority=wo.priority,
        sla_started_at=wo.created_at,
        due_at=wo.due_at,
        status=wo.status,
        completed_at=wo.completed_at,
        now=now,
    )
    return {
        "id": wo.id,
        "work_order_code": wo.work_order_code,
        "incident_id": wo.incident_id,
        "incident_tracking_code": inc.tracking_code if inc else None,
        "incident_description": inc.description if inc else None,
        "building_id": inc.building_id if inc else None,
        "building_name": inc.building.name if (inc and inc.building) else None,
        "apartment_code": inc.resident.apartment.code if (inc and inc.resident and inc.resident.apartment) else None,
        "floor_label": inc.floor_label if inc else None,
        "location_detail": inc.location_detail if inc else None,
        "department_id": wo.department_id,
        "department_name": wo.department.name if wo.department else None,
        "assigned_employee_id": wo.assigned_employee_id,
        "assigned_employee_name": wo.assigned_employee.user.full_name if (wo.assigned_employee and wo.assigned_employee.user) else None,
        "title": wo.title,
        "instructions": wo.instructions,
        "priority": wo.priority,
        "status": wo.status,
        "is_overdue": sla["is_overdue"],
        "sla": sla,
        "server_time": sla["server_time"],
        "sla_duration_hours": sla["sla_duration_hours"],
        "sla_started_at": sla["sla_started_at"],
        "sla_status": sla["sla_status"],
        "sla_label_vi": sla["sla_label_vi"],
        "remaining_seconds": sla["remaining_seconds"],
        "overdue_seconds": sla["overdue_seconds"],
        "resolution_summary": wo.resolution_summary,
        "due_at": wo.due_at.isoformat() if wo.due_at else None,
        "completed_at": wo.completed_at.isoformat() if wo.completed_at else None,
        "created_at": wo.created_at.isoformat() if wo.created_at else None,
        "updated_at": wo.updated_at.isoformat() if wo.updated_at else None,
    }


@router.get("/work-orders")
def list_work_orders(
    status_filter: Optional[str] = Query(None, alias="status"),
    sla_status: Optional[str] = Query(None),
    department_id: Optional[int] = None,
    priority: Optional[str] = None,
    mine_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(require_roles("manager", "employee", "admin")),
    db: Session = Depends(get_db),
):
    role = current_user.role.code
    q = db.query(WorkOrder).join(Incident, WorkOrder.incident_id == Incident.id)
    if role == "manager":
        allowed = get_manager_building_ids(current_user) or []
        q = q.filter(Incident.building_id.in_(allowed))
        if department_id is not None:
            q = q.filter(WorkOrder.department_id == department_id)
    elif role == "employee":
        if not current_user.employee:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "server_time": utcnow().isoformat()}
        q = q.filter(WorkOrder.department_id == current_user.employee.department_id)
        if mine_only:
            q = q.filter(WorkOrder.assigned_employee_id == current_user.employee.id)
    elif department_id is not None:
        q = q.filter(WorkOrder.department_id == department_id)

    if status_filter:
        q = q.filter(WorkOrder.status == status_filter)
    if priority:
        q = q.filter(WorkOrder.priority == priority)

    now_snap = utcnow()
    if sla_status:
        all_rows = q.order_by(WorkOrder.created_at.desc()).all()
        serialized = [_serialize_wo(w, now=now_snap) for w in all_rows]
        filtered = [item for item in serialized if item["sla_status"] == sla_status]
        total = len(filtered)
        page_items = filtered[(page - 1) * page_size: page * page_size]
        return {"items": page_items, "total": total, "page": page, "page_size": page_size, "server_time": now_snap.isoformat()}

    total = q.count()
    rows = q.order_by(WorkOrder.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_serialize_wo(w, now=now_snap) for w in rows], "total": total, "page": page, "page_size": page_size, "server_time": now_snap.isoformat()}


@router.get("/work-orders/my-stats")
def employee_personal_stats(
    current_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    if not current_user.employee:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ nhân viên.")
    dept_id = current_user.employee.department_id
    emp_id = current_user.employee.id
    dept_wos = db.query(WorkOrder).filter(WorkOrder.department_id == dept_id).all()
    mine = [w for w in dept_wos if w.assigned_employee_id == emp_id]
    return {
        "employee_code": current_user.employee.employee_code,
        "department_name": current_user.employee.department.name,
        "department_total": len(dept_wos),
        "department_unassigned": sum(1 for w in dept_wos if w.assigned_employee_id is None and w.status == "assigned"),
        "assigned_to_me": len(mine),
        "in_progress": sum(1 for w in mine if w.status in ("accepted", "in_progress")),
        "completed": sum(1 for w in mine if w.status == "completed"),
        "transfer_requested": sum(1 for w in mine if w.status == "transfer_requested"),
        "emergency_open": sum(1 for w in dept_wos if w.priority == "emergency" and w.status not in ("completed", "cancelled")),
    }


@router.post("/work-orders", status_code=status.HTTP_201_CREATED)
def create_work_order(
    payload: WorkOrderCreate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    inc = db.get(Incident, payload.incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_building_scope(current_user, inc.building_id)
    dept = db.get(Department, payload.department_id)
    if not dept:
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ phận.")
    if payload.assigned_employee_id is not None:
        emp = db.get(Employee, payload.assigned_employee_id)
        if not emp or emp.department_id != dept.id:
            raise HTTPException(status_code=400, detail="Nhân viên không thuộc bộ phận đã chọn.")

    cnt = db.query(WorkOrder).count() + 1
    now_create = utcnow()
    sla_hrs = payload.due_hours if payload.due_hours is not None else get_sla_hours(payload.priority)
    wo = WorkOrder(
        work_order_code=f"WO-2026-{cnt:05d}-{uuid.uuid4().hex[:4].upper()}",
        incident_id=inc.id,
        department_id=dept.id,
        assigned_employee_id=payload.assigned_employee_id,
        title=payload.title,
        instructions=payload.instructions or inc.description,
        priority=payload.priority,
        status="assigned",
        due_at=compute_due_at(now_create, payload.priority, override_hours=sla_hrs),
        created_by_user_id=current_user.id,
    )
    db.add(wo)
    db.flush()
    db.add(WorkAssignment(work_order_id=wo.id, to_department_id=dept.id, assigned_employee_id=payload.assigned_employee_id, assigned_by_user_id=current_user.id, action="manager_assign"))
    db.add(StatusHistory(entity_type="work_order", entity_id=wo.id, from_status=None, to_status="assigned", changed_by_user_id=current_user.id, note="Tạo công việc mới"))
    write_audit_log(db, current_user, "work_order.create", "work_order", wo.id, details={"incident_id": inc.id, "department_id": dept.id}, request=request)
    db.commit()
    db.refresh(wo)
    return _serialize_wo(wo)


@router.get("/work-orders/{wo_id}")
def get_work_order_detail(
    wo_id: int,
    current_user: User = Depends(require_roles("manager", "employee", "admin")),
    db: Session = Depends(get_db),
):
    wo = db.get(WorkOrder, wo_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Không tìm thấy công việc.")
    assert_work_order_access(current_user, wo)
    assignments = db.query(WorkAssignment).filter(WorkAssignment.work_order_id == wo.id).order_by(WorkAssignment.created_at.asc()).all()
    histories = db.query(StatusHistory).filter(StatusHistory.entity_type == "work_order", StatusHistory.entity_id == wo.id).order_by(StatusHistory.created_at.asc()).all()
    return {
        **_serialize_wo(wo),
        "assignment_history": [
            {
                "id": a.id,
                "from_department_id": a.from_department_id,
                "to_department_id": a.to_department_id,
                "assigned_employee_id": a.assigned_employee_id,
                "action": a.action,
                "note": a.note,
                "created_at": a.created_at.isoformat(),
            }
            for a in assignments
        ],
        "status_history": [
            {"id": h.id, "from_status": h.from_status, "to_status": h.to_status, "note": h.note, "created_at": h.created_at.isoformat()}
            for h in histories
        ],
    }


@router.patch("/work-orders/{wo_id}")
def update_work_order(
    wo_id: int,
    payload: WorkOrderUpdate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "employee", "admin")),
    db: Session = Depends(get_db),
):
    wo = db.get(WorkOrder, wo_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Không tìm thấy công việc.")
    assert_work_order_access(current_user, wo)

    role = current_user.role.code
    old_status = wo.status
    inc = wo.incident

    # Employee cannot directly transfer department without manager approval (must use status='transfer_requested')
    if role == "employee":
        if payload.department_id is not None and payload.department_id != wo.department_id:
            raise HTTPException(status_code=403, detail="Nhân viên không thể tự điều chuyển bộ phận; hãy gửi yêu cầu điều chuyển (transfer_requested).")
        # Claim unassigned work order on accept/start
        if wo.assigned_employee_id is None and payload.status in ("accepted", "in_progress"):
            wo.assigned_employee_id = current_user.employee.id

    if role in ("manager", "admin"):
        if payload.department_id is not None and payload.department_id != wo.department_id:
            new_dept = db.get(Department, payload.department_id)
            if not new_dept:
                raise HTTPException(status_code=404, detail="Không tìm thấy bộ phận mới.")
            old_dept_id = wo.department_id
            wo.department_id = new_dept.id
            wo.assigned_employee_id = payload.assigned_employee_id
            wo.status = "assigned"
            db.add(WorkAssignment(work_order_id=wo.id, from_department_id=old_dept_id, to_department_id=new_dept.id, assigned_employee_id=wo.assigned_employee_id, assigned_by_user_id=current_user.id, action="transfer_approved", note=payload.note))
            emp_uids = get_employees_for_department(db, new_dept.id)
            if emp_uids:
                notify_users(db, title=f"Công việc {wo.work_order_code} được điều chuyển sang {new_dept.name}", body=payload.note or wo.title, user_ids=emp_uids, category="work_order", related_incident_id=inc.id, related_work_order_id=wo.id, created_by_user_id=current_user.id)
        elif payload.assigned_employee_id is not None:
            emp = db.get(Employee, payload.assigned_employee_id)
            if not emp or emp.department_id != wo.department_id:
                raise HTTPException(status_code=400, detail="Nhân viên không thuộc bộ phận của công việc.")
            wo.assigned_employee_id = emp.id
            db.add(WorkAssignment(work_order_id=wo.id, to_department_id=wo.department_id, assigned_employee_id=emp.id, assigned_by_user_id=current_user.id, action="manager_assign", note=payload.note))

        if payload.priority is not None and payload.priority != wo.priority:
            old_prio = wo.priority
            old_due = wo.due_at
            was_overdue = compute_sla_snapshot(
                priority=old_prio, sla_started_at=wo.created_at, due_at=old_due, status=wo.status, completed_at=wo.completed_at
            )["is_overdue"]
            wo.priority = payload.priority
            if wo.status not in ("completed", "cancelled") and wo.created_at is not None:
                wo.due_at = compute_due_at(wo.created_at, payload.priority)
            write_audit_log(
                db,
                current_user,
                "work_order.sla_priority_updated",
                "work_order",
                wo.id,
                details={
                    "old_priority": old_prio,
                    "new_priority": payload.priority,
                    "old_due_at": old_due.isoformat() if old_due else None,
                    "new_due_at": wo.due_at.isoformat() if wo.due_at else None,
                    "was_already_overdue": was_overdue,
                    "note": payload.note,
                },
                request=request,
            )

    if payload.status is not None and payload.status != old_status:
        assert_work_order_transition(old_status, payload.status)
        wo.status = payload.status
        if payload.status == "completed":
            wo.completed_at = utcnow()
        if payload.status == "transfer_requested":
            db.add(WorkAssignment(work_order_id=wo.id, from_department_id=wo.department_id, to_department_id=wo.department_id, assigned_employee_id=wo.assigned_employee_id, assigned_by_user_id=current_user.id, action="transfer_request", note=payload.note))
            mgr_ids = get_managers_for_building(db, inc.building_id)
            if mgr_ids:
                notify_users(db, title=f"Yêu cầu điều chuyển công việc {wo.work_order_code}", body=payload.note or "Nhân viên đề nghị BQL điều chuyển bộ phận xử lý.", user_ids=mgr_ids, category="work_order", building_id=inc.building_id, related_incident_id=inc.id, related_work_order_id=wo.id, created_by_user_id=current_user.id)
        db.add(StatusHistory(entity_type="work_order", entity_id=wo.id, from_status=old_status, to_status=wo.status, changed_by_user_id=current_user.id, note=payload.note or payload.resolution_summary))

    if payload.resolution_summary is not None:
        wo.resolution_summary = payload.resolution_summary

    db.flush()

    # Enforce Multi-Work-Order parent incident synchronization invariant!
    all_wos = db.query(WorkOrder).filter(WorkOrder.incident_id == inc.id).all()
    new_inc_status = compute_incident_status_from_work_orders(inc.status, [w.status for w in all_wos])
    if new_inc_status != inc.status and inc.status not in ("closed", "waiting_for_info"):
        prev_inc_st = inc.status
        inc.status = new_inc_status
        if new_inc_status == "resolved":
            inc.resolved_at = utcnow()
        db.add(StatusHistory(entity_type="incident", entity_id=inc.id, from_status=prev_inc_st, to_status=new_inc_status, changed_by_user_id=current_user.id, note=f"Đồng bộ từ công việc {wo.work_order_code} ({wo.status})"))
        notify_users(
            db,
            title=f"Cập nhật tiến độ phản ánh {inc.tracking_code}",
            body=(
                f"Phản ánh của bạn đã hoàn thành xử lý. {wo.resolution_summary or 'Vui lòng kiểm tra và đánh giá chất lượng dịch vụ.'}"
                if new_inc_status == "resolved"
                else f"Bộ phận {wo.department.name} đang xử lý phản ánh của bạn."
            ),
            user_ids=[inc.resident.user_id],
            category="incident_update",
            related_incident_id=inc.id,
            related_work_order_id=wo.id,
            created_by_user_id=current_user.id,
        )

    write_audit_log(db, current_user, "work_order.update", "work_order", wo.id, reason=payload.note, details={"from": old_status, "to": wo.status}, request=request)
    db.commit()
    db.refresh(wo)
    return _serialize_wo(wo)
