"""Pydantic v2 request/response DTOs with strict input validation and Mass-Assignment protection."""

import re
from datetime import date, datetime
from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$")


def _validate_email(value: str) -> str:
    cleaned = value.strip().lower()
    if len(cleaned) > 254 or ".." in cleaned or not _EMAIL_RE.match(cleaned):
        raise ValueError("Địa chỉ email không hợp lệ.")
    return cleaned


EmailField = Annotated[str, AfterValidator(_validate_email)]


# --- Auth ---
class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=80)
    password: str = Field(..., min_length=6, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=6, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class PasswordRecoveryRequest(BaseModel):
    username_or_email: str = Field(..., min_length=3, max_length=160)


class PushTokenRequest(BaseModel):
    expo_push_token: str = Field(..., min_length=8, max_length=255)


# --- Buildings / Floors / Apartments ---
class BuildingCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=30)
    name: str = Field(..., min_length=2, max_length=140)
    address: str = Field(..., min_length=4, max_length=255)
    total_floors: int = Field(1, ge=1, le=120)
    description: Optional[str] = None


class BuildingUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=140)
    address: Optional[str] = Field(None, min_length=4, max_length=255)
    total_floors: Optional[int] = Field(None, ge=1, le=120)
    description: Optional[str] = None


class FloorCreate(BaseModel):
    building_id: int
    floor_number: int = Field(..., ge=-5, le=120)
    label: str = Field(..., min_length=1, max_length=60)


class ApartmentCreate(BaseModel):
    building_id: int
    floor_id: int
    code: str = Field(..., min_length=2, max_length=40)
    area_sqm: float = Field(65.0, gt=10.0, le=1000.0)
    bedrooms: int = Field(2, ge=0, le=20)
    occupancy_status: Literal["occupied", "vacant", "maintenance"] = "vacant"
    owner_name: Optional[str] = None
    tenant_name: Optional[str] = None


class ApartmentUpdate(BaseModel):
    area_sqm: Optional[float] = Field(None, gt=10.0, le=1000.0)
    bedrooms: Optional[int] = Field(None, ge=0, le=20)
    occupancy_status: Optional[Literal["occupied", "vacant", "maintenance"]] = None
    owner_name: Optional[str] = None
    tenant_name: Optional[str] = None
    note: Optional[str] = None


# --- Residents & Households ---
class ResidentCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=80)
    email: EmailField
    phone: Optional[str] = Field(None, max_length=30)
    full_name: str = Field(..., min_length=2, max_length=140)
    password: str = Field(..., min_length=8, max_length=128)
    resident_code: str = Field(..., min_length=2, max_length=40)
    apartment_id: int
    residency_type: Literal["owner", "tenant", "family_member"] = "owner"
    emergency_contact: Optional[str] = None
    move_in_date: Optional[date] = None


class ResidentUpdateByManager(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=140)
    phone: Optional[str] = Field(None, max_length=30)
    apartment_id: Optional[int] = None
    residency_type: Optional[Literal["owner", "tenant", "family_member"]] = None
    emergency_contact: Optional[str] = None
    move_out_date: Optional[date] = None
    status: Optional[Literal["active", "moved_out", "suspended"]] = None
    is_active: Optional[bool] = None
    reason: Optional[str] = None


class ResidentSelfUpdate(BaseModel):
    phone: Optional[str] = Field(None, max_length=30)
    emergency_contact: Optional[str] = Field(None, max_length=140)


class ProfileUpdateRequestCreate(BaseModel):
    requested_changes: Dict[str, Any]
    reason: str = Field(..., min_length=5, max_length=1000)


class HouseholdMemberCreate(BaseModel):
    apartment_id: int
    full_name: str = Field(..., min_length=2, max_length=140)
    relationship_to_head: str = Field(..., min_length=2, max_length=60)
    phone: Optional[str] = Field(None, max_length=30)
    is_primary_contact: bool = False


# --- Departments & Employees ---
class DepartmentCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=140)
    hotline: Optional[str] = None
    description: Optional[str] = None
    # Note: ai_label is intentionally NOT accepted on create so business departments NEVER mutate frozen 6-label AI space!


class DepartmentUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=140)
    hotline: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None


class EmployeeCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=80)
    email: EmailField
    phone: Optional[str] = None
    full_name: str = Field(..., min_length=2, max_length=140)
    password: str = Field(..., min_length=8, max_length=128)
    employee_code: str = Field(..., min_length=2, max_length=40)
    department_id: int
    job_title: str = Field(..., min_length=2, max_length=120)


class EmployeeUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    department_id: Optional[int] = None
    job_title: Optional[str] = None
    is_available: Optional[bool] = None
    is_active: Optional[bool] = None


# --- Incidents & AI Review Center ---
class IncidentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # Prevent mass-assignment of status/department/role!
    description: str = Field(..., min_length=5, max_length=3000)
    title: Optional[str] = Field(None, max_length=200)
    building_id: Optional[int] = None
    apartment_id: Optional[int] = None
    floor_label: Optional[str] = Field(None, max_length=60)
    location_detail: Optional[str] = Field(None, max_length=255)
    idempotency_key: Optional[str] = Field(None, max_length=120)


class WorkOrderDraft(BaseModel):
    department_id: int
    assigned_employee_id: Optional[int] = None
    title: str = Field(..., min_length=3, max_length=200)
    instructions: Optional[str] = None
    priority: Literal["low", "medium", "high", "emergency"] = "medium"
    due_hours: int = Field(24, ge=1, le=720)


class ManagerReviewDecision(BaseModel):
    action: Literal["confirm_and_assign", "override_and_assign", "request_info", "close_invalid"]
    reason: str = Field(..., min_length=3, max_length=1000)
    incident_types: Optional[List[Literal["electricity", "water", "elevator", "sanitation"]]] = None
    priority: Optional[Literal["low", "medium", "high", "emergency"]] = None
    multiplicity: Optional[Literal["single", "multiple", "insufficient", "none"]] = None
    work_orders: List[WorkOrderDraft] = Field(default_factory=list)
    info_request_message: Optional[str] = None


class IncidentCommentCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)
    work_order_id: Optional[int] = None
    is_internal: bool = False


class ResidentSupplementRequest(BaseModel):
    additional_info: str = Field(..., min_length=3, max_length=2000)


class ReopenCreate(BaseModel):
    reason: str = Field(..., min_length=5, max_length=1000)


class FeedbackCreate(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    comment: Optional[str] = Field(None, max_length=1000)


class IncidentStatusUpdate(BaseModel):
    status: str
    note: Optional[str] = None


# --- Work Orders ---
class WorkOrderCreate(BaseModel):
    incident_id: int
    department_id: int
    assigned_employee_id: Optional[int] = None
    title: str = Field(..., min_length=3, max_length=200)
    instructions: Optional[str] = None
    priority: Literal["low", "medium", "high", "emergency"] = "medium"
    due_hours: Optional[int] = Field(None, ge=1, le=720)


class WorkOrderUpdate(BaseModel):
    status: Optional[Literal["assigned", "accepted", "in_progress", "transfer_requested", "completed", "cancelled"]] = None
    assigned_employee_id: Optional[int] = None
    department_id: Optional[int] = None
    priority: Optional[Literal["low", "medium", "high", "emergency"]] = None
    resolution_summary: Optional[str] = None
    note: Optional[str] = None


# --- Notifications & Services ---
class NotificationCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    body: str = Field(..., min_length=3, max_length=3000)
    category: Literal["announcement", "incident_update", "emergency_alert", "work_order", "service"] = "announcement"
    scope: Literal["all", "building", "department", "direct"] = "all"
    building_id: Optional[int] = None
    department_id: Optional[int] = None
    recipient_user_ids: Optional[List[int]] = None


class ServiceRequestCreate(BaseModel):
    service_category: Literal["parking_card", "move_permit", "resident_card", "amenity_booking", "general_support"]
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=5, max_length=2000)


class ServiceRequestUpdate(BaseModel):
    status: Optional[Literal["received", "assigned", "in_progress", "completed", "rejected"]] = None
    assigned_department_id: Optional[int] = None
    assigned_employee_id: Optional[int] = None
    resolution_note: Optional[str] = None
