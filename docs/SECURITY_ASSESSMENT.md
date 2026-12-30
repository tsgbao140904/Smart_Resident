# BÁO CÁO ĐÁNH GIÁ BẢO MẬT & QUYỀN RIÊNG TƯ (SECURITY ASSESSMENT)
**Smart Apartment Resident Management System — Đối chiếu OWASP API Top 10:2023, ASVS & MASVS**

- **Ngày đánh giá:** 2026-12-15
- **Môi trường kiểm thử:** Môi trường cục bộ do đồ án kiểm soát (CSDL tạm, FastAPI TestClient & Live Uvicorn localhost).
- **Tuyên bố phạm vi trung thực:** Kết quả dưới đây phản ánh các biện pháp đã triển khai và các ca kiểm thử đã chạy trong phạm vi đồ án tốt nghiệp; **không** cấu thành chứng nhận tuân thủ OWASP, ASVS, MASVS hay bảo mật vận hành thương mại (production-ready).

---

## 1. Đối chiếu OWASP API Security Top 10:2023, ASVS & MASVS

| Mã tham chiếu | Nguy cơ / Yêu cầu | Biện pháp triển khai thực tế trong hệ thống | Bằng chứng kiểm thử tự động | Trạng thái |
| --- | --- | --- | --- | --- |
| **API1:2023 — BOLA** | Truy cập trái phép tài nguyên của người/tòa nhà/bộ phận khác | Kiểm tra chủ sở hữu tại Backend: `assert_incident_access`, `assert_building_scope`, `assert_work_order_access` ([deps.py](../backend/app/core/deps.py)) cho mọi GET/PATCH/Upload/Download | `test_07`, `test_nfr_state_machine_and_rbac_edge_cases`: cư dân A2 nhận `403` trên phản ánh/ảnh của A1; `manager_b` nhận `403` trên Tòa A; `emp_plumb` nhận `403` trên WO của `electrical` | **PASS** |
| **API2:2023 — Broken Auth** | Xác thực yếu, mật khẩu plaintext, phiên không thu hồi | `bcrypt` (cost 12), Access JWT hết hạn 30 phút, Refresh Token rotation lưu SHA-256 hash trong bảng `refresh_tokens`, thu hồi toàn bộ khi logout hoặc đổi mật khẩu ([auth.py](../backend/app/api/auth.py), [security.py](../backend/app/core/security.py)) | `test_02`, `test_nfr_sec_owasp_controls`: anonymous `401`, JWT hết hạn `401`, JWT sai chữ ký `401`, refresh cũ sau rotation/logout `401` | **PASS** |
| **API3:2023 — BOPLA / Mass Assignment** | Ghi đè trường nhạy cảm (`status`, `is_emergency`, `role`, `ai_label`) | Pydantic `ConfigDict(extra="forbid")` trên `IncidentCreate`; tách `ResidentSelfUpdate` khỏi `ResidentUpdateByManager`; chặn trường `ai_label` khi tạo bộ phận mới ([dto.py](../backend/app/schemas/dto.py)) | `test_nfr_sec_owasp_controls`: gửi thêm `status/assigned_department_id/is_emergency` trả `422`; tạo bộ phận mới giữ `ai_label = None` | **PASS** |
| **API4:2023 — Resource Consumption** | Spam đăng nhập/gửi phản ánh, upload tệp dung lượng lớn | Sliding-window Rate Limiter (`RATE_LIMIT_AUTH_PER_MIN`, `RATE_LIMIT_INCIDENT_PER_MIN`), giới hạn tệp 5 MB, kiểm tra magic bytes JPEG/PNG/WEBP ([security.py](../backend/app/core/security.py)) | `test_nfr_sec_owasp_controls`: kích hoạt Rate Limiter trả HTTP `429`; `test_07`: chặn tệp giả mạo định dạng với `400` | **PASS** |
| **API5:2023 — BFLA** | Leo thang chức năng (Nhân viên/Cư dân gọi API Ban quản lý) | `require_roles(...)` trên mọi endpoint quản trị + Route Guard 403 trên Web React | `test_07`, `test_nfr_state_machine_and_rbac_edge_cases` (`403` tại Backend), Playwright `18_web_employee_403_guard.png` (`403` trên Web) | **PASS** |
| **API8:2023 & ASVS — Misconfiguration / Injection** | SQL Injection, Path Traversal, thiếu Security Headers, lộ stack trace | SQLAlchemy ORM tham số hóa, tải ảnh qua ID DB + kiểm tra `.resolve()` trong `UPLOAD_DIR`, tiêu đề `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `X-Request-ID`, CORS theo danh sách nguồn, handler 500 ẩn stack trace ([main.py](../backend/app/main.py)) | `test_nfr_sec_owasp_controls`: SQLi login `401` & search không lỗi, Path Traversal `404/422`, Security Headers hiện diện | **PASS** |
| **MASVS-STORAGE** | Lưu JWT trên thiết bị di động không an toàn | Mobile sử dụng `expo-secure-store` trên iOS/Android native ([storage.ts](../resident-mobile/src/api/storage.ts)); fallback `sessionStorage` chỉ cho trình duyệt xem trước Web; không dùng `AsyncStorage` | Kiểm tra mã nguồn & Jest `mobile.test.tsx` (native Android vật lý chưa chạy do thiếu thiết bị) | **PARTIAL** *(thiếu kiểm thử native)* |
| **TLS / HTTPS vận hành** | Truyền dữ liệu trên mạng LAN/Internet | Bổ sung `Strict-Transport-Security` (HSTS `max-age=31536000; includeSubDomains`) tự động khi có `HTTPS` / `X-Forwarded-Proto: https` ([main.py](../backend/app/main.py)); môi trường demo LAN hiện dùng HTTP cục bộ | `test_16_auth_full_lifecycle_and_hsts_header` xác minh HSTS PASS; vẫn cần reverse proxy TLS/HTTPS khi triển khai ngoài localhost | **PARTIAL** *(demo LAN HTTP)* |

---

## 2. Kết quả Quét Tĩnh (SAST) & Kiểm toán Phụ thuộc (SCA)

### 2.1. Phân tích tĩnh Python Backend — Bandit (`backend/app/`, `4.256` LOC)
Bằng chứng: [bandit_report.json](../backend/data/bandit_report.json)
- **Trước khắc phục:** `0 HIGH`, `1 MEDIUM` (`B614`: `torch.load(..., weights_only=False)` tại `engine.py:169`), `9 LOW` (4 `B101` assert, 3 `subprocess` cho JVM VnCoreNLP, 2 `B105` cảnh báo giả trên chuỗi `"bearer"`).
- **Sau khắc phục:** Đã chuyển `torch.load(..., weights_only=True)` (xác minh nạp thành công checkpoint `best_model.pt`) và thay toàn bộ `assert` bằng `RuntimeError`.
- **Kết quả cuối cùng:** **`0 CRITICAL` · `0 HIGH` · `0 MEDIUM` · `5 LOW`** (3 LOW là lệnh `subprocess.Popen(["java", ...])` với danh sách tham số cố định không nhận input người dùng; 2 LOW là dương tính giả trên `token_type="bearer"` của OAuth2).

### 2.2. Kiểm toán phụ thuộc Python — `pip-audit` (`0` lỗ hổng!)
Bằng chứng: [pip_audit_report.json](../backend/data/pip_audit_report.json) (`requirements.txt` & cây phụ thuộc):
- **Trước khắc phục:** `1` gói phụ thuộc bắc cầu `dnspython==2.8.0` (do `pydantic[email]` → `email-validator` kéo theo) mang 2 CVE (`CVE-2026-114605`, `CVE-2026-128089`).
- **Sau khắc phục:** Thay `EmailStr` bằng bộ kiểm tra định dạng email chuẩn RFC không cần DNS trong [dto.py](../backend/app/schemas/dto.py), đổi `requirements.txt` sang `pydantic==2.14.4` và gỡ bỏ hoàn toàn `email-validator` & `dnspython`.
- **Kết quả cuối cùng:** **`No known vulnerabilities found` (`0 CRITICAL · 0 HIGH · 0 MEDIUM · 0 LOW`)**!

### 2.3. Kiểm toán phụ thuộc Frontend — `npm audit`
Bằng chứng: [npm_audit_web_prod.json](../backend/data/npm_audit_web_prod.json), [npm_audit_web.json](../backend/data/npm_audit_web.json), [npm_audit_mobile.json](../backend/data/npm_audit_mobile.json)
- **Management Web (`management-web/`):**
  - Đã nâng cấp `react-router-dom` lên **`7.18.7`** (`tsc`, Vitest `3/3`, `vite build`, Playwright Chrome & Edge đều PASS) → **phụ thuộc production (`npm audit --omit=dev`) đạt `0 vulnerabilities`!**
  - Còn `6` cảnh báo (`2 critical`, `1 high`, `3 moderate`) **hoàn toàn thuộc `devDependencies`** (`vitest@2.1.9`, `tinypool`, `vite-node`, chỉ chạy lúc kiểm thử cục bộ, **không** có trong bundle tĩnh `dist/`).
- **Resident Mobile (`resident-mobile/`):** `1 critical`, `7 high`, `52 moderate` nằm trong công cụ dòng lệnh phát triển `@expo/cli`, `tar`, `cacache`, `@xmldom/xmldom` (gắn liền Expo SDK 52; nâng cấp lên `expo@58` là SemVer Major phá vỡ tương thích React Native `0.76`) và `query-string@7.1.3` (bắt buộc giữ bản CommonJS để `expo-router@4` chạy được trên Metro Web).
- **Kết luận trung thực cho `NFR-SEC-04`:** Toàn bộ runtime Backend (`Bandit 0H/0M`, `pip-audit 0 vuln`) và production bundle Web (`npm audit --omit=dev = 0 vuln`) đều sạch lỗ hổng; tuy nhiên do vẫn còn cảnh báo ở `devDependencies` (`vitest@2`) và toolchain Expo SDK 52 CLI cần nâng SemVer Major, hạng mục `NFR-SEC-04` được giữ trung thực ở trạng thái **`PARTIAL`** (KHÔNG đánh dấu `PASS` hình thức).

---

## 3. Quyền riêng tư, Tối thiểu hóa Dữ liệu & Tuân thủ

1. **Thu thập tối thiểu (Data Minimization):** Chỉ lưu các thuộc tính cần thiết cho quản lý cư trú và xử lý sự cố (họ tên, email, SĐT, mã căn hộ, liên hệ khẩn cấp); không thu thập CCCD, tài khoản ngân hàng, sinh trắc học hay dữ liệu nhạy cảm không liên quan.
2. **Kiểm soát tệp đính kèm & nhật ký:** Ảnh hiện trường không mở thư mục tĩnh công khai; mọi yêu cầu tải ảnh đều đi qua `GET /api/incidents/{id}/attachments/{att_id}` với kiểm tra JWT + BOLA. Nhật ký kiểm toán (`audit_logs`) chỉ cho phép thêm mới, không lưu mật khẩu/JWT và giới hạn chỉ Ban quản lý/Admin được tra cứu.
3. **Ẩn danh dữ liệu kiểm thử:** Toàn bộ dữ liệu seed demo sử dụng tên nhân vật giả lập (`resident_a1`, `Nguyễn Văn Quản Lý`); tập độc lập nguồn ngoài `independent-external-v1` đã loại bỏ toàn bộ trường PII từ UIT-VSFC và NYC 311.
4. **Lưu ý pháp lý:** Thiết kế hướng theo nguyên tắc tối thiểu hóa và bảo vệ dữ liệu cá nhân (tham khảo Nghị định 13/2023/NĐ-CP của Việt Nam về bảo vệ dữ liệu cá nhân); đồ án không đưa ra tuyên bố tuân thủ pháp lý chính thức khi chưa có đánh giá pháp chế độc lập.
