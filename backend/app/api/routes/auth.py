"""Auth & User profile endpoints (/api/auth, /api/users)."""

from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, require_roles, write_audit_log
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    rate_limiter,
    utcnow,
    verify_password,
)
from app.db.session import get_db
from app.models.entities import RefreshToken, User
from app.schemas.dto import (
    ChangePasswordRequest,
    LoginRequest,
    PasswordRecoveryRequest,
    PushTokenRequest,
    RefreshRequest,
)


router = APIRouter()


def serialize_user(user: User) -> dict:
    data = {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "phone": user.phone,
        "full_name": user.full_name,
        "role": user.role.code if user.role else None,
        "role_name": user.role.name if user.role else None,
        "is_active": user.is_active,
        "managed_building_ids": user.managed_building_ids or [],
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }
    if user.resident:
        apt = user.resident.apartment
        data["resident"] = {
            "id": user.resident.id,
            "resident_code": user.resident.resident_code,
            "apartment_id": apt.id,
            "apartment_code": apt.code,
            "building_id": apt.building_id,
            "building_name": apt.building.name if apt.building else None,
            "floor_label": apt.floor.label if apt.floor else None,
            "residency_type": user.resident.residency_type,
            "emergency_contact": user.resident.emergency_contact,
            "status": user.resident.status,
        }
    if user.employee:
        data["employee"] = {
            "id": user.employee.id,
            "employee_code": user.employee.employee_code,
            "department_id": user.employee.department_id,
            "department_name": user.employee.department.name if user.employee.department else None,
            "department_ai_label": user.employee.department.ai_label if user.employee.department else None,
            "job_title": user.employee.job_title,
            "is_available": user.employee.is_available,
        }
    return data


@router.post("/auth/login", tags=["Authentication"], summary="Đăng nhập hệ thống")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"login:{client_ip}", settings.RATE_LIMIT_AUTH_PER_MIN, 60)

    user = db.query(User).filter(User.username == payload.username.strip()).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        write_audit_log(db, None, "auth.login_failed", "user", payload.username, details={"reason": "invalid_credentials"}, request=request)
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sai tên đăng nhập hoặc mật khẩu.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tài khoản đã bị vô hiệu hóa.")

    role_code = user.role.code
    access_token = create_access_token(user.id, role_code)
    refresh_token, exp_dt = create_refresh_token(user.id, role_code)
    db.add(RefreshToken(user_id=user.id, token_hash=hash_token(refresh_token), expires_at=exp_dt, revoked=False))
    write_audit_log(db, user, "auth.login_success", "user", user.id, request=request)
    db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in_minutes": settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        "user": serialize_user(user),
    }


@router.post("/auth/refresh", tags=["Authentication"], summary="Xoay vòng Refresh Token")
def refresh_session(payload: RefreshRequest, db: Session = Depends(get_db)):
    claims = decode_token(payload.refresh_token, expected_type="refresh")
    token_row = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(payload.refresh_token)).first()
    if token_row is None or token_row.revoked:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Phiên đăng nhập đã bị thu hồi.")
    exp = token_row.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token đã hết hạn.")

    user = db.get(User, int(claims["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tài khoản không hợp lệ.")

    # Rotate refresh token cleanly
    token_row.revoked = True
    new_access = create_access_token(user.id, user.role.code)
    new_refresh, new_exp = create_refresh_token(user.id, user.role.code)
    db.add(RefreshToken(user_id=user.id, token_hash=hash_token(new_refresh), expires_at=new_exp, revoked=False))
    db.commit()

    return {
        "access_token": new_access,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in_minutes": settings.ACCESS_TOKEN_EXPIRE_MINUTES,
    }


@router.post("/auth/logout", tags=["Authentication"], summary="Đăng xuất và thu hồi phiên")
def logout(
    payload: RefreshRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    token_row = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == hash_token(payload.refresh_token), RefreshToken.user_id == current_user.id)
        .first()
    )
    if token_row:
        token_row.revoked = True
    write_audit_log(db, current_user, "auth.logout", "user", current_user.id, request=request)
    db.commit()
    return {"message": "Đăng xuất thành công."}


@router.get("/auth/me", tags=["Authentication"], summary="Xem thông tin phiên đăng nhập")
@router.get("/users/me", tags=["Users and Access Control"], summary="Xem hồ sơ tài khoản hiện tại")
def get_me(current_user: User = Depends(get_current_user)):
    return serialize_user(current_user)


@router.post("/auth/change-password", tags=["Authentication"], summary="Đổi mật khẩu và thu hồi phiên cũ")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mật khẩu hiện tại không đúng.")
    current_user.password_hash = hash_password(payload.new_password)
    # Revoke all existing refresh tokens on password change
    db.query(RefreshToken).filter(RefreshToken.user_id == current_user.id, RefreshToken.revoked.is_(False)).update({"revoked": True})
    write_audit_log(db, current_user, "auth.change_password", "user", current_user.id, request=request)
    db.commit()
    return {"message": "Đổi mật khẩu thành công. Các phiên cũ đã được thu hồi."}


@router.post("/auth/recover", tags=["Authentication"], summary="Gửi yêu cầu khôi phục mật khẩu")
def request_password_recovery(payload: PasswordRecoveryRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"recover:{client_ip}", settings.RATE_LIMIT_AUTH_PER_MIN, 60)
    # Non-enumerating response (OWASP Authentication best practice): never reveal whether account exists
    user = (
        db.query(User)
        .filter((User.username == payload.username_or_email) | (User.email == payload.username_or_email))
        .first()
    )
    if user:
        write_audit_log(db, None, "auth.recovery_requested", "user", user.id, reason="Yêu cầu hỗ trợ khôi phục tài khoản qua BQL", request=request)
        db.commit()
    return {
        "message": "Nếu tài khoản tồn tại trong hệ thống, yêu cầu khôi phục mật khẩu đã được ghi nhận và chuyển Ban quản lý xác minh cấp lại."
    }


@router.post("/auth/push-token", tags=["Authentication"], summary="Đăng ký thiết bị nhận thông báo")
def register_push_token(
    payload: PushTokenRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    current_user.expo_push_token = payload.expo_push_token
    db.commit()
    return {"message": "Đã đăng ký push token thành công."}


@router.get("/users", tags=["Users and Access Control"], summary="Danh sách tài khoản trong phạm vi quản lý")
def list_users(
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.id.asc()).all()
    if current_user.role.code == "manager":
        allowed = set(current_user.managed_building_ids or [])
        filtered = []
        for u in users:
            if u.id == current_user.id:
                filtered.append(u)
            elif u.resident and u.resident.apartment.building_id in allowed:
                filtered.append(u)
            elif u.employee:
                filtered.append(u)
        users = filtered
    return {"items": [serialize_user(u) for u in users], "total": len(users)}
