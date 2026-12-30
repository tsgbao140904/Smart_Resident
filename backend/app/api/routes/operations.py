"""Notifications, Resident Services, Operational Analytics/Exports, Audit Logs, Health & Diagnostics (/api/*)."""

import csv
import io
import json
import uuid
from collections import Counter
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.engine import ai_engine
from app.core.config import WORKSPACE_ROOT, settings
from app.core.deps import (
    assert_building_scope,
    get_current_user,
    get_manager_building_ids,
    get_managers_for_building,
    notify_users,
    require_roles,
    write_audit_log,
)
from app.core.security import utcnow
from app.db.session import get_db
from app.models.entities import (
    Apartment,
    AuditLog,
    Building,
    Department,
    Employee,
    Incident,
    IncidentPrediction,
    Notification,
    NotificationRecipient,
    Resident,
    RoutingDecision,
    ServiceRequest,
    User,
    WorkOrder,
)
from app.schemas.dto import NotificationCreate, ServiceRequestCreate, ServiceRequestUpdate


router = APIRouter()


# ---------------- Health (Public Operational) & Admin Diagnostics ----------------
@router.get("/health", tags=["System Health"], summary="Kiểm tra trạng thái dịch vụ")
def health_check(db: Session = Depends(get_db)):
    """Minimal public readiness probe (does NOT expose internal AI thresholds, model versions, DB creds, or research hashes)."""
    db_ok = True
    schema_ok = True
    try:
        db.execute(text("SELECT 1"))
        rev = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
        if rev is not None and rev != settings.EXPECTED_ALEMBIC_REVISION:
            schema_ok = False
    except Exception:
        db_ok = False
        schema_ok = False
    ready_ok = db_ok and schema_ok
    return {
        "status": "ok" if ready_ok else "degraded",
        "database": "connected" if ready_ok else ("schema_mismatch" if db_ok else "error"),
        "ai_engine": {
            "ready": ai_engine.ready and not ai_engine.simulated_unavailable,
        },
    }


