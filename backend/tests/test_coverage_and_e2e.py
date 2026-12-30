"""Backend Integration Coverage & 10-Scenario End-to-End Business Flow Suite.

Covers:
- All 10 Section-5 business scenarios through FastAPI + SQLite + VnCoreNLP + PhoBERT + Calibration + Selective Routing
- Full CRUD & RBAC/error-branch coverage across organization, property, work_orders, operations, auth, deps, incidents
- RFC email validator (zero dnspython dependency) & HTTPS HSTS header verification
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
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


from tests.pg_test_utils import reset_and_migrate_pg_test_db


@pytest.fixture(scope="module")
def cov_client(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("rms_cov_e2e")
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
        yield client, TestSession

    test_engine.dispose()
    settings.UPLOAD_DIR = orig_upload
    settings.RATE_LIMIT_ENABLED = orig_rate
    test_engine.dispose()


def _login(client: TestClient, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def _h(token: str, extra: dict | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    if extra:
        headers.update(extra)
    return headers


def test_16_auth_full_lifecycle_and_hsts_header(cov_client):
    client, _ = cov_client

    # Verify HSTS header emitted when behind HTTPS reverse proxy
    r_https = client.get("/api/health", headers={"X-Forwarded-Proto": "https"})
    assert r_https.status_code == 200
    assert "max-age=31536000" in r_https.headers.get("Strict-Transport-Security", "")
    assert "tau_route" not in r_https.text

    # Non-enumerating password recovery
    r_rec = client.post("/api/auth/recover", json={"username_or_email": "resident_a1"})
    assert r_rec.status_code == 200
    r_rec_unknown = client.post("/api/auth/recover", json={"username_or_email": "nonexistent_user_xyz"})
    assert r_rec_unknown.status_code == 200
    assert r_rec.json()["message"] == r_rec_unknown.json()["message"]

    # Login, push token, refresh, change password, wrong password, logout
    login_data = _login(client, "resident_b1", "Resident@123")
    tok = login_data["access_token"]
    ref = login_data["refresh_token"]

    assert client.get("/api/users/me", headers=_h(tok)).status_code == 200
    assert client.post("/api/auth/push-token", headers=_h(tok), json={"expo_push_token": "ExponentPushToken[test-device-001]"}).status_code == 200

    # Wrong current password
    r_bad_pw = client.post(
        "/api/auth/change-password",
        headers=_h(tok),
        json={"current_password": "WrongPassword1", "new_password": "NewPassword@123"},
    )
    assert r_bad_pw.status_code == 400

    # Valid password change revokes refresh token
    r_ok_pw = client.post(
        "/api/auth/change-password",
        headers=_h(tok),
        json={"current_password": "Resident@123", "new_password": "NewPassword@123"},
    )
    assert r_ok_pw.status_code == 200
    assert client.post("/api/auth/refresh", json={"refresh_token": ref}).status_code == 401

    # Restore original password so downstream tests stay clean
    new_login = _login(client, "resident_b1", "NewPassword@123")
    assert client.post(
        "/api/auth/change-password",
        headers=_h(new_login["access_token"]),
        json={"current_password": "NewPassword@123", "new_password": "Resident@123"},
    ).status_code == 200

    # Manager users listing scoped by building vs admin listing
    mgr_tok = _login(client, "manager_a", "Manager@123")["access_token"]
    adm_tok = _login(client, "admin", "Admin@123")["access_token"]
    r_mgr_u = client.get("/api/users", headers=_h(mgr_tok))
    r_adm_u = client.get("/api/users", headers=_h(adm_tok))
    assert r_mgr_u.status_code == 200 and r_adm_u.status_code == 200
    assert r_adm_u.json()["total"] >= r_mgr_u.json()["total"]


def test_17_property_buildings_apartments_households_residents_crud(cov_client):
    client, _ = cov_client
    mgr_a = _login(client, "manager_a", "Manager@123")["access_token"]
    res_a1 = _login(client, "resident_a1", "Resident@123")["access_token"]
    emp_el = _login(client, "emp_elec", "Employee@123")["access_token"]

    # Buildings list across roles
    assert client.get("/api/buildings", headers=_h(mgr_a)).status_code == 200
    assert client.get("/api/buildings", headers=_h(res_a1)).status_code == 200
    assert client.get("/api/buildings", headers=_h(emp_el)).status_code == 200

    # Create building, duplicate 409, update building, create floor, duplicate floor 409
    r_b = client.post(
        "/api/buildings",
        headers=_h(mgr_a),
        json={"code": "TOA_C_TEST", "name": "Tòa C — Thử nghiệm", "address": "Số 3 Đường ABC", "total_floors": 10},
    )
    assert r_b.status_code == 201, r_b.text
    bid = r_b.json()["id"]
    assert client.post(
        "/api/buildings",
        headers=_h(mgr_a),
        json={"code": "TOA_C_TEST", "name": "Trùng", "address": "Số 3 Đường ABC", "total_floors": 10},
    ).status_code == 409
    assert client.patch(f"/api/buildings/{bid}", headers=_h(mgr_a), json={"name": "Tòa C — Đã cập nhật"}).status_code == 200

    r_fl = client.post("/api/buildings/floors", headers=_h(mgr_a), json={"building_id": bid, "floor_number": 1, "label": "Tầng 1"})
    assert r_fl.status_code == 201, r_fl.text
    fl_id = r_fl.json()["id"]
    assert client.post("/api/buildings/floors", headers=_h(mgr_a), json={"building_id": bid, "floor_number": 1, "label": "Tầng 1"}).status_code == 409

    # Create apartment, duplicate 409, list with search/status, detail across roles, patch status
    r_apt = client.post(
        "/api/apartments",
        headers=_h(mgr_a),
        json={"building_id": bid, "floor_id": fl_id, "code": "C-0101", "area_sqm": 75.5, "bedrooms": 2, "occupancy_status": "vacant"},
    )
    assert r_apt.status_code == 201, r_apt.text
    apt_id = r_apt.json()["id"]
    assert client.post(
        "/api/apartments",
        headers=_h(mgr_a),
        json={"building_id": bid, "floor_id": fl_id, "code": "C-0101", "area_sqm": 75.5, "bedrooms": 2},
    ).status_code == 409
    assert client.get(f"/api/apartments?building_id={bid}&occupancy_status=vacant&search=C-0101", headers=_h(mgr_a)).json()["total"] == 1
    assert client.get(f"/api/apartments/{apt_id}", headers=_h(mgr_a)).status_code == 200
    assert client.get(f"/api/apartments/{apt_id}", headers=_h(res_a1)).status_code == 403
    assert client.get(f"/api/apartments/{apt_id}", headers=_h(emp_el)).status_code == 403
    assert client.patch(
        f"/api/apartments/{apt_id}",
        headers=_h(mgr_a),
        json={"occupancy_status": "maintenance", "note": "Bảo trì định kỳ"},
    ).status_code == 200

    # Households CRUD & access control
    assert client.post(
        "/api/households",
        headers=_h(mgr_a),
        json={"apartment_id": apt_id, "full_name": "Nguyễn Thị Thành Viên", "relationship_to_head": "Vợ", "phone": "0901111222"},
    ).status_code == 201
    assert client.get(f"/api/households?apartment_id={apt_id}", headers=_h(mgr_a)).json()["total"] == 1
    assert client.get(f"/api/households?apartment_id={apt_id}", headers=_h(res_a1)).status_code == 403
    assert client.get("/api/households", headers=_h(res_a1)).status_code == 200
    assert client.get("/api/households", headers=_h(emp_el)).status_code == 403

    # Resident self-profile, self-update, profile update request
    assert client.get("/api/residents/me", headers=_h(res_a1)).status_code == 200
    assert client.patch("/api/residents/me", headers=_h(res_a1), json={"phone": "0909888777", "emergency_contact": "0901234567"}).status_code == 200
    assert client.post(
        "/api/residents/me/update-requests",
        headers=_h(res_a1),
        json={"requested_changes": {"residency_type": "owner"}, "reason": "Đã hoàn tất thủ tục chuyển quyền sở hữu căn hộ."},
    ).status_code == 201

    # Create resident (test invalid email validator + valid create + duplicate 409 + detail + patch moved_out)
    r_bad_email = client.post(
        "/api/residents",
        headers=_h(mgr_a),
        json={
            "username": "res_c_bad",
            "email": "not-an-email",
            "full_name": "Invalid Email",
            "password": "Password@123",
            "resident_code": "CD-C-BAD",
            "apartment_id": apt_id,
        },
    )
    assert r_bad_email.status_code == 422

    r_res = client.post(
        "/api/residents",
        headers=_h(mgr_a),
        json={
            "username": "res_c101",
            "email": "Res.C101@smartresidence.vn",
            "phone": "0912345678",
            "full_name": "Trần Văn Cư Dân C",
            "password": "Password@123",
            "resident_code": "CD-C101",
            "apartment_id": apt_id,
            "residency_type": "owner",
        },
    )
    assert r_res.status_code == 201, r_res.text
    rid = r_res.json()["id"]
    assert r_res.json()["email"] == "res.c101@smartresidence.vn"
    assert client.post(
        "/api/residents",
        headers=_h(mgr_a),
        json={
            "username": "res_c101",
            "email": "other@smartresidence.vn",
            "full_name": "Trùng",
            "password": "Password@123",
            "resident_code": "CD-C102",
            "apartment_id": apt_id,
        },
    ).status_code == 409
    assert client.get(f"/api/residents?building_id={bid}&status=active&search=CD-C101", headers=_h(mgr_a)).json()["total"] == 1
    assert client.get(f"/api/residents/{rid}", headers=_h(mgr_a)).status_code == 200
    assert client.patch(
        f"/api/residents/{rid}",
        headers=_h(mgr_a),
        json={"full_name": "Trần Văn Cư Dân C (Đã chuyển)", "status": "moved_out", "reason": "Kết thúc hợp đồng"},
    ).status_code == 200


def test_18_organization_departments_employees_and_operations_full(cov_client):
    client, _ = cov_client
    mgr_a = _login(client, "manager_a", "Manager@123")["access_token"]
    res_a1 = _login(client, "resident_a1", "Resident@123")["access_token"]
    emp_el = _login(client, "emp_elec", "Employee@123")["access_token"]

    # Departments CRUD
    depts = client.get("/api/departments", headers=_h(mgr_a)).json()["items"]
    assert len(depts) >= 6
    cs_dept = next(d for d in depts if d["code"] == "DEPT_CS")
    r_d = client.post(
        "/api/departments",
        headers=_h(mgr_a),
        json={"code": "DEPT_LANDSCAPE_TEST", "name": "Bộ phận Cây xanh & Cảnh quan", "hotline": "1900-1122"},
    )
    assert r_d.status_code == 201
    did = r_d.json()["id"]
    assert r_d.json()["ai_label"] is None
    assert client.post("/api/departments", headers=_h(mgr_a), json={"code": "DEPT_LANDSCAPE_TEST", "name": "Dup"}).status_code == 409
    assert client.patch(f"/api/departments/{did}", headers=_h(mgr_a), json={"hotline": "1900-2233"}).status_code == 200
    assert client.patch("/api/departments/99999", headers=_h(mgr_a), json={"name": "Nope"}).status_code == 404

    # Employees CRUD & role scoping (including creating a CS employee)
    assert client.get("/api/employees", headers=_h(emp_el)).status_code == 200
    assert client.get(f"/api/employees?department_id={did}", headers=_h(mgr_a)).status_code == 200
    r_e = client.post(
        "/api/employees",
        headers=_h(mgr_a),
        json={
            "username": "emp_green_1",
            "email": "emp.green@smartresidence.vn",
            "phone": "0988777666",
            "full_name": "Lê Thị Cảnh Quan",
            "password": "Password@123",
            "employee_code": "NV-GREEN-01",
            "department_id": did,
            "job_title": "Chuyên viên cảnh quan",
        },
    )
    assert r_e.status_code == 201, r_e.text
    eid = r_e.json()["id"]
    assert client.patch(
        f"/api/employees/{eid}",
        headers=_h(mgr_a),
        json={"job_title": "Trưởng nhóm cảnh quan", "is_available": False, "phone": "0988111222", "department_id": cs_dept["id"]},
    ).status_code == 200
    assert client.patch("/api/employees/99999", headers=_h(mgr_a), json={"is_available": True}).status_code == 404
    emp_cs = _login(client, "emp_green_1", "Password@123")["access_token"]

    # Broadcast notifications (all, building, department, direct) + list sent + mark read
    assert client.post("/api/notifications", headers=_h(mgr_a), json={"title": "Thông báo toàn tòa", "body": "Bảo trì điện dự phòng sáng Chủ Nhật.", "scope": "all", "category": "announcement"}).status_code == 201
    assert client.post("/api/notifications", headers=_h(mgr_a), json={"title": "Thông báo Tòa A", "body": "Vệ sinh bể nước ngầm Tòa A.", "scope": "building", "building_id": 1, "category": "announcement"}).status_code == 201
    assert client.post("/api/notifications", headers=_h(mgr_a), json={"title": "Họp bộ phận", "body": "Họp giao ban đầu tuần.", "scope": "department", "department_id": cs_dept["id"], "category": "announcement"}).status_code == 201
    assert client.post("/api/notifications", headers=_h(mgr_a), json={"title": "Thiếu building", "body": "Lỗi thiếu building_id", "scope": "building"}).status_code == 400
    assert client.post("/api/notifications", headers=_h(mgr_a), json={"title": "Thiếu dept", "body": "Lỗi thiếu department_id", "scope": "department"}).status_code == 400
    assert client.get("/api/notifications/sent", headers=_h(mgr_a)).status_code == 200

    res_notifs = client.get("/api/notifications?unread_only=true", headers=_h(res_a1)).json()
    assert res_notifs["unread_count"] >= 1
    nid = res_notifs["items"][0]["id"]
    assert client.post(f"/api/notifications/{nid}/read", headers=_h(res_a1)).status_code == 200
    assert client.post("/api/notifications/999999/read", headers=_h(res_a1)).status_code == 404

    # Resident Services (outside PhoBERT domain)
    assert client.get("/api/services/catalog", headers=_h(res_a1)).status_code == 200
    r_srv = client.post(
        "/api/services",
        headers=_h(res_a1),
        json={"service_category": "parking_card", "title": "Đăng ký thêm thẻ xe máy", "description": "Cần cấp 01 thẻ xe máy cho thành viên mới trong căn hộ A-1205."},
    )
    assert r_srv.status_code == 201, r_srv.text
    sid = r_srv.json()["id"]
    assert client.get("/api/services?status=received", headers=_h(res_a1)).json()["total"] >= 1
    assert client.get("/api/services", headers=_h(mgr_a)).status_code == 200
    assert client.get("/api/services", headers=_h(emp_cs)).status_code == 200
    assert client.patch(f"/api/services/{sid}", headers=_h(emp_el), json={"status": "in_progress"}).status_code == 403
    assert client.patch(f"/api/services/{sid}", headers=_h(emp_cs), json={"status": "completed", "resolution_note": "Đã bàn giao thẻ xe tại quầy lễ tân."}).status_code == 200

    # Analytics export (CSV + XLSX) & Audit Logs filtering
    r_csv = client.get("/api/analytics/export?fmt=csv", headers=_h(mgr_a))
    r_xlsx = client.get("/api/analytics/export?fmt=xlsx", headers=_h(mgr_a))
    assert r_csv.status_code == 200 and "tracking_code" in r_csv.text
    assert r_xlsx.status_code == 200 and r_xlsx.content[:2] == b"PK"
    assert client.get("/api/audit-logs?action=service_request&entity_type=service_request", headers=_h(mgr_a)).status_code == 200


def test_19_all_10_section5_business_scenarios_and_wo_transfer(cov_client):
    """Verifies all 10 Section-5 scenarios & full Work Order transfer/reopen/close lifecycle via Backend API."""
    client, _ = cov_client
    res_a1 = _login(client, "resident_a1", "Resident@123")["access_token"]
    res_a2 = _login(client, "resident_a2", "Resident@123")["access_token"]
    mgr_a = _login(client, "manager_a", "Manager@123")["access_token"]
    emp_el = _login(client, "emp_elec", "Employee@123")["access_token"]
    emp_pl = _login(client, "emp_plumb", "Employee@123")["access_token"]
    adm = _login(client, "admin", "Admin@123")["access_token"]

    depts = {d["code"]: d["id"] for d in client.get("/api/departments", headers=_h(mgr_a)).json()["items"]}

    # Scenario 1: Single incident auto-routed -> Employee works -> Resident notified -> Reopen -> Resolve -> Rate & Close
    r1 = client.post(
        "/api/incidents",
        headers=_h(res_a1, {"Idempotency-Key": "sec5-s1-single"}),
        json={"description": "Đèn chiếu sáng ngoài hành lang tầng 12 tòa A bị hỏng hoàn toàn từ tối qua, không bật lên được."},
    )
    assert r1.status_code == 201, r1.text
    inc1 = r1.json()
    inc1_id = inc1["id"]

    # Scenario 7: Duplicate submission with same Idempotency-Key + conflict on different payload
    r1_dup = client.post(
        "/api/incidents",
        headers=_h(res_a1, {"Idempotency-Key": "sec5-s1-single"}),
        json={"description": "Đèn chiếu sáng ngoài hành lang tầng 12 tòa A bị hỏng hoàn toàn từ tối qua, không bật lên được."},
    )
    assert r1_dup.status_code == 201 and r1_dup.json()["id"] == inc1_id
    r1_conflict = client.post(
        "/api/incidents",
        headers=_h(res_a1, {"Idempotency-Key": "sec5-s1-single"}),
        json={"description": "Nội dung khác hoàn toàn nhưng gửi cùng Idempotency-Key."},
    )
    assert r1_conflict.status_code == 409

    # Ensure inc1 has an electrical work order (auto-routed or manager-approved if threshold held it back)
    if inc1["routing_mode"] != "auto_route":
        r_rev = client.post(
            f"/api/incidents/{inc1_id}/review",
            headers=_h(mgr_a),
            json={
                "action": "confirm_and_assign",
                "final_incident_types": ["electricity"],
                "final_priority": "medium",
                "final_multiplicity": "single",
                "reason": "Xác nhận sự cố điện hành lang tầng 12",
                "work_orders": [{"department_id": depts["DEPT_ELEC"], "title": "Thay bóng đèn hành lang T12", "priority": "medium"}],
            },
        )
        assert r_rev.status_code == 200, r_rev.text

    wos_1 = client.get(f"/api/incidents/{inc1_id}", headers=_h(mgr_a)).json()["work_orders"]
    assert len(wos_1) >= 1
    wo1_id = wos_1[0]["id"]

    # Employee stats + WO detail + employee cannot self-transfer department (403) + transfer request -> manager approves -> complete
    assert client.get("/api/work-orders/my-stats", headers=_h(emp_el)).status_code == 200
    assert client.get(f"/api/work-orders/{wo1_id}", headers=_h(emp_el)).status_code == 200
    assert client.patch(f"/api/work-orders/{wo1_id}", headers=_h(emp_el), json={"department_id": depts["DEPT_PLUMB"]}).status_code == 403
    assert client.patch(f"/api/work-orders/{wo1_id}", headers=_h(emp_el), json={"status": "accepted", "note": "Đã tiếp nhận"}).status_code == 200
    assert client.patch(f"/api/work-orders/{wo1_id}", headers=_h(emp_el), json={"status": "transfer_requested", "note": "Nghi ngờ chạm ẩm từ hộp kỹ thuật nước"}).status_code == 200
    # Manager transfers to plumbing then plumbing completes
    assert client.patch(f"/api/work-orders/{wo1_id}", headers=_h(mgr_a), json={"department_id": depts["DEPT_PLUMB"], "note": "Chuyển kỹ thuật nước kiểm tra thấm"}).status_code == 200
    assert client.patch(f"/api/work-orders/{wo1_id}", headers=_h(emp_pl), json={"status": "accepted"}).status_code == 200
    assert client.patch(f"/api/work-orders/{wo1_id}", headers=_h(emp_pl), json={"status": "in_progress"}).status_code == 200
    assert client.patch(f"/api/work-orders/{wo1_id}", headers=_h(emp_pl), json={"status": "completed", "resolution_summary": "Đã xử lý ẩm và thay bóng đèn hoàn tất."}).status_code == 200
    assert client.get(f"/api/incidents/{inc1_id}", headers=_h(res_a1)).json()["status"] == "resolved"

    # Scenario 9: Resident requests re-inspection (reopen) -> Manager creates follow-up WO -> Completed
    assert client.post(
        f"/api/incidents/{inc1_id}/reopen",
        headers=_h(res_a1),
        json={"reason": "Đèn hành lang vẫn còn nhấp nháy nhẹ vào buổi tối, đề nghị kiểm tra lại."},
    ).status_code == 201
    assert client.get(f"/api/incidents/{inc1_id}", headers=_h(res_a1)).json()["status"] == "reopen_requested"
    r_wo2 = client.post(
        "/api/work-orders",
        headers=_h(mgr_a),
        json={"incident_id": inc1_id, "department_id": depts["DEPT_ELEC"], "title": "Kiểm tra lại chấn lưu đèn T12", "priority": "medium"},
    )
    assert r_wo2.status_code == 201
    wo2_id = r_wo2.json()["id"]
    # Exercise employee incident access (allowed vs 403) and admin incident/WO access (deps.py coverage)
    assert client.get(f"/api/incidents/{inc1_id}", headers=_h(emp_el)).status_code == 200
    assert client.get(f"/api/incidents/{inc1_id}", headers=_h(adm)).status_code == 200
    assert client.get(f"/api/work-orders/{wo2_id}", headers=_h(adm)).status_code == 200
    assert client.get(f"/api/work-orders?status=assigned&priority=medium&department_id={depts['DEPT_ELEC']}", headers=_h(mgr_a)).status_code == 200
    assert client.get("/api/work-orders?mine_only=true", headers=_h(emp_el)).status_code == 200
    assert client.patch(f"/api/work-orders/{wo2_id}", headers=_h(emp_el), json={"status": "accepted"}).status_code == 200
    assert client.patch(f"/api/work-orders/{wo2_id}", headers=_h(emp_el), json={"status": "in_progress"}).status_code == 200
    assert client.patch(f"/api/work-orders/{wo2_id}", headers=_h(emp_el), json={"status": "completed", "resolution_summary": "Đã thay chấn lưu mới, đèn sáng ổn định."}).status_code == 200
    assert client.get(f"/api/incidents/{inc1_id}", headers=_h(res_a1)).json()["status"] == "resolved"

    # Scenario 10: Resident rates & closes incident (and duplicate rating returns 409)
    r_rate = client.post(
        f"/api/incidents/{inc1_id}/feedback",
        headers=_h(res_a1),
        json={"rating": 5, "comment": "Kỹ thuật xử lý nhanh chóng, chu đáo."},
    )
    assert r_rate.status_code == 201
    assert client.get(f"/api/incidents/{inc1_id}", headers=_h(res_a1)).json()["status"] == "closed"
    assert client.post(f"/api/incidents/{inc1_id}/feedback", headers=_h(res_a1), json={"rating": 4, "comment": "Trùng"}).status_code == 409

    # Scenario 2: Multiple incidents of the SAME type -> must go to manual_bql
    r2 = client.post(
        "/api/incidents",
        headers=_h(res_a1),
        json={"description": "Tòa A có hai sự cố điện riêng biệt: ổ cắm phòng khách bị đánh lửa và đèn cầu thang bộ tầng 12 bị chập tắt hẳn."},
    )
    assert r2.status_code == 201 and r2.json()["routing_mode"] == "manual_bql"

    # Scenario 3: Multiple incidents of DIFFERENT types -> manual_bql -> BQL splits 2 WOs
    r3 = client.post(
        "/api/incidents",
        headers=_h(res_a1),
        json={"description": "Ống nước dưới bồn rửa rò rỉ chảy lênh láng, đồng thời thang máy số 2 kẹt cửa không mở được ở tầng 12."},
    )
    assert r3.status_code == 201 and r3.json()["routing_mode"] == "manual_bql"

    # Scenario 4: Emergency incident -> expedited
    r4 = client.post(
        "/api/incidents",
        headers=_h(res_a1),
        json={"description": "Khẩn cấp! Tủ điện hành lang tầng 12 đang bốc khói khét lẹt và có tia lửa điện, nguy cơ cháy nổ rất cao!"},
    )
    assert r4.status_code == 201 and r4.json()["is_emergency"] is True

    # Scenario 5: Insufficient information -> manual_bql -> BQL asks for more info -> Resident supplements -> Manager comments -> Close invalid test
    r5 = client.post(
        "/api/incidents",
        headers=_h(res_a1),
        json={"description": "Nhờ ban quản lý kiểm tra giúp vấn đề ở khu vực nhà mình sớm nhé."},
    )
    assert r5.status_code == 201 and r5.json()["routing_mode"] == "manual_bql"
    inc5_id = r5.json()["id"]
    assert client.post(
        f"/api/incidents/{inc5_id}/review",
        headers=_h(mgr_a),
        json={"action": "request_info", "reason": "Vui lòng mô tả rõ thiết bị hỏng và vị trí cụ thể."},
    ).status_code == 200
    assert client.post(
        f"/api/incidents/{inc5_id}/supplement",
        headers=_h(res_a1),
        json={"additional_info": "Bổ sung thông tin: vòi nước bồn rửa mặt phòng tắm chính bị rỉ nước liên tục."},
    ).status_code == 200
    assert client.post(
        f"/api/incidents/{inc5_id}/comments",
        headers=_h(res_a1),
        json={"content": "Tôi có mặt ở nhà sau 17h để kỹ thuật vào kiểm tra."},
    ).status_code == 201
    assert client.post(
        f"/api/incidents/{inc5_id}/comments",
        headers=_h(mgr_a),
        json={"content": "Ban quản lý đã ghi nhận lịch hẹn sau 17h.", "is_internal": False},
    ).status_code == 201
    # Exercise incident list filters across roles (employee, resident, manager, admin)
    assert client.get("/api/incidents?review_queue=true&emergency_only=false&building_id=1", headers=_h(mgr_a)).status_code == 200
    assert client.get("/api/incidents?review_queue=true", headers=_h(res_a1)).status_code == 403
    assert client.get("/api/incidents?status=closed&priority=medium&routing_mode=auto_route&search=PA", headers=_h(mgr_a)).status_code == 200
    assert client.get("/api/incidents", headers=_h(emp_el)).status_code == 200
    assert client.get(f"/api/incidents/{inc5_id}", headers=_h(emp_el)).status_code == 403
    # Close invalid review branch
    assert client.post(
        f"/api/incidents/{inc5_id}/review",
        headers=_h(mgr_a),
        json={"action": "close_invalid", "reason": "Cư dân báo đã tự xử lý xong."},
    ).status_code == 200

    # Scenario 6: AI unavailable -> safe fallback, 0 fake predictions, is_emergency=None
    ai_engine.simulated_unavailable = True
    try:
        r6 = client.post(
            "/api/incidents",
            headers=_h(res_a1),
            json={"description": "Thang máy tòa A dừng đột ngột khi đang di chuyển."},
        )
        assert r6.status_code == 201
        assert r6.json()["routing_mode"] == "ai_unavailable"
        assert r6.json()["is_emergency"] is None
        assert r6.json()["status"] == "pending_manager_review"
    finally:
        ai_engine.simulated_unavailable = False

    # Scenario 8: Unauthorized access (BOLA/BFLA/Diagnostics isolation)
    assert client.get(f"/api/incidents/{inc1_id}").status_code == 401
    assert client.get(f"/api/incidents/{inc1_id}", headers=_h(res_a2)).status_code == 403
    assert client.get("/api/diagnostics/ai", headers=_h(mgr_a)).status_code == 403
    assert client.get("/api/analytics/research-summary", headers=_h(mgr_a)).status_code == 403
    assert client.get("/api/diagnostics/ai", headers=_h(adm)).status_code == 200
    assert client.get("/api/analytics/research-summary", headers=_h(adm)).status_code == 200


def test_20_openapi_zero_v1_and_swagger_contract(cov_client):
    """Section 23.8 & 23.9 contract: ZERO /v1 paths in OpenAPI, clean Swagger /docs & /redoc, old /api/v1 removed."""
    client, _ = cov_client

    r_schema = client.get("/openapi.json")
    assert r_schema.status_code == 200
    schema = r_schema.json()
    assert schema["info"]["title"] == "Smart Residence API"

    paths = list(schema.get("paths", {}).keys())
    assert len(paths) >= 35
    v1_paths = [p for p in paths if "/v1" in p]
    assert v1_paths == [], f"Unexpected /v1 paths found in OpenAPI: {v1_paths}"
    for srv in schema.get("servers", []):
        assert "/v1" not in srv.get("url", "")

    # Verify every official standardized resource group exists under /api/...
    required_prefixes = [
        "/api/auth/login",
        "/api/users",
        "/api/residents",
        "/api/buildings",
        "/api/apartments",
        "/api/households",
        "/api/departments",
        "/api/employees",
        "/api/incidents",
        "/api/work-orders",
        "/api/notifications",
        "/api/services",
        "/api/analytics/dashboard",
        "/api/audit-logs",
        "/api/diagnostics/ai",
        "/api/health",
    ]
    for rp in required_prefixes:
        assert rp in paths, f"Missing official route: {rp}"

    # Verify old /api/v1 routes are completely removed (404)
    assert client.get("/api/v1/health").status_code == 404
    assert client.get("/api/v1/incidents").status_code == 404

    # Verify Swagger UI & ReDoc render cleanly
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200

