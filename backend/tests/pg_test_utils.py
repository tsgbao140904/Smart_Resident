"""Shared PostgreSQL 17 Test Database Helper for Smart Residence Backend Tests (Section 47).
ALWAYS runs against isolated `smart_residence_test` (NEVER touches operational `smart_residence`!)
using real Alembic migrations + least-privilege `sr_app` runtime role!
"""
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.db.session import make_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]


def reset_and_migrate_pg_test_db():
    """Drop & recreate schema in `smart_residence_test`, run `alembic upgrade head`, return `sr_app` engine."""
    mig_url = settings.TEST_DATABASE_URL
    app_url = settings.TEST_APP_DATABASE_URL or mig_url
    assert mig_url and mig_url.startswith("postgresql"), f"TEST_DATABASE_URL must be PostgreSQL, got: {mig_url!r}"
    assert "smart_residence_test" in mig_url, f"SAFETY GUARD: refusing to reset non-test DB: {mig_url}"

    eng_mig = create_engine(mig_url, isolation_level="AUTOCOMMIT")
    try:
        with eng_mig.connect() as conn:
            # Clean all tables/sequences owned by sr_migrator inside public schema
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
            conn.execute(text("GRANT USAGE ON SCHEMA public TO sr_app"))
    finally:
        eng_mig.dispose()

    # Run real Alembic migrations (`0001_initial_schema` -> `0002_pg_constraints_indexes`)
    orig_alembic_url = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = mig_url
    try:
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        command.upgrade(cfg, "head")
    finally:
        if orig_alembic_url is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = orig_alembic_url

    # Ensure sr_app has explicit DML privileges on all freshly migrated tables & sequences
    eng_mig2 = create_engine(mig_url, isolation_level="AUTOCOMMIT")
    try:
        with eng_mig2.connect() as conn:
            conn.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO sr_app"))
            conn.execute(text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO sr_app"))
    finally:
        eng_mig2.dispose()

    return make_engine(app_url)
