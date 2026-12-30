"""Complete SQLAlchemy 2.0 ORM schema (27 domain tables, PostgreSQL & SQLite WAL compatible)."""

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.security import utcnow
from app.db.session import Base


# ---------------------------------------------------------------------------
# 1. Authentication, RBAC & Sessions
# ---------------------------------------------------------------------------
class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)


class Permission(Base):
    __tablename__ = "permissions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), nullable=False)
    permission_id: Mapped[int] = mapped_column(ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (UniqueConstraint("role_id", "permission_id", name="uq_role_perm"),)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30))
    full_name: Mapped[str] = mapped_column(String(140), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    managed_building_ids: Mapped[Optional[List[int]]] = mapped_column(JSON, default=list)
    expo_push_token: Mapped[Optional[str]] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    role: Mapped["Role"] = relationship("Role", lazy="joined")
    resident: Mapped[Optional["Resident"]] = relationship("Resident", back_populates="user", uselist=False)
    employee: Mapped[Optional["Employee"]] = relationship("Employee", back_populates="user", uselist=False)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 2. Buildings, Floors, Apartments, Residents, Households & Occupancy
# ---------------------------------------------------------------------------
class Building(Base):
    __tablename__ = "buildings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    total_floors: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    floors: Mapped[List["Floor"]] = relationship("Floor", back_populates="building", cascade="all, delete-orphan")


class Floor(Base):
    __tablename__ = "floors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    floor_number: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(60), nullable=False)
    __table_args__ = (UniqueConstraint("building_id", "floor_number", name="uq_building_floor"),)

    building: Mapped["Building"] = relationship("Building", back_populates="floors")
    apartments: Mapped[List["Apartment"]] = relationship("Apartment", back_populates="floor", cascade="all, delete-orphan")


class Apartment(Base):
    __tablename__ = "apartments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    floor_id: Mapped[int] = mapped_column(ForeignKey("floors.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    area_sqm: Mapped[float] = mapped_column(Float, default=65.0, nullable=False)
    bedrooms: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    occupancy_status: Mapped[str] = mapped_column(String(30), default="occupied", nullable=False)  # occupied|vacant|maintenance
    owner_name: Mapped[Optional[str]] = mapped_column(String(140))
    tenant_name: Mapped[Optional[str]] = mapped_column(String(140))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("building_id", "code", name="uq_building_apartment_code"),)

    floor: Mapped["Floor"] = relationship("Floor", back_populates="apartments")
    building: Mapped["Building"] = relationship("Building")


class Resident(Base):
    __tablename__ = "residents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    resident_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    apartment_id: Mapped[int] = mapped_column(ForeignKey("apartments.id"), nullable=False, index=True)
    residency_type: Mapped[str] = mapped_column(String(30), default="owner", nullable=False)  # owner|tenant|family_member
    emergency_contact: Mapped[Optional[str]] = mapped_column(String(140))
    move_in_date: Mapped[Optional[date]] = mapped_column(Date)
    move_out_date: Mapped[Optional[date]] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(30), default="active", nullable=False)  # active|moved_out|suspended
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="resident", lazy="joined")
    apartment: Mapped["Apartment"] = relationship("Apartment", lazy="joined")


class HouseholdMember(Base):
    __tablename__ = "household_members"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    apartment_id: Mapped[int] = mapped_column(ForeignKey("apartments.id", ondelete="CASCADE"), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(140), nullable=False)
    relationship_to_head: Mapped[str] = mapped_column(String(60), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(30))
    is_primary_contact: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class OccupancyRecord(Base):
    __tablename__ = "occupancy_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    apartment_id: Mapped[int] = mapped_column(ForeignKey("apartments.id", ondelete="CASCADE"), nullable=False, index=True)
    resident_id: Mapped[Optional[int]] = mapped_column(ForeignKey("residents.id", ondelete="SET NULL"))
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)  # move_in|move_out|ownership_change|status_change
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ProfileUpdateRequest(Base):
    __tablename__ = "profile_update_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resident_id: Mapped[int] = mapped_column(ForeignKey("residents.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_changes: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)  # pending|approved|rejected
    reviewed_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    review_note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 3. Departments & Employees (Consistent mapping to 6 locked AI labels)
# ---------------------------------------------------------------------------
class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    # Optional mapping to one of the 6 FROZEN AI labels (NULL for purely business departments -> never expands AI label space!)
    ai_label: Mapped[Optional[str]] = mapped_column(String(50), unique=True, index=True)
    hotline: Mapped[Optional[str]] = mapped_column(String(40))
    description: Mapped[Optional[str]] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    employee_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False, index=True)
    job_title: Mapped[str] = mapped_column(String(120), nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="employee", lazy="joined")
    department: Mapped["Department"] = relationship("Department", lazy="joined")


