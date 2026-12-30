"""Alembic migration environment (PostgreSQL-only runtime via MIGRATION_DATABASE_URL / DATABASE_URL)."""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import settings
from app.db.session import Base
from app.models import entities  # noqa: F401 — register all ORM tables on Base.metadata


config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Prefer explicit CLI/env MIGRATION_DATABASE_URL (sr_migrator role) -> DATABASE_URL
migration_url = (
    os.environ.get("ALEMBIC_DATABASE_URL")
    or os.environ.get("MIGRATION_DATABASE_URL")
    or settings.MIGRATION_DATABASE_URL
    or settings.DATABASE_URL
)
if not migration_url or not migration_url.startswith("postgresql"):
    raise RuntimeError(f"Alembic requires a valid PostgreSQL URL, got: {migration_url!r}")

config.set_main_option("sqlalchemy.url", migration_url.replace("%", "%%"))
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
