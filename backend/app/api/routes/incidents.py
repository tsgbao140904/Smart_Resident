"""Incident management, automated classification/routing & review workflows (/api/incidents)."""

import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.engine import ai_engine, shadow_ai_engine
from app.core.config import settings
from app.core.deps import (
    assert_building_scope,
    assert_incident_access,
    get_current_user,
    get_employees_for_department,
    get_manager_building_ids,
    get_managers_for_building,
    notify_users,
    require_roles,
    write_audit_log,
)
from app.core.security import rate_limiter, utcnow, validate_and_save_image
from app.db.session import get_db
from app.models.entities import (
    Apartment,
    Department,
    Employee,
    Incident,
    IncidentAttachment,
    IncidentComment,
    IncidentPrediction,
    ModelVersion,
    ReopenRequest,
    ResidentFeedback,
    RoutingDecision,
    RoutingPolicyVersion,
    StatusHistory,
    User,
    WorkAssignment,
    WorkOrder,
)
from app.schemas.dto import (
    FeedbackCreate,
    IncidentCommentCreate,
    IncidentCreate,
    IncidentStatusUpdate,
    ManagerReviewDecision,
    ReopenCreate,
    ResidentSupplementRequest,
)
from app.services.state_machine import INCIDENT_STATE_LABELS_VI, assert_incident_transition


router = APIRouter(tags=["Incidents"])

from app.services.sla import SLA_HOURS_BY_PRIORITY, compute_sla_snapshot


def _gen_tracking_code(db: Session) -> str:
    cnt = db.query(Incident).count() + 1
    suffix = uuid.uuid4().hex[:4].upper()
    return f"PA-2026-{cnt:05d}-{suffix}"


def _gen_wo_code(db: Session) -> str:
    cnt = db.query(WorkOrder).count() + 1
    suffix = uuid.uuid4().hex[:4].upper()
    return f"WO-2026-{cnt:05d}-{suffix}"


def _record_status(db: Session, entity_type: str, entity_id: int, from_st: Optional[str], to_st: str, user_id: Optional[int], note: Optional[str] = None):
    db.add(StatusHistory(entity_type=entity_type, entity_id=entity_id, from_status=from_st, to_status=to_st, changed_by_user_id=user_id, note=note))


def _serialize_prediction(p: IncidentPrediction, include_technical: bool = False) -> dict:
    data = {
        "id": p.id,
        "token_overflow": p.token_overflow,
        "calibrated_probabilities": p.calibrated_probabilities,
        "pred_incident_types": p.pred_incident_types,
        "pred_priority": p.pred_priority,
        "pred_multiplicity": p.pred_multiplicity,
        "pred_departments": p.pred_departments,
        "joint_confidence": p.joint_confidence,
        "expedited_emergency": p.expedited_emergency,
        "ai_decision": p.ai_decision,
        "ai_reason": p.ai_reason,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }
    if include_technical:
        data.update(
            {
                "model_version": p.model_version.version_tag if p.model_version else None,
                "routing_policy_version": p.routing_policy_version.policy_version if p.routing_policy_version else None,
                "normalized_text": p.normalized_text,
                "segmented_text": p.segmented_text,
                "bpe_token_count": p.bpe_token_count,
                "p_emergency": p.p_emergency,
                "latency_breakdown_ms": p.latency_breakdown_ms,
                "device_used": p.device_used,
            }
        )
    return data


def _serialize_incident_summary(inc: Incident, include_ai: bool = True) -> dict:
    latest_pred = inc.predictions[-1] if inc.predictions else None
    item = {
        "id": inc.id,
        "tracking_code": inc.tracking_code,
        "resident_id": inc.resident_id,
        "resident_name": inc.resident.user.full_name if (inc.resident and inc.resident.user) else None,
        "resident_code": inc.resident.resident_code if inc.resident else None,
        "building_id": inc.building_id,
        "building_name": inc.building.name if inc.building else None,
        "apartment_id": inc.apartment_id,
        "apartment_code": inc.resident.apartment.code if (inc.resident and inc.resident.apartment) else None,
        "floor_label": inc.floor_label,
        "location_detail": inc.location_detail,
        "title": inc.title,
        "description": inc.description,
        "status": inc.status,
        "status_label_vi": INCIDENT_STATE_LABELS_VI.get(inc.status, inc.status),
        "ai_status": inc.ai_status,
        "routing_mode": inc.routing_mode,
        "effective_incident_types": inc.effective_incident_types or [],
        "effective_priority": inc.effective_priority,
        "effective_multiplicity": inc.effective_multiplicity,
        "is_emergency": inc.is_emergency,
        "assigned_department_id": inc.assigned_department_id,
        "assigned_department_name": inc.assigned_department.name if inc.assigned_department else None,
        "work_order_count": len(inc.work_orders),
        "attachment_count": len(inc.attachments),
        "due_at": inc.due_at.isoformat() if inc.due_at else None,
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        "closed_at": inc.closed_at.isoformat() if inc.closed_at else None,
        "created_at": inc.created_at.isoformat() if inc.created_at else None,
        "updated_at": inc.updated_at.isoformat() if inc.updated_at else None,
        "sla": compute_sla_snapshot(
            priority=inc.effective_priority,
            sla_started_at=inc.created_at,
            due_at=inc.due_at,
            status=inc.status,
            completed_at=inc.resolved_at or inc.closed_at,
        ),
    }
    if include_ai and latest_pred is not None:
        item["latest_prediction"] = _serialize_prediction(latest_pred)
    return item