@router.get("/diagnostics/ai", tags=["System Diagnostics"], summary="Chẩn đoán kỹ thuật nội bộ (Admin)")
def ai_technical_diagnostics(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Restricted technical diagnostics endpoint (Admin ONLY) preserving artifact & PostgreSQL integrity."""
    db_ok = True
    db_info = {}
    try:
        db_name, db_user, pg_ver = db.execute(
            text("SELECT current_database(), current_user, version()")
        ).fetchone()
        rev = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
        db_info = {
            "dialect": db.bind.dialect.name if db.bind is not None else "postgresql",
            "database": db_name,
            "user": db_user,
            "postgresql_version": pg_ver,
            "alembic_revision": rev,
            "schema_ready": rev == settings.EXPECTED_ALEMBIC_REVISION,
        }
    except Exception:
        db_ok = False
    drift_monitoring = {}
    try:
        inc_rows = db.query(Incident.description, Incident.routing_mode, Incident.is_emergency, Incident.effective_priority).all()
        pred_rows = db.query(IncidentPrediction.joint_confidence, IncidentPrediction.ai_reason).all()
        n_inc = len(inc_rows)
        noisy_cnt = 0
        auto_cnt = 0
        manual_cnt = 0
        em_cnt = 0
        prio_dist = Counter()
        for desc, rmode, is_em, eff_prio in inc_rows:
            txt = desc or ""
            ws = [w for w in txt.split() if any(ch.isalpha() for ch in w)]
            dr = (sum(1 for w in ws if not w.isascii()) / len(ws)) if ws else 1.0
            if txt.isascii() or dr < 0.28:
                noisy_cnt += 1
            if rmode == "auto_route":
                auto_cnt += 1
            else:
                manual_cnt += 1
            if is_em is True:
                em_cnt += 1
            if eff_prio:
                prio_dist[eff_prio] += 1
        confs = sorted(float(jc) for jc, _ in pred_rows if jc is not None)
        ood_or_risk_rejects = sum(1 for _, rsn in pred_rows if rsn and ("ood" in rsn or "risk" in rsn or "conflict" in rsn))
        n_overrides = db.query(RoutingDecision).filter(RoutingDecision.decision == "manager_overridden").count()
        p50_conf = round(confs[len(confs) // 2], 4) if confs else None
        min_conf = round(confs[0], 4) if confs else None
        noisy_rate = round(noisy_cnt / max(1, n_inc), 4)
        manual_rate = round(manual_cnt / max(1, n_inc), 4)
        override_rate = round(n_overrides / max(1, n_inc), 4)
        alerts = []
        if n_inc >= 20 and noisy_rate > 0.45:
            alerts.append("high_orthography_drift")
        if n_inc >= 20 and manual_rate > 0.75:
            alerts.append("elevated_manual_review_rate")
        if n_inc >= 20 and override_rate > 0.15:
            alerts.append("elevated_bql_override_rate")
        drift_monitoring = {
            "total_incidents_observed": n_inc,
            "total_ai_predictions_logged": len(pred_rows),
            "priority_distribution": dict(prio_dist),
            "noisy_orthography_rate": noisy_rate,
            "auto_route_rate": round(auto_cnt / max(1, n_inc), 4),
            "manual_review_rate": manual_rate,
            "emergency_rate": round(em_cnt / max(1, n_inc), 4),
            "ood_or_risk_reject_count": ood_or_risk_rejects,
            "bql_override_count": n_overrides,
            "bql_override_rate": override_rate,
            "confidence_p50": p50_conf,
            "confidence_min": min_conf,
            "drift_alerts": alerts,
            "monitoring_status": "healthy" if not alerts else "attention_required",
        }
    except Exception:
        drift_monitoring = {"monitoring_status": "unavailable"}

    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "database_info": db_info,
        "ai_engine": {
            "ready": ai_engine.ready and not ai_engine.simulated_unavailable,
            "device": f"{ai_engine.device.type}{'_fp16' if ai_engine.use_fp16 else '_fp32'}",
            "model_version": ai_engine.model_version_tag,
            "policy_version": ai_engine.policy_version_tag,
            "tau_route": ai_engine.policy.get("tau_route"),
            "tau_emergency": ai_engine.policy.get("tau_emergency"),
            "dataset_manifest_sha256": ai_engine.dataset_manifest_sha256,
            "vncorenlp_ready": bool(ai_engine.segmenter and ai_engine.segmenter.available),
            "startup_ms": ai_engine.startup_ms,
        },
        "drift_monitoring": drift_monitoring,
    }


# ---------------- Notifications ----------------
@router.get("/notifications", tags=["Notifications"], summary="Danh sách thông báo của tài khoản")
def list_my_notifications(
    unread_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(NotificationRecipient).filter(NotificationRecipient.user_id == current_user.id)
    if unread_only:
        q = q.filter(NotificationRecipient.is_read.is_(False))
    total = q.count()
    unread_count = (
        db.query(NotificationRecipient)
        .filter(NotificationRecipient.user_id == current_user.id, NotificationRecipient.is_read.is_(False))
        .count()
    )
    rows = q.order_by(NotificationRecipient.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "id": nr.notification_id,
            "recipient_row_id": nr.id,
            "title": nr.notification.title,
            "body": nr.notification.body,
            "category": nr.notification.category,
            "scope": nr.notification.scope,
            "related_incident_id": nr.notification.related_incident_id,
            "related_work_order_id": nr.notification.related_work_order_id,
            "is_read": nr.is_read,
            "read_at": nr.read_at.isoformat() if nr.read_at else None,
            "created_at": nr.notification.created_at.isoformat(),
        }
        for nr in rows
    ]
    return {"items": items, "total": total, "unread_count": unread_count, "page": page, "page_size": page_size}


@router.post("/notifications/{notification_id}/read", tags=["Notifications"], summary="Đánh dấu thông báo đã đọc")
def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    nr = (
        db.query(NotificationRecipient)
        .filter(NotificationRecipient.notification_id == notification_id, NotificationRecipient.user_id == current_user.id)
        .first()
    )
    if not nr:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")
    nr.is_read = True
    nr.read_at = utcnow()
    db.commit()
    return {"notification_id": notification_id, "is_read": True}


@router.get("/notifications/sent", tags=["Notifications"], summary="Danh sách thông báo đã phát hành")
def list_sent_notifications(
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    q = db.query(Notification).filter(Notification.scope.in_(["all", "building", "department", "direct"]))
    if current_user.role.code == "manager":
        allowed = get_manager_building_ids(current_user) or []
        q = q.filter((Notification.created_by_user_id == current_user.id) | (Notification.building_id.in_(allowed)))
    rows = q.order_by(Notification.created_at.desc()).limit(100).all()
    items = []
    for n in rows:
        recs = db.query(NotificationRecipient).filter(NotificationRecipient.notification_id == n.id).all()
        items.append(
            {
                "id": n.id,
                "title": n.title,
                "body": n.body,
                "category": n.category,
                "scope": n.scope,
                "building_id": n.building_id,
                "recipient_count": len(recs),
                "read_count": sum(1 for r in recs if r.is_read),
                "created_at": n.created_at.isoformat(),
            }
        )
    return {"items": items, "total": len(items)}


@router.post("/notifications", status_code=status.HTTP_201_CREATED, tags=["Notifications"], summary="Phát hành thông báo mới")
def broadcast_notification(
    payload: NotificationCreate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    allowed_bld = get_manager_building_ids(current_user)
    target_uids = []
    if payload.scope == "all":
        res_q = db.query(Resident).join(Apartment, Resident.apartment_id == Apartment.id)
        if allowed_bld is not None:
            res_q = res_q.filter(Apartment.building_id.in_(allowed_bld))
        target_uids = [r.user_id for r in res_q.all()]
    elif payload.scope == "building":
        if payload.building_id is None:
            raise HTTPException(status_code=400, detail="Cần chọn building_id khi gửi theo tòa nhà.")
        assert_building_scope(current_user, payload.building_id)
        res_rows = db.query(Resident).join(Apartment, Resident.apartment_id == Apartment.id).filter(Apartment.building_id == payload.building_id).all()
        target_uids = [r.user_id for r in res_rows]
    elif payload.scope == "department":
        if payload.department_id is None:
            raise HTTPException(status_code=400, detail="Cần chọn department_id khi gửi theo bộ phận.")
        emps = db.query(Employee).filter(Employee.department_id == payload.department_id).all()
        target_uids = [e.user_id for e in emps]
    elif payload.scope == "direct":
        target_uids = list(payload.recipient_user_ids or [])

    if not target_uids:
        raise HTTPException(status_code=400, detail="Không có người nhận phù hợp trong phạm vi đã chọn.")

    notif = notify_users(
        db,
        title=payload.title,
        body=payload.body,
        user_ids=target_uids,
        category=payload.category,
        scope=payload.scope,
        building_id=payload.building_id,
        created_by_user_id=current_user.id,
    )
    write_audit_log(db, current_user, "notification.broadcast", "notification", notif.id, details={"scope": payload.scope, "recipients": len(set(target_uids))}, request=request)
    db.commit()
    return {"id": notif.id, "title": notif.title, "recipient_count": len(set(target_uids))}


# ---------------- Resident Services (OUTSIDE PhoBERT AI domain!) ----------------
SERVICE_CATALOG = [
    {"code": "parking_card", "name": "Đăng ký / cấp lại thẻ gửi xe", "sla_hours": 48, "department_code": "DEPT_CS"},
    {"code": "move_permit", "name": "Đăng ký giấy phép vận chuyển đồ / chuyển nhà", "sla_hours": 24, "department_code": "DEPT_CS"},
    {"code": "resident_card", "name": "Cấp mới / cấp lại thẻ cư dân thang máy", "sla_hours": 48, "department_code": "DEPT_CS"},
    {"code": "amenity_booking", "name": "Đăng ký sử dụng phòng sinh hoạt cộng đồng", "sla_hours": 24, "department_code": "DEPT_CS"},
    {"code": "general_support", "name": "Hỗ trợ thủ tục hành chính cư dân khác", "sla_hours": 48, "department_code": "DEPT_CS"},
]


def _serialize_service(s: ServiceRequest) -> dict:
    return {
        "id": s.id,
        "request_code": s.request_code,
        "resident_id": s.resident_id,
        "resident_name": s.resident.user.full_name if (s.resident and s.resident.user) else None,
        "apartment_code": s.resident.apartment.code if (s.resident and s.resident.apartment) else None,
        "building_id": s.building_id,
        "service_category": s.service_category,
        "title": s.title,
        "description": s.description,
        "status": s.status,
        "assigned_department_id": s.assigned_department_id,
        "assigned_department_name": s.assigned_department.name if s.assigned_department else None,
        "assigned_employee_id": s.assigned_employee_id,
        "resolution_note": s.resolution_note,
        "created_at": s.created_at.isoformat(),
        "updated_at": s.updated_at.isoformat(),
    }


@router.get("/services/catalog", tags=["Resident Services"], summary="Danh mục dịch vụ cư dân")
def get_service_catalog(current_user: User = Depends(get_current_user)):
    return {"items": SERVICE_CATALOG}


@router.get("/services", tags=["Resident Services"], summary="Danh sách yêu cầu dịch vụ")
def list_service_requests(
    status_filter: Optional[str] = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role = current_user.role.code
    q = db.query(ServiceRequest)
    if role == "resident":
        if not current_user.resident:
            return {"items": [], "total": 0}
        q = q.filter(ServiceRequest.resident_id == current_user.resident.id)
    elif role == "manager":
        allowed = get_manager_building_ids(current_user) or []
        q = q.filter(ServiceRequest.building_id.in_(allowed))
    elif role == "employee":
        if not current_user.employee:
            return {"items": [], "total": 0}
        q = q.filter(ServiceRequest.assigned_department_id == current_user.employee.department_id)
    if status_filter:
        q = q.filter(ServiceRequest.status == status_filter)
    rows = q.order_by(ServiceRequest.created_at.desc()).all()
    return {"items": [_serialize_service(s) for s in rows], "total": len(rows)}


@router.post("/services", status_code=status.HTTP_201_CREATED, tags=["Resident Services"], summary="Tạo yêu cầu dịch vụ cư dân")
def create_service_request(
    payload: ServiceRequestCreate,
    request: Request,
    current_user: User = Depends(require_roles("resident")),
    db: Session = Depends(get_db),
):
    """Non-incident resident service request — NEVER sent through PhoBERT incident classifier."""
    if not current_user.resident:
        raise HTTPException(status_code=400, detail="Tài khoản chưa có hồ sơ cư dân.")
    r = current_user.resident
    cs_dept = db.query(Department).filter(Department.code == "DEPT_CS").first()
    cnt = db.query(ServiceRequest).count() + 1
    sr = ServiceRequest(
        request_code=f"DV-2026-{cnt:05d}-{uuid.uuid4().hex[:4].upper()}",
        resident_id=r.id,
        building_id=r.apartment.building_id,
        apartment_id=r.apartment_id,
        service_category=payload.service_category,
        title=payload.title,
        description=payload.description,
        status="received",
        assigned_department_id=cs_dept.id if cs_dept else None,
    )
    db.add(sr)
    db.flush()
    mgr_ids = get_managers_for_building(db, r.apartment.building_id)
    if mgr_ids:
        notify_users(db, title=f"Yêu cầu dịch vụ mới {sr.request_code}", body=f"{current_user.full_name} ({r.apartment.code}): {sr.title}", user_ids=mgr_ids, category="service", building_id=r.apartment.building_id, created_by_user_id=current_user.id)
    write_audit_log(db, current_user, "service_request.create", "service_request", sr.id, request=request)
    db.commit()
    db.refresh(sr)
    return _serialize_service(sr)


@router.patch("/services/{service_id}", tags=["Resident Services"], summary="Cập nhật trạng thái yêu cầu dịch vụ")
def update_service_request(
    service_id: int,
    payload: ServiceRequestUpdate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "employee", "admin")),
    db: Session = Depends(get_db),
):
    sr = db.get(ServiceRequest, service_id)
    if not sr:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu dịch vụ.")
    if current_user.role.code == "manager":
        assert_building_scope(current_user, sr.building_id)
    elif current_user.role.code == "employee":
        if not current_user.employee or sr.assigned_department_id != current_user.employee.department_id:
            raise HTTPException(status_code=403, detail="Không có quyền xử lý yêu cầu dịch vụ này.")

    changes = payload.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(sr, k, v)
    notify_users(db, title=f"Cập nhật yêu cầu dịch vụ {sr.request_code}", body=f"Trạng thái mới: {sr.status}. {sr.resolution_note or ''}", user_ids=[sr.resident.user_id], category="service", created_by_user_id=current_user.id)
    write_audit_log(db, current_user, "service_request.update", "service_request", sr.id, details=changes, request=request)
    db.commit()
    db.refresh(sr)
    return _serialize_service(sr)


# ---------------- Real-DB Operational Analytics & CSV/Excel Export ----------------
def _query_scoped_incidents(db: Session, user: User):
    q = db.query(Incident)
    allowed = get_manager_building_ids(user)
    if allowed is not None:
        q = q.filter(Incident.building_id.in_(allowed))
    return q.all()


@router.get("/analytics/dashboard", tags=["Analytics"], summary="KPI và thống kê vận hành thời gian thực")
def analytics_dashboard(
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    """Real operational metrics computed strictly from database records (NEVER hardcoded / simulated)."""
    allowed = get_manager_building_ids(current_user)
    apt_q = db.query(Apartment)
    res_q = db.query(Resident).join(Apartment, Resident.apartment_id == Apartment.id)
    if allowed is not None:
        apt_q = apt_q.filter(Apartment.building_id.in_(allowed))
        res_q = res_q.filter(Apartment.building_id.in_(allowed))

    apts = apt_q.all()
    residents = res_q.all()
    incidents = _query_scoped_incidents(db, current_user)
    inc_ids = [i.id for i in incidents]
    wos = db.query(WorkOrder).filter(WorkOrder.incident_id.in_(inc_ids)).all() if inc_ids else []
    decisions = db.query(RoutingDecision).filter(RoutingDecision.incident_id.in_(inc_ids)).all() if inc_ids else []

    now = utcnow()
    overdue_inc = 0
    resolution_hours = []
    for i in incidents:
        due = i.due_at
        if due and due.tzinfo is None:
            due = due.replace(tzinfo=now.tzinfo)
        if due and due < now and i.status not in ("resolved", "closed"):
            overdue_inc += 1
        if i.resolved_at and i.created_at:
            r_at = i.resolved_at if i.resolved_at.tzinfo else i.resolved_at.replace(tzinfo=now.tzinfo)
            c_at = i.created_at if i.created_at.tzinfo else i.created_at.replace(tzinfo=now.tzinfo)
            resolution_hours.append((r_at - c_at).total_seconds() / 3600.0)

    type_counts = Counter()
    prio_counts = Counter()
    status_counts = Counter()
    bld_counts = Counter()
    for i in incidents:
        status_counts[i.status] += 1
        prio_counts[i.effective_priority or "unclassified"] += 1
        bld_counts[i.building.name if i.building else f"B{i.building_id}"] += 1
        for t in (i.effective_incident_types or []):
            type_counts[t] += 1

    dept_stats = []
    for d in db.query(Department).order_by(Department.id.asc()).all():
        d_wos = [w for w in wos if w.department_id == d.id]
        dept_stats.append(
            {
                "department_id": d.id,
                "department_name": d.name,
                "ai_label": d.ai_label,
                "total_work_orders": len(d_wos),
                "completed_work_orders": sum(1 for w in d_wos if w.status == "completed"),
                "open_work_orders": sum(1 for w in d_wos if w.status in ("assigned", "accepted", "in_progress")),
            }
        )

    total_inc = len(incidents)
    auto_cnt = sum(1 for i in incidents if i.routing_mode == "auto_route")
    manual_cnt = sum(1 for i in incidents if i.routing_mode == "manual_bql")
    ai_unavail_cnt = sum(1 for i in incidents if i.routing_mode == "ai_unavailable")
    mgr_reviews = [rd for rd in decisions if rd.actor_type == "manager"]
    mgr_overrides = [rd for rd in mgr_reviews if rd.is_override]

    occupied_apts = sum(1 for a in apts if a.occupancy_status == "occupied")
    completed_wos = sum(1 for w in wos if w.status == "completed")
    recent_incs = sorted(incidents, key=lambda x: x.id, reverse=True)[:5]

    return {
        "data_origin": "operational_database_realtime",
        "note_on_ai_accuracy": "Tỷ lệ tự động định tuyến phản ánh tỷ trọng phân phối tự động trong vận hành, không phải chỉ số đo lường độ chính xác phân loại.",
        "kpi": {
            "total_residents": len(residents),
            "active_residents": sum(1 for r in residents if r.status == "active"),
            "total_apartments": len(apts),
            "occupancy_rate": round(occupied_apts / len(apts), 4) if apts else 0.0,
            "apartments_by_status": dict(Counter(a.occupancy_status for a in apts)),
            "total_incidents": total_inc,
            "new_incidents": status_counts["received"] + status_counts["pending_classification"] + status_counts["classified"],
            "pending_manager_review": status_counts["pending_manager_review"],
            "in_progress_incidents": status_counts["assigned"] + status_counts["in_progress"] + status_counts["waiting_for_info"],
            "resolved_or_closed_incidents": status_counts["resolved"] + status_counts["closed"],
            "emergency_incidents": sum(1 for i in incidents if i.is_emergency is True),
            "overdue_incidents": overdue_inc,
            "completed_work_orders": completed_wos,
            "total_work_orders": len(wos),
            "work_order_completion_rate": round(completed_wos / len(wos), 4) if wos else 0.0,
            "resolution_rate": round((status_counts["resolved"] + status_counts["closed"]) / total_inc, 4) if total_inc else 0.0,
            "avg_resolution_hours": round(sum(resolution_hours) / len(resolution_hours), 2) if resolution_hours else None,
        },
        "ai_operations": {
            "auto_routed_count": auto_cnt,
            "manual_review_count": manual_cnt,
            "ai_unavailable_count": ai_unavail_cnt,
            "auto_routing_rate": round(auto_cnt / total_inc, 4) if total_inc else 0.0,
            "manual_review_rate": round(manual_cnt / total_inc, 4) if total_inc else 0.0,
            "manager_review_count": len(mgr_reviews),
            "manager_override_count": len(mgr_overrides),
            "manager_override_rate": round(len(mgr_overrides) / len(mgr_reviews), 4) if mgr_reviews else 0.0,
        },
        "breakdowns": {
            "by_incident_type": dict(type_counts),
            "by_priority": dict(prio_counts),
            "by_status": dict(status_counts),
            "by_building": dict(bld_counts),
            "by_department": dept_stats,
        },
        "recent_activities": [
            {
                "id": i.id,
                "tracking_code": i.tracking_code,
                "apartment_code": i.resident.apartment.code if (i.resident and i.resident.apartment) else None,
                "title": i.title,
                "status": i.status,
                "created_at": i.created_at.isoformat() if i.created_at else None,
            }
            for i in recent_incs
        ],
    }


@router.get("/analytics/research-summary", tags=["System Diagnostics"], summary="Tổng hợp chỉ số đánh giá mô hình nội bộ (Admin)")
def research_summary(current_user: User = Depends(require_roles("admin"))):
    """Strictly separated locked final research results loaded from 04_mo_hinh_hoc_sau/results/metrics/final_fair_comparison_results.json."""
    res_path = WORKSPACE_ROOT / "04_mo_hinh_hoc_sau" / "results" / "metrics" / "final_fair_comparison_results.json"
    if not res_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp kết quả nghiên cứu đã khóa.")
    data = json.loads(res_path.read_text(encoding="utf-8"))
    eval_final = data.get("independent_eval_final_320", {})
    eval_test = data.get("dataset_final_test_1151", {})
    return {
        "data_origin": "locked_research_evaluation_dataset_final",
        "dataset_manifest_sha256": ai_engine.dataset_manifest_sha256,
        "locked_policy": {
            "policy_version": ai_engine.policy_version_tag,
            "tau_route": ai_engine.policy.get("tau_route"),
            "tau_emergency": ai_engine.policy.get("tau_emergency"),
        },
        "final_fair_comparison": {
            "independent_eval_final_320": {
                "svm_final_macro_f1": eval_final.get("svm_final", {}).get("mean_macro_f1"),
                "phobert_final_macro_f1": eval_final.get("phobert_final", {}).get("mean_macro_f1"),
                "phobert_final_dept_f1": eval_final.get("phobert_final", {}).get("departments_macro_f1"),
                "phobert_final_mult_ece": eval_final.get("phobert_final", {}).get("multiplicity_ece"),
            },
            "dataset_final_test_1151": {
                "svm_final_macro_f1": eval_test.get("svm_final", {}).get("mean_macro_f1"),
                "phobert_final_macro_f1": eval_test.get("phobert_final", {}).get("mean_macro_f1"),
            },
        },
        "inference_latency_research": data.get("performance_e20"),
    }


@router.get("/analytics/export", tags=["Analytics"], summary="Xuất báo cáo phản ánh định dạng CSV hoặc Excel")
def export_incidents_report(
    fmt: str = Query("csv", pattern="^(csv|xlsx)$"),
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    incidents = _query_scoped_incidents(db, current_user)
    headers = [
        "tracking_code", "building", "apartment", "resident", "status", "routing_mode",
        "effective_priority", "effective_multiplicity", "effective_incident_types",
        "assigned_department", "is_emergency", "created_at",
    ]
    rows = [
        [
            i.tracking_code,
            i.building.name if i.building else "",
            i.resident.apartment.code if (i.resident and i.resident.apartment) else "",
            i.resident.user.full_name if (i.resident and i.resident.user) else "",
            i.status,
            i.routing_mode,
            i.effective_priority or "",
            i.effective_multiplicity or "",
            ",".join(i.effective_incident_types or []),
            i.assigned_department.name if i.assigned_department else "",
            "" if i.is_emergency is None else str(i.is_emergency),
            i.created_at.isoformat() if i.created_at else "",
        ]
        for i in incidents
    ]

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        writer.writerows(rows)
        return StreamingResponse(
            iter([buf.getvalue().encode("utf-8-sig")]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="bao_cao_phan_anh.csv"'},
        )

    wb = Workbook()
    ws = wb.active
    ws.title = "PhanAnhCuDan"
    ws.append(headers)
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return StreamingResponse(
        out,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="bao_cao_phan_anh.xlsx"'},
    )


# ---------------- Immutable Audit Logs (Read-only) ----------------
@router.get("/audit-logs", tags=["Audit Logs"], summary="Tra cứu nhật ký kiểm toán bất biến")
def list_audit_logs(
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=200),
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    if entity_type:
        q = q.filter(AuditLog.entity_type == entity_type)
    total = q.count()
    rows = q.order_by(AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [
            {
                "id": a.id,
                "actor_user_id": a.actor_user_id,
                "actor_role": a.actor_role,
                "action": a.action,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "reason": a.reason,
                "details": a.details,
                "ip_address": a.ip_address,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
