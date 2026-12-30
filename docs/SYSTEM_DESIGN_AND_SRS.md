# ĐẶC TẢ YÊU CẦU, KIẾN TRÚC HỆ THỐNG, CƠ SỞ DỮ LIỆU, API & BẢO MẬT
**Hệ thống Quản lý Cư dân Chung cư Thông minh (AI-powered Apartment Resident Management System)**

- **Đề tài:** Xây dựng hệ thống phân loại và định tuyến phản ánh của cư dân chung cư sử dụng mô hình học sâu
- **Kiến trúc triển khai:** Modular Monolith (`05_he_thong_phan_mem/`: `backend/`, `management-web/`, `resident-mobile/`)
- **Sản phẩm nghiên cứu đóng băng (bất biến):** Bộ dữ liệu `dataset-6000-v1` (SHA-256 `f9616ff735ea843623f2600794f8b3fef82839bfe1fc0a5f85c1c934e39f7261`), checkpoint `phobert_mt_4200_seed42/best_model.pt`, `calibrator.json` (4 scalar temperatures) và `routing_policy_locked.json` (`tau_route = 0.98`, `tau_emergency = 0.50`).

---

## 1. Software Requirements Specification (SRS)

### 1.1. Ba tác nhân nghiệp vụ chính (tuân thủ đề cương đã duyệt)
1. **Cư dân (`resident`) — Resident Mobile App (React Native + Expo):** Đăng nhập an toàn (SecureStore), quản lý phiên/đổi mật khẩu/khôi phục, xem hồ sơ cá nhân & hộ gia đình, gửi yêu cầu cập nhật hồ sơ, gửi phản ánh tiếng Việt tự nhiên kèm ảnh (không ép chọn loại sự cố/bộ phận thủ công), nhận mã theo dõi, theo dõi timeline/bộ phận phụ trách, bổ sung thông tin, trao đổi, yêu cầu kiểm tra lại, đánh giá sao, nhận thông báo trong ứng dụng & dịch vụ cư dân ngoài miền AI.
2. **Ban quản lý tòa nhà (`manager`) — Management Web App (React + Vite):** Quản trị tòa nhà/tầng/căn hộ/hộ gia đình/cư dân/bộ phận/nhân viên trong phạm vi tòa nhà được giao (`managed_building_ids`), vận hành **AI Review Center** (xem xác suất hiệu chuẩn, xác nhận/điều chỉnh nhãn, tách 1 phản ánh thành `1..N` Work Orders không ghi đè dự đoán AI gốc), quản lý công việc, phát hành thông báo, xử lý dịch vụ cư dân, xem thống kê thời gian thực + xuất CSV/Excel và tra cứu Audit Log bất biến.
3. **Nhân viên bộ phận (`employee`) — Management Web App (Role-scoped):** Xem bảng việc cá nhân & danh sách công việc thuộc bộ phận được giao, tiếp nhận, bắt đầu xử lý, tải ảnh trước/sau xử lý, trao đổi, gửi yêu cầu điều chuyển (cần BQL duyệt) và báo cáo hoàn thành; **bị chặn** truy cập hồ sơ cư dân, căn hộ, bộ phận khác và Audit Log.

### 1.2. Yêu cầu phi chức năng (NFR)
- **Độ trễ vận hành:** Thời gian ghi nhận (`Time-to-Receipt`) < 50 ms; toàn trình HTTP `POST /api/incidents` trên RTX 3050 Ti GPU FP16 đạt `p50 = 35.21 ms`, `p95 = 46.58 ms`, tỷ lệ lỗi `0%`.
- **An toàn dữ liệu & Sẵn sàng:** Mất dịch vụ AI không làm mất phản ánh, không sinh dự đoán giả và không giả định phản ánh không khẩn cấp (`is_emergency = NULL`).
- **Tương đương suy luận (Inference Parity):** Khớp 100% văn bản tách từ VnCoreNLP 1.2, 100% token IDs, sai số logit FP32 $\le 4.8\times 10^{-7}$, sai số FP16 $\le 0.0054$, khớp 100% quyết định định tuyến.
- **Bảo mật:** Đối chiếu OWASP API Security Top 10 (2023) và OWASP MASVS.