def _serialize_incident_detail(inc: Incident, db: Session, viewer_role: str) -> dict:
    include_ai = viewer_role in ("manager", "admin")
    base = _serialize_incident_summary(inc, include_ai=include_ai)
    histories = (
        db.query(StatusHistory)
        .filter(StatusHistory.entity_type == "incident", StatusHistory.entity_id == inc.id)
        .order_by(StatusHistory.created_at.asc())
        .all()
    )
    comments_q = db.query(IncidentComment).filter(IncidentComment.incident_id == inc.id)
    if viewer_role == "resident":
        comments_q = comments_q.filter(IncidentComment.is_internal.is_(False))
    comments = comments_q.order_by(IncidentComment.created_at.asc()).all()
    reopens = db.query(ReopenRequest).filter(ReopenRequest.incident_id == inc.id).order_by(ReopenRequest.created_at.desc()).all()
    fb = db.query(ResidentFeedback).filter(ResidentFeedback.incident_id == inc.id).first()

    base["timeline"] = [
        {
            "id": h.id,
            "from_status": h.from_status,
            "to_status": h.to_status,
            "to_status_label_vi": INCIDENT_STATE_LABELS_VI.get(h.to_status, h.to_status),
            "note": h.note,
            "created_at": h.created_at.isoformat(),
        }
        for h in histories
    ]
    base["comments"] = [
        {
            "id": c.id,
            "author_user_id": c.author_user_id,
            "author_name": c.author.full_name if c.author else None,
            "author_role": c.author.role.code if (c.author and c.author.role) else None,
            "content": c.content,
            "is_internal": c.is_internal,
            "work_order_id": c.work_order_id,
            "created_at": c.created_at.isoformat(),
        }
        for c in comments
    ]
    base["attachments"] = [
        {
            "id": a.id,
            "attachment_kind": a.attachment_kind,
            "content_type": a.content_type,
            "file_size_bytes": a.file_size_bytes,
            "work_order_id": a.work_order_id,
            "download_url": f"{settings.API_PREFIX}/incidents/{inc.id}/attachments/{a.id}",
            "created_at": a.created_at.isoformat(),
        }
        for a in inc.attachments
    ]
    base["work_orders"] = [
        {
            "id": w.id,
            "work_order_code": w.work_order_code,
            "department_id": w.department_id,
            "department_name": w.department.name if w.department else None,
            "assigned_employee_id": w.assigned_employee_id,
            "assigned_employee_name": w.assigned_employee.user.full_name if (w.assigned_employee and w.assigned_employee.user) else None,
            "title": w.title,
            "priority": w.priority,
            "status": w.status,
            "resolution_summary": w.resolution_summary,
            "due_at": w.due_at.isoformat() if w.due_at else None,
            "completed_at": w.completed_at.isoformat() if w.completed_at else None,
            "created_at": w.created_at.isoformat() if w.created_at else None,
            "sla": compute_sla_snapshot(
                priority=w.priority,
                sla_started_at=w.created_at,
                due_at=w.due_at,
                status=w.status,
                completed_at=w.completed_at,
            ),
        }
        for w in inc.work_orders
    ]
    base["reopen_requests"] = [
        {"id": r.id, "reason": r.reason, "status": r.status, "review_note": r.review_note, "created_at": r.created_at.isoformat()}
        for r in reopens
    ]
    base["feedback"] = (
        {"rating": fb.rating, "comment": fb.comment, "created_at": fb.created_at.isoformat()} if fb else None
    )
    if include_ai:
        include_tech = viewer_role == "admin"
        base["predictions"] = [_serialize_prediction(p, include_technical=include_tech) for p in inc.predictions]
        base["routing_decisions"] = [
            {
                "id": rd.id,
                "actor_type": rd.actor_type,
                "actor_user_id": rd.actor_user_id,
                "decision": rd.decision,
                "reason": rd.reason,
                "selected_incident_types": rd.selected_incident_types,
                "selected_priority": rd.selected_priority,
                "selected_multiplicity": rd.selected_multiplicity,
                "selected_department_ids": rd.selected_department_ids,
                "is_override": rd.is_override,
                "created_at": rd.created_at.isoformat(),
            }
            for rd in inc.routing_decisions
        ]
    return base


