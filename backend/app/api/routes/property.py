"""Building, Floor, Apartment, Household & Resident management endpoints."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.deps import (
    assert_building_scope,
    get_current_user,
    get_manager_building_ids,
    get_managers_for_building,
    notify_users,
    require_roles,
    write_audit_log,
)
from app.core.security import hash_password
from app.db.session import get_db
from app.models.entities import (
    Apartment,
    Building,
    Floor,
    HouseholdMember,
    OccupancyRecord,
    ProfileUpdateRequest,
    Resident,
    Role,
    User,
)
from app.schemas.dto import (
    ApartmentCreate,
    ApartmentUpdate,
    BuildingCreate,
    BuildingUpdate,
    FloorCreate,
    HouseholdMemberCreate,
    ProfileUpdateRequestCreate,
    ResidentCreate,
    ResidentSelfUpdate,
    ResidentUpdateByManager,
)


router = APIRouter()


def _serialize_apartment(apt: Apartment) -> dict:
    return {
        "id": apt.id,
        "building_id": apt.building_id,
        "building_name": apt.building.name if apt.building else None,
        "floor_id": apt.floor_id,
        "floor_label": apt.floor.label if apt.floor else None,
        "code": apt.code,
        "area_sqm": apt.area_sqm,
        "bedrooms": apt.bedrooms,
        "occupancy_status": apt.occupancy_status,
        "owner_name": apt.owner_name,
        "tenant_name": apt.tenant_name,
        "updated_at": apt.updated_at.isoformat() if apt.updated_at else None,
    }


def _serialize_resident(r: Resident) -> dict:
    apt = r.apartment
    return {
        "id": r.id,
        "user_id": r.user_id,
        "resident_code": r.resident_code,
        "username": r.user.username if r.user else None,
        "full_name": r.user.full_name if r.user else None,
        "email": r.user.email if r.user else None,
        "phone": r.user.phone if r.user else None,
        "is_active": r.user.is_active if r.user else False,
        "apartment_id": r.apartment_id,
        "apartment_code": apt.code if apt else None,
        "building_id": apt.building_id if apt else None,
        "building_name": apt.building.name if (apt and apt.building) else None,
        "floor_label": apt.floor.label if (apt and apt.floor) else None,
        "residency_type": r.residency_type,
        "emergency_contact": r.emergency_contact,
        "move_in_date": r.move_in_date.isoformat() if r.move_in_date else None,
        "move_out_date": r.move_out_date.isoformat() if r.move_out_date else None,
        "status": r.status,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


# ---------------- Buildings & Floors ----------------
@router.get("/buildings", tags=["Buildings"], summary="Danh sách tòa nhà và tầng")
def list_buildings(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(Building)
    role = current_user.role.code
    if role == "manager":
        allowed = get_manager_building_ids(current_user) or []
        q = q.filter(Building.id.in_(allowed))
    elif role == "resident":
        if not current_user.resident:
            return {"items": [], "total": 0}
        q = q.filter(Building.id == current_user.resident.apartment.building_id)
    elif role == "employee":
        # Employee only sees minimal building names/codes for work order location display
        pass
    items = []
    for b in q.order_by(Building.id.asc()).all():
        floors = db.query(Floor).filter(Floor.building_id == b.id).order_by(Floor.floor_number.asc()).all()
        apt_count = db.query(Apartment).filter(Apartment.building_id == b.id).count()
        items.append(
            {
                "id": b.id,
                "code": b.code,
                "name": b.name,
                "address": b.address,
                "total_floors": b.total_floors,
                "description": b.description,
                "apartment_count": apt_count,
                "floors": [{"id": f.id, "floor_number": f.floor_number, "label": f.label} for f in floors],
            }
        )
    return {"items": items, "total": len(items)}


@router.post("/buildings", status_code=status.HTTP_201_CREATED, tags=["Buildings"], summary="Thêm tòa nhà mới")
def create_building(
    payload: BuildingCreate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    if db.query(Building).filter(Building.code == payload.code).first():
        raise HTTPException(status_code=409, detail="Mã tòa nhà đã tồn tại.")
    b = Building(**payload.model_dump())
    db.add(b)
    db.flush()
    # Automatically grant creator manager access to the new building
    if current_user.role.code == "manager":
        cur_ids = list(current_user.managed_building_ids or [])
        if b.id not in cur_ids:
            current_user.managed_building_ids = cur_ids + [b.id]
    write_audit_log(db, current_user, "building.create", "building", b.id, details=payload.model_dump(), request=request)
    db.commit()
    db.refresh(b)
    return {"id": b.id, "code": b.code, "name": b.name, "address": b.address, "total_floors": b.total_floors}


@router.patch("/buildings/{building_id}", tags=["Buildings"], summary="Cập nhật thông tin tòa nhà")
def update_building(
    building_id: int,
    payload: BuildingUpdate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    assert_building_scope(current_user, building_id)
    b = db.get(Building, building_id)
    if not b:
        raise HTTPException(status_code=404, detail="Không tìm thấy tòa nhà.")
    changes = payload.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(b, k, v)
    write_audit_log(db, current_user, "building.update", "building", b.id, details=changes, request=request)
    db.commit()
    return {"id": b.id, "code": b.code, "name": b.name, "address": b.address, "total_floors": b.total_floors}


@router.post("/buildings/floors", status_code=status.HTTP_201_CREATED, tags=["Buildings"], summary="Thêm tầng mới cho tòa nhà")
def create_floor(
    payload: FloorCreate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    assert_building_scope(current_user, payload.building_id)
    if not db.get(Building, payload.building_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy tòa nhà.")
    if db.query(Floor).filter(Floor.building_id == payload.building_id, Floor.floor_number == payload.floor_number).first():
        raise HTTPException(status_code=409, detail="Tầng này đã tồn tại trong tòa nhà.")
    f = Floor(**payload.model_dump())
    db.add(f)
    db.flush()
    write_audit_log(db, current_user, "floor.create", "floor", f.id, details=payload.model_dump(), request=request)
    db.commit()
    return {"id": f.id, "building_id": f.building_id, "floor_number": f.floor_number, "label": f.label}


# ---------------- Apartments ----------------
@router.get("/apartments", tags=["Apartments"], summary="Danh sách căn hộ có lọc và phân trang")
def list_apartments(
    building_id: Optional[int] = None,
    occupancy_status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    q = db.query(Apartment)
    allowed = get_manager_building_ids(current_user)
    if allowed is not None:
        q = q.filter(Apartment.building_id.in_(allowed))
    if building_id is not None:
        assert_building_scope(current_user, building_id)
        q = q.filter(Apartment.building_id == building_id)
    if occupancy_status:
        q = q.filter(Apartment.occupancy_status == occupancy_status)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((Apartment.code.ilike(like)) | (Apartment.owner_name.ilike(like)) | (Apartment.tenant_name.ilike(like)))
    total = q.count()
    rows = q.order_by(Apartment.building_id.asc(), Apartment.code.asc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_serialize_apartment(a) for a in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/apartments", status_code=status.HTTP_201_CREATED, tags=["Apartments"], summary="Thêm căn hộ mới")
def create_apartment(
    payload: ApartmentCreate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    assert_building_scope(current_user, payload.building_id)
    fl = db.get(Floor, payload.floor_id)
    if not fl or fl.building_id != payload.building_id:
        raise HTTPException(status_code=400, detail="Tầng không thuộc tòa nhà đã chọn.")
    if db.query(Apartment).filter(Apartment.building_id == payload.building_id, Apartment.code == payload.code).first():
        raise HTTPException(status_code=409, detail="Mã căn hộ đã tồn tại trong tòa nhà.")
    apt = Apartment(**payload.model_dump())
    db.add(apt)
    db.flush()
    write_audit_log(db, current_user, "apartment.create", "apartment", apt.id, details=payload.model_dump(), request=request)
    db.commit()
    db.refresh(apt)
    return _serialize_apartment(apt)


@router.get("/apartments/{apartment_id}", tags=["Apartments"], summary="Chi tiết căn hộ và lịch sử cư trú")
def get_apartment_detail(
    apartment_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    apt = db.get(Apartment, apartment_id)
    if not apt:
        raise HTTPException(status_code=404, detail="Không tìm thấy căn hộ.")
    role = current_user.role.code
    if role == "resident":
        if not current_user.resident or current_user.resident.apartment_id != apartment_id:
            raise HTTPException(status_code=403, detail="Bạn chỉ được xem thông tin căn hộ của mình.")
    elif role in ("manager", "admin"):
        assert_building_scope(current_user, apt.building_id)
    else:
        raise HTTPException(status_code=403, detail="Nhân viên bộ phận không được truy cập hồ sơ căn hộ.")

    members = db.query(HouseholdMember).filter(HouseholdMember.apartment_id == apartment_id).all()
    history = db.query(OccupancyRecord).filter(OccupancyRecord.apartment_id == apartment_id).order_by(OccupancyRecord.effective_date.desc()).all()
    residents = db.query(Resident).filter(Resident.apartment_id == apartment_id).all()
    return {
        **_serialize_apartment(apt),
        "residents": [_serialize_resident(r) for r in residents],
        "household_members": [
            {
                "id": m.id,
                "full_name": m.full_name,
                "relationship_to_head": m.relationship_to_head,
                "phone": m.phone,
                "is_primary_contact": m.is_primary_contact,
                "status": m.status,
            }
            for m in members
        ],
        "occupancy_history": [
            {
                "id": h.id,
                "event_type": h.event_type,
                "effective_date": h.effective_date.isoformat(),
                "note": h.note,
            }
            for h in history
        ],
    }


@router.patch("/apartments/{apartment_id}", tags=["Apartments"], summary="Cập nhật trạng thái căn hộ")
def update_apartment(
    apartment_id: int,
    payload: ApartmentUpdate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    apt = db.get(Apartment, apartment_id)
    if not apt:
        raise HTTPException(status_code=404, detail="Không tìm thấy căn hộ.")
    assert_building_scope(current_user, apt.building_id)
    changes = payload.model_dump(exclude_none=True)
    note = changes.pop("note", None)
    old_status = apt.occupancy_status
    for k, v in changes.items():
        setattr(apt, k, v)
    if "occupancy_status" in changes and changes["occupancy_status"] != old_status:
        db.add(
            OccupancyRecord(
                apartment_id=apt.id,
                event_type="status_change",
                effective_date=date.today(),
                note=note or f"Đổi trạng thái căn hộ {old_status} -> {apt.occupancy_status}",
            )
        )
    write_audit_log(db, current_user, "apartment.update", "apartment", apt.id, reason=note, details=changes, request=request)
    db.commit()
    db.refresh(apt)
    return _serialize_apartment(apt)


# ---------------- Households ----------------
@router.get("/households", tags=["Households"], summary="Danh sách thành viên hộ gia đình")
def list_household_members(
    apartment_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role = current_user.role.code
    if role == "resident":
        if not current_user.resident:
            return {"items": [], "total": 0}
        target_apt = current_user.resident.apartment_id
        if apartment_id is not None and apartment_id != target_apt:
            raise HTTPException(status_code=403, detail="Bạn chỉ được xem thành viên hộ gia đình của căn hộ mình.")
        rows = db.query(HouseholdMember).filter(HouseholdMember.apartment_id == target_apt).all()
    elif role in ("manager", "admin"):
        q = db.query(HouseholdMember).join(Apartment, HouseholdMember.apartment_id == Apartment.id)
        allowed = get_manager_building_ids(current_user)
        if allowed is not None:
            q = q.filter(Apartment.building_id.in_(allowed))
        if apartment_id is not None:
            q = q.filter(HouseholdMember.apartment_id == apartment_id)
        rows = q.all()
    else:
        raise HTTPException(status_code=403, detail="Không có quyền xem dữ liệu hộ gia đình.")
    return {
        "items": [
            {
                "id": m.id,
                "apartment_id": m.apartment_id,
                "full_name": m.full_name,
                "relationship_to_head": m.relationship_to_head,
                "phone": m.phone,
                "is_primary_contact": m.is_primary_contact,
                "status": m.status,
            }
            for m in rows
        ],
        "total": len(rows),
    }


@router.post("/households", status_code=status.HTTP_201_CREATED, tags=["Households"], summary="Thêm thành viên hộ gia đình")
def add_household_member(
    payload: HouseholdMemberCreate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    apt = db.get(Apartment, payload.apartment_id)
    if not apt:
        raise HTTPException(status_code=404, detail="Không tìm thấy căn hộ.")
    assert_building_scope(current_user, apt.building_id)
    m = HouseholdMember(**payload.model_dump())
    db.add(m)
    db.flush()
    write_audit_log(db, current_user, "household.add_member", "household_member", m.id, details=payload.model_dump(), request=request)
    db.commit()
    return {
        "id": m.id,
        "apartment_id": m.apartment_id,
        "full_name": m.full_name,
        "relationship_to_head": m.relationship_to_head,
        "phone": m.phone,
        "is_primary_contact": m.is_primary_contact,
        "status": m.status,
    }


# ---------------- Residents ----------------
@router.get("/residents/me", tags=["Residents"], summary="Xem hồ sơ cá nhân và căn hộ của cư dân")
def get_my_resident_profile(current_user: User = Depends(require_roles("resident")), db: Session = Depends(get_db)):
    if not current_user.resident:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ cư dân.")
    r = current_user.resident
    apt = r.apartment
    members = db.query(HouseholdMember).filter(HouseholdMember.apartment_id == apt.id).all()
    history = db.query(OccupancyRecord).filter(OccupancyRecord.apartment_id == apt.id).order_by(OccupancyRecord.effective_date.desc()).all()
    reqs = db.query(ProfileUpdateRequest).filter(ProfileUpdateRequest.resident_id == r.id).order_by(ProfileUpdateRequest.created_at.desc()).all()
    return {
        "profile": _serialize_resident(r),
        "apartment": _serialize_apartment(apt),
        "household_members": [
            {"id": m.id, "full_name": m.full_name, "relationship_to_head": m.relationship_to_head, "phone": m.phone, "is_primary_contact": m.is_primary_contact}
            for m in members
        ],
        "occupancy_history": [
            {"id": h.id, "event_type": h.event_type, "effective_date": h.effective_date.isoformat(), "note": h.note}
            for h in history
        ],
        "update_requests": [
            {"id": req.id, "requested_changes": req.requested_changes, "reason": req.reason, "status": req.status, "review_note": req.review_note, "created_at": req.created_at.isoformat()}
            for req in reqs
        ],
    }


@router.patch("/residents/me", tags=["Residents"], summary="Cư dân tự cập nhật số điện thoại / liên hệ khẩn cấp")
def update_my_resident_profile(
    payload: ResidentSelfUpdate,
    request: Request,
    current_user: User = Depends(require_roles("resident")),
    db: Session = Depends(get_db),
):
    if not current_user.resident:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ cư dân.")
    changes = payload.model_dump(exclude_none=True)
    if "phone" in changes:
        current_user.phone = changes["phone"]
    if "emergency_contact" in changes:
        current_user.resident.emergency_contact = changes["emergency_contact"]
    write_audit_log(db, current_user, "resident.self_update", "resident", current_user.resident.id, details=changes, request=request)
    db.commit()
    return _serialize_resident(current_user.resident)


@router.post("/residents/me/update-requests", status_code=status.HTTP_201_CREATED, tags=["Residents"], summary="Gửi yêu cầu cập nhật hồ sơ cư trú tới Ban quản lý")
def submit_profile_update_request(
    payload: ProfileUpdateRequestCreate,
    request: Request,
    current_user: User = Depends(require_roles("resident")),
    db: Session = Depends(get_db),
):
    if not current_user.resident:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ cư dân.")
    req = ProfileUpdateRequest(
        resident_id=current_user.resident.id,
        requested_changes=payload.requested_changes,
        reason=payload.reason,
        status="pending",
    )
    db.add(req)
    db.flush()
    mgr_ids = get_managers_for_building(db, current_user.resident.apartment.building_id)
    if mgr_ids:
        notify_users(
            db,
            title=f"Yêu cầu cập nhật hồ sơ cư dân {current_user.resident.resident_code}",
            body=f"Cư dân {current_user.full_name} đề nghị cập nhật thông tin: {payload.reason}",
            user_ids=mgr_ids,
            category="service",
            building_id=current_user.resident.apartment.building_id,
            created_by_user_id=current_user.id,
        )
    write_audit_log(db, current_user, "resident.profile_update_request", "profile_update_request", req.id, reason=payload.reason, request=request)
    db.commit()
    return {"id": req.id, "status": req.status, "requested_changes": req.requested_changes, "reason": req.reason}


@router.get("/residents", tags=["Residents"], summary="Danh sách cư dân có tìm kiếm và phân trang")
def list_residents(
    building_id: Optional[int] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    q = db.query(Resident).join(User, Resident.user_id == User.id).join(Apartment, Resident.apartment_id == Apartment.id)
    allowed = get_manager_building_ids(current_user)
    if allowed is not None:
        q = q.filter(Apartment.building_id.in_(allowed))
    if building_id is not None:
        assert_building_scope(current_user, building_id)
        q = q.filter(Apartment.building_id == building_id)
    if status_filter:
        q = q.filter(Resident.status == status_filter)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((User.full_name.ilike(like)) | (Resident.resident_code.ilike(like)) | (Apartment.code.ilike(like)) | (User.phone.ilike(like)))
    total = q.count()
    rows = q.order_by(Resident.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_serialize_resident(r) for r in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/residents", status_code=status.HTTP_201_CREATED, tags=["Residents"], summary="Tạo hồ sơ cư dân mới")
def create_resident(
    payload: ResidentCreate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    apt = db.get(Apartment, payload.apartment_id)
    if not apt:
        raise HTTPException(status_code=404, detail="Không tìm thấy căn hộ.")
    assert_building_scope(current_user, apt.building_id)
    if db.query(User).filter((User.username == payload.username) | (User.email == payload.email)).first():
        raise HTTPException(status_code=409, detail="Tên đăng nhập hoặc email đã tồn tại.")
    if db.query(Resident).filter(Resident.resident_code == payload.resident_code).first():
        raise HTTPException(status_code=409, detail="Mã cư dân đã tồn tại.")

    res_role = db.query(Role).filter(Role.code == "resident").first()
    u = User(
        username=payload.username,
        email=payload.email,
        phone=payload.phone,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role_id=res_role.id,
        is_active=True,
    )
    db.add(u)
    db.flush()
    r = Resident(
        user_id=u.id,
        resident_code=payload.resident_code,
        apartment_id=apt.id,
        residency_type=payload.residency_type,
        emergency_contact=payload.emergency_contact,
        move_in_date=payload.move_in_date or date.today(),
        status="active",
    )
    db.add(r)
    db.flush()
    apt.occupancy_status = "occupied"
    db.add(OccupancyRecord(apartment_id=apt.id, resident_id=r.id, event_type="move_in", effective_date=r.move_in_date or date.today(), note=f"Đăng ký cư dân mới {r.resident_code}"))
    write_audit_log(db, current_user, "resident.create", "resident", r.id, details={"resident_code": r.resident_code, "apartment_id": apt.id}, request=request)
    db.commit()
    db.refresh(r)
    return _serialize_resident(r)


@router.get("/residents/{resident_id}", tags=["Residents"], summary="Chi tiết hồ sơ cư dân")
def get_resident_detail(
    resident_id: int,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    r = db.get(Resident, resident_id)
    if not r:
        raise HTTPException(status_code=404, detail="Không tìm thấy cư dân.")
    assert_building_scope(current_user, r.apartment.building_id)
    members = db.query(HouseholdMember).filter(HouseholdMember.apartment_id == r.apartment_id).all()
    history = db.query(OccupancyRecord).filter(OccupancyRecord.apartment_id == r.apartment_id).order_by(OccupancyRecord.effective_date.desc()).all()
    return {
        **_serialize_resident(r),
        "household_members": [{"id": m.id, "full_name": m.full_name, "relationship_to_head": m.relationship_to_head, "phone": m.phone} for m in members],
        "occupancy_history": [{"id": h.id, "event_type": h.event_type, "effective_date": h.effective_date.isoformat(), "note": h.note} for h in history],
    }


@router.patch("/residents/{resident_id}", tags=["Residents"], summary="Cập nhật hồ sơ hoặc trạng thái cư trú")
def update_resident(
    resident_id: int,
    payload: ResidentUpdateByManager,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    r = db.get(Resident, resident_id)
    if not r:
        raise HTTPException(status_code=404, detail="Không tìm thấy cư dân.")
    assert_building_scope(current_user, r.apartment.building_id)
    changes = payload.model_dump(exclude_none=True)
    reason = changes.pop("reason", None)
    if "full_name" in changes:
        r.user.full_name = changes["full_name"]
    if "phone" in changes:
        r.user.phone = changes["phone"]
    if "is_active" in changes:
        r.user.is_active = changes["is_active"]
    if "apartment_id" in changes:
        new_apt = db.get(Apartment, changes["apartment_id"])
        if not new_apt:
            raise HTTPException(status_code=404, detail="Không tìm thấy căn hộ mới.")
        assert_building_scope(current_user, new_apt.building_id)
        r.apartment_id = new_apt.id
    for f in ("residency_type", "emergency_contact", "move_out_date", "status"):
        if f in changes:
            setattr(r, f, changes[f])
    if changes.get("status") == "moved_out":
        db.add(OccupancyRecord(apartment_id=r.apartment_id, resident_id=r.id, event_type="move_out", effective_date=r.move_out_date or date.today(), note=reason or "Cư dân chuyển đi"))
    write_audit_log(db, current_user, "resident.update", "resident", r.id, reason=reason, details=changes, request=request)
    db.commit()
    db.refresh(r)
    return _serialize_resident(r)
