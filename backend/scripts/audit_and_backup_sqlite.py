"""HRU v4.1 Step 1 — Group B (`DB01-DB02`):
1. Audits live SQLite DB (`05_he_thong_phan_mem/backend/data/resident_mgmt.db`): version, journal/WAL,
   exact table list, row counts, foreign keys, integrity check, orphan check, PA-2026-00004..00007 verification.
2. Creates a CONSISTENT immutable snapshot via SQLite Online Backup API (`sqlite3.Connection.backup`)
   into `05_he_thong_phan_mem/backend/data/backups/` with SHA-256 & full JSON manifest.
3. Measures clean SQLite Baseline Performance (read/write/transaction/concurrent latency on an isolated temp copy!).
"""
import concurrent.futures
import hashlib
import json
import shutil
import sqlite3
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
BACKEND = WS / "05_he_thong_phan_mem" / "backend"
DB_PATH = BACKEND / "data" / "resident_mgmt.db"
BACKUP_DIR = BACKEND / "data" / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)
OUT_JSON = BACKEND / "data" / "sqlite_audit_and_baseline.json"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def main():
    assert DB_PATH.exists(), f"SQLite DB not found: {DB_PATH}"

    # 1. Consistent Online Backup via SQLite Online Backup API (NEVER raw file copy while WAL active!)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_file = BACKUP_DIR / f"resident_mgmt_pre_pg_migration_{ts}.sqlite.bak"
    src_conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(str(backup_file))
    with dst_conn:
        src_conn.backup(dst_conn)
    dst_conn.close()

    # Run audit on the consistent snapshot + inspect live metadata
    src_conn.row_factory = sqlite3.Row
    sqlite_ver = src_conn.execute("SELECT sqlite_version()").fetchone()[0]
    journal_mode = src_conn.execute("PRAGMA journal_mode").fetchone()[0]
    page_size = src_conn.execute("PRAGMA page_size").fetchone()[0]
    page_count = src_conn.execute("PRAGMA page_count").fetchone()[0]
    fk_status = src_conn.execute("PRAGMA foreign_keys").fetchone()[0]
    integrity = src_conn.execute("PRAGMA integrity_check").fetchone()[0]

    # Audit on backup copy with FK enforcement ON to detect any orphans
    bconn = sqlite3.connect(str(backup_file))
    bconn.row_factory = sqlite3.Row
    bconn.execute("PRAGMA foreign_keys = ON")
    fk_violations = [dict(r) for r in bconn.execute("PRAGMA foreign_key_check").fetchall()]
    backup_integrity = bconn.execute("PRAGMA integrity_check").fetchone()[0]

    tables = [
        r[0]
        for r in bconn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]
    indexes = [
        {"name": r[0], "table": r[1], "sql": r[2]}
        for r in bconn.execute(
            "SELECT name, tbl_name, sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL ORDER BY tbl_name, name"
        ).fetchall()
    ]
    triggers = [r[0] for r in bconn.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall()]
    views = [r[0] for r in bconn.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall()]

    table_inventory = {}
    total_business_rows = 0
    for tbl in tables:
        cnt = int(bconn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0])
        cols = [dict(r) for r in bconn.execute(f'PRAGMA table_info("{tbl}")').fetchall()]
        fks = [dict(r) for r in bconn.execute(f'PRAGMA foreign_key_list("{tbl}")').fetchall()]
        table_inventory[tbl] = {
            "row_count": cnt,
            "columns": cols,
            "foreign_keys": fks,
        }
        if tbl != "alembic_version":
            total_business_rows += cnt

    alembic_rev = None
    if "alembic_version" in tables:
        row_av = bconn.execute("SELECT version_num FROM alembic_version").fetchone()
        alembic_rev = row_av[0] if row_av else None

    # Verify historical 4 live incidents PA-2026-00004..00007
    hist_4 = []
    if "incidents" in tables:
        inc_cols = {c["name"] for c in table_inventory["incidents"]["columns"]}
        prio_col = "priority" if "priority" in inc_cols else ("final_priority" if "final_priority" in inc_cols else "NULL AS priority")
        for r in bconn.execute(
            f"SELECT id, tracking_code, status, routing_mode, {prio_col}, is_emergency, created_at FROM incidents "
            "WHERE tracking_code LIKE 'PA-2026-0000%' ORDER BY tracking_code"
        ).fetchall():
            d = dict(r)
            wo_cnt = int(bconn.execute("SELECT COUNT(*) FROM work_orders WHERE incident_id=?", (d["id"],)).fetchone()[0])
            pred_cnt = int(bconn.execute("SELECT COUNT(*) FROM incident_predictions WHERE incident_id=?", (d["id"],)).fetchone()[0])
            d["work_order_count"] = wo_cnt
            d["prediction_count"] = pred_cnt
            hist_4.append(d)

    bconn.close()
    src_conn.close()

    # 2. Measure clean SQLite Baseline Performance on an isolated TEMP copy (NEVER writes to production DB!)
    with tempfile.TemporaryDirectory(prefix="sqlite_bench_") as td:
        tmp_db = Path(td) / "bench.db"
        shutil.copy2(backup_file, tmp_db)
        c = sqlite3.connect(str(tmp_db))
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        # Read latency (200 complex join queries)
        read_lats = []
        for _ in range(200):
            t0 = time.perf_counter()
            _ = c.execute(
                "SELECT i.id, i.tracking_code, i.status, a.code, b.code FROM incidents i "
                "LEFT JOIN apartments a ON i.apartment_id=a.id LEFT JOIN buildings b ON a.building_id=b.id "
                "ORDER BY i.created_at DESC LIMIT 50"
            ).fetchall()
            read_lats.append((time.perf_counter() - t0) * 1000.0)
        # Write latency (100 transactional audit log inserts)
        write_lats = []
        for idx in range(100):
            t0 = time.perf_counter()
            with c:
                c.execute(
                    "INSERT INTO audit_logs (action, entity_type, entity_id, details, created_at) VALUES (?, ?, ?, ?, ?)",
                    ("bench.write", "benchmark", idx, '{"bench": true}', datetime.now(timezone.utc).isoformat()),
                )
            write_lats.append((time.perf_counter() - t0) * 1000.0)
        c.close()

        # Concurrent write contention test (10 threads × 20 writes each)
        def _worker(wid: int):
            w_lats, errs = [], 0
            wc = sqlite3.connect(str(tmp_db), timeout=5.0)
            wc.execute("PRAGMA journal_mode=WAL")
            for k in range(20):
                t0 = time.perf_counter()
                try:
                    with wc:
                        wc.execute(
                            "INSERT INTO audit_logs (action, entity_type, entity_id, details, created_at) VALUES (?, ?, ?, ?, ?)",
                            ("bench.concurrent", "benchmark", wid * 100 + k, "{}", datetime.now(timezone.utc).isoformat()),
                        )
                    w_lats.append((time.perf_counter() - t0) * 1000.0)
                except sqlite3.OperationalError:
                    errs += 1
            wc.close()
            return w_lats, errs

        all_clats, tot_cerr = [], 0
        t_c0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
            for wl, er in ex.map(_worker, range(10)):
                all_clats.extend(wl)
                tot_cerr += er
        c_elapsed = time.perf_counter() - t_c0

    backup_sha = sha256(backup_file)
    backup_manifest = {
        "backup_id": backup_file.stem,
        "created_utc": ts,
        "source_path": str(DB_PATH.relative_to(WS)).replace("\\", "/"),
        "backup_path": str(backup_file.relative_to(WS)).replace("\\", "/"),
        "backup_sha256": backup_sha,
        "backup_size_bytes": backup_file.stat().st_size,
        "sqlite_version": sqlite_ver,
        "alembic_revision": alembic_rev,
        "integrity_check": backup_integrity,
        "foreign_key_violations": len(fk_violations),
        "table_count": len(tables),
        "total_business_rows": total_business_rows,
        "table_row_counts": {k: v["row_count"] for k, v in table_inventory.items()},
        "retention_policy": "IMMUTABLE_PRE_MIGRATION_ARCHIVE — NEVER include in AI DELETE_MANIFEST.md",
    }
    (BACKUP_DIR / f"{backup_file.stem}.manifest.json").write_text(
        json.dumps(backup_manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    audit = {
        "sqlite_meta": {
            "path": str(DB_PATH.relative_to(WS)).replace("\\", "/"),
            "size_bytes": DB_PATH.stat().st_size,
            "sqlite_version": sqlite_ver,
            "journal_mode": journal_mode,
            "page_size": page_size,
            "page_count": page_count,
            "fk_pragma_default": fk_status,
            "integrity_check": integrity,
            "fk_violations": fk_violations,
            "alembic_revision": alembic_rev,
        },
        "schema_summary": {
            "table_count": len(tables),
            "business_table_count": len([t for t in tables if t != "alembic_version"]),
            "index_count": len(indexes),
            "trigger_count": len(triggers),
            "view_count": len(views),
            "total_business_rows": total_business_rows,
        },
        "table_row_counts": {k: v["row_count"] for k, v in table_inventory.items()},
        "table_inventory": table_inventory,
        "indexes": indexes,
        "historical_incidents_pa2026": hist_4,
        "backup_manifest": backup_manifest,
        "sqlite_baseline_perf": {
            "read_p50_ms": round(float(np.percentile(read_lats, 50)), 3),
            "read_p95_ms": round(float(np.percentile(read_lats, 95)), 3),
            "write_p50_ms": round(float(np.percentile(write_lats, 50)), 3),
            "write_p95_ms": round(float(np.percentile(write_lats, 95)), 3),
            "concurrent_10t_200w_p50_ms": round(float(np.percentile(all_clats, 50)), 3) if all_clats else None,
            "concurrent_10t_200w_p95_ms": round(float(np.percentile(all_clats, 95)), 3) if all_clats else None,
            "concurrent_10t_200w_tps": round(len(all_clats) / max(1e-6, c_elapsed), 1),
            "concurrent_lock_errors": tot_cerr,
        },
    }
    OUT_JSON.write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[SQLITE AUDIT] SQLite {sqlite_ver} | journal={journal_mode} | tables={len(tables)} | business_rows={total_business_rows} | alembic={alembic_rev} | fk_violations={len(fk_violations)} | integrity={backup_integrity}")
    print(f"[BACKUP CREATED] {backup_file.name} | SHA-256={backup_sha} | {backup_file.stat().st_size} bytes")
    print(f"[HISTORICAL 4 INCIDENTS] found {len(hist_4)}:", [(x["tracking_code"], x["status"], x["work_order_count"], x["prediction_count"]) for x in hist_4])
    print(f"[SQLITE BASELINE PERF]", json.dumps(audit["sqlite_baseline_perf"]))
    print("[NON-EMPTY TABLES]:", {k: v["row_count"] for k, v in table_inventory.items() if v["row_count"] > 0})


if __name__ == "__main__":
    main()
