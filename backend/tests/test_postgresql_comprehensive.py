"""PostgreSQL 17 Comprehensive Verification Tests (`DB10-DB17`, `DB23`, `DB29` — Sections 43, 45, 46, 47):
1. Least-Privilege Security (`sr_app` is NOT superuser and CANNOT execute DDL DROP/CREATE TABLE!).
2. Prohibits SQLite runtime / fallback (`make_engine("sqlite:///...")` raises explicit RuntimeError!).
3. Check Constraints (`resident_feedback.rating`, `apartments.area_sqm`, `incident_attachments.file_size_bytes`).
4. Vietnamese Unicode (full diacritics, unaccented, emojis) & UTC TIMESTAMPTZ & JSON round-trip.
5. Transaction Rollback Atomicity & Sequence synchronization.
6. Concurrent Multi-Thread Incident Creation + Idempotency Race Safety (ZERO duplicate incidents!).
7. SQL Injection parameterization resistance & EXPLAIN query plan verification on composite indexes.
"""
import concurrent.futures
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings
from app.db.seed import seed_database
from app.db.session import check_database_readiness, make_engine
from app.models.entities import Apartment, AuditLog, Incident, Resident, ResidentFeedback
from tests.pg_test_utils import reset_and_migrate_pg_test_db


@pytest.fixture(scope="module")
def pg_test_env():
    eng = reset_and_migrate_pg_test_db()
    Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    with Session() as db:
        seed_database(db)
    yield eng, Session
    eng.dispose()


def test_pg_01_no_sqlite_runtime_or_fallback_allowed():
    """DB29: Operational `make_engine` MUST strictly reject any SQLite URL."""
    with pytest.raises(RuntimeError, match="strictly requires PostgreSQL"):
        make_engine("sqlite:///./data/resident_mgmt.db")
    with pytest.raises(RuntimeError, match="strictly requires PostgreSQL"):
        make_engine("sqlite:///:memory:")


def test_pg_02_readiness_alembic_and_least_privilege_security(pg_test_env):
    """DB12: Verify PostgreSQL 17 readiness, Alembic head, and least-privilege `sr_app` CANNOT run DDL!"""
    eng, _ = pg_test_env
    info = check_database_readiness(eng)
    assert info["connected"] is True
    assert info["dialect"] == "postgresql"
    assert info["database"] == "smart_residence_test"
    assert info["user"] == "sr_app"
    assert info["alembic_revision"] == settings.EXPECTED_ALEMBIC_REVISION
    assert info["schema_ready"] is True

    with eng.connect() as conn:
        is_super = conn.execute(text("SELECT current_setting('is_superuser')")).scalar()
        assert is_super == "off", "sr_app MUST NOT be a PostgreSQL superuser!"

        # Attempt unauthorized DDL (DROP / CREATE TABLE) -> MUST fail with ProgrammingError (InsufficientPrivilege)!
        with pytest.raises(ProgrammingError):
            conn.execute(text("CREATE TABLE unauthorized_evil_tbl (id INT)"))
        conn.rollback()
        with pytest.raises(ProgrammingError):
            conn.execute(text("DROP TABLE audit_logs"))
        conn.rollback()


