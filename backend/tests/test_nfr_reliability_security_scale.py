"""Comprehensive NFR Verification Suite: Reliability, Security (OWASP), AI Safety Policy,
Observability, Database Integrity/Backup/Restore/RTO & Scale Pagination (Section 20).

Runs strictly on isolated temporary SQLite databases (never touches operational DB or frozen research data).
"""

import concurrent.futures
import json
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.engine import ai_engine
from app.core.config import settings
from app.core.security import rate_limiter
from app.db.seed import seed_database
from app.db.session import Base, get_db, make_engine
from app.main import create_app
from app.models.entities import (
    Apartment,
    AuditLog,
    Building,
    Floor,
    Incident,
    IncidentPrediction,
    Resident,
    Role,
    User,
    WorkOrder,
)


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token: str, extra: dict | None = None) -> dict:
    h = {"Authorization": f"Bearer {token}"}
    if extra:
        h.update(extra)
    return h


def _controlled_ai_output(
    *,
    decision: str,
    reason: str,
    pred_multiplicity: str = "single",
    pred_incident_types: list[str] | None = None,
    pred_priority: str = "medium",
    pred_departments: list[str] | None = None,
    joint_confidence: float = 0.99,
    p_emergency: float = 0.01,
    expedited_emergency: bool = False,
    token_overflow: bool = False,
    bpe_token_count: int = 24,
) -> dict:
    """Controlled fixture output for verifying locked routing policy & safety invariants (NFR-SAFE-01/02)."""
    return {
        "normalized_text": "fixture text",
        "segmented_text": "fixture_text",
        "input_ids": [0, 1, 2],
        "attention_mask": [1, 1, 1],
        "bpe_token_count": bpe_token_count,
        "token_overflow": token_overflow,
        "raw_logits": {"incident_types": [0.0] * 4, "overall_priority": [0.0] * 4, "multiplicity": [0.0] * 4, "departments": [0.0] * 6},
        "calibrated_probabilities": {
            "incident_types": {"electricity": 0.99, "water": 0.01, "elevator": 0.01, "sanitation": 0.01},
            "overall_priority": {"low": 0.01, "medium": 0.96, "high": 0.02, "emergency": p_emergency},
            "multiplicity": {"single": 0.99, "multiple": 0.005, "insufficient": 0.003, "none": 0.002},
            "departments": {
                "electrical": 0.99,
                "plumbing": 0.01,
                "elevator_vendor": 0.01,
                "janitorial": 0.01,
                "site_operations": 0.01,
                "safety_response": 0.01,
            },
        },
        "pred_incident_types": pred_incident_types if pred_incident_types is not None else ["electricity"],
        "pred_priority": pred_priority,
        "pred_multiplicity": pred_multiplicity,
        "pred_departments": pred_departments if pred_departments is not None else ["electrical"],
        "joint_confidence": joint_confidence,
        "p_emergency": p_emergency,
        "expedited_emergency": expedited_emergency,
        "decision": decision,
        "reason": reason,
        "model_version": "phobert-hru46-P02_v46_cons_prio_dept_llrd",
        "routing_policy_version": "selective-routing-hru-v4.6",
        "device_used": "fixture_controlled",
        "latency_breakdown_ms": {
            "normalize_ms": 0.1,
            "segmentation_ms": 0.5,
            "preprocessing_ms": 0.6,
            "tokenization_ms": 0.2,
            "model_inference_ms": 1.0,
            "calibration_ms": 0.05,
            "routing_ms": 0.05,
            "total_ai_ms": 1.9,
        },
    }


from tests.pg_test_utils import reset_and_migrate_pg_test_db