---

## 2. Kiến trúc hệ thống & Tích hợp AI PhoBERT

![Kiến trúc tổng thể Modular Monolith và Tích hợp AI](charts/01_system_and_ai_architecture.png)

### 2.1. Tách lớp rõ ràng (Modular Monolith)
- **Lớp giao diện:** `resident-mobile/` (React Native 0.76 + Expo SDK 52 + Expo Router v4 + TanStack Query) và `management-web/` (React 18 + TypeScript + Vite 6 + React Router 6 + TanStack Query + Recharts). Tuyệt đối không nhúng PhoBERT trong Mobile hoặc trình duyệt.
- **Lớp API & Bảo mật:** `backend/app/api/` (6 router phủ đủ 15 nhóm tài nguyên `/api/*`), xác thực JWT Access (30 phút) + Refresh Rotation (7 ngày, lưu SHA-256 hash), Rate Limiting cửa sổ trượt, CORS chặt, Security Headers và kiểm tra quyền mức đối tượng (`assert_incident_access`, `assert_work_order_access`, `assert_building_scope`).
- **Lớp nghiệp vụ & Vòng đời:** `backend/app/services/state_machine.py` kiểm soát 10 trạng thái phản ánh và bất biến đa Work Order (phản ánh chỉ chuyển `resolved` khi toàn bộ Work Order hoạt động đã `completed`).
- **Lớp AI suy luận đóng băng:** `backend/app/ai/engine.py` + `SegmentStream.class` (JVM thường trực gọi `VnCoreNLP-1.2.jar` mất `p50 = 1.57 ms`), nạp `best_model.pt` + `tokenizer/` + `calibrator.json` + `routing_policy_locked.json` **một lần duy nhất** lúc khởi động với `model.eval()` và `torch.inference_mode()`. Đầu vào vượt 128 BPE tokens được gắn cờ `token_overflow=True` và chuyển `manual_bql` an toàn (không âm thầm cắt cụt sự cố thứ hai).

---

## 3. Vòng đời Phản ánh & Luồng Tuần tự Nghiệp vụ

![Sơ đồ State Machine 10 trạng thái](charts/02_incident_state_machine.png)

![Biểu đồ tuần tự luồng Tự động và Human-in-the-loop](charts/03_sequence_auto_and_hitl.png)

---

## 4. Thiết kế Cơ sở dữ liệu (27 bảng SQLAlchemy 2.0 + Alembic)

Toàn bộ lược đồ quan hệ khai báo tại [entities.py](../backend/app/models/entities.py) và quản lý phiên bản bằng Alembic ([0001_initial_schema.py](../backend/alembic/versions/0001_initial_schema.py)), tương thích cả **SQLite WAL** (mặc định phát triển Windows) và **PostgreSQL 16** (đổi `DATABASE_URL` trong `.env`):

| Nhóm thực thể | Danh sách bảng | Ràng buộc toàn vẹn chính |
| --- | --- | --- |
| Xác thực & RBAC | `roles`, `permissions`, `role_permissions`, `users`, `refresh_tokens` | `UNIQUE(username)`, `UNIQUE(email)`, `UNIQUE(token_hash)`, `bcrypt` cost=12 |
| Bất động sản & Cư dân | `buildings`, `floors`, `apartments`, `residents`, `household_members`, `occupancy_records`, `profile_update_requests` | `UNIQUE(building_id, floor_number)`, `UNIQUE(building_id, code)`, `FK` cascade |
| Tổ chức & Nhân sự | `departments`, `employees` | `departments.ai_label` ánh xạ cố định 6 nhãn AI; bộ phận nghiệp vụ mới có `ai_label = NULL` |
| Đăng ký mô hình AI | `model_versions`, `routing_policy_versions` | Lưu SHA-256 `dataset-6000-v1`, tham số `calibrator.json`, `tau_route=0.98`, `tau_emergency=0.50` |
| Phản ánh & Công việc | `incidents`, `incident_attachments`, `incident_predictions`, `routing_decisions`, `work_orders`, `work_assignments`, `status_histories`, `incident_comments`, `reopen_requests`, `resident_feedback` | `UNIQUE(resident_id, idempotency_key)`, bảng `incident_predictions` & `routing_decisions` **bất biến (append-only)** |
| Thông báo, Dịch vụ & Kiểm toán | `notifications`, `notification_recipients`, `service_requests`, `audit_logs` | `service_requests` tách khỏi AI; `audit_logs` chỉ thêm mới (không có endpoint sửa/xóa) |

