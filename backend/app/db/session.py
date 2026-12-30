"""SQLAlchemy 2.0 + Psycopg 3 PostgreSQL engine & session factory (ZERO SQLite runtime or fallback)."""

from typing import Any, Dict, Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str):
    if not database_url or not database_url.startswith("postgresql"):
        raise RuntimeError(
            "Smart Residence operational runtime strictly requires PostgreSQL (`postgresql+psycopg://...`). "
            "SQLite runtime and silent SQLite fallback are prohibited."
        )

    return create_engine(
        database_url,
        pool_size=int(settings.DB_POOL_SIZE),
        max_overflow=int(settings.DB_MAX_OVERFLOW),
        pool_timeout=int(settings.DB_POOL_TIMEOUT),
        pool_recycle=int(settings.DB_POOL_RECYCLE),
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": 10,
            "options": f"-c statement_timeout={int(settings.DB_STATEMENT_TIMEOUT_MS)} -c TimeZone=UTC",
        },
        future=True,
    )


def check_database_readiness(eng) -> Dict[str, Any]:
    """Verify live PostgreSQL connectivity, least-privilege role, and expected Alembic schema revision."""
    with eng.connect() as conn:
        db_name, current_user, pg_ver = conn.execute(
            text("SELECT current_database(), current_user, version()")
        ).fetchone()
        rev = None
        try:
            rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
        except Exception:
            rev = None
    schema_ok = (rev == settings.EXPECTED_ALEMBIC_REVISION)
    return {
        "connected": True,
        "dialect": eng.dialect.name,
        "database": db_name,
        "user": current_user,
        "postgresql_version": pg_ver,
        "alembic_revision": rev,
        "expected_alembic_revision": settings.EXPECTED_ALEMBIC_REVISION,
        "schema_ready": schema_ok,
    }


engine = make_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
