"""Idempotent database seed: RBAC roles, buildings/apartments, residents, 6 AI departments, employees, frozen AI metadata."""

import json
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.entities import (
    Apartment,
    Building,
    Department,
    Employee,
    Floor,
    HouseholdMember,
    ModelVersion,
    Notification,
    NotificationRecipient,
    OccupancyRecord,
    Permission,
    Resident,
    Role,
    RolePermission,
    RoutingPolicyVersion,
    ServiceRequest,
    User,
)


FROZEN_DATASET_SHA256 = "c4f67febd8eadb419dccb68e9b15a6d4cd7cc5e7cca5606e24ff684306cba1c1"

AI_DEPARTMENT_SEED = [
    ("DEPT_ELEC", "Bộ phận Kỹ thuật Điện", "electrical", "1900-1001", "Xử lý sự cố hệ thống điện chiếu sáng, tủ điện, ổ cắm, aptomat"),
    ("DEPT_PLUMB", "Bộ phận Cấp thoát nước", "plumbing", "1900-1002", "Xử lý rò rỉ, vỡ ống, tắc cống, mất nước, thấm trần do đường ống"),
    ("DEPT_ELEV", "Đơn vị Bảo trì Thang máy", "elevator_vendor", "1900-1003", "Bảo trì, cứu hộ và sửa chữa hệ thống thang máy, cửa tầng"),
    ("DEPT_JANIT", "Bộ phận Vệ sinh Môi trường", "janitorial", "1900-1004", "Thu gom rác, khử mùi, vệ sinh hành lang, tầng hầm, khu vực công cộng"),
    ("DEPT_OPS", "Bộ phận Vận hành Tòa nhà", "site_operations", "1900-1005", "Hỗ trợ vận hành thiết bị chung, thẻ từ, biển báo, điều phối hiện trường"),
    ("DEPT_SAFE", "Bộ phận An ninh & PCCC", "safety_response", "1900-1006", "Ứng cứu khẩn cấp, an toàn điện cháy nổ, cứu hộ thang máy, an ninh tòa nhà"),
    # Extra business department WITHOUT ai_label -> proves adding business units NEVER mutates frozen 6-label AI space!
    ("DEPT_CS", "Bộ phận Chăm sóc Cư dân", None, "1900-1007", "Tiếp nhận yêu cầu dịch vụ hành chính, thẻ xe, giấy phép chuyển đồ"),
]