# ---------------------------------------------------------------------------
# 4. Frozen AI Model & Routing Policy Registries
# ---------------------------------------------------------------------------
class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_tag: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    architecture: Mapped[str] = mapped_column(String(120), nullable=False)
    dataset_manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    checkpoint_path: Mapped[str] = mapped_column(String(255), nullable=False)
    calibrator_params: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class RoutingPolicyVersion(Base):
    __tablename__ = "routing_policy_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    policy_version: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    tau_route: Mapped[float] = mapped_column(Float, nullable=False)
    tau_emergency: Mapped[float] = mapped_column(Float, nullable=False)
    rules_summary: Mapped[List[str]] = mapped_column(JSON, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 5. Incidents, Immutable AI Predictions, Routing Decisions & Work Orders
# ---------------------------------------------------------------------------
class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tracking_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    resident_id: Mapped[int] = mapped_column(ForeignKey("residents.id"), nullable=False, index=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id"), nullable=False, index=True)
    apartment_id: Mapped[Optional[int]] = mapped_column(ForeignKey("apartments.id"), index=True)
    floor_label: Mapped[Optional[str]] = mapped_column(String(60))
    location_detail: Mapped[Optional[str]] = mapped_column(String(255))
    title: Mapped[Optional[str]] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, nullable=False)

    status: Mapped[str] = mapped_column(String(40), default="received", nullable=False, index=True)
    ai_status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)  # completed|unavailable|token_overflow
    routing_mode: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)  # auto_route|manual_bql|ai_unavailable

    # Operational (post-review / effective) fields — strictly separated from immutable AI prediction!
    effective_incident_types: Mapped[Optional[List[str]]] = mapped_column(JSON)
    effective_priority: Mapped[Optional[str]] = mapped_column(String(30), index=True)
    effective_multiplicity: Mapped[Optional[str]] = mapped_column(String(30))
    is_emergency: Mapped[Optional[bool]] = mapped_column(Boolean, index=True)  # NULL when AI unavailable (never assume false!)
    assigned_department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id"), index=True)

    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120))
    due_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("resident_id", "idempotency_key", name="uq_incident_resident_idempotency"),
        Index("ix_incidents_building_status", "building_id", "status"),
    )

    resident: Mapped["Resident"] = relationship("Resident", lazy="joined")
    building: Mapped["Building"] = relationship("Building", lazy="joined")
    assigned_department: Mapped[Optional["Department"]] = relationship("Department", lazy="joined")
    predictions: Mapped[List["IncidentPrediction"]] = relationship("IncidentPrediction", back_populates="incident", order_by="IncidentPrediction.id")
    routing_decisions: Mapped[List["RoutingDecision"]] = relationship("RoutingDecision", back_populates="incident", order_by="RoutingDecision.id")
    work_orders: Mapped[List["WorkOrder"]] = relationship("WorkOrder", back_populates="incident", order_by="WorkOrder.id")
    attachments: Mapped[List["IncidentAttachment"]] = relationship("IncidentAttachment", back_populates="incident", order_by="IncidentAttachment.id")


class IncidentAttachment(Base):
    __tablename__ = "incident_attachments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    work_order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("work_orders.id", ondelete="SET NULL"), index=True)
    uploaded_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    attachment_kind: Mapped[str] = mapped_column(String(30), default="resident_evidence", nullable=False)  # resident_evidence|before_work|after_work
    file_path: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(60), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    incident: Mapped["Incident"] = relationship("Incident", back_populates="attachments")


class IncidentPrediction(Base):
    """IMMUTABLE record of PhoBERT Multi-task prediction + Temperature Scaling calibration."""
    __tablename__ = "incident_predictions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id"), nullable=False)
    routing_policy_version_id: Mapped[int] = mapped_column(ForeignKey("routing_policy_versions.id"), nullable=False)

    normalized_text: Mapped[str] = mapped_column(Text, nullable=False)
    segmented_text: Mapped[str] = mapped_column(Text, nullable=False)
    bpe_token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    token_overflow: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    raw_logits: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    calibrated_probabilities: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    pred_incident_types: Mapped[List[str]] = mapped_column(JSON, nullable=False)
    pred_priority: Mapped[str] = mapped_column(String(30), nullable=False)
    pred_multiplicity: Mapped[str] = mapped_column(String(30), nullable=False)
    pred_departments: Mapped[List[str]] = mapped_column(JSON, nullable=False)

    joint_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    p_emergency: Mapped[float] = mapped_column(Float, nullable=False)
    expedited_emergency: Mapped[bool] = mapped_column(Boolean, nullable=False)
    ai_decision: Mapped[str] = mapped_column(String(40), nullable=False)  # auto_route|manual_bql
    ai_reason: Mapped[str] = mapped_column(String(80), nullable=False)
    latency_breakdown_ms: Mapped[Dict[str, float]] = mapped_column(JSON, nullable=False)
    device_used: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    incident: Mapped["Incident"] = relationship("Incident", back_populates="predictions")
    model_version: Mapped["ModelVersion"] = relationship("ModelVersion", lazy="joined")
    routing_policy_version: Mapped["RoutingPolicyVersion"] = relationship("RoutingPolicyVersion", lazy="joined")