---

## 5. Đặc tả REST API (`/api/*` — OpenAPI 3.1 tại `/docs`)

| Nhóm API | Đường dẫn chính | Quyền truy cập |
| --- | --- | --- |
| Auth & Users | `POST /auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/change-password`, `/auth/recover`, `/auth/push-token`, `GET /auth/me`, `GET /users` | Public (login/recover) / Authenticated / Manager |
| Buildings & Apartments | `GET/POST /buildings`, `PATCH /buildings/{id}`, `POST /buildings/floors`, `GET/POST /apartments`, `GET/PATCH /apartments/{id}` | Scoped by role & `managed_building_ids` |
| Households & Residents | `GET/POST /households`, `GET/PATCH /residents/me`, `POST /residents/me/update-requests`, `GET/POST /residents`, `GET/PATCH /residents/{id}` | Resident (own) / Manager (building scope) |
| Departments & Employees | `GET/POST /departments`, `PATCH /departments/{id}`, `GET/POST /employees`, `PATCH /employees/{id}` | Auth (read depts) / Manager (CRUD) |
| Incidents & AI Review | `POST /incidents` (`Idempotency-Key`), `GET /incidents` (`review_queue`), `GET /incidents/{id}`, `POST /incidents/{id}/review`, `/supplement`, `/comments`, `/reopen`, `/feedback`, `PATCH /incidents/{id}/status`, `POST/GET /incidents/{id}/attachments` | Strict BOLA per role/building/department |
| Work Orders | `GET/POST /work-orders`, `GET /work-orders/my-stats`, `GET/PATCH /work-orders/{id}` | Manager / Department Employee |
| Notifications, Services, Analytics, Audit, Health | `GET/POST /notifications`, `POST /notifications/{id}/read`, `GET /notifications/sent`, `GET/POST /services`, `PATCH /services/{id}`, `GET /analytics/dashboard`, `/analytics/research-summary`, `/analytics/export?fmt=csv|xlsx`, `GET /audit-logs`, `GET /health` | Role-enforced |

---

## 6. Thiết kế Bảo mật (Đối chiếu OWASP API Top 10 & Mobile MASVS)

| Nguy cơ OWASP | Biện pháp triển khai thực tế | Bằng chứng kiểm thử |
| --- | --- | --- |
| **API1 — Broken Object Level Authorization (BOLA)** | Kiểm tra chủ sở hữu tại Backend (`assert_incident_access`, `assert_building_scope`, `assert_work_order_access`) trên mọi GET/PATCH/Upload/Download | `test_07`: cư dân A2 nhận `403` khi đọc phản ánh/ảnh của A1; `manager_b` nhận `403` trên Tòa A |
| **API2 — Broken Authentication** | `bcrypt` (cost 12), Access JWT hết hạn 30 phút, Refresh Token rotation lưu SHA-256 hash trong DB, thu hồi khi logout/đổi mật khẩu | `test_02`: mật khẩu không lưu plaintext, token cũ sau rotation/logout trả `401` |
| **API3 — Mass Assignment** | Pydantic `extra="forbid"` trên `IncidentCreate`; tách riêng `ResidentSelfUpdate` khỏi `ResidentUpdateByManager`; chặn trường `ai_label` khi tạo bộ phận | `dto.py` & `test_07` |
| **API4 — Unrestricted Resource Consumption** | Sliding-window Rate Limiter (`RATE_LIMIT_AUTH_PER_MIN`, `RATE_LIMIT_INCIDENT_PER_MIN`), giới hạn tệp ảnh 5 MB & kiểm tra magic bytes JPEG/PNG/WEBP | `test_07`: chặn tệp giả mạo định dạng với `400` |
| **API5 — Broken Function Level Authorization (BFLA)** | `require_roles(...)` trên mọi endpoint quản trị + Route Guard 403 trên Management Web | `test_07` (Backend `403`) & `app.test.tsx` (Web 403 Guard) |
| **MASVS-STORAGE & NETWORK** | Mobile lưu token bằng `expo-secure-store` (tuyệt đối không dùng `AsyncStorage`); tệp đính kèm không public URL, luôn tải qua endpoint có JWT | `resident-mobile/src/api/storage.ts` & `test_07` |
| **Bảo vệ dữ liệu cá nhân** | Thu thập tối thiểu trường cần thiết (họ tên, SĐT, email, mã căn hộ, liên hệ khẩn cấp); không ghi mật khẩu/token vào log; lưu vết truy cập trong `audit_logs` (theo nguyên tắc tối thiểu hóa dữ liệu của Nghị định 13/2023/NĐ-CP — cần tư vấn pháp chế khi triển khai thương mại). | `entities.py`, `auth.py` |

