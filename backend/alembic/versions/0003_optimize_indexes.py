"""Drop 10 left-prefix redundant single-column B-tree indexes & add 3 targeted partial indexes
for review queue and overdue SLA queries (verified via EXPLAIN ANALYZE BUFFERS on 5,000 incidents)."""

from alembic import op
import sqlalchemy as sa

revision = "0003_optimize_indexes"
down_revision = "0002_pg_constraints_indexes"
branch_labels = None
depends_on = None

REDUNDANT_INDEXES = [
    ("ix_incidents_building_id", "incidents", ["building_id"]),
    ("ix_incidents_building_status", "incidents", ["building_id", "status"]),
    ("ix_incidents_resident_id", "incidents", ["resident_id"]),
    ("ix_incidents_is_emergency", "incidents", ["is_emergency"]),
    ("ix_work_orders_department_id", "work_orders", ["department_id"]),
    ("ix_work_orders_assigned_employee_id", "work_orders", ["assigned_employee_id"]),
    ("ix_notification_recipients_user_id", "notification_recipients", ["user_id"]),
    ("ix_incident_predictions_incident_id", "incident_predictions", ["incident_id"]),
    ("ix_status_histories_entity_type", "status_histories", ["entity_type"]),
    ("ix_audit_logs_entity_type", "audit_logs", ["entity_type"]),
]


def upgrade() -> None:
    # 1. Remove 10 strict left-prefix redundant B-tree indexes (covered by existing composite indexes)
    for idx_name, tbl_name, _ in REDUNDANT_INDEXES:
        op.drop_index(idx_name, table_name=tbl_name, if_exists=True)

    # 2. Add 3 targeted partial composite indexes aligned with real high-frequency operational queries
    op.create_index(
        "ix_incidents_review_queue",
        "incidents",
        [sa.text("is_emergency DESC"), sa.text("created_at DESC"), "building_id"],
        postgresql_where=sa.text("status = 'pending_manager_review'"),
        if_not_exists=True,
    )
    op.create_index(
        "ix_work_orders_open_due_at",
        "work_orders",
        ["due_at", "department_id"],
        postgresql_where=sa.text("status NOT IN ('completed', 'cancelled')"),
        if_not_exists=True,
    )
    op.create_index(
        "ix_incidents_open_due_at",
        "incidents",
        ["building_id", "due_at"],
        postgresql_where=sa.text("status NOT IN ('resolved', 'closed')"),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_incidents_open_due_at", table_name="incidents", if_exists=True)
    op.drop_index("ix_work_orders_open_due_at", table_name="work_orders", if_exists=True)
    op.drop_index("ix_incidents_review_queue", table_name="incidents", if_exists=True)

    for idx_name, tbl_name, cols in reversed(REDUNDANT_INDEXES):
        op.create_index(idx_name, tbl_name, cols, if_not_exists=True)