@router.post("/incidents", status_code=status.HTTP_201_CREATED)
def create_incident(
    payload: IncidentCreate,
    request: Request,
    idempotency_key_header: Optional[str] = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(require_roles("resident")),
    db: Session = Depends(get_db),
):
    """Submit a natural-language Vietnamese resident incident -> persist -> PhoBERT AI -> Calibration -> Selective Routing."""
    t_req_start = time.perf_counter()
    rate_limiter.check(f"incident:{current_user.id}", settings.RATE_LIMIT_INCIDENT_PER_MIN, 60)

    if not current_user.resident:
        raise HTTPException(status_code=400, detail="Tài khoản chưa gắn hồ sơ cư dân.")
    resident = current_user.resident
    idem_key = (idempotency_key_header or payload.idempotency_key or "").strip() or None

    cleaned_desc = payload.description.strip()

    # Idempotency check (prevents duplicate incident/work order on double-tap or network retry!)
    if idem_key:
        existing = (
            db.query(Incident)
            .filter(Incident.resident_id == resident.id, Incident.idempotency_key == idem_key)
            .first()
        )
        if existing:
            if existing.description != cleaned_desc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency-Key đã được sử dụng với nội dung phản ánh khác.",
                )
            return {
                **_serialize_incident_detail(existing, db, viewer_role="resident"),
                "idempotent_replay": True,
            }

    # Resolve building & apartment strictly within resident's authorized building
    apt = resident.apartment
    building_id = payload.building_id or apt.building_id
    if building_id != apt.building_id:
        raise HTTPException(status_code=403, detail="Bạn chỉ được gửi phản ánh thuộc tòa nhà nơi bạn cư trú.")
    apartment_id = payload.apartment_id or apt.id
    if apartment_id != apt.id:
        raise HTTPException(status_code=403, detail="Không được gửi phản ánh nhân danh căn hộ khác.")

    # Step A: Save incident immediately (Time-to-Receipt — NEVER lose a report even if AI fails!)
    t_db_start = time.perf_counter()
    inc = Incident(
        tracking_code=_gen_tracking_code(db),
        resident_id=resident.id,
        building_id=building_id,
        apartment_id=apartment_id,
        floor_label=payload.floor_label or (apt.floor.label if apt.floor else None),
        location_detail=payload.location_detail,
        title=payload.title or payload.description[:80],
        description=cleaned_desc,
        status="received",
        ai_status="pending",
        routing_mode="pending",
        idempotency_key=idem_key,
    )
    db.add(inc)
    try:
        db.flush()
        _record_status(db, "incident", inc.id, None, "received", current_user.id, "Tiếp nhận phản ánh từ cư dân")
        db.commit()
    except IntegrityError:
        db.rollback()
        if idem_key:
            winner = (
                db.query(Incident)
                .filter(Incident.resident_id == resident.id, Incident.idempotency_key == idem_key)
                .first()
            )
            if winner is not None:
                if winner.description != cleaned_desc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Idempotency-Key đã được sử dụng với nội dung phản ánh khác.",
                    )
                return {
                    **_serialize_incident_detail(winner, db, viewer_role="resident"),
                    "idempotent_replay": True,
                }
        raise
    time_to_receipt_ms = round((time.perf_counter() - t_req_start) * 1000.0, 3)

    # Step B: Invoke Real PhoBERT Multi-task Engine (with safe fallback on outage!)
    inc.status = "pending_classification"
    _record_status(db, "incident", inc.id, "received", "pending_classification", None, "Phản ánh đang được phân loại")

    mv = db.query(ModelVersion).filter(ModelVersion.is_active.is_(True)).order_by(ModelVersion.id.desc()).first()
    pv = db.query(RoutingPolicyVersion).filter(RoutingPolicyVersion.is_active.is_(True)).order_by(RoutingPolicyVersion.id.desc()).first()
    mgr_ids = get_managers_for_building(db, building_id)

    ai_timing = {}
    try:
        res = ai_engine.predict(inc.description)
        ai_timing = res["latency_breakdown_ms"]

        pred = IncidentPrediction(
            incident_id=inc.id,
            model_version_id=mv.id,
            routing_policy_version_id=pv.id,
            normalized_text=res["normalized_text"],
            segmented_text=res["segmented_text"],
            bpe_token_count=res["bpe_token_count"],
            token_overflow=res["token_overflow"],
            raw_logits=res["raw_logits"],
            calibrated_probabilities=res["calibrated_probabilities"],
            pred_incident_types=res["pred_incident_types"],
            pred_priority=res["pred_priority"],
            pred_multiplicity=res["pred_multiplicity"],
            pred_departments=res["pred_departments"],
            joint_confidence=res["joint_confidence"],
            p_emergency=res["p_emergency"],
            expedited_emergency=res["expedited_emergency"],
            ai_decision=res["decision"],
            ai_reason=res["reason"],
            latency_breakdown_ms=res["latency_breakdown_ms"],
            device_used=res["device_used"],
        )
        db.add(pred)

        inc.ai_status = "token_overflow" if res["token_overflow"] else "completed"
        inc.effective_incident_types = res["pred_incident_types"]
        inc.effective_priority = res["pred_priority"]
        inc.effective_multiplicity = res["pred_multiplicity"]
        # NFR-SAFE-02: Never assume is_emergency=False when input exceeded 128 BPE tokens!
        inc.is_emergency = True if res["expedited_emergency"] else (None if res["token_overflow"] else False)
        inc.due_at = utcnow() + timedelta(hours=SLA_HOURS_BY_PRIORITY.get(res["pred_priority"], 24))
        inc.status = "classified"
        _record_status(db, "incident", inc.id, "pending_classification", "classified", None, "Hệ thống đã hoàn tất phân loại phản ánh")

        # Map predicted AI labels -> DB Department IDs
        ai_depts = (
            db.query(Department)
            .filter(Department.ai_label.in_(res["pred_departments"]), Department.is_active.is_(True))
            .all()
            if res["pred_departments"]
            else []
        )

        # Operational Mode Risk Control (strictly separate from frozen routing_policy_locked.json):
        # In "advisory" or "shadow" mode, AI predicts & advises BQL but NEVER auto-dispatches without human approval!
        op_mode = (settings.AI_OPERATION_MODE or "active").lower()
        effective_decision = res["decision"]
        effective_reason = res["reason"]
        if op_mode in ("advisory", "shadow") and effective_decision == "auto_route":
            effective_decision = "manual_bql"
            effective_reason = f"{op_mode}_mode_human_approval_required"

        # Optional Shadow Deployment comparison (runs candidate v2 safely without altering operational state)
        if op_mode == "shadow" and shadow_ai_engine.ready:
            try:
                cand_res = shadow_ai_engine.predict(inc.description, presegmented_text=res["segmented_text"])
                write_audit_log(
                    db,
                    current_user,
                    "ai.shadow_comparison",
                    "incident",
                    inc.id,
                    details={
                        "tracking_code": inc.tracking_code,
                        "primary_version": res["model_version"],
                        "candidate_version": cand_res["model_version"],
                        "primary_decision": res["decision"],
                        "candidate_decision": cand_res["decision"],
                        "primary_multiplicity": res["pred_multiplicity"],
                        "candidate_multiplicity": cand_res["pred_multiplicity"],
                        "primary_types": res["pred_incident_types"],
                        "candidate_types": cand_res["pred_incident_types"],
                        "primary_depts": res["pred_departments"],
                        "candidate_depts": cand_res["pred_departments"],
                        "primary_confidence": res["joint_confidence"],
                        "candidate_confidence": cand_res["joint_confidence"],
                    },
                    request=request,
                )
            except Exception:
                pass

        # Auto-route ONLY when operational mode is active AND locked policy accepts AND >= 1 active DB department matches
        if effective_decision == "auto_route" and len(ai_depts) >= 1:
            inc.routing_mode = "auto_route"
            inc.assigned_department_id = ai_depts[0].id
            inc.status = "assigned"
            _record_status(db, "incident", inc.id, "classified", "assigned", None, f"Phản ánh đã được chuyển đến {', '.join(d.name for d in ai_depts)}")

            db.add(
                RoutingDecision(
                    incident_id=inc.id,
                    actor_type="ai",
                    decision="auto_route",
                    reason=res["reason"],
                    selected_incident_types=res["pred_incident_types"],
                    selected_priority=res["pred_priority"],
                    selected_multiplicity=res["pred_multiplicity"],
                    selected_department_ids=[d.id for d in ai_depts],
                    is_override=False,
                )
            )
            # Create Work Order(s) automatically for the matched department(s)
            for dept in ai_depts:
                wo = WorkOrder(
                    work_order_code=_gen_wo_code(db),
                    incident_id=inc.id,
                    department_id=dept.id,
                    title=f"[{inc.tracking_code}] {inc.title}",
                    instructions=inc.description,
                    priority=res["pred_priority"],
                    status="assigned",
                    due_at=inc.due_at,
                )
                db.add(wo)
                db.flush()
                db.add(WorkAssignment(work_order_id=wo.id, to_department_id=dept.id, action="auto_assign", note="Hệ thống tự động phân công theo phân loại sự cố"))
                _record_status(db, "work_order", wo.id, None, "assigned", None, "Tự động tạo từ phản ánh cư dân")

                emp_uids = get_employees_for_department(db, dept.id)
                if emp_uids:
                    notify_users(
                        db,
                        title=f"{'[KHẨN CẤP] ' if inc.is_emergency else ''}Công việc mới {wo.work_order_code}",
                        body=f"Căn hộ {apt.code}: {inc.description[:140]}",
                        user_ids=emp_uids,
                        category="emergency_alert" if inc.is_emergency else "work_order",
                        building_id=building_id,
                        related_incident_id=inc.id,
                        related_work_order_id=wo.id,
                    )

            # Notify resident & managers on emergency
            notify_users(
                db,
                title=f"Phản ánh {inc.tracking_code} đã được tiếp nhận và phân công",
                body=f"Phản ánh của bạn đã được chuyển tới {', '.join(d.name for d in ai_depts)} xử lý.",
                user_ids=[current_user.id],
                category="incident_update",
                related_incident_id=inc.id,
            )
            if inc.is_emergency and mgr_ids:
                notify_users(
                    db,
                    title=f"[KHẨN CẤP] Phản ánh {inc.tracking_code} tại {apt.code}",
                    body="Hệ thống ghi nhận phản ánh có dấu hiệu khẩn cấp và đã kích hoạt ưu tiên xử lý.",
                    user_ids=mgr_ids,
                    category="emergency_alert",
                    building_id=building_id,
                    related_incident_id=inc.id,
                )
        else:
            # Manual BQL Review Queue (multi-incident, insufficient, out-of-scope, low-confidence, or token overflow)
            inc.routing_mode = "manual_bql"
            inc.status = "pending_manager_review"
            _record_status(db, "incident", inc.id, "classified", "pending_manager_review", None, "Ban quản lý đang xem xét và điều phối phản ánh")
            db.add(
                RoutingDecision(
                    incident_id=inc.id,
                    actor_type="ai",
                    decision="manual_bql",
                    reason=effective_reason,
                    selected_incident_types=res["pred_incident_types"],
                    selected_priority=res["pred_priority"],
                    selected_multiplicity=res["pred_multiplicity"],
                    selected_department_ids=[d.id for d in ai_depts],
                    is_override=False,
                )
            )
            if mgr_ids:
                notify_users(
                    db,
                    title=f"{'[KHẨN CẤP - XEM XÉT NGAY] ' if inc.is_emergency else '[Cần xem xét] '}Phản ánh {inc.tracking_code} chờ BQL điều phối",
                    body=f"Nội dung phản ánh tại {apt.code}: {inc.description[:140]}",
                    user_ids=mgr_ids,
                    category="emergency_alert" if inc.is_emergency else "incident_update",
                    building_id=building_id,
                    related_incident_id=inc.id,
                )
            notify_users(
                db,
                title=f"Phản ánh {inc.tracking_code} đã được tiếp nhận",
                body="Ban quản lý đang xem xét phản ánh và sẽ sớm chuyển đến bộ phận phụ trách phù hợp.",
                user_ids=[current_user.id],
                category="incident_update",
                related_incident_id=inc.id,
            )

    except Exception as exc:
        # Scenario E — AI Service Outage: NEVER lose report, NEVER fake prediction, NEVER assume non-emergency!
        inc.ai_status = "unavailable"
        inc.routing_mode = "ai_unavailable"
        inc.is_emergency = None  # Explicitly unknown — NOT assumed False!
        inc.status = "pending_manager_review"
        _record_status(db, "incident", inc.id, "pending_classification", "pending_manager_review", None, "Ban quản lý đang tiếp nhận và kiểm tra phản ánh trực tiếp")
        db.add(
            RoutingDecision(
                incident_id=inc.id,
                actor_type="ai",
                decision="manual_bql",
                reason=f"ai_service_unavailable: {type(exc).__name__}",
                is_override=False,
            )
        )
        if mgr_ids:
            notify_users(
                db,
                title=f"[CẢNH BÁO AI GIÁN ĐOẠN] Kiểm tra ngay phản ánh {inc.tracking_code}",
                body="Dịch vụ AI tạm không khả dụng (không giả định mức ưu tiên). Đề nghị BQL kiểm tra trực tiếp phản ánh này.",
                user_ids=mgr_ids,
                category="emergency_alert",
                building_id=building_id,
                related_incident_id=inc.id,
            )
        notify_users(
            db,
            title=f"Phản ánh {inc.tracking_code} đã được lưu thành công",
            body="Phản ánh của bạn đã được ghi nhận và chuyển trực tiếp tới Ban quản lý kiểm tra.",
            user_ids=[current_user.id],
            category="incident_update",
            related_incident_id=inc.id,
        )

    write_audit_log(
        db,
        current_user,
        "incident.create",
        "incident",
        inc.id,
        details={"tracking_code": inc.tracking_code, "ai_status": inc.ai_status, "routing_mode": inc.routing_mode},
        request=request,
    )
    db.commit()
    db.refresh(inc)

    total_ms = round((time.perf_counter() - t_req_start) * 1000.0, 3)
    db_ms = round(max(0.0, total_ms - ai_timing.get("total_ai_ms", 0.0)), 3)
    detail = _serialize_incident_detail(inc, db, viewer_role="resident")
    detail["idempotent_replay"] = False
    detail["timing_ms"] = {
        "time_to_receipt_ms": time_to_receipt_ms,
        "time_to_routing_ms": total_ms,
        "server_http_ms": total_ms,
        "database_and_app_ms": db_ms,
        **ai_timing,
    }
    return detail


