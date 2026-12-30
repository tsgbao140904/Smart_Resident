"""Department & Employee management endpoints (/api/departments, /api/employees)."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_roles, write_audit_log
from app.core.security import hash_password
from app.db.session import get_db
from app.models.entities import Department, Employee, Role, User, WorkOrder
from app.schemas.dto import DepartmentCreate, DepartmentUpdate, EmployeeCreate, EmployeeUpdate


router = APIRouter()


@router.get("/departments", tags=["Departments"], summary="Danh sách bộ phận xử lý")
def list_departments(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    depts = db.query(Department).order_by(Department.id.asc()).all()
    items = []
    for d in depts:
        emp_cnt = db.query(Employee).filter(Employee.department_id == d.id).count()
        active_wo = (
            db.query(WorkOrder)
            .filter(WorkOrder.department_id == d.id, WorkOrder.status.in_(["assigned", "accepted", "in_progress"]))
            .count()
        )
        items.append(
            {
                "id": d.id,
                "code": d.code,
                "name": d.name,
                "ai_label": d.ai_label,
                "hotline": d.hotline,
                "description": d.description,
                "is_active": d.is_active,
                "employee_count": emp_cnt,
                "active_work_orders": active_wo,
            }
        )
    return {"items": items, "total": len(items)}


@router.post("/departments", status_code=status.HTTP_201_CREATED, tags=["Departments"], summary="Tạo bộ phận nghiệp vụ mới")
def create_department(
    payload: DepartmentCreate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    if db.query(Department).filter(Department.code == payload.code).first():
        raise HTTPException(status_code=409, detail="Mã bộ phận đã tồn tại.")
    # Business-added department ALWAYS has ai_label=None (NEVER expands frozen 6-label AI space!)
    d = Department(**payload.model_dump(), ai_label=None, is_active=True)
    db.add(d)
    db.flush()
    write_audit_log(db, current_user, "department.create", "department", d.id, details=payload.model_dump(), request=request)
    db.commit()
    return {"id": d.id, "code": d.code, "name": d.name, "ai_label": d.ai_label, "hotline": d.hotline, "is_active": d.is_active}


@router.patch("/departments/{department_id}", tags=["Departments"], summary="Cập nhật thông tin bộ phận")
def update_department(
    department_id: int,
    payload: DepartmentUpdate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    d = db.get(Department, department_id)
    if not d:
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ phận.")
    changes = payload.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(d, k, v)
    write_audit_log(db, current_user, "department.update", "department", d.id, details=changes, request=request)
    db.commit()
    return {"id": d.id, "code": d.code, "name": d.name, "ai_label": d.ai_label, "hotline": d.hotline, "is_active": d.is_active}


@router.get("/employees", tags=["Employees"], summary="Danh sách nhân viên bộ phận")
def list_employees(
    department_id: Optional[int] = None,
    current_user: User = Depends(require_roles("manager", "admin", "employee")),
    db: Session = Depends(get_db),
):
    q = db.query(Employee)
    if current_user.role.code == "employee":
        if not current_user.employee:
            return {"items": [], "total": 0}
        # Employee only sees peers in their own department
        q = q.filter(Employee.department_id == current_user.employee.department_id)
    elif department_id is not None:
        q = q.filter(Employee.department_id == department_id)

    items = []
    for e in q.order_by(Employee.id.asc()).all():
        active_wo = (
            db.query(WorkOrder)
            .filter(WorkOrder.assigned_employee_id == e.id, WorkOrder.status.in_(["assigned", "accepted", "in_progress"]))
            .count()
        )
        completed_wo = (
            db.query(WorkOrder)
            .filter(WorkOrder.assigned_employee_id == e.id, WorkOrder.status == "completed")
            .count()
        )
        items.append(
            {
                "id": e.id,
                "user_id": e.user_id,
                "employee_code": e.employee_code,
                "username": e.user.username if e.user else None,
                "full_name": e.user.full_name if e.user else None,
                "email": e.user.email if e.user else None,
                "phone": e.user.phone if e.user else None,
                "is_active": e.user.is_active if e.user else False,
                "department_id": e.department_id,
                "department_name": e.department.name if e.department else None,
                "department_ai_label": e.department.ai_label if e.department else None,
                "job_title": e.job_title,
                "is_available": e.is_available,
                "active_work_orders": active_wo,
                "completed_work_orders": completed_wo,
            }
        )
    return {"items": items, "total": len(items)}


@router.post("/employees", status_code=status.HTTP_201_CREATED, tags=["Employees"], summary="Thêm tài khoản nhân viên bộ phận")
def create_employee(
    payload: EmployeeCreate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    if not db.get(Department, payload.department_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ phận.")
    if db.query(User).filter((User.username == payload.username) | (User.email == payload.email)).first():
        raise HTTPException(status_code=409, detail="Tên đăng nhập hoặc email đã tồn tại.")
    if db.query(Employee).filter(Employee.employee_code == payload.employee_code).first():
        raise HTTPException(status_code=409, detail="Mã nhân viên đã tồn tại.")

    emp_role = db.query(Role).filter(Role.code == "employee").first()
    u = User(
        username=payload.username,
        email=payload.email,
        phone=payload.phone,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role_id=emp_role.id,
        is_active=True,
    )
    db.add(u)
    db.flush()
    e = Employee(
        user_id=u.id,
        employee_code=payload.employee_code,
        department_id=payload.department_id,
        job_title=payload.job_title,
        is_available=True,
    )
    db.add(e)
    db.flush()
    write_audit_log(db, current_user, "employee.create", "employee", e.id, details={"employee_code": e.employee_code, "department_id": e.department_id}, request=request)
    db.commit()
    return {
        "id": e.id,
        "employee_code": e.employee_code,
        "full_name": u.full_name,
        "department_id": e.department_id,
        "job_title": e.job_title,
        "is_available": e.is_available,
    }


@router.patch("/employees/{employee_id}", tags=["Employees"], summary="Cập nhật thông tin nhân viên")
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    request: Request,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
):
    e = db.get(Employee, employee_id)
    if not e:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên.")
    changes = payload.model_dump(exclude_none=True)
    if "full_name" in changes:
        e.user.full_name = changes["full_name"]
    if "phone" in changes:
        e.user.phone = changes["phone"]
    if "is_active" in changes:
        e.user.is_active = changes["is_active"]
    if "department_id" in changes:
        if not db.get(Department, changes["department_id"]):
            raise HTTPException(status_code=404, detail="Không tìm thấy bộ phận mới.")
        e.department_id = changes["department_id"]
    if "job_title" in changes:
        e.job_title = changes["job_title"]
    if "is_available" in changes:
        e.is_available = changes["is_available"]
    write_audit_log(db, current_user, "employee.update", "employee", e.id, details=changes, request=request)
    db.commit()
    return {"id": e.id, "employee_code": e.employee_code, "department_id": e.department_id, "job_title": e.job_title, "is_available": e.is_available}