def seed_database(db: Session) -> None:
    if db.query(Role).first() is not None:
        return  # Already seeded idempotently

    # 1. Roles & Permissions
    roles = {
        "resident": Role(code="resident", name="Cư dân", description="Gửi và theo dõi phản ánh, hồ sơ cá nhân, dịch vụ cư dân"),
        "manager": Role(code="manager", name="Ban quản lý tòa nhà", description="Quản trị tòa nhà, cư dân, xem xét phản ánh, phân công công việc và thống kê"),
        "employee": Role(code="employee", name="Nhân viên bộ phận", description="Tiếp nhận, xử lý, cập nhật tiến độ và báo cáo hoàn thành công việc được giao"),
        "admin": Role(code="admin", name="Quản trị kỹ thuật", description="Quản trị cấu hình hệ thống kỹ thuật toàn cục"),
    }
    db.add_all(roles.values())
    db.flush()

    perm_codes = [
        "incident:create", "incident:read_own", "incident:read_building", "incident:review_ai",
        "work_order:manage", "work_order:execute", "resident:manage", "building:manage",
        "department:manage", "notification:broadcast", "service:manage", "analytics:read", "audit:read",
    ]
    perms = {c: Permission(code=c, description=c) for c in perm_codes}
    db.add_all(perms.values())
    db.flush()

    role_perm_map = {
        "resident": ["incident:create", "incident:read_own"],
        "employee": ["work_order:execute"],
        "manager": [
            "incident:read_building", "incident:review_ai", "work_order:manage",
            "resident:manage", "building:manage", "department:manage",
            "notification:broadcast", "service:manage", "analytics:read", "audit:read",
        ],
        "admin": perm_codes,
    }
    for rcode, pcodes in role_perm_map.items():
        for pc in pcodes:
            db.add(RolePermission(role_id=roles[rcode].id, permission_id=perms[pc].id))

    # 2. Buildings, Floors, Apartments
    b_a = Building(code="TOA-A", name="Tòa A - Sunshine Tower", address="120 Nguyễn Tất Thành, TP. Quy Nhơn", total_floors=15, description="Khối chung cư khu Đông")
    b_b = Building(code="TOA-B", name="Tòa B - Riverside Tower", address="122 Nguyễn Tất Thành, TP. Quy Nhơn", total_floors=12, description="Khối chung cư ven sông")
    db.add_all([b_a, b_b])
    db.flush()

    floors_a = {n: Floor(building_id=b_a.id, floor_number=n, label=f"Tầng {n}") for n in (1, 5, 8, 12)}
    floors_b = {n: Floor(building_id=b_b.id, floor_number=n, label=f"Tầng {n}") for n in (1, 3, 9)}
    db.add_all(list(floors_a.values()) + list(floors_b.values()))
    db.flush()

    apt_a501 = Apartment(building_id=b_a.id, floor_id=floors_a[5].id, code="A-0501", area_sqm=72.5, bedrooms=2, occupancy_status="occupied", owner_name="Nguyễn Minh Anh")
    apt_a802 = Apartment(building_id=b_a.id, floor_id=floors_a[8].id, code="A-0802", area_sqm=85.0, bedrooms=3, occupancy_status="occupied", owner_name="Trần Quốc Bảo", tenant_name="Lê Thị Thu Hà")
    apt_a1203 = Apartment(building_id=b_a.id, floor_id=floors_a[12].id, code="A-1203", area_sqm=68.0, bedrooms=2, occupancy_status="vacant", owner_name="Phạm Văn Cường")
    apt_b301 = Apartment(building_id=b_b.id, floor_id=floors_b[3].id, code="B-0301", area_sqm=75.0, bedrooms=2, occupancy_status="occupied", owner_name="Võ Hoàng Nam")
    apt_b905 = Apartment(building_id=b_b.id, floor_id=floors_b[9].id, code="B-0905", area_sqm=90.0, bedrooms=3, occupancy_status="maintenance", owner_name="Đặng Ngọc Lan")
    db.add_all([apt_a501, apt_a802, apt_a1203, apt_b301, apt_b905])
    db.flush()

    # 3. Departments (6 AI-mapped + 1 business-only)
    dept_by_code = {}
    for code, name, ai_lbl, hotline, desc in AI_DEPARTMENT_SEED:
        d = Department(code=code, name=name, ai_label=ai_lbl, hotline=hotline, description=desc, is_active=True)
        db.add(d)
        dept_by_code[code] = d
    db.flush()

    # 4. Users (Managers, Residents, Department Employees, Technical Admin)
    pwd_mgr = hash_password("Manager@123")
    pwd_res = hash_password("Resident@123")
    pwd_emp = hash_password("Employee@123")
    pwd_adm = hash_password("Admin@123")

    u_mgr_a = User(username="manager_a", email="manager.a@chungcu.vn", phone="0901000001", full_name="Nguyễn Văn Minh", password_hash=pwd_mgr, role_id=roles["manager"].id, managed_building_ids=[b_a.id, b_b.id])
    u_mgr_b = User(username="manager_b", email="manager.b@chungcu.vn", phone="0901000002", full_name="Lê Thị Bình", password_hash=pwd_mgr, role_id=roles["manager"].id, managed_building_ids=[b_b.id])
    u_admin = User(username="admin", email="admin@chungcu.vn", phone="0901000000", full_name="Phạm Minh Quân", password_hash=pwd_adm, role_id=roles["admin"].id, managed_building_ids=[b_a.id, b_b.id])

    u_res_a1 = User(username="resident_a1", email="minhanh@chungcu.vn", phone="0912345601", full_name="Nguyễn Minh Anh", password_hash=pwd_res, role_id=roles["resident"].id)
    u_res_a2 = User(username="resident_a2", email="thuha@chungcu.vn", phone="0912345602", full_name="Lê Thị Thu Hà", password_hash=pwd_res, role_id=roles["resident"].id)
    u_res_b1 = User(username="resident_b1", email="hoangnam@chungcu.vn", phone="0912345603", full_name="Võ Hoàng Nam", password_hash=pwd_res, role_id=roles["resident"].id)

    emp_defs = [
        ("emp_elec", "elec@chungcu.vn", "0981000011", "Trần Văn Nam", "NV-ELEC-01", "DEPT_ELEC", "Kỹ thuật viên Điện"),
        ("emp_plumb", "plumb@chungcu.vn", "0981000012", "Phạm Quang Huy", "NV-PLUMB-01", "DEPT_PLUMB", "Kỹ thuật viên Cấp thoát nước"),
        ("emp_elev", "elev@chungcu.vn", "0981000013", "Hoàng Thanh Tùng", "NV-ELEV-01", "DEPT_ELEV", "Kỹ sư Bảo trì Thang máy"),
        ("emp_janit", "janit@chungcu.vn", "0981000014", "Vũ Thị Mai", "NV-JANIT-01", "DEPT_JANIT", "Tổ trưởng Vệ sinh Môi trường"),
        ("emp_ops", "ops@chungcu.vn", "0981000015", "Bùi Quốc Khánh", "NV-OPS-01", "DEPT_OPS", "Chuyên viên Vận hành Tòa nhà"),
        ("emp_safety", "safety@chungcu.vn", "0981000016", "Đỗ Văn Hùng", "NV-SAFE-01", "DEPT_SAFE", "Cán bộ An ninh & PCCC"),
    ]
    emp_users = []
    for uname, mail, phone, fname, *_ in emp_defs:
        emp_users.append(User(username=uname, email=mail, phone=phone, full_name=fname, password_hash=pwd_emp, role_id=roles["employee"].id))

    db.add_all([u_mgr_a, u_mgr_b, u_admin, u_res_a1, u_res_a2, u_res_b1] + emp_users)
    db.flush()

    for u_emp, (_, _, _, _, ecode, dcode, title) in zip(emp_users, emp_defs):
        db.add(Employee(user_id=u_emp.id, employee_code=ecode, department_id=dept_by_code[dcode].id, job_title=title, is_available=True))

    # 5. Residents, Household Members & Occupancy Records
    r_a1 = Resident(user_id=u_res_a1.id, resident_code="CD-A0501", apartment_id=apt_a501.id, residency_type="owner", emergency_contact="Nguyễn Văn Hùng - 0912000111", move_in_date=date(2024, 3, 1), status="active")
    r_a2 = Resident(user_id=u_res_a2.id, resident_code="CD-A0802", apartment_id=apt_a802.id, residency_type="tenant", emergency_contact="Lê Văn Tùng - 0912000222", move_in_date=date(2025, 1, 15), status="active")
    r_b1 = Resident(user_id=u_res_b1.id, resident_code="CD-B0301", apartment_id=apt_b301.id, residency_type="owner", emergency_contact="Võ Thị Mai - 0912000333", move_in_date=date(2023, 9, 10), status="active")
    db.add_all([r_a1, r_a2, r_b1])
    db.flush()

    db.add_all([
        HouseholdMember(apartment_id=apt_a501.id, full_name="Nguyễn Minh Anh", relationship_to_head="Chủ hộ", phone="0912345601", is_primary_contact=True),
        HouseholdMember(apartment_id=apt_a501.id, full_name="Nguyễn Hoàng Gia", relationship_to_head="Vợ/Chồng", phone="0912345699", is_primary_contact=False),
        HouseholdMember(apartment_id=apt_a802.id, full_name="Lê Thị Thu Hà", relationship_to_head="Người thuê chính", phone="0912345602", is_primary_contact=True),
        HouseholdMember(apartment_id=apt_b301.id, full_name="Võ Hoàng Nam", relationship_to_head="Chủ hộ", phone="0912345603", is_primary_contact=True),
        OccupancyRecord(apartment_id=apt_a501.id, resident_id=r_a1.id, event_type="move_in", effective_date=date(2024, 3, 1), note="Nhận bàn giao căn hộ A-0501"),
        OccupancyRecord(apartment_id=apt_a802.id, resident_id=r_a2.id, event_type="move_in", effective_date=date(2025, 1, 15), note="Hợp đồng thuê 12 tháng"),
        OccupancyRecord(apartment_id=apt_b301.id, resident_id=r_b1.id, event_type="move_in", effective_date=date(2023, 9, 10), note="Nhận bàn giao căn hộ B-0301"),
    ])

    # 6. Frozen AI ModelVersion & RoutingPolicyVersion (loaded directly from locked JSON artifacts)
    cal_path = settings.resolve_path(settings.AI_CALIBRATOR_PATH)
    pol_path = settings.resolve_path(settings.AI_POLICY_PATH)
    cal_data = json.loads(cal_path.read_text(encoding="utf-8")) if cal_path.exists() else {}
    pol_data = json.loads(pol_path.read_text(encoding="utf-8")) if pol_path.exists() else {
        "policy_version": "selective-routing-rsu-stageB",
        "tau_route": 0.60,
        "tau_emergency": 0.12,
        "mandatory_business_rules": [],
    }
    db.add(
        ModelVersion(
            version_tag="phobert-hru46-P02_v46_cons_prio_dept_llrd",
            architecture="PhoBERT Fine-tuning đa nhiệm (Backbone HRU v4.6 + RSU Stage B Routing Policy)",
            dataset_manifest_sha256=FROZEN_DATASET_SHA256,
            checkpoint_path="ml/artifacts/phobert_final/best_model.pt",
            calibrator_params=cal_data,
            is_active=True,
        )
    )
    db.add(
        RoutingPolicyVersion(
            policy_version=pol_data.get("policy_version", "selective-routing-rsu-stageB"),
            tau_route=float(pol_data.get("tau_route", 0.60)),
            tau_emergency=float(pol_data.get("tau_emergency", 0.12)),
            rules_summary=pol_data.get("mandatory_business_rules", []),
            is_active=True,
        )
    )

    # 7. Welcome Announcement & Sample Service Request (Non-AI domain)
    n_welcome = Notification(
        title="Thông báo vận hành hệ thống tiếp nhận phản ánh cư dân",
        body="Ban quản lý kính thông báo hệ thống phản ánh thông minh hỗ trợ phân loại và điều phối nhanh đã chính thức đi vào hoạt động.",
        category="announcement",
        scope="all",
        created_by_user_id=u_mgr_a.id,
    )
    db.add(n_welcome)
    db.flush()
    for uid in (u_res_a1.id, u_res_a2.id, u_res_b1.id):
        db.add(NotificationRecipient(notification_id=n_welcome.id, user_id=uid, is_read=False))

    db.add(
        ServiceRequest(
            request_code="DV-2026-00001",
            resident_id=r_a1.id,
            building_id=b_a.id,
            apartment_id=apt_a501.id,
            service_category="parking_card",
            title="Đăng ký cấp thêm 01 thẻ gửi xe máy",
            description="Gia đình mới mua thêm 01 xe máy biển số 77-G1 123.45, đề nghị BQL cấp thẻ gửi xe tầng hầm B1.",
            status="received",
            assigned_department_id=dept_by_code["DEPT_CS"].id,
        )
    )

    db.commit()