@router.get("/incidents")
def list_incidents(
    status_filter: Optional[str] = Query(None, alias="status"),
    priority: Optional[str] = None,
    routing_mode: Optional[str] = None,
    building_id: Optional[int] = None,
    department_id: Optional[int] = None,
    emergency_only: bool = False,
    review_queue: bool = False,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role = current_user.role.code
    q = db.query(Incident)
    if role == "resident":
        if not current_user.resident:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
        q = q.filter(Incident.resident_id == current_user.resident.id)
    elif role == "manager":
        allowed = get_manager_building_ids(current_user) or []
        q = q.filter(Incident.building_id.in_(allowed))
    elif role == "employee":
        if not current_user.employee:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
        wo_inc_ids = [
            row[0]
            for row in db.query(WorkOrder.incident_id).filter(WorkOrder.department_id == current_user.employee.department_id).distinct().all()
        ]
        if not wo_inc_ids:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
        q = q.filter(Incident.id.in_(wo_inc_ids))

    if review_queue:
        if role not in ("manager", "admin"):
            raise HTTPException(status_code=403, detail="Chỉ Ban quản lý được truy cập AI Review Center.")
        q = q.filter(Incident.status == "pending_manager_review")
    if status_filter:
        q = q.filter(Incident.status == status_filter)
    if priority:
        q = q.filter(Incident.effective_priority == priority)
    if routing_mode:
        q = q.filter(Incident.routing_mode == routing_mode)
    if building_id is not None:
        if role in ("manager", "resident"):
            assert_building_scope(current_user, building_id)
        q = q.filter(Incident.building_id == building_id)
    if department_id is not None:
        q = q.filter(Incident.assigned_department_id == department_id)
    if emergency_only:
        q = q.filter(Incident.is_emergency.is_(True))
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((Incident.tracking_code.ilike(like)) | (Incident.description.ilike(like)) | (Incident.title.ilike(like)))

    total = q.count()
    # Emergency reports surface first when reviewing queue!
    order_clause = [Incident.is_emergency.desc(), Incident.created_at.desc()] if review_queue else [Incident.created_at.desc()]
    rows = q.order_by(*order_clause).offset((page - 1) * page_size).limit(page_size).all()
    include_ai = role in ("manager", "admin")
    return {
        "items": [_serialize_incident_summary(i, include_ai=include_ai) for i in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/incidents/{incident_id}")
def get_incident_detail(
    incident_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_incident_access(current_user, inc, db)
    return _serialize_incident_detail(inc, db, viewer_role=current_user.role.code)


@router.post("/incidents/{incident_id}/review")
def manager_review_incident(
    incident_id: int,
    payload: ManagerReviewDecision,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    """AI Review Center Human-in-the-loop decision: confirm/override/split into 1..N Work Orders without altering AI predictions."""
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_building_scope(current_user, inc.building_id)

    old_status = inc.status
    latest_pred = inc.predictions[-1] if inc.predictions else None

    if payload.action == "request_info":
        assert_incident_transition(inc.status, "waiting_for_info")
        inc.status = "waiting_for_info"
        msg = payload.info_request_message or payload.reason
        _record_status(db, "incident", inc.id, old_status, "waiting_for_info", current_user.id, msg)
        db.add(IncidentComment(incident_id=inc.id, author_user_id=current_user.id, content=f"[Yêu cầu bổ sung thông tin] {msg}", is_internal=False))
        db.add(RoutingDecision(incident_id=inc.id, actor_type="manager", actor_user_id=current_user.id, decision="request_info", reason=payload.reason, is_override=False))
        notify_users(
            db,
            title=f"Ban quản lý yêu cầu bổ sung thông tin cho {inc.tracking_code}",
            body=msg,
            user_ids=[inc.resident.user_id],
            category="incident_update",
            related_incident_id=inc.id,
            created_by_user_id=current_user.id,
        )
    elif payload.action == "close_invalid":
        assert_incident_transition(inc.status, "closed")
        inc.status = "closed"
        inc.closed_at = utcnow()
        if payload.multiplicity:
            inc.effective_multiplicity = payload.multiplicity
        _record_status(db, "incident", inc.id, old_status, "closed", current_user.id, payload.reason)
        db.add(RoutingDecision(incident_id=inc.id, actor_type="manager", actor_user_id=current_user.id, decision="manager_overridden", reason=payload.reason, is_override=True))
        notify_users(
            db,
            title=f"Phản ánh {inc.tracking_code} đã được đóng",
            body=f"Lý do từ Ban quản lý: {payload.reason}",
            user_ids=[inc.resident.user_id],
            category="incident_update",
            related_incident_id=inc.id,
            created_by_user_id=current_user.id,
        )
    else:
        # confirm_and_assign OR override_and_assign -> creates 1..N Work Orders from the SINGLE original Incident!
        if not payload.work_orders:
            raise HTTPException(status_code=400, detail="Cần chỉ định ít nhất 1 công việc (Work Order) để phân công bộ phận.")
        assert_incident_transition(inc.status, "assigned")

        is_override = payload.action == "override_and_assign"
        if payload.incident_types is not None:
            inc.effective_incident_types = payload.incident_types
        if payload.priority is not None:
            inc.effective_priority = payload.priority
            inc.is_emergency = payload.priority == "emergency"
        if payload.multiplicity is not None:
            inc.effective_multiplicity = payload.multiplicity
        if latest_pred and (
            (payload.priority and payload.priority != latest_pred.pred_priority)
            or (payload.multiplicity and payload.multiplicity != latest_pred.pred_multiplicity)
            or (payload.incident_types is not None and set(payload.incident_types) != set(latest_pred.pred_incident_types))
        ):
            is_override = True

        dept_ids = []
        created_wos = []
        for draft in payload.work_orders:
            dept = db.get(Department, draft.department_id)
            if not dept:
                raise HTTPException(status_code=404, detail=f"Không tìm thấy bộ phận ID={draft.department_id}.")
            if draft.assigned_employee_id is not None:
                emp = db.get(Employee, draft.assigned_employee_id)
                if not emp or emp.department_id != dept.id:
                    raise HTTPException(status_code=400, detail="Nhân viên được chọn không thuộc bộ phận tương ứng.")
            wo = WorkOrder(
                work_order_code=_gen_wo_code(db),
                incident_id=inc.id,
                department_id=dept.id,
                assigned_employee_id=draft.assigned_employee_id,
                title=draft.title,
                instructions=draft.instructions or inc.description,
                priority=draft.priority,
                status="assigned",
                due_at=utcnow() + timedelta(hours=draft.due_hours),
                created_by_user_id=current_user.id,
            )
            db.add(wo)
            db.flush()
            db.add(
                WorkAssignment(
                    work_order_id=wo.id,
                    to_department_id=dept.id,
                    assigned_employee_id=draft.assigned_employee_id,
                    assigned_by_user_id=current_user.id,
                    action="manager_assign",
                    note=payload.reason,
                )
            )
            _record_status(db, "work_order", wo.id, None, "assigned", current_user.id, f"BQL phân công từ phản ánh {inc.tracking_code}")
            dept_ids.append(dept.id)
            created_wos.append((wo, dept))

            emp_uids = (
                [db.get(Employee, draft.assigned_employee_id).user_id]
                if draft.assigned_employee_id
                else get_employees_for_department(db, dept.id)
            )
            if emp_uids:
                notify_users(
                    db,
                    title=f"Công việc mới {wo.work_order_code} ({dept.name})",
                    body=f"Phân công từ BQL cho phản ánh {inc.tracking_code}: {wo.title}",
                    user_ids=emp_uids,
                    category="emergency_alert" if draft.priority == "emergency" else "work_order",
                    building_id=inc.building_id,
                    related_incident_id=inc.id,
                    related_work_order_id=wo.id,
                    created_by_user_id=current_user.id,
                )

        inc.assigned_department_id = dept_ids[0]
        inc.status = "assigned"
        _record_status(
            db,
            "incident",
            inc.id,
            old_status,
            "assigned",
            current_user.id,
            f"BQL đã phân công {len(created_wos)} công việc ({payload.reason})",
        )
        db.add(
            RoutingDecision(
                incident_id=inc.id,
                actor_type="manager",
                actor_user_id=current_user.id,
                decision="manager_overridden" if is_override else "manager_confirmed",
                reason=payload.reason,
                selected_incident_types=inc.effective_incident_types,
                selected_priority=inc.effective_priority,
                selected_multiplicity=inc.effective_multiplicity,
                selected_department_ids=dept_ids,
                is_override=is_override,
            )
        )
        notify_users(
            db,
            title=f"Phản ánh {inc.tracking_code} đã được phân công xử lý",
            body=f"Ban quản lý đã phân công {len(created_wos)} hạng mục xử lý tới bộ phận phụ trách.",
            user_ids=[inc.resident.user_id],
            category="incident_update",
            related_incident_id=inc.id,
            created_by_user_id=current_user.id,
        )

    write_audit_log(
        db,
        current_user,
        f"incident.review.{payload.action}",
        "incident",
        inc.id,
        reason=payload.reason,
        details={"work_orders_created": len(payload.work_orders)},
        request=request,
    )
    db.commit()
    db.refresh(inc)
    return _serialize_incident_detail(inc, db, viewer_role=current_user.role.code)


@router.post("/incidents/{incident_id}/supplement")
def resident_supplement_info(
    incident_id: int,
    payload: ResidentSupplementRequest,
    request: Request,
    current_user: User = Depends(require_roles("resident")),
    db: Session = Depends(get_db),
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_incident_access(current_user, inc, db)
    db.add(IncidentComment(incident_id=inc.id, author_user_id=current_user.id, content=f"[Bổ sung thông tin] {payload.additional_info}", is_internal=False))
    if inc.status == "waiting_for_info":
        assert_incident_transition(inc.status, "pending_manager_review")
        inc.status = "pending_manager_review"
        _record_status(db, "incident", inc.id, "waiting_for_info", "pending_manager_review", current_user.id, "Cư dân đã bổ sung thông tin")
        mgr_ids = get_managers_for_building(db, inc.building_id)
        if mgr_ids:
            notify_users(
                db,
                title=f"Cư dân đã bổ sung thông tin cho {inc.tracking_code}",
                body=payload.additional_info[:180],
                user_ids=mgr_ids,
                category="incident_update",
                building_id=inc.building_id,
                related_incident_id=inc.id,
                created_by_user_id=current_user.id,
            )
    write_audit_log(db, current_user, "incident.supplement", "incident", inc.id, request=request)
    db.commit()
    db.refresh(inc)
    return _serialize_incident_detail(inc, db, viewer_role="resident")


@router.post("/incidents/{incident_id}/comments", status_code=status.HTTP_201_CREATED)
def add_incident_comment(
    incident_id: int,
    payload: IncidentCommentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_incident_access(current_user, inc, db)
    is_internal = bool(payload.is_internal and current_user.role.code in ("manager", "employee", "admin"))
    c = IncidentComment(
        incident_id=inc.id,
        work_order_id=payload.work_order_id,
        author_user_id=current_user.id,
        content=payload.content.strip(),
        is_internal=is_internal,
    )
    db.add(c)
    db.flush()
    if not is_internal and current_user.role.code != "resident":
        notify_users(
            db,
            title=f"Trao đổi mới trên phản ánh {inc.tracking_code}",
            body=f"{current_user.full_name}: {payload.content[:140]}",
            user_ids=[inc.resident.user_id],
            category="incident_update",
            related_incident_id=inc.id,
            created_by_user_id=current_user.id,
        )
    db.commit()
    return {"id": c.id, "content": c.content, "is_internal": c.is_internal, "created_at": c.created_at.isoformat()}


@router.post("/incidents/{incident_id}/reopen", status_code=status.HTTP_201_CREATED)
def request_reopen_incident(
    incident_id: int,
    payload: ReopenCreate,
    request: Request,
    current_user: User = Depends(require_roles("resident")),
    db: Session = Depends(get_db),
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_incident_access(current_user, inc, db)
    assert_incident_transition(inc.status, "reopen_requested")
    old_st = inc.status
    inc.status = "reopen_requested"
    req = ReopenRequest(incident_id=inc.id, requested_by_user_id=current_user.id, reason=payload.reason, status="pending")
    db.add(req)
    _record_status(db, "incident", inc.id, old_st, "reopen_requested", current_user.id, payload.reason)
    mgr_ids = get_managers_for_building(db, inc.building_id)
    if mgr_ids:
        notify_users(
            db,
            title=f"Cư dân yêu cầu kiểm tra lại {inc.tracking_code}",
            body=payload.reason,
            user_ids=mgr_ids,
            category="incident_update",
            building_id=inc.building_id,
            related_incident_id=inc.id,
            created_by_user_id=current_user.id,
        )
    write_audit_log(db, current_user, "incident.reopen_request", "incident", inc.id, reason=payload.reason, request=request)
    db.commit()
    return {"id": req.id, "incident_status": inc.status, "reason": req.reason}


@router.post("/incidents/{incident_id}/feedback", status_code=status.HTTP_201_CREATED)
def submit_resident_feedback(
    incident_id: int,
    payload: FeedbackCreate,
    request: Request,
    current_user: User = Depends(require_roles("resident")),
    db: Session = Depends(get_db),
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_incident_access(current_user, inc, db)
    if inc.status not in ("resolved", "closed"):
        raise HTTPException(status_code=409, detail="Chỉ có thể đánh giá sau khi phản ánh đã hoàn thành xử lý.")
    if db.query(ResidentFeedback).filter(ResidentFeedback.incident_id == inc.id).first():
        raise HTTPException(status_code=409, detail="Bạn đã gửi đánh giá cho phản ánh này.")
    fb = ResidentFeedback(incident_id=inc.id, resident_id=current_user.resident.id, rating=payload.rating, comment=payload.comment)
    db.add(fb)
    if inc.status == "resolved":
        inc.status = "closed"
        inc.closed_at = utcnow()
        _record_status(db, "incident", inc.id, "resolved", "closed", current_user.id, f"Cư dân xác nhận & đánh giá {payload.rating}/5 sao")
    write_audit_log(db, current_user, "incident.feedback", "incident", inc.id, details={"rating": payload.rating}, request=request)
    db.commit()
    return {"id": fb.id, "rating": fb.rating, "comment": fb.comment, "incident_status": inc.status}


@router.patch("/incidents/{incident_id}/status")
def update_incident_status(
    incident_id: int,
    payload: IncidentStatusUpdate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_building_scope(current_user, inc.building_id)
    assert_incident_transition(inc.status, payload.status)
    old_st = inc.status
    inc.status = payload.status
    if payload.status == "closed":
        inc.closed_at = utcnow()
    elif payload.status == "resolved":
        inc.resolved_at = utcnow()
    _record_status(db, "incident", inc.id, old_st, payload.status, current_user.id, payload.note)
    write_audit_log(db, current_user, "incident.status_change", "incident", inc.id, reason=payload.note, details={"from": old_st, "to": payload.status}, request=request)
    db.commit()
    return {"id": inc.id, "status": inc.status}


@router.post("/incidents/{incident_id}/attachments", status_code=status.HTTP_201_CREATED)
async def upload_incident_attachment(
    incident_id: int,
    file: UploadFile = File(...),
    attachment_kind: str = Form("resident_evidence"),
    work_order_id: Optional[int] = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_incident_access(current_user, inc, db)
    if attachment_kind not in ("resident_evidence", "before_work", "after_work"):
        raise HTTPException(status_code=400, detail="Loại tệp đính kèm không hợp lệ.")
    if current_user.role.code == "resident" and attachment_kind != "resident_evidence":
        raise HTTPException(status_code=403, detail="Cư dân chỉ được tải lên ảnh minh chứng phản ánh.")

    rel_path, content_type, size_bytes = await validate_and_save_image(file, subdir="incidents")
    att = IncidentAttachment(
        incident_id=inc.id,
        work_order_id=work_order_id,
        uploaded_by_user_id=current_user.id,
        attachment_kind=attachment_kind,
        file_path=rel_path,
        content_type=content_type,
        file_size_bytes=size_bytes,
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    return {
        "id": att.id,
        "incident_id": att.incident_id,
        "attachment_kind": att.attachment_kind,
        "content_type": att.content_type,
        "file_size_bytes": att.file_size_bytes,
        "download_url": f"{settings.API_PREFIX}/incidents/{inc.id}/attachments/{att.id}",
    }


@router.get("/incidents/{incident_id}/attachments/{attachment_id}")
def download_incident_attachment(
    incident_id: int,
    attachment_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Authorized attachment download — never exposes resident files publicly without RBAC check!"""
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản ánh.")
    assert_incident_access(current_user, inc, db)
    att = db.get(IncidentAttachment, attachment_id)
    if not att or att.incident_id != inc.id:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp đính kèm.")
    full_path = (settings.upload_path / att.file_path).resolve()
    if not str(full_path).startswith(str(settings.upload_path.resolve())) or not full_path.exists():
        raise HTTPException(status_code=404, detail="Tệp không còn tồn tại trên máy chủ.")
    return FileResponse(path=str(full_path), media_type=att.content_type)
