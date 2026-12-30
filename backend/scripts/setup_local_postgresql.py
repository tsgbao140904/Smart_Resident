"""Initialize and configure dedicated local PostgreSQL 17.12 cluster for Smart Residence (127.0.0.1:5432)
with SCRAM-SHA-256 auth, least-privilege roles (sr_migrator, sr_app, sr_backup), and 3 isolated DBs:
  - smart_residence (operational)
  - smart_residence_staging (migration rehearsal & backup/restore verification)
  - smart_residence_test (automated Pytest, load & concurrency isolation)
Generates strong random credentials saved ONLY to gitignored `05_he_thong_phan_mem/backend/.env`!
"""
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
BACKEND = WS / "05_he_thong_phan_mem" / "backend"
PG_BIN = Path(r"D:\Program Files\PostgreSQL\17\bin")
PG_DATA = BACKEND / "data" / "pgdata_smart_residence"
PG_LOG = BACKEND / "data" / "pg_smart_residence.log"
PORT = 5432


def run(cmd, env=None, check=True):
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"CMD FAILED ({r.returncode}): {cmd}\nSTDOUT: {r.stdout}\nSTDERR: {r.stderr}")
    return r


def main():
    assert (PG_BIN / "initdb.exe").exists(), f"PostgreSQL 17 bin not found at {PG_BIN}"

    # Generate strong random credentials (never printed in full to logs!)
    pw_admin = secrets.token_urlsafe(20)
    pw_migrator = secrets.token_urlsafe(20)
    pw_app = secrets.token_urlsafe(20)
    pw_backup = secrets.token_urlsafe(20)

    if not (PG_DATA / "PG_VERSION").exists():
        PG_DATA.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as tf:
            tf.write(pw_admin)
            pwfile = tf.name
        try:
            run([
                str(PG_BIN / "initdb.exe"),
                "-D", str(PG_DATA),
                "-U", "sr_superadmin",
                "-E", "UTF8",
                "--locale=C",
                "-A", "scram-sha-256",
                f"--pwfile={pwfile}",
            ])
        finally:
            os.unlink(pwfile)

        # Configure postgresql.conf (localhost-only 127.0.0.1:5432, full durability ON: fsync=on, full_page_writes=on, wal_level=replica)
        pg_conf = PG_DATA / "postgresql.conf"
        conf_txt = pg_conf.read_text(encoding="utf-8")
        conf_txt += (
            "\n# === Smart Residence PostgreSQL 17 Production-Safe Local Config ===\n"
            "listen_addresses = '127.0.0.1'\n"
            f"port = {PORT}\n"
            "max_connections = 60\n"
            "shared_buffers = 256MB\n"
            "work_mem = 8MB\n"
            "effective_cache_size = 1GB\n"
            "password_encryption = 'scram-sha-256'\n"
            "fsync = on\n"
            "synchronous_commit = on\n"
            "full_page_writes = on\n"
            "log_min_duration_statement = 250\n"
            "timezone = 'UTC'\n"
        )
        pg_conf.write_text(conf_txt, encoding="utf-8")

        # Strict pg_hba.conf: ONLY 127.0.0.1 / ::1 with scram-sha-256!
        hba = (
            "# Smart Residence Strict Localhost-Only SCRAM-SHA-256 Auth\n"
            "host    all    all    127.0.0.1/32    scram-sha-256\n"
            "host    all    all    ::1/128         scram-sha-256\n"
        )
        (PG_DATA / "pg_hba.conf").write_text(hba, encoding="utf-8")
        print("[INITDB] Initialized PostgreSQL 17.12 cluster at", PG_DATA)

    # Start PostgreSQL server if not running (detached, DEVNULL pipes so parent never blocks!)
    chk = run([str(PG_BIN / "pg_isready.exe"), "-h", "127.0.0.1", "-p", str(PORT)], check=False)
    if chk.returncode != 0:
        r_st = subprocess.run(
            [str(PG_BIN / "pg_ctl.exe"), "-D", str(PG_DATA), "-l", str(PG_LOG), "-w", "start"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if r_st.returncode != 0:
            raise RuntimeError(f"pg_ctl start failed: see {PG_LOG}")
        print(f"[STARTED] PostgreSQL 17.12 running on 127.0.0.1:{PORT}")
    else:
        print(f"[RUNNING] PostgreSQL 17.12 already accepting connections on 127.0.0.1:{PORT}")

    # Provision least-privilege roles & 3 isolated databases
    env = dict(os.environ)
    env["PGPASSWORD"] = pw_admin

    def psql(sql: str, db: str = "postgres"):
        return run([str(PG_BIN / "psql.exe"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "sr_superadmin", "-d", db, "-v", "ON_ERROR_STOP=1", "-c", sql], env=env)

    # Create or update roles cleanly (least privilege!)
    psql(f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='sr_migrator') THEN CREATE ROLE sr_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{pw_migrator}'; ELSE ALTER ROLE sr_migrator WITH PASSWORD '{pw_migrator}'; END IF; END $$;")
    psql(f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='sr_app') THEN CREATE ROLE sr_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{pw_app}'; ELSE ALTER ROLE sr_app WITH PASSWORD '{pw_app}'; END IF; END $$;")
    psql(f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='sr_backup') THEN CREATE ROLE sr_backup LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{pw_backup}'; ELSE ALTER ROLE sr_backup WITH PASSWORD '{pw_backup}'; END IF; END $$;")
    psql("GRANT pg_read_all_data TO sr_backup;")

    for db_name in ("smart_residence", "smart_residence_staging", "smart_residence_test"):
        ex = run([str(PG_BIN / "psql.exe"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "sr_superadmin", "-d", "postgres", "-tAc", f"SELECT 1 FROM pg_database WHERE datname='{db_name}'"], env=env).stdout.strip()
        if ex != "1":
            psql(f'CREATE DATABASE "{db_name}" OWNER sr_migrator ENCODING \'UTF8\';')
        psql(f'REVOKE ALL ON DATABASE "{db_name}" FROM PUBLIC;')
        psql(f'GRANT ALL PRIVILEGES ON DATABASE "{db_name}" TO sr_migrator;')
        psql(f'GRANT CONNECT ON DATABASE "{db_name}" TO sr_app;')
        psql(f'GRANT CONNECT ON DATABASE "{db_name}" TO sr_backup;')
        psql("REVOKE CREATE ON SCHEMA public FROM PUBLIC;", db=db_name)
        psql("GRANT USAGE, CREATE ON SCHEMA public TO sr_migrator;", db=db_name)
        psql("GRANT USAGE ON SCHEMA public TO sr_app;", db=db_name)
        psql("ALTER DEFAULT PRIVILEGES FOR ROLE sr_migrator IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sr_app;", db=db_name)
        psql("ALTER DEFAULT PRIVILEGES FOR ROLE sr_migrator IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO sr_app;", db=db_name)

    # Write gitignored backend/.env & public sanitized backend/.env.example
    env_file = BACKEND / ".env"
    env_file.write_text(
        f"# Smart Residence Local Operational PostgreSQL Configuration (DO NOT COMMIT!)\n"
        f"DATABASE_URL=postgresql+psycopg://sr_app:{pw_app}@127.0.0.1:{PORT}/smart_residence\n"
        f"MIGRATION_DATABASE_URL=postgresql+psycopg://sr_migrator:{pw_migrator}@127.0.0.1:{PORT}/smart_residence\n"
        f"STAGING_DATABASE_URL=postgresql+psycopg://sr_migrator:{pw_migrator}@127.0.0.1:{PORT}/smart_residence_staging\n"
        f"TEST_DATABASE_URL=postgresql+psycopg://sr_migrator:{pw_migrator}@127.0.0.1:{PORT}/smart_residence_test\n"
        f"TEST_APP_DATABASE_URL=postgresql+psycopg://sr_app:{pw_app}@127.0.0.1:{PORT}/smart_residence_test\n"
        f"BACKUP_DATABASE_USER=sr_backup\n"
        f"BACKUP_DATABASE_PASSWORD={pw_backup}\n"
        f"PG_BIN_DIR={PG_BIN}\n"
        f"PG_HOST=127.0.0.1\n"
        f"PG_PORT={PORT}\n"
        f"DB_POOL_SIZE=10\n"
        f"DB_MAX_OVERFLOW=10\n"
        f"DB_POOL_TIMEOUT=30\n"
        f"DB_POOL_RECYCLE=1800\n"
        f"DB_STATEMENT_TIMEOUT_MS=15000\n",
        encoding="utf-8",
    )

    (BACKEND / ".env.example").write_text(
        "# Smart Residence PostgreSQL Environment Template (replace placeholders with strong secrets)\n"
        "DATABASE_URL=postgresql+psycopg://APP_USER:APP_PASSWORD@127.0.0.1:5432/smart_residence\n"
        "MIGRATION_DATABASE_URL=postgresql+psycopg://MIGRATOR_USER:MIGRATOR_PASSWORD@127.0.0.1:5432/smart_residence\n"
        "STAGING_DATABASE_URL=postgresql+psycopg://MIGRATOR_USER:MIGRATOR_PASSWORD@127.0.0.1:5432/smart_residence_staging\n"
        "TEST_DATABASE_URL=postgresql+psycopg://MIGRATOR_USER:MIGRATOR_PASSWORD@127.0.0.1:5432/smart_residence_test\n"
        "TEST_APP_DATABASE_URL=postgresql+psycopg://APP_USER:APP_PASSWORD@127.0.0.1:5432/smart_residence_test\n"
        "BACKUP_DATABASE_USER=BACKUP_USER\n"
        "BACKUP_DATABASE_PASSWORD=BACKUP_PASSWORD\n"
        "PG_BIN_DIR=C:\\Program Files\\PostgreSQL\\17\\bin\n"
        "PG_HOST=127.0.0.1\n"
        "PG_PORT=5432\n"
        "DB_POOL_SIZE=10\n"
        "DB_MAX_OVERFLOW=10\n"
        "DB_POOL_TIMEOUT=30\n"
        "DB_POOL_RECYCLE=1800\n"
        "DB_STATEMENT_TIMEOUT_MS=15000\n"
        "AI_DEVICE=auto\n"
        "AI_OPERATION_MODE=active\n"
        "JWT_SECRET_KEY=CHANGE_ME_TO_STRONG_64_CHAR_RANDOM_SECRET\n",
        encoding="utf-8",
    )

    # Verify non-superuser sr_app can connect via psycopg 3!
    import psycopg
    with psycopg.connect(f"postgresql://sr_app:{pw_app}@127.0.0.1:{PORT}/smart_residence") as conn:
        ver, user, is_super = conn.execute("SELECT version(), current_user, current_setting('is_superuser')").fetchone()
    print(f"[VERIFIED PSYCOPG 3] Connected as '{user}' (is_superuser={is_super}) | {ver}")


if __name__ == "__main__":
    main()
