# Kế hoạch Sao lưu, Diễn tập Phục hồi và Chuyển đổi PostgreSQL 17.12 (Smart Residence)

## 1. Kiểm kê Cụm Cơ sở dữ liệu Vận hành Hiện hành

- **Hệ quản trị:** PostgreSQL 17.12 (`x86_64-windows`, cổng `127.0.0.1:5432`)
- **Thư mục PGDATA hiện hành (giữ nguyên cho tới khi người dùng phê duyệt cutover):** `05_he_thong_phan_mem/backend/data/pgdata_smart_residence`
- **Cơ sở dữ liệu:** `smart_residence` (vận hành), `smart_residence_staging` (diễn tập phục hồi), `smart_residence_test` (kiểm thử tự động)
- **Tách quyền tối thiểu (Least Privilege Roles):** `sr_app` (ứng dụng CRUD), `sr_migrator` (chạy Alembic DDL), `sr_backup` (chỉ đọc phục vụ `pg_dump`), `sr_superadmin` (quản trị cụm)
- **Lược đồ đã xác minh:** `31` bảng (`30` bảng thực thể nghiệp vụ + `alembic_version`), `58` ràng buộc khóa ngoại (`FK`), `30` chuỗi tự tăng (`sequences`), phiên bản Alembic `0002_pg_constraints_indexes`.
- **Số bản ghi vận hành chốt trước sao lưu:** `119` phản ánh (`incidents`), `119` dự đoán AI (`incident_predictions`), `121` quyết định định tuyến (`routing_decisions`), `56` công việc (`work_orders`), `58` phân công (`work_assignments`), `571` lịch sử trạng thái (`status_histories`), `245` nhật ký kiểm toán (`audit_logs`), `13` tài khoản (`users`).

## 2. Kết quả Sao lưu và Diễn tập Phục hồi trên Staging (`PASS`)

- **Tệp sao lưu nhị phân (`pg_dump -Fc`):** `smart-residence/runtime_data/backups/smart_residence_verified_backup.dump` *(nằm trong `.gitignore`, tuyệt đối không commit lên Git)*
- **Kích thước:** `227.833` byte | **Thời gian sao lưu:** `0,313 s`
- **SHA-256:** `92b8812a7badb6df5d34441868f2c43bd29c56032664fd1c24522cb19cb14478`
- **Diễn tập phục hồi vào `smart_residence_staging`:** `0,408 s`
- **Đối chiếu sau phục hồi:**
  - Số bảng: `31 / 31` khớp
  - Ràng buộc khóa ngoại: `58 / 58` khớp
  - Sequences: `30 / 30` khớp
  - Phiên bản Alembic: `0002_pg_constraints_indexes` khớp
  - Số dòng trên toàn bộ `31` bảng: **`0` sai lệch** (`incidents = 119`, `work_orders = 56`, `users = 13`, `audit_logs = 245`)
  - Kết nối ứng dụng bằng quyền tối thiểu `sr_app` vào `smart_residence_staging`: **PASS** (`119` phản ánh).

## 3. Kế hoạch Chuyển đổi (Cutover) PGDATA sang `smart-residence/runtime_data/pgdata` *(Chờ Người dùng Phê duyệt)*

Không di chuyển thư mục PGDATA đang chạy tự động khi chưa có xác nhận trực tiếp từ người dùng. Khi người dùng đồng ý cutover:

1. Dừng Backend FastAPI để đóng mọi phiên ghi (`scripts/stop-all.ps1`).
2. Chạy thêm 01 bản sao lưu `pg_dump -Fc` chốt cuối ngay trước cutover và kiểm tra SHA-256.
3. Dừng cụm PostgreSQL hiện hành an toàn bằng `pg_ctl -D "...\pgdata_smart_residence" stop -m fast`.
4. Khởi tạo hoặc sao chép cụm PGDATA mới vào `smart-residence/runtime_data/pgdata` (hoặc khôi phục từ `smart_residence_verified_backup.dump` vào instance mới).
5. Khởi động PostgreSQL từ `smart-residence/runtime_data/pgdata`, xác nhận `pg_isready`, kiểm tra `31` bảng và `119` phản ánh, chạy `pytest`.

## 4. Kế hoạch Hoàn tác (Rollback)

Nếu có bất kỳ sai lệch nào sau cutover:
1. Dừng cụm mới tại `smart-residence/runtime_data/pgdata`.
2. Khởi động lại nguyên trạng cụm gốc tại `05_he_thong_phan_mem/backend/data/pgdata_smart_residence` (không xóa thư mục gốc cho tới khi vận hành ổn định sau bảo vệ).
3. Kiểm tra lại `pg_isready` và `GET /api/health`.