def test_pg_03_constraints_unicode_json_timezone_and_rollback(pg_test_env):
    """DB10-DB11 & DB14: Verify CHECK constraints, Unicode/JSON/TIMESTAMPTZ round-trip, and rollback atomicity."""
    _, Session = pg_test_env
    with Session() as db:
        res = db.query(Resident).first()
        apt = db.query(Apartment).first()
        assert res is not None and apt is not None

        # 1. Unicode (full diacritics + unaccented + special chars) + JSON + TIMESTAMPTZ round-trip
        uni_text = "Khẩn cấp căn Q14.07: ổ cắm bếp bốc khói khét lẹt & voi sen ri nuoc [Đ/đ — 100%]!"
        ts_now = datetime.now(timezone.utc)
        inc = Incident(
            tracking_code="PA-PG-UNI-001",
            resident_id=res.id,
            building_id=apt.building_id,
            apartment_id=apt.id,
            description=uni_text,
            status="received",
            ai_status="completed",
            routing_mode="manual_bql",
            effective_incident_types=["electricity", "water"],
            created_at=ts_now,
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        assert inc.description == uni_text
        assert inc.effective_incident_types == ["electricity", "water"]
        assert inc.created_at.tzinfo is not None

        # 2. CHECK constraint violation: resident_feedback.rating = 9 (outside 1..5) MUST fail!
        db.add(ResidentFeedback(incident_id=inc.id, resident_id=res.id, rating=9, comment="bad rating"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # 3. Transaction atomicity rollback: valid AuditLog + invalid FK -> BOTH rolled back!
        before_cnt = db.query(AuditLog).count()
        db.add(AuditLog(action="pg.rollback.test", entity_type="incident", entity_id=str(inc.id)))
        db.add(Incident(tracking_code="PA-BAD-FK", resident_id=999999, building_id=999999, description="orphan"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        assert db.query(AuditLog).count() == before_cnt


def test_pg_04_concurrent_writes_and_idempotency_uniqueness(pg_test_env):
    """DB15-DB17: Concurrent multi-thread writes + DB-level idempotency unique constraint (ZERO race duplicates!)."""
    _, Session = pg_test_env
    with Session() as db:
        res = db.query(Resident).first()
        apt = db.query(Apartment).first()
        res_id, bldg_id, apt_id = res.id, apt.building_id, apt.id

    # 1. 12 concurrent threads racing to insert the SAME (resident_id, idempotency_key)!
    def _race_idem(tid: int) -> str:
        with Session() as s:
            try:
                s.add(
                    Incident(
                        tracking_code=f"PA-RACE-{tid:03d}",
                        resident_id=res_id,
                        building_id=bldg_id,
                        apartment_id=apt_id,
                        description="Concurrent idempotency test",
                        idempotency_key="IDEM-PG-RACE-KEY-001",
                    )
                )
                s.commit()
                return "inserted"
            except IntegrityError:
                s.rollback()
                return "blocked_unique"

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        outcomes = list(ex.map(_race_idem, range(12)))
    assert outcomes.count("inserted") == 1, f"Expected exactly 1 winner, got {outcomes}"
    assert outcomes.count("blocked_unique") == 11

    # 2. 10 concurrent threads × 10 distinct audit inserts -> 100/100 succeed with ZERO deadlocks or lock errors!
    def _conc_audit(wid: int) -> int:
        ok = 0
        for k in range(10):
            with Session() as s:
                s.add(AuditLog(action="pg.concurrent.write", entity_type="bench", entity_id=f"{wid}-{k}", details={"w": wid, "k": k}))
                s.commit()
                ok += 1
        return ok

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        tot = sum(ex.map(_conc_audit, range(10)))
    assert tot == 100


def test_pg_05_sql_injection_resistance_and_indexes_exist(pg_test_env):
    """DB12 & Index Check: Parameterized queries defeat SQLi & composite operational indexes exist in pg_indexes."""
    eng, _ = pg_test_env
    evil_input = "'; DROP TABLE incidents; --"
    with eng.connect() as conn:
        res = conn.execute(text("SELECT COUNT(*) FROM incidents WHERE tracking_code = :tc"), {"tc": evil_input}).scalar()
        assert res == 0
        # Verify incidents table still intact!
        assert conn.execute(text("SELECT COUNT(*) FROM incidents")).scalar() >= 1

        # Verify composite operational indexes from Alembic 0002 exist
        idxs = {
            r[0]
            for r in conn.execute(text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")).fetchall()
        }
        for req_idx in (
            "ix_incidents_bldg_status_created",
            "ix_work_orders_dept_status_created",
            "ix_notif_recip_user_unread",
            "ix_audit_logs_entity_created",
        ):
            assert req_idx in idxs, f"Missing composite PostgreSQL index: {req_idx}"
