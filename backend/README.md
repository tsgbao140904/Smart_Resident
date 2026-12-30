# Smart Residence — Backend API (FastAPI Modular Monolith)

## Cấu trúc thư mục
```text
backend/
├── app/
│   ├── main.py              # Khởi tạo FastAPI, OpenAPI metadata, CORS, Security Headers, Lifespan
│   ├── api/
│   │   ├── router.py        # Đăng ký tập trung toàn bộ route nghiệp vụ dưới tiền tố /api
│   │   └── routes/          # auth, property, organization, incidents, work_orders, operations
│   ├── core/                # config (pydantic-settings), security (JWT/bcrypt/rate-limit), deps (RBAC/BOLA/audit)
│   ├── db/                  # SQLAlchemy 2.0 session (SQLite WAL / PostgreSQL) & seed demo
│   ├── models/              # 27 thực thể quan hệ (entities.py)
│   ├── schemas/             # Pydantic v2 DTOs (dto.py, extra="forbid", RFC email validator)
│   ├── services/            # Máy trạng thái 10 trạng thái & bất biến đa công việc (state_machine.py)
│   └── ai/                  # Tích hợp suy luận đóng băng (engine.py + VnCoreNLP SegmentStream.java)
├── alembic/                 # Migration cơ sở dữ liệu
├── tests/                   # Pytest tích hợp, Inference Parity, NFR, OWASP, OpenAPI contract
├── requirements.txt
├── pyproject.toml
└── .env.example
```

## Chuẩn đường dẫn REST API (`/api/...` — không `/v1`)
- Base URL: `http://127.0.0.1:8000/api`
- Swagger UI: `http://127.0.0.1:8000/docs` · OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`
- Các nhóm tài nguyên chính: `/api/auth`, `/api/users`, `/api/residents`, `/api/buildings`, `/api/apartments`, `/api/households`, `/api/departments`, `/api/employees`, `/api/incidents`, `/api/work-orders`, `/api/notifications`, `/api/services`, `/api/analytics`, `/api/audit-logs`, `/api/diagnostics/ai` *(admin)*, `/api/health`.

## Khởi chạy & Kiểm thử
```powershell
# Chạy migration và khởi động máy chủ phát triển
& "..\..\04_mo_hinh_hoc_sau\.venv_cuda\Scripts\python.exe" -m alembic upgrade head
& "..\..\04_mo_hinh_hoc_sau\.venv_cuda\Scripts\uvicorn.exe" app.main:app --host 0.0.0.0 --port 8000

# Chạy toàn bộ kiểm thử + độ phủ nhánh
& "..\..\04_mo_hinh_hoc_sau\.venv_cuda\Scripts\pytest.exe" tests/ --cov=app --cov-branch -v
```