---

## 7. Ma trận Đối chiếu Tài liệu Kỹ thuật & Ma trận Truy xuất Yêu cầu (RTM)

### 7.1. Tài liệu kỹ thuật chính thức đối chiếu (tách biệt với bài báo khoa học `R01–R37`)
- **Backend & DB:** FastAPI `0.162.5`, Pydantic `2.14.4`, SQLAlchemy `2.0.59`, Alembic `1.20.1`, OpenAPI 3.1, PyJWT `2.15.1`, bcrypt `5.1.0`, Pytest `9.2.0`, HTTPX `0.29.0`.
- **AI Runtime:** PyTorch `2.6.0+cu124`, Hugging Face Transformers `4.44.2`, VinAI PhoBERT-base, VnCoreNLP `1.2`.
- **Web & Mobile:** React `18.3.1`, TypeScript `5.6.3`, Vite `6.4.6`, React Router `6.28`, TanStack Query `5.62`, Recharts `2.15`, Vitest `2.1.9`, React Native `0.76.6`, Expo SDK `52`, Expo Router `4.0`, Expo SecureStore `14.0`, Expo ImagePicker `16.0`, Expo Notifications `0.29`, Jest + React Native Testing Library, Maestro YAML.

### 7.2. Requirement Traceability Matrix (RTM)
| Nhóm yêu cầu (Đề cương & Goal) | Module thực thi | Bằng chứng kiểm thử |
| --- | --- | --- |
| 4 loại sự cố / 4 mức ưu tiên / 4 multiplicity / 6 bộ phận đóng băng | `backend/app/ai/engine.py`, `backend/app/db/seed.py` | `test_01_health_and_frozen_artifacts`, `test_inference_parity` |
| Phân loại tự động + Calibration + Selective Routing (`tau=0.98`, `tau_em=0.50`) | `backend/app/api/incidents.py`, `engine.py` | `test_03` (Scen A), `test_04` (Scen B), `test_05` (Scen C & D), `test_06` (Scen E) |
| Mobile App cư dân React Native + Expo (8.1–8.9) | `resident-mobile/app/*`, `src/*` | `tsc --noEmit` (0 lỗi), Jest/RNTL `3/3 PASS`, `maestro/resident_e2e_flow.yaml` |
| Web Ban quản lý & Nhân viên (9.1–9.11, 10) | `management-web/src/pages/*` | `tsc --noEmit` (0 lỗi), Vitest `3/3 PASS`, `vite build` PASS |
| Phân quyền 3 vai trò + Bảo mật OWASP | `backend/app/core/deps.py`, `security.py` | `test_02`, `test_07` (Scen F, H, upload, state machine) |
| Đo hiệu năng HTTP & AI tách bạch | `backend/benchmark_performance.py` | `backend/data/performance_benchmark.json` |
| Tập kiểm thử độc lập nguồn ngoài xác minh | `02_du_lieu_nghien_cuu/independent_test_kit/build_and_eval_external_v1.py` | `02_du_lieu_nghien_cuu/ket_qua/independent-external-v1/` |
