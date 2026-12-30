# Kiến trúc CSDL PostgreSQL 17.12, Schema, Ràng buộc & Chỉ mục (Mục 42–43)

- **Hệ quản trị chính thức:** `PostgreSQL 17.12 on x86_64-windows, compiled by msvc-19.44.35230, 64-bit`
- **Cluster cục bộ tách biệt:** `05_he_thong_phan_mem/backend/data/pgdata_smart_residence` (lắng nghe cục bộ `127.0.0.1:5432`, xác thực `SCRAM-SHA-256`, độ bền đầy đủ `fsync=on, synchronous_commit=on, full_page_writes=on`).
- **Tách biệt 3 CSDL & 3 Role tối thiểu quyền (Principle of Least Privilege):**
  1. `sr_migrator`: Quyền DDL/Alembic migration trên `smart_residence`, `smart_residence_staging`, `smart_residence_test`.
  2. `sr_app` (`is_superuser = off`): Chỉ có quyền DML (`SELECT, INSERT, UPDATE, DELETE` + `USAGE, SELECT` trên sequences) — **bị PostgreSQL từ chối DDL (`CREATE/DROP/ALTER`)**.
  3. `sr_backup` (`pg_read_all_data`): Chỉ có quyền đọc phục vụ `pg_dump`.
- **Driver & Connection Pool:** SQLAlchemy 2.0 + `psycopg[binary] 3.2.6` (Psycopg 3), `QueuePool` (`pool_size=10, max_overflow=20, pool_pre_ping=True, pool_recycle=1800, pool_timeout=30`), `statement_timeout=15000 ms`, `lock_timeout=5000 ms`.
- **Cấm tuyệt đối SQLite ở runtime/fallback:** `app/db/session.py` kiểm tra nghiêm ngặt `DATABASE_URL` phải bắt đầu bằng `postgresql` — bất kỳ URL `sqlite://` nào đều ném `RuntimeError` ngay khi khởi tạo!
- **Alembic Migrations:**
  - `0001_initial_schema`: Toàn bộ 30 bảng nghiệp vụ với `TIMESTAMPTZ`, `BOOLEAN`, `JSON`, `BIGINT`/`INTEGER` sequences.
  - `0002_pg_constraints_indexes`: Bổ sung 4 `CHECK` constraints nghiệp vụ (`ck_incidents_status`, `ck_work_orders_status`, `ck_resident_feedback_rating` 1..5, `ck_apartments_area_positive`) và 9 chỉ mục tổ hợp vận hành (tiêu biểu `ix_incidents_bldg_status_created` trên `(building_id, status, created_at DESC)`).
- **Docker Compose:** `05_he_thong_phan_mem/docker-compose.yml` dùng `postgres:17.2-alpine` + container `migrate` chạy `alembic upgrade head` + `healthcheck` (`pg_isready`).
