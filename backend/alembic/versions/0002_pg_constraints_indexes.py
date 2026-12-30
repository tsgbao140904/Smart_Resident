"""PostgreSQL production constraints & composite operational indexes (Section 43 & 45)."""

from alembic import op
import sqlalchemy as sa

revision = "0002_pg_constraints_indexes"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Explicit data integrity CHECK constraints
    op.create_check_constraint(
        "ck_resident_feedback_rating_range",
        "resident_feedback",
        "rating >= 1 AND rating <= 5",
    )
    op.create_check_constraint(
        "ck_incident_attachments_size_pos",
        "incident_attachments",
        "file_size_bytes > 0",
    )
    op.create_check_constraint(
        "ck_buildings_total_floors_pos",
        "buildings",
        "total_floors >= 1",
    )
    op.create_check_constraint(
        "ck_apartments_area_pos",
        "apartments",
        "area_sqm > 0",
    )

    # 2. High-value composite operational indexes aligned with real Smart Residence queries
    op.create_index(
        "ix_incidents_bldg_status_created",
        "incidents",
        ["building_id", "status", sa.text("created_at DESC")],
        if_not_exists=True,
    )
    op.create_index(
        "ix_incidents_resident_created",
        "incidents",
        ["resident_id", sa.text("created_at DESC")],
        if_not_exists=True,
    )
    op.create_index(
        "ix_incidents_emergency_status",
        "incidents",
        ["is_emergency", "status", sa.text("created_at DESC")],
        if_not_exists=True,
    )
    op.create_index(
        "ix_work_orders_dept_status_created",
        "work_orders",
        ["department_id", "status", sa.text("created_at DESC")],
        if_not_exists=True,
    )
    op.create_index(
        "ix_work_orders_emp_status",
        "work_orders",
        ["assigned_employee_id", "status"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_notif_recip_user_unread",
        "notification_recipients",
        ["user_id", "is_read", sa.text("id DESC")],
        if_not_exists=True,
    )
    op.create_index(
        "ix_status_hist_entity_created",
        "status_histories",
        ["entity_type", "entity_id", "created_at"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_audit_logs_entity_created",
        "audit_logs",
        ["entity_type", "entity_id", sa.text("created_at DESC")],
        if_not_exists=True,
    )
    op.create_index(
        "ix_incident_preds_incident_created",
        "incident_predictions",
        ["incident_id", sa.text("created_at DESC")],
        if_not_exists=True,
    )


def downgrade() -> None:
    for idx, tbl in [
        ("ix_incident_preds_incident_created", "incident_predictions"),
        ("ix_audit_logs_entity_created", "audit_logs"),
        ("ix_status_hist_entity_created", "status_histories"),
        ("ix_notif_recip_user_unread", "notification_recipients"),
        ("ix_work_orders_emp_status", "work_orders"),
        ("ix_work_orders_dept_status_created", "work_orders"),
        ("ix_incidents_emergency_status", "incidents"),
        ("ix_incidents_resident_created", "incidents"),
        ("ix_incidents_bldg_status_created", "incidents"),
    ]:
        op.drop_index(idx, table_name=tbl, if_exists=True)

    for ck, tbl in [
        ("ck_apartments_area_pos", "apartments"),
        ("ck_buildings_total_floors_pos", "buildings"),
        ("ck_incident_attachments_size_pos", "incident_attachments"),
        ("ck_resident_feedback_rating_range", "resident_feedback"),
    ]:
        op.drop_constraint(ck, tbl, type_="check")