class RoutingDecision(Base):
    """IMMUTABLE log distinguishing AI routing vs Manager Human-in-the-loop review decisions."""
    __tablename__ = "routing_decisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)  # ai|manager
    actor_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(40), nullable=False)  # auto_route|manual_bql|manager_confirmed|manager_overridden|request_info
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    selected_incident_types: Mapped[Optional[List[str]]] = mapped_column(JSON)
    selected_priority: Mapped[Optional[str]] = mapped_column(String(30))
    selected_multiplicity: Mapped[Optional[str]] = mapped_column(String(30))
    selected_department_ids: Mapped[Optional[List[int]]] = mapped_column(JSON)
    is_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    incident: Mapped["Incident"] = relationship("Incident", back_populates="routing_decisions")


class WorkOrder(Base):
    __tablename__ = "work_orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    work_order_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False, index=True)
    assigned_employee_id: Mapped[Optional[int]] = mapped_column(ForeignKey("employees.id"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    instructions: Mapped[Optional[str]] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(30), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="assigned", nullable=False, index=True)
    resolution_summary: Mapped[Optional[str]] = mapped_column(Text)
    due_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    incident: Mapped["Incident"] = relationship("Incident", back_populates="work_orders")
    department: Mapped["Department"] = relationship("Department", lazy="joined")
    assigned_employee: Mapped[Optional["Employee"]] = relationship("Employee", lazy="joined")


class WorkAssignment(Base):
    __tablename__ = "work_assignments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    work_order_id: Mapped[int] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    from_department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id"))
    to_department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    assigned_employee_id: Mapped[Optional[int]] = mapped_column(ForeignKey("employees.id"))
    assigned_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40), nullable=False)  # auto_assign|manager_assign|transfer_request|transfer_approved
    note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class StatusHistory(Base):
    __tablename__ = "status_histories"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)  # incident|work_order|service_request
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    from_status: Mapped[Optional[str]] = mapped_column(String(40))
    to_status: Mapped[str] = mapped_column(String(40), nullable=False)
    changed_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class IncidentComment(Base):
    __tablename__ = "incident_comments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    work_order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("work_orders.id", ondelete="SET NULL"))
    author_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    author: Mapped["User"] = relationship("User", lazy="joined")


class ReopenRequest(Base):
    __tablename__ = "reopen_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)  # pending|approved|rejected
    reviewed_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    review_note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ResidentFeedback(Base):
    __tablename__ = "resident_feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), unique=True, nullable=False)
    resident_id: Mapped[int] = mapped_column(ForeignKey("residents.id"), nullable=False)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..5
    comment: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 6. Notifications, Resident Services (Non-AI) & Immutable Audit Logs
# ---------------------------------------------------------------------------
class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(40), default="announcement", nullable=False)  # announcement|incident_update|emergency_alert|work_order|service
    scope: Mapped[str] = mapped_column(String(30), default="direct", nullable=False)  # all|building|department|direct
    building_id: Mapped[Optional[int]] = mapped_column(ForeignKey("buildings.id"))
    related_incident_id: Mapped[Optional[int]] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"))
    related_work_order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("work_orders.id", ondelete="SET NULL"))
    created_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class NotificationRecipient(Base):
    __tablename__ = "notification_recipients"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    notification_id: Mapped[int] = mapped_column(ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("notification_id", "user_id", name="uq_notif_user"),)

    notification: Mapped["Notification"] = relationship("Notification", lazy="joined")


class ServiceRequest(Base):
    """Resident services OUTSIDE the PhoBERT incident domain (NEVER sent to PhoBERT)."""
    __tablename__ = "service_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    resident_id: Mapped[int] = mapped_column(ForeignKey("residents.id"), nullable=False, index=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id"), nullable=False, index=True)
    apartment_id: Mapped[int] = mapped_column(ForeignKey("apartments.id"), nullable=False)
    service_category: Mapped[str] = mapped_column(String(60), nullable=False)  # parking_card|move_permit|resident_card|amenity_booking|general_support
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="received", nullable=False, index=True)  # received|assigned|in_progress|completed|rejected
    assigned_department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id"))
    assigned_employee_id: Mapped[Optional[int]] = mapped_column(ForeignKey("employees.id"))
    resolution_note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    resident: Mapped["Resident"] = relationship("Resident", lazy="joined")
    assigned_department: Mapped[Optional["Department"]] = relationship("Department", lazy="joined")


class AuditLog(Base):
    """Append-only audit trail (never modified or deleted via business APIs)."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), index=True)
    actor_role: Mapped[Optional[str]] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(60))
    reason: Mapped[Optional[str]] = mapped_column(Text)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON)
    ip_address: Mapped[Optional[str]] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
