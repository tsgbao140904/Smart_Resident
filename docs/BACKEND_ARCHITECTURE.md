# Kiến trúc Backend — Smart Residence (FastAPI Modular Monolith)

## 1. Tổng quan kiến trúc

Backend của hệ thống **Smart Residence** được xây dựng theo mô hình **Modular Monolith** trên nền **FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic**, tách bạch rõ ràng giữa lớp giao diện API (`api/`), lớp lõi bảo mật & cấu hình (`core/`), lớp ánh xạ dữ liệu (`models/`), lớp hợp đồng dữ liệu (`schemas/`) và lớp xử lý nghiệp vụ + suy luận AI (`services/`).

Kiến trúc này phù hợp với quy mô đồ án tốt nghiệp và triển khai chung cư thực tế: bảo đảm tính nhất quán giao dịch (ACID trên SQLite WAL / sẵn sàng PostgreSQL), độ trễ thấp trong cùng tiến trình khi tích hợp mô hình PhoBERT Multi-task và VnCoreNLP 1.2, đồng thời dễ kiểm thử hồi quy và bảo trì.

## 2. Cấu trúc thư mục `backend/`

```text
backend/
├── app/
│   ├── main.py                      # FastAPI entry point, lifespan, middleware, OpenAPI 3.1 metadata
│   ├── api/
│   │   ├── deps.py                  # Dependency injection: DB session, JWT current_user, RBAC guards
│   │   ├── router.py                # Aggregator gom toàn bộ route dưới prefix /api (không /v1)
│   │   └── routes/
│   │       ├── auth.py              # /api/auth/* (login, refresh, logout, me, password, recover, push-token)
│   │       ├── property.py          # /api/buildings/*, /api/apartments/*, /api/residents/*
│   │       ├── organization.py      # /api/departments/*, /api/employees/*
│   │       ├── incidents.py         # /api/incidents/*, /api/ai/*, /api/attachments/*
│   │       ├── work_orders.py       # /api/work-orders/*
│   │       └── operations.py        # /api/services/*, /api/notifications/*, /api/analytics/*, /api/audit-logs, /api/health
│   ├── core/
│   │   ├── config.py                # Settings từ biến môi trường (API_PREFIX="/api", JWT, CORS, AI paths)
│   │   ├── database.py              # SQLAlchemy Engine, SQLite WAL PRAGMA, SessionLocal
│   │   └── security.py              # Argon2/PBKDF2 hashing, JWT access/refresh, token rotation, rate limiting
│   ├── models/
│   │   └── entities.py              # 16 bảng quan hệ (User, Building, Apartment, Resident, Incident, WorkOrder, ...)
│   ├── schemas/
│   │   └── dto.py                   # Pydantic v2 DTO, RFC EmailField (không phụ thuộc dnspython)
│   └── services/
│       ├── ai_engine.py             # Đọc frozen PhoBERT Multi-task + VnCoreNLP + calibrator + routing_policy_locked
│       ├── incident_service.py      # State machine phản ánh, idempotency, auto-route vs manual review, audit
│       └── seed.py                  # Dữ liệu khởi tạo vận hành độc lập (tách biệt hoàn toàn dataset-6000-v1)
├── alembic/                         # Quản lý migration lược đồ CSDL
├── tests/                           # 20 bài kiểm thử tự động (API, RBAC, Parity, Concurrency, OpenAPI zero-/v1)
├── benchmark_concurrency_nfr.py     # Đo hiệu năng đồng thời GPU FP16 / CPU FP32
├── soak_test_30min.py               # Kiểm thử ổn định liên tục 30 phút
├── pyproject.toml                   # Cấu hình Pytest, Coverage, Ruff
└── requirements.txt                 # Phụ thuộc Python đã kiểm chứng SCA (0 lỗ hổng pip-audit)
```

## 3. Phân tách tầng trách nhiệm (Layered Architecture)

| Tầng | Vị trí | Trách nhiệm chính |
| :--- | :--- | :--- |
| **Presentation / HTTP API** | `app/api/router.py`, `app/api/routes/*.py`, `app/api/deps.py` | Định tuyến `/api/...`, xác thực Bearer JWT, kiểm tra phân quyền RBAC + Resource-level, xác thực Pydantic DTO, chuẩn hóa mã trạng thái HTTP. |
| **Application & Domain Services** | `app/services/incident_service.py`, `app/services/seed.py` | Vòng đời sự cố (State Machine), khóa Idempotency-Key chống gửi trùng, tách nhiều Work Orders khi Ban quản lý duyệt thủ công, ghi Audit Log và sinh Notification. |
| **AI Inference Engine** | `app/services/ai_engine.py` | Nạp một lần (singleton lifecycle) bộ tài nguyên nghiên cứu đã đóng băng: `VnCoreNLP-1.2.jar` -> BPE Tokenizer -> `phobert_mt_4200_seed42/best_model.pt` -> Post-hoc Temperature Scaling (`calibrator.json`) -> Selective Routing (`routing_policy_locked.json`, `tau_route=0.98`, `tau_emergency=0.50`). Có cơ chế chịu lỗi (AI fallback sang `pending_manager_review` khi AI không khả dụng). |
| **Persistence / ORM** | `app/models/entities.py`, `app/core/database.py`, `alembic/` | 16 thực thể quan hệ với Foreign Keys, Unique Constraints, Indexes, SQLite WAL + `busy_timeout=30000ms` (sẵn sàng chuyển đổi PostgreSQL qua `DATABASE_URL`). |
| **Cross-cutting Security & Middleware** | `app/main.py`, `app/core/security.py` | Security Headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Strict-Transport-Security` khi HTTPS/proxy HTTPS), CORS allowlist, Rate Limiting chống brute-force. |

## 4. Tách biệt môi trường nghiên cứu và vận hành

- Toàn bộ trọng số, tokenizer, calibrator và routing policy được nạp **chỉ đọc (read-only)** từ thư mục nghiên cứu đã khóa (`04_mo_hinh_hoc_sau/ket_qua/...`), tuyệt đối không sửa đổi hay huấn luyện lại từ dữ liệu vận hành.
- Các tham số nội bộ (`tau_route`, `tau_emergency`, `checkpoint`, `manifest_sha256`) chỉ được lưu trong cấu hình kỹ thuật và endpoint chẩn đoán có phân quyền `manager/admin` (`/api/ai/diagnostics`); không công khai cho cư dân hay nhân viên thông thường.
- Dữ liệu Seed (`app/services/seed.py`) độc lập hoàn toàn với 6.000 mẫu của `dataset-6000-v1`.

## 5. Kiểm chứng chất lượng Backend

- **Unit, Integration, RBAC, Inference Parity & OpenAPI Contract:** `20/20 PASSED` (`pytest tests/ --cov=app --cov-branch -v`), tổng độ phủ **`89%`** (mọi module đạt `>= 81%`, `app/api/router.py` `100%`).
- **SAST (Bandit `-ll`):** `0 High`, `0 Medium`.
- **SCA (`pip-audit`):** `0` lỗ hổng bảo mật đã biết.
