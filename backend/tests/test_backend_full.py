"""Comprehensive Backend, Database, Security, RBAC, State Machine & E2E Scenarios A-H Tests (Sections 22 & 25)."""

import io
import shutil
import struct
import sys
import zlib
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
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
from app.models.entities import Incident, IncidentPrediction, User, WorkOrder


def _make_valid_png_bytes() -> bytes:
    """Create a real 1x1 valid PNG binary for file upload security tests."""
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data))
    raw = zlib.compress(b"\x00\xff\x00\x00")
    idat = struct.pack(">I", len(raw)) + b"IDAT" + raw + struct.pack(">I", zlib.crc32(b"IDAT" + raw))
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    return sig + ihdr + idat + iend


from tests.pg_test_utils import reset_and_migrate_pg_test_db


@pytest.fixture(scope="module")
def test_env(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("rms_test")
    upload_dir = tmp_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    orig_upload = settings.UPLOAD_DIR
    orig_rate = settings.RATE_LIMIT_ENABLED
    settings.UPLOAD_DIR = str(upload_dir)
    settings.RATE_LIMIT_ENABLED = False
    rate_limiter.reset()

    test_engine = reset_and_migrate_pg_test_db()
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    with TestSession() as db:
        seed_database(db)

    if not ai_engine.ready:
        ai_engine.load()

    app = create_app()

    def _override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        yield {"client": client, "Session": TestSession, "engine": test_engine, "tmp_dir": tmp_dir}

    ai_engine.shutdown()
    test_engine.dispose()
    settings.UPLOAD_DIR = orig_upload
    settings.RATE_LIMIT_ENABLED = orig_rate


def _login(client: TestClient, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def _hdr(token: str, extra: dict = None) -> dict:
    h = {"Authorization": f"Bearer {token}"}
    if extra:
        h.update(extra)
    return h


def test_01_health_and_frozen_artifacts(test_env):
    client = test_env["client"]
    # 1. Public /health returns ONLY operational status — NEVER exposes internal thresholds, model version, or SHA-256!
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["database"] == "connected"
    assert body["ai_engine"]["ready"] is True
    for forbidden_key in ("tau_route", "tau_emergency", "dataset_manifest_sha256", "model_version", "policy_version"):
        assert forbidden_key not in body["ai_engine"], f"Public /health leaked {forbidden_key}"

    # 2. Diagnostics & Research endpoints MUST block anonymous (401) and non-admin roles (403)
    assert client.get("/api/diagnostics/ai").status_code == 401
    mgr_tok = _login(client, "manager_a", "Manager@123")["access_token"]
    res_tok = _login(client, "resident_a1", "Resident@123")["access_token"]
    assert client.get("/api/diagnostics/ai", headers=_hdr(mgr_tok)).status_code == 403
    assert client.get("/api/diagnostics/ai", headers=_hdr(res_tok)).status_code == 403
    assert client.get("/api/analytics/research-summary", headers=_hdr(mgr_tok)).status_code == 403

    # 3. Technical Admin CAN inspect internal frozen artifact diagnostics for auditability
    adm_tok = _login(client, "admin", "Admin@123")["access_token"]
    r_diag = client.get("/api/diagnostics/ai", headers=_hdr(adm_tok))
    assert r_diag.status_code == 200
    diag = r_diag.json()
    assert diag["ai_engine"]["tau_route"] == 0.60
    assert diag["ai_engine"]["tau_emergency"] == 0.12
    assert diag["ai_engine"]["dataset_manifest_sha256"] == "c4f67febd8eadb419dccb68e9b15a6d4cd7cc5e7cca5606e24ff684306cba1c1"
    assert "drift_monitoring" in diag and diag["drift_monitoring"]["monitoring_status"] in ("healthy", "attention_required")
    assert "priority_distribution" in diag["drift_monitoring"]


def test_02_auth_password_hashing_refresh_logout_and_recovery(test_env):
    client = test_env["client"]
    # Verify password is NEVER stored plaintext
    with test_env["Session"]() as db:
        u = db.query(User).filter(User.username == "resident_a1").first()
        assert u.password_hash != "Resident@123"
        assert u.password_hash.startswith("$2b$")

    # Wrong password -> 401
    bad = client.post("/api/auth/login", json={"username": "resident_a1", "password": "WrongPassword1"})
    assert bad.status_code == 401

    # Login -> refresh rotation -> logout revokes new refresh token
    tok = _login(client, "resident_a1", "Resident@123")
    r_ref = client.post("/api/auth/refresh", json={"refresh_token": tok["refresh_token"]})
    assert r_ref.status_code == 200
    new_tok = r_ref.json()

    # Old rotated refresh token must be rejected
    r_old = client.post("/api/auth/refresh", json={"refresh_token": tok["refresh_token"]})
    assert r_old.status_code == 401

    # Logout revokes current refresh token
    r_out = client.post("/api/auth/logout", json={"refresh_token": new_tok["refresh_token"]}, headers=_hdr(new_tok["access_token"]))
    assert r_out.status_code == 200
    r_after = client.post("/api/auth/refresh", json={"refresh_token": new_tok["refresh_token"]})
    assert r_after.status_code == 401

    # Non-enumerating password recovery
    r_rec = client.post("/api/auth/recover", json={"username_or_email": "nonexistent@chungcu.vn"})
    assert r_rec.status_code == 200


def test_03_scenario_A_auto_route_end_to_end(test_env):
    """Scenario A: Clear single incident -> PhoBERT auto-routes -> Employee accepts/starts/completes -> Resident rates."""
    client = test_env["client"]
    res_tok = _login(client, "resident_a1", "Resident@123")["access_token"]
    mgr_tok = _login(client, "manager_a", "Manager@123")["access_token"]

    # Clear single electrical incident
    r = client.post(
        "/api/incidents",
        json={
            "description": "Đèn chiếu sáng hành lang tầng 5 tòa A bị tắt hoàn toàn từ tối qua, công tắc không hoạt động, nhờ kỹ thuật điện kiểm tra thay bóng.",
            "floor_label": "Tầng 5",
            "location_detail": "Hành lang trước căn hộ A-0501",
        },
        headers=_hdr(res_tok, {"Idempotency-Key": "scen-A-001"}),
    )
    assert r.status_code == 201, r.text
    inc = r.json()
    assert inc["tracking_code"].startswith("PA-2026-")
    assert inc["ai_status"] == "completed"
    assert inc["timing_ms"]["time_to_receipt_ms"] >= 0

    # Check manager view has immutable AI prediction
    r_mgr = client.get(f"/api/incidents/{inc['id']}", headers=_hdr(mgr_tok))
    assert r_mgr.status_code == 200
    det = r_mgr.json()
    assert len(det["predictions"]) == 1
    assert det["predictions"][0]["pred_multiplicity"] == "single"

    # If model auto-routed, verify work order exists; if high threshold routed to BQL, verify BQL assigns cleanly
    if inc["routing_mode"] == "auto_route":
        assert inc["status"] == "assigned"
        assert len(det["work_orders"]) >= 1
        wo = det["work_orders"][0]
    else:
        # Still handle cleanly if calibrated confidence was slightly below 0.98
        elec_dept_id = next(d["id"] for d in client.get("/api/departments", headers=_hdr(mgr_tok)).json()["items"] if d["ai_label"] == "electrical")
        rev = client.post(
            f"/api/incidents/{inc['id']}/review",
            json={
                "action": "confirm_and_assign",
                "reason": "Xác nhận sự cố điện đơn lẻ",
                "work_orders": [{"department_id": elec_dept_id, "title": "Thay đèn hành lang tầng 5", "priority": "medium"}],
            },
            headers=_hdr(mgr_tok),
        )
        assert rev.status_code == 200
        wo = rev.json()["work_orders"][0]

    # Department employee executes work order (find matching department employee)
    dept_to_emp = {
        "electrical": "emp_elec",
        "plumbing": "emp_plumb",
        "elevator_vendor": "emp_elev",
        "janitorial": "emp_janit",
        "site_operations": "emp_ops",
        "safety_response": "emp_safety",
    }
    depts = {d["id"]: d["ai_label"] for d in client.get("/api/departments", headers=_hdr(mgr_tok)).json()["items"]}
    emp_user = dept_to_emp[depts[wo["department_id"]]]
    emp_tok = _login(client, emp_user, "Employee@123")["access_token"]

    assert client.patch(f"/api/work-orders/{wo['id']}", json={"status": "accepted"}, headers=_hdr(emp_tok)).status_code == 200
    assert client.patch(f"/api/work-orders/{wo['id']}", json={"status": "in_progress", "note": "Đang thay bóng đèn"}, headers=_hdr(emp_tok)).status_code == 200
    assert client.patch(
        f"/api/work-orders/{wo['id']}",
        json={"status": "completed", "resolution_summary": "Đã thay mới bóng LED hành lang tầng 5, kiểm tra sáng ổn định."},
        headers=_hdr(emp_tok),
    ).status_code == 200

    # Incident must automatically transition to resolved & notify resident
    inc_after = client.get(f"/api/incidents/{inc['id']}", headers=_hdr(res_tok)).json()
    assert inc_after["status"] == "resolved"

    # Resident submits 5-star feedback -> incident closes!
    fb = client.post(f"/api/incidents/{inc['id']}/feedback", json={"rating": 5, "comment": "Xử lý nhanh gọn!"}, headers=_hdr(res_tok))
    assert fb.status_code == 201
    assert fb.json()["incident_status"] == "closed"


def test_04_scenario_B_multi_incident_manual_review_and_multi_wo_invariant(test_env):
    """Scenario B: Multi-incident -> AI forces manual_bql -> Manager splits into 2 Work Orders -> AI prediction immutable."""
    client = test_env["client"]
    res_tok = _login(client, "resident_a1", "Resident@123")["access_token"]
    mgr_tok = _login(client, "manager_a", "Manager@123")["access_token"]
    elec_tok = _login(client, "emp_elec", "Employee@123")["access_token"]
    plumb_tok = _login(client, "emp_plumb", "Employee@123")["access_token"]

    r = client.post(
        "/api/incidents",
        json={
            "description": "Tại sảnh tầng 5, đèn hành lang đã tắt hoàn toàn từ tối qua. Ngoài ra, thang máy số 2 bị kẹt nút gọi tầng không lên xuống được và đường ống nước gần hộp kỹ thuật cũng đang rò rỉ chảy tràn ra sàn.",
        },
        headers=_hdr(res_tok, {"Idempotency-Key": "scen-B-001"}),
    )
    assert r.status_code == 201
    inc = r.json()
    # Multi-incident MUST go to manual_bql (never auto-routed)!
    assert inc["routing_mode"] == "manual_bql"
    assert inc["status"] == "pending_manager_review"

    det_before = client.get(f"/api/incidents/{inc['id']}", headers=_hdr(mgr_tok)).json()
    orig_pred = det_before["predictions"][0]
    assert orig_pred["ai_decision"] == "manual_bql"
    assert orig_pred["pred_multiplicity"] == "multiple" or orig_pred["ai_reason"] == "low_confidence_reject"

    # Manager splits 1 incident into 2 separate Work Orders (electrical + plumbing)
    depts = {d["ai_label"]: d["id"] for d in client.get("/api/departments", headers=_hdr(mgr_tok)).json()["items"] if d["ai_label"]}
    rev = client.post(
        f"/api/incidents/{inc['id']}/review",
        json={
            "action": "override_and_assign",
            "reason": "Tách 2 công việc độc lập cho Điện và Nước từ phản ánh đa sự cố",
            "incident_types": ["electricity", "water", "sanitation"],
            "priority": "high",
            "multiplicity": "multiple",
            "work_orders": [
                {"department_id": depts["electrical"], "title": "Sửa đèn hành lang tầng 5", "priority": "high"},
                {"department_id": depts["plumbing"], "title": "Xử lý rò rỉ ống hộp kỹ thuật tầng 5", "priority": "high"},
            ],
        },
        headers=_hdr(mgr_tok),
    )
    assert rev.status_code == 200
    det_after = rev.json()
    assert len(det_after["work_orders"]) == 2
    # Original AI prediction MUST NOT be overwritten!
    assert det_after["predictions"][0] == orig_pred
    assert len(det_after["routing_decisions"]) == 2
    assert det_after["routing_decisions"][-1]["actor_type"] == "manager"

    wo1, wo2 = det_after["work_orders"]
    # Complete ONLY WO#1 -> parent Incident must stay in_progress (NOT resolved!)
    client.patch(f"/api/work-orders/{wo1['id']}", json={"status": "in_progress"}, headers=_hdr(elec_tok))
    client.patch(f"/api/work-orders/{wo1['id']}", json={"status": "completed", "resolution_summary": "Xong điện"}, headers=_hdr(elec_tok))
    mid = client.get(f"/api/incidents/{inc['id']}", headers=_hdr(mgr_tok)).json()
    assert mid["status"] == "in_progress"

    # Complete WO#2 -> NOW parent Incident becomes resolved!
    client.patch(f"/api/work-orders/{wo2['id']}", json={"status": "in_progress"}, headers=_hdr(plumb_tok))
    client.patch(f"/api/work-orders/{wo2['id']}", json={"status": "completed", "resolution_summary": "Xong ống nước"}, headers=_hdr(plumb_tok))
    end = client.get(f"/api/incidents/{inc['id']}", headers=_hdr(mgr_tok)).json()
    assert end["status"] == "resolved"


def test_05_scenario_C_emergency_and_D_insufficient_info_loop(test_env):
    """Scenarios C (Emergency expedited) & D (Insufficient info -> BQL asks resident -> resident supplements)."""
    client = test_env["client"]
    res_tok = _login(client, "resident_a1", "Resident@123")["access_token"]
    mgr_tok = _login(client, "manager_a", "Manager@123")["access_token"]

    # Scenario C: Emergency (elevator trapped / smoke / electrical spark)
    r_em = client.post(
        "/api/incidents",
        json={"description": "Khẩn cấp! Tủ điện tầng 5 đang phát tia lửa, bốc khói khét nồng nặc và có nguy cơ cháy lan sang hành lang!"},
        headers=_hdr(res_tok, {"Idempotency-Key": "scen-C-001"}),
    )
    assert r_em.status_code == 201
    em_inc = r_em.json()
    assert em_inc["is_emergency"] is True

    # Scenario D: Insufficient info -> manual_bql -> manager requests info -> resident supplements
    r_ins = client.post(
        "/api/incidents",
        json={"description": "Khu vực gần nhà tôi có vấn đề hơi bất thường, nhờ ban quản lý kiểm tra giúp xem sao."},
        headers=_hdr(res_tok, {"Idempotency-Key": "scen-D-001"}),
    )
    assert r_ins.status_code == 201
    ins_inc = r_ins.json()
    assert ins_inc["routing_mode"] == "manual_bql"
    assert ins_inc["status"] == "pending_manager_review"

    req_info = client.post(
        f"/api/incidents/{ins_inc['id']}/review",
        json={"action": "request_info", "reason": "Thiếu vị trí và mô tả cụ thể", "info_request_message": "Anh/chị vui lòng cho biết rõ sự cố xảy ra ở thiết bị nào?"},
        headers=_hdr(mgr_tok),
    )
    assert req_info.status_code == 200
    assert req_info.json()["status"] == "waiting_for_info"

    sup = client.post(
        f"/api/incidents/{ins_inc['id']}/supplement",
        json={"additional_info": "Đường ống thoát sàn ban công bị nghẹt nước tràn ra ngoài."},
        headers=_hdr(res_tok),
    )
    assert sup.status_code == 200
    assert sup.json()["status"] == "pending_manager_review"


def test_06_scenario_E_ai_outage_graceful_fallback(test_env):
    """Scenario E: When AI is unavailable, incident MUST be saved safely, NEVER faked, NEVER assumed non-emergency."""
    client = test_env["client"]
    res_tok = _login(client, "resident_a1", "Resident@123")["access_token"]
    mgr_tok = _login(client, "manager_a", "Manager@123")["access_token"]

    ai_engine.simulated_unavailable = True
    try:
        r = client.post(
            "/api/incidents",
            json={"description": "Ống nước nhà vệ sinh tầng 5 bị vỡ phun nước mạnh khắp sàn."},
            headers=_hdr(res_tok, {"Idempotency-Key": "scen-E-001"}),
        )
        assert r.status_code == 201
        inc = r.json()
        assert inc["ai_status"] == "unavailable"
        assert inc["routing_mode"] == "ai_unavailable"
        assert inc["is_emergency"] is None  # NEVER assumed False!
        assert inc["status"] == "pending_manager_review"
        det = client.get(f"/api/incidents/{inc['id']}", headers=_hdr(mgr_tok)).json()
        assert len(det["predictions"]) == 0  # Zero fake AI predictions!
    finally:
        ai_engine.simulated_unavailable = False


def test_07_scenario_F_rbac_isolation_G_resident_mgmt_H_idempotency_uploads_and_state_machine(test_env):
    """Scenarios F (RBAC/BOLA/BFLA), G (Resident Management), H (Idempotency), File Uploads, State Machine & Exports."""
    client = test_env["client"]
    res_a1 = _login(client, "resident_a1", "Resident@123")["access_token"]
    res_a2 = _login(client, "resident_a2", "Resident@123")["access_token"]
    mgr_a = _login(client, "manager_a", "Manager@123")["access_token"]
    mgr_b = _login(client, "manager_b", "Manager@123")["access_token"]  # Only manages Building B!
    emp_janit = _login(client, "emp_janit", "Employee@123")["access_token"]

    # Scenario H: Idempotency check
    p_idem = {"description": "Bóng đèn cầu thang bộ tầng 5 bị hỏng cần thay mới."}
    r1 = client.post("/api/incidents", json=p_idem, headers=_hdr(res_a1, {"Idempotency-Key": "idem-unique-999"}))
    r2 = client.post("/api/incidents", json=p_idem, headers=_hdr(res_a1, {"Idempotency-Key": "idem-unique-999"}))
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]
    assert r2.json()["idempotent_replay"] is True
    inc_id = r1.json()["id"]

    # Scenario F: Strict Object-Level & Function-Level Authorization
    # 1) Resident A2 CANNOT view Resident A1's incident
    assert client.get(f"/api/incidents/{inc_id}", headers=_hdr(res_a2)).status_code == 403
    # 2) Resident CANNOT access resident list, audit logs, or AI Review Center
    assert client.get("/api/residents", headers=_hdr(res_a1)).status_code == 403
    assert client.get("/api/audit-logs", headers=_hdr(res_a1)).status_code == 403
    assert client.get("/api/incidents?review_queue=true", headers=_hdr(res_a1)).status_code == 403
    # 3) Employee CANNOT access resident directory or apartments CRUD
    assert client.get("/api/residents", headers=_hdr(emp_janit)).status_code == 403
    assert client.get("/api/apartments", headers=_hdr(emp_janit)).status_code == 403
    # 4) Manager B (Building B only) CANNOT view Building A's incident!
    assert client.get(f"/api/incidents/{inc_id}", headers=_hdr(mgr_b)).status_code == 403

    # File Upload Security: reject spoofed executable disguised as JPEG, accept real PNG, block cross-resident download!
    bad_up = client.post(
        f"/api/incidents/{inc_id}/attachments",
        files={"file": ("evil.jpg", b"NOT_A_JPEG_EXE_PAYLOAD", "image/jpeg")},
        headers=_hdr(res_a1),
    )
    assert bad_up.status_code == 400

    good_up = client.post(
        f"/api/incidents/{inc_id}/attachments",
        files={"file": ("proof.png", _make_valid_png_bytes(), "image/png")},
        headers=_hdr(res_a1),
    )
    assert good_up.status_code == 201
    att_url = good_up.json()["download_url"]
    assert client.get(att_url, headers=_hdr(res_a1)).status_code == 200
    assert client.get(att_url, headers=_hdr(res_a2)).status_code == 403  # Protected attachment!

    # State Machine invalid jump -> 409 Conflict
    bad_st = client.patch(f"/api/incidents/{inc_id}/status", json={"status": "closed"}, headers=_hdr(mgr_a))
    if r1.json()["status"] == "assigned":
        assert bad_st.status_code == 409

    # Scenario G: Manager creates Building -> Floor -> Apartment -> Resident -> HouseholdMember -> Resident logs in
    bld = client.post("/api/buildings", json={"code": "TOA-C", "name": "Tòa C - Garden View", "address": "124 Nguyễn Tất Thành", "total_floors": 10}, headers=_hdr(mgr_a))
    assert bld.status_code == 201
    b_id = bld.json()["id"]
    fl = client.post("/api/buildings/floors", json={"building_id": b_id, "floor_number": 2, "label": "Tầng 2"}, headers=_hdr(mgr_a))
    assert fl.status_code == 201
    apt = client.post("/api/apartments", json={"building_id": b_id, "floor_id": fl.json()["id"], "code": "C-0201", "area_sqm": 70.0, "bedrooms": 2}, headers=_hdr(mgr_a))
    assert apt.status_code == 201
    new_res = client.post(
        "/api/residents",
        json={
            "username": "resident_c1",
            "email": "c1@chungcu.vn",
            "phone": "0933445566",
            "full_name": "Trần Cư Dân Mới",
            "password": "NewResident@123",
            "resident_code": "CD-C0201",
            "apartment_id": apt.json()["id"],
            "residency_type": "owner",
        },
        headers=_hdr(mgr_a),
    )
    assert new_res.status_code == 201
    hh = client.post("/api/households", json={"apartment_id": apt.json()["id"], "full_name": "Trần Gia Bảo", "relationship_to_head": "Con"}, headers=_hdr(mgr_a))
    assert hh.status_code == 201

    c1_tok = _login(client, "resident_c1", "NewResident@123")["access_token"]
    prof = client.get("/api/residents/me", headers=_hdr(c1_tok))
    assert prof.status_code == 200
    assert prof.json()["apartment"]["code"] == "C-0201"
    assert any(m["full_name"] == "Trần Gia Bảo" for m in prof.json()["household_members"])

    # Non-AI Service Request (does NOT invoke PhoBERT)
    svc = client.post("/api/services", json={"service_category": "move_permit", "title": "Đăng ký chuyển đồ nội thất", "description": "Vận chuyển sofa vào chiều thứ 7."}, headers=_hdr(c1_tok))
    assert svc.status_code == 201
    assert svc.json()["request_code"].startswith("DV-2026-")

    # Analytics Dashboard + CSV & Excel Export + Audit Logs (research-summary restricted strictly to Admin!)
    dash = client.get("/api/analytics/dashboard", headers=_hdr(mgr_a))
    assert dash.status_code == 200
    assert dash.json()["kpi"]["total_incidents"] >= 4
    assert client.get("/api/analytics/research-summary", headers=_hdr(mgr_a)).status_code == 403
    adm_tok = _login(client, "admin", "Admin@123")["access_token"]
    assert client.get("/api/analytics/research-summary", headers=_hdr(adm_tok)).status_code == 200
    csv_r = client.get("/api/analytics/export?fmt=csv", headers=_hdr(mgr_a))
    assert csv_r.status_code == 200 and "tracking_code" in csv_r.text
    xlsx_r = client.get("/api/analytics/export?fmt=xlsx", headers=_hdr(mgr_a))
    assert xlsx_r.status_code == 200 and xlsx_r.content[:2] == b"PK"
    aud = client.get("/api/audit-logs", headers=_hdr(mgr_a))
    assert aud.status_code == 200 and aud.json()["total"] > 0


def test_08_alembic_migration_and_postgresql_downgrade_upgrade():
    """Verify real PostgreSQL 17 Alembic downgrade/upgrade round-trip on isolated `smart_residence_test`."""
    import os
    mig_url = settings.TEST_DATABASE_URL
    assert "smart_residence_test" in mig_url
    orig_env = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = mig_url
    try:
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        command.downgrade(cfg, "0001_initial_schema")
        command.upgrade(cfg, "head")
    finally:
        if orig_env is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = orig_env