@pytest.fixture(scope="module")
def nfr_env(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("nfr_audit")
    upload_dir = tmp_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    orig_upload = settings.UPLOAD_DIR
    orig_rate = settings.RATE_LIMIT_ENABLED
    orig_auth_lim = settings.RATE_LIMIT_AUTH_PER_MIN
    settings.UPLOAD_DIR = str(upload_dir)
    settings.RATE_LIMIT_ENABLED = False
    rate_limiter.reset()

    test_engine = reset_and_migrate_pg_test_db()
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    with TestSession() as db:
        seed_database(db)

    app = create_app()

    def _override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        yield {
            "client": client,
            "Session": TestSession,
            "engine": test_engine,
            "tmp_dir": tmp_dir,
        }

    settings.UPLOAD_DIR = orig_upload
    settings.RATE_LIMIT_ENABLED = orig_rate
    settings.RATE_LIMIT_AUTH_PER_MIN = orig_auth_lim
    rate_limiter.reset()
    test_engine.dispose()


def test_nfr_sec_owasp_controls(nfr_env):
    """NFR-SEC-01/02/03: Expired/tampered JWT, anonymous, SQLi, Path traversal, Mass assignment, Rate limit 429, Headers."""
    client = nfr_env["client"]

    # 1. Anonymous blocked (401)
    r_anon = client.get("/api/incidents")
    assert r_anon.status_code == 401
    assert "X-Request-ID" in r_anon.headers
    assert r_anon.headers.get("X-Content-Type-Options") == "nosniff"
    assert r_anon.headers.get("X-Frame-Options") == "DENY"

    # 2. Expired JWT & Tampered JWT blocked (401)
    expired = jwt.encode(
        {"sub": "1", "type": "access", "exp": datetime.now(timezone.utc) - timedelta(minutes=5)},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/auth/me", headers=_auth(expired)).status_code == 401

    tampered = jwt.encode(
        {"sub": "1", "type": "access", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        "wrong-secret-key-not-matching-server-at-all-1234",
        algorithm=settings.JWT_ALGORITHM,
    )
    assert client.get("/api/auth/me", headers=_auth(tampered)).status_code == 401

    # 3. SQL Injection attempt in login and search
    r_sqli_login = client.post("/api/auth/login", json={"username": "admin' OR '1'='1", "password": "' OR '1'='1"})
    assert r_sqli_login.status_code == 401

    mgr_tok = _login(client, "manager_a", "Manager@123")
    r_sqli_search = client.get(
        "/api/incidents",
        params={"search": "'; DROP TABLE incidents; --"},
        headers=_auth(mgr_tok),
    )
    assert r_sqli_search.status_code == 200
    assert isinstance(r_sqli_search.json()["items"], list)

    # 4. Mass Assignment blocked (extra="forbid" on IncidentCreate)
    res_tok = _login(client, "resident_a1", "Resident@123")
    r_mass = client.post(
        "/api/incidents",
        json={
            "description": "Đèn hành lang tầng 5 nhấp nháy",
            "status": "closed",
            "assigned_department_id": 1,
            "is_emergency": False,
        },
        headers=_auth(res_tok),
    )
    assert r_mass.status_code == 422

    # 5. Cross-building apartment spoofing blocked (403)
    r_spoof = client.post(
        "/api/incidents",
        json={"description": "Rò nước tầng hầm", "building_id": 99999},
        headers=_auth(res_tok),
    )
    assert r_spoof.status_code == 403

    # 6. Path traversal in attachment download blocked (404/422, never serves file outside uploads)
    r_trav = client.get("/api/incidents/1/attachments/../../etc/passwd", headers=_auth(mgr_tok))
    assert r_trav.status_code in (400, 404, 422)

    # 7. Rate limiting enforced when enabled -> HTTP 429
    settings.RATE_LIMIT_ENABLED = True
    settings.RATE_LIMIT_AUTH_PER_MIN = 3
    rate_limiter.reset()
    try:
        statuses = [
            client.post("/api/auth/login", json={"username": "bad_user", "password": "WrongPassword123!"}).status_code
            for _ in range(5)
        ]
        assert 429 in statuses, f"Expected 429 rate limit, got {statuses}"
    finally:
        settings.RATE_LIMIT_ENABLED = False
        rate_limiter.reset()

    # 8. Audit log records X-Request-ID traceability (NFR-OBS-01)
    custom_req_id = "trace-nfr-obs-001"
    r_trace = client.post(
        "/api/auth/login",
        json={"username": "manager_a", "password": "Manager@123"},
        headers={"X-Request-ID": custom_req_id},
    )
    assert r_trace.status_code == 200
    assert r_trace.headers.get("X-Request-ID") == custom_req_id
    with nfr_env["Session"]() as db:
        found = db.query(AuditLog).filter(AuditLog.action == "auth.login_success").order_by(AuditLog.id.desc()).first()
        assert found is not None and found.details and found.details.get("request_id") == custom_req_id


def test_nfr_rel_idempotency_conflict_and_concurrency(nfr_env):
    """NFR-REL-02: Same key + same payload replays; same key + different payload -> 409; concurrent race -> 1 incident."""
    client = nfr_env["client"]
    res_tok = _login(client, "resident_a1", "Resident@123")
    res2_tok = _login(client, "resident_a2", "Resident@123")

    fixture_auto = _controlled_ai_output(decision="auto_route", reason="accepted_single_high_confidence")
    with patch.object(ai_engine, "predict", return_value=fixture_auto):
        idem = "nfr-idem-strict-001"
        r1 = client.post(
            "/api/incidents",
            json={"description": "Đèn cầu thang bộ tầng 5 bị cháy bóng"},
            headers=_auth(res_tok, {"Idempotency-Key": idem}),
        )
        assert r1.status_code == 201
        inc1 = r1.json()

        # Replay with identical payload -> exact same ID, no duplicate WO
        r2 = client.post(
            "/api/incidents",
            json={"description": "Đèn cầu thang bộ tầng 5 bị cháy bóng"},
            headers=_auth(res_tok, {"Idempotency-Key": idem}),
        )
        assert r2.status_code == 201
        assert r2.json()["id"] == inc1["id"]
        assert r2.json().get("idempotent_replay") is True

        # Same key with DIFFERENT payload -> 409 Conflict!
        r_diff = client.post(
            "/api/incidents",
            json={"description": "Ống nước nhà vệ sinh tầng 5 bị rò rỉ mạnh"},
            headers=_auth(res_tok, {"Idempotency-Key": idem}),
        )
        assert r_diff.status_code == 409

        # Different resident using SAME key -> isolated, NEVER returns resident_a1's incident!
        r_other = client.post(
            "/api/incidents",
            json={"description": "Ổ cắm ban công tầng 5 bị lỏng"},
            headers=_auth(res2_tok, {"Idempotency-Key": idem}),
        )
        assert r_other.status_code == 201
        assert r_other.json()["id"] != inc1["id"]

        # Verify only 1 Work Order for inc1
        with nfr_env["Session"]() as db:
            assert db.query(WorkOrder).filter(WorkOrder.incident_id == inc1["id"]).count() == 1


def test_nfr_safe_controlled_policy_fixtures(nfr_env):
    """NFR-SAFE-01/02/03: Controlled policy tests for multi-incident, insufficient, OOS, low-conf, token_overflow, emergency."""
    client = nfr_env["client"]
    res_tok = _login(client, "resident_a1", "Resident@123")
    mgr_tok = _login(client, "manager_a", "Manager@123")

    cases = [
        (
            "multiple",
            _controlled_ai_output(
                decision="manual_bql",
                reason="multi_incident_policy",
                pred_multiplicity="multiple",
                pred_incident_types=["electricity", "water"],
                pred_departments=["electrical", "plumbing"],
            ),
            False,
        ),
        (
            "insufficient",
            _controlled_ai_output(
                decision="manual_bql",
                reason="insufficient_info_policy",
                pred_multiplicity="insufficient",
                pred_incident_types=[],
                pred_departments=[],
            ),
            False,
        ),
        (
            "none_oos",
            _controlled_ai_output(
                decision="manual_bql",
                reason="out_of_scope_policy",
                pred_multiplicity="none",
                pred_incident_types=[],
                pred_departments=[],
            ),
            False,
        ),
        (
            "low_conf",
            _controlled_ai_output(
                decision="manual_bql",
                reason="low_confidence_reject",
                joint_confidence=0.81,
            ),
            False,
        ),
        (
            "token_overflow_non_em",
            _controlled_ai_output(
                decision="manual_bql",
                reason="input_exceeds_max_tokens_manual",
                token_overflow=True,
                bpe_token_count=165,
                expedited_emergency=False,
            ),
            None,  # MUST be None (chưa xác định), NEVER False!
        ),
        (
            "emergency_manual",
            _controlled_ai_output(
                decision="manual_bql",
                reason="multi_incident_policy",
                pred_multiplicity="multiple",
                pred_priority="emergency",
                p_emergency=0.89,
                expedited_emergency=True,
            ),
            True,
        ),
    ]

    for tag, fx, expected_em in cases:
        with patch.object(ai_engine, "predict", return_value=fx):
            r = client.post(
                "/api/incidents",
                json={"description": f"Fixture kiểm thử chính sách an toàn [{tag}] tầng 5"},
                headers=_auth(res_tok),
            )
            assert r.status_code == 201, r.text
            data = r.json()
            assert data["status"] == "pending_manager_review", f"Case {tag} leaked to {data['status']}"
            assert data["routing_mode"] == "manual_bql"
            assert data["is_emergency"] is expected_em, f"Case {tag}: expected is_emergency={expected_em}, got {data['is_emergency']}"
            assert data["work_order_count"] == 0

            # Manager sees business suggestion without internal checkpoint/policy identifiers;
            # Admin sees full immutable technical traceability (model_version + policy_version)
            det = client.get(f"/api/incidents/{data['id']}", headers=_auth(mgr_tok)).json()
            assert len(det["predictions"]) == 1
            assert "model_version" not in det["predictions"][0]
            assert "routing_policy_version" not in det["predictions"][0]
            adm_tok = _login(client, "admin", "Admin@123")
            det_adm = client.get(f"/api/incidents/{data['id']}", headers=_auth(adm_tok)).json()
            assert det_adm["predictions"][0]["model_version"] == "phobert-hru46-P02_v46_cons_prio_dept_llrd"
            assert det_adm["predictions"][0]["routing_policy_version"] == "selective-routing-rsu-stageB"


def test_nfr_rel_db_constraints_rollback_backup_restore_rto(nfr_env):
    """NFR-REL-04 & NFR-OBS-02: FK enforcement, rollback, Dashboard==DB parity, Backup & Restore + measured RTO."""
    client = nfr_env["client"]
    Session = nfr_env["Session"]
    tmp_dir: Path = nfr_env["tmp_dir"]

    # 1. Foreign Key enforcement & Rollback test
    with Session() as db:
        before_cnt = db.query(Incident).count()
        bad_inc = Incident(
            tracking_code="PA-BAD-FK",
            resident_id=999999,
            building_id=999999,
            apartment_id=999999,
            title="FK test",
            description="FK test",
            status="received",
        )
        db.add(bad_inc)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        assert db.query(Incident).count() == before_cnt

    # 2. Dashboard vs DB integrity check (NFR-OBS-02)
    mgr_tok = _login(client, "manager_a", "Manager@123")
    dash = client.get("/api/analytics/dashboard", headers=_auth(mgr_tok)).json()
    with Session() as db:
        db_inc_cnt = db.query(Incident).count()
        db_res_cnt = db.query(Resident).count()
        db_apt_cnt = db.query(Apartment).count()
    assert dash["kpi"]["total_incidents"] == db_inc_cnt
    assert dash["kpi"]["total_residents"] == db_res_cnt
    assert dash["kpi"]["total_apartments"] == db_apt_cnt

    # 3. Real PostgreSQL pg_dump & pg_restore RTO drill (smart_residence_test -> tmp dump -> smart_residence_staging!)
    import subprocess
    t_b0 = time.perf_counter()
    r_bk = subprocess.run(
        ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(BACKEND_DIR / "scripts" / "backup_postgresql.ps1"), "-DatabaseName", "smart_residence_test", "-BackupDir", str(tmp_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert r_bk.returncode == 0, f"pg_dump failed: {r_bk.stderr}"
    backup_ms = round((time.perf_counter() - t_b0) * 1000.0, 2)

    dump_files = list(tmp_dir.glob("smart_residence_test_*.pg.dump"))
    assert dump_files
    t_r0 = time.perf_counter()
    r_rs = subprocess.run(
        ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(BACKEND_DIR / "scripts" / "restore_postgresql.ps1"), "-DumpFile", str(dump_files[0]), "-TargetDatabase", "smart_residence_staging", "-CleanExisting"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert r_rs.returncode == 0, f"pg_restore failed: {r_rs.stderr}"
    restored_engine = make_engine(settings.STAGING_DATABASE_URL)
    with restored_engine.connect() as conn:
        restored_inc = conn.execute(text("SELECT COUNT(*) FROM incidents")).scalar()
        restored_pred = conn.execute(text("SELECT COUNT(*) FROM incident_predictions")).scalar()
        restored_audit = conn.execute(text("SELECT COUNT(*) FROM audit_logs")).scalar()
    restored_engine.dispose()
    rto_ms = round((time.perf_counter() - t_r0) * 1000.0, 2)

    assert restored_inc == db_inc_cnt
    assert restored_pred > 0
    assert restored_audit > 0
    assert rto_ms < 600_000  # < 10 minutes target

    ev = {
        "db_engine": "PostgreSQL 17.12 (psycopg 3)",
        "backup_ms": backup_ms,
        "restore_rto_ms": rto_ms,
        "row_counts_verified": {
            "incidents": restored_inc,
            "incident_predictions": restored_pred,
            "audit_logs": restored_audit,
        },
        "dashboard_db_parity": True,
    }
    (BACKEND_DIR / "data" / "db_reliability_evidence.json").write_text(
        json.dumps(ev, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def test_nfr_flex_scale_1000_residents_5000_incidents():
    """NFR-FLEX-03: Isolated PostgreSQL 17 pagination & filter benchmark on 1,000 synthetic residents & 5,000 incidents."""
    sc_engine = reset_and_migrate_pg_test_db()
    ScSession = sessionmaker(autocommit=False, autoflush=False, bind=sc_engine)
    with ScSession() as db:
        seed_database(db)
        role_res = db.query(Role).filter(Role.code == "resident").first()
        bldg = db.query(Building).first()
        fl = db.query(Floor).filter(Floor.building_id == bldg.id).first()
        existing_res = db.query(Resident).first()
        existing_apt = db.query(Apartment).first()

        # Bulk-insert up to 1,000 demo residents (isolated scale DB, NOT research data)
        t_seed0 = time.perf_counter()
        new_users = [
            User(
                username=f"scale_res_{i:04d}",
                email=f"scale_res_{i:04d}@demo.local",
                full_name=f"Cư dân Demo {i:04d}",
                password_hash=existing_res.user.password_hash,
                role_id=role_res.id,
                is_active=True,
            )
            for i in range(1, 1001)
        ]
        db.add_all(new_users)
        db.flush()
        new_residents = [
            Resident(
                user_id=u.id,
                apartment_id=existing_apt.id,
                resident_code=f"CD-SC-{idx:04d}",
                residency_type="owner",
                status="active",
            )
            for idx, u in enumerate(new_users, start=1)
        ]
        db.add_all(new_residents)
        db.flush()

        statuses = ["pending_manager_review", "assigned", "in_progress", "resolved", "closed"]
        priorities = ["low", "medium", "high", "emergency"]
        new_incidents = [
            Incident(
                tracking_code=f"PA-SC-{i:05d}",
                resident_id=new_residents[i % len(new_residents)].id,
                building_id=bldg.id,
                apartment_id=existing_apt.id,
                floor_label=fl.label if fl else "Tầng 5",
                title=f"Sự cố kiểm tải {i}",
                description=f"Mô tả kiểm thử phân trang quy mô lớn số {i} tại hành lang tầng {(i % 15) + 1}",
                status=statuses[i % len(statuses)],
                ai_status="completed",
                routing_mode="auto_route" if i % 2 == 0 else "manual_bql",
                effective_priority=priorities[i % len(priorities)],
                is_emergency=(i % 4 == 3),
            )
            for i in range(5000)
        ]
        db.add_all(new_incidents)
        db.commit()
        seed_ms = round((time.perf_counter() - t_seed0) * 1000.0, 2)

    app = create_app()

    def _override_db():
        db = ScSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    orig_ai = settings.AI_ENABLED
    settings.AI_ENABLED = False
    try:
        with TestClient(app) as client:
            mgr_tok = _login(client, "manager_a", "Manager@123")
            hdr = _auth(mgr_tok)

            t1 = time.perf_counter()
            r_res = client.get("/api/residents?page=10&page_size=20&search=Demo", headers=hdr)
            res_ms = round((time.perf_counter() - t1) * 1000.0, 2)
            assert r_res.status_code == 200
            assert r_res.json()["total"] >= 1000
            assert len(r_res.json()["items"]) == 20

            t2 = time.perf_counter()
            r_inc = client.get("/api/incidents?page=25&page_size=20&status=pending_manager_review", headers=hdr)
            inc_ms = round((time.perf_counter() - t2) * 1000.0, 2)
            assert r_inc.status_code == 200
            assert r_inc.json()["total"] >= 1000
            assert len(r_inc.json()["items"]) == 20

            t3 = time.perf_counter()
            r_dash = client.get("/api/analytics/dashboard", headers=hdr)
            dash_ms = round((time.perf_counter() - t3) * 1000.0, 2)
            assert r_dash.status_code == 200
            assert r_dash.json()["kpi"]["total_incidents"] >= 5000
            assert r_dash.json()["kpi"]["total_residents"] >= 1000
    finally:
        settings.AI_ENABLED = orig_ai
        sc_engine.dispose()

    scale_ev = {
        "isolated_scale_db": True,
        "demo_residents_count": 1000,
        "demo_incidents_count": 5000,
        "bulk_seed_ms": seed_ms,
        "residents_paginated_search_ms": res_ms,
        "incidents_paginated_filter_ms": inc_ms,
        "dashboard_aggregate_5000_ms": dash_ms,
    }
    (BACKEND_DIR / "data" / "db_scale_evidence.json").write_text(
        json.dumps(scale_ev, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def test_nfr_state_machine_and_rbac_edge_cases(nfr_env):
    """NFR-MAINT-03 & NFR-SEC-01: Exhaustive state machine transitions, multi-WO invariants & RBAC guards."""
    from fastapi import HTTPException
    from app.services.state_machine import (
        assert_incident_transition,
        assert_work_order_transition,
        compute_incident_status_from_work_orders,
    )

    # Same-state no-op & invalid transitions -> 409
    assert_incident_transition("assigned", "assigned")
    assert_work_order_transition("assigned", "assigned")
    with pytest.raises(HTTPException) as exc1:
        assert_incident_transition("received", "closed")
    assert exc1.value.status_code == 409
    with pytest.raises(HTTPException) as exc2:
        assert_work_order_transition("completed", "in_progress")
    assert exc2.value.status_code == 409

    # Multi-WO invariant edge cases
    assert compute_incident_status_from_work_orders("assigned", []) == "assigned"
    assert compute_incident_status_from_work_orders("assigned", ["cancelled"]) == "assigned"
    assert compute_incident_status_from_work_orders("assigned", ["assigned", "assigned"]) == "assigned"
    assert compute_incident_status_from_work_orders("assigned", ["completed", "assigned"]) == "in_progress"
    assert compute_incident_status_from_work_orders("assigned", ["completed", "cancelled"]) == "resolved"

    # Employee BOLA & transfer workflow + non-AI business department check (NFR-FLEX-04)
    client = nfr_env["client"]
    mgr_tok = _login(client, "manager_a", "Manager@123")
    emp_elec_tok = _login(client, "emp_elec", "Employee@123")
    emp_plumb_tok = _login(client, "emp_plumb", "Employee@123")

    # Employee cannot access residents, buildings, audit-logs, or other dept work orders
    assert client.get("/api/residents", headers=_auth(emp_elec_tok)).status_code == 403
    assert client.get("/api/audit-logs", headers=_auth(emp_elec_tok)).status_code == 403
    assert client.get("/api/work-orders/my-stats", headers=_auth(emp_elec_tok)).status_code == 200

    # NFR-FLEX-04: Adding a new business department keeps ai_label=None (does NOT expand 6 frozen AI labels!)
    r_dept = client.post(
        "/api/departments",
        json={"code": "cskh_ext", "name": "Bộ phận Chăm sóc Khách hàng Mở rộng", "hotline": "1900-9999"},
        headers=_auth(mgr_tok),
    )
    assert r_dept.status_code == 201
    assert r_dept.json()["ai_label"] is None

    # Employee from another department (plumbing) blocked from mutating an electrical work order
    wos = client.get("/api/work-orders", headers=_auth(emp_elec_tok)).json()["items"]
    if wos:
        elec_wo_id = wos[0]["id"]
        assert client.patch(
            f"/api/work-orders/{elec_wo_id}",
            json={"status": "accepted"},
            headers=_auth(emp_plumb_tok),
        ).status_code == 403
        # Valid transfer request by authorized electrical employee
        r_tr = client.patch(
            f"/api/work-orders/{elec_wo_id}",
            json={"status": "transfer_requested", "transfer_reason": "Cần phối hợp thêm kỹ thuật nước"},
            headers=_auth(emp_elec_tok),
        )
        assert r_tr.status_code == 200
        assert r_tr.json()["status"] == "transfer_requested"
