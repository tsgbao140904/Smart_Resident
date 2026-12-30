# ĐẶC TẢ YÊU CẦU PHI CHỨC NĂNG & KHUNG TIÊU CHUẨN CHẤT LƯỢNG PHẦN MỀM
**Hệ thống Quản lý Cư dân Chung cư Thông minh — Tích hợp Mô hình Học sâu PhoBERT Multi-task**

- **Ngày chốt đặc tả & kiểm định:** 2026-12-15
- **Phạm vi áp dụng:** Backend FastAPI (`05_he_thong_phan_mem/backend/`), Cơ sở dữ liệu chính thức SQLite 3 WAL (hỗ trợ migration PostgreSQL 16), AI Inference Engine PhoBERT (`phobert_mt_4200_seed42`, `calibrator.json`, `routing_policy_locked.json` đã đóng băng), Ứng dụng Web React (`management-web/`) cho Ban quản lý & Nhân viên bộ phận, và Ứng dụng Di động React Native + Expo (`resident-mobile/`) cho Cư dân.
- **Nguyên tắc phân tách:** Các ngưỡng định lượng trong tài liệu này là **mục tiêu nghiệm thu đề xuất của đồ án** (thesis proposed acceptance targets), **không phải** ngưỡng bắt buộc do ISO/OWASP/WCAG quy định, và **không phải** số liệu đã đo (số liệu đo thực tế nằm tại [NFR_TEST_REPORT.md](NFR_TEST_REPORT.md)). Không tự ý hạ ngưỡng sau khi đo để đánh dấu `PASS`; không tuyên bố đạt chứng nhận ISO, OWASP, WCAG hay chất lượng vận hành thương mại.

---

## 1. Khung Tiêu chuẩn Tham chiếu Chính thức & Đối chiếu Phiên bản

| Chuẩn / Tài liệu | Phiên bản & Tình trạng công bố | Nguồn chính thức | Mức truy cập xác minh | Vai trò áp dụng trong đồ án |
| --- | --- | --- | --- | --- |
| **ISO/IEC 25010:2023** | SQuaRE — Product Quality Model (bản thay thế ISO/IEC 25010:2011; mở rộng từ 8 lên **9 đặc tính chất lượng**) | https://www.iso.org/standard/78176.html | Xác minh tóm tắt công khai & danh mục 9 đặc tính chính thức (không có toàn văn trả phí) | Khung phân loại 9 đặc tính: Functional Suitability, Performance Efficiency, Compatibility, **Interaction Capability** (thay Usability), Reliability, Security, Maintainability, **Flexibility** (thay Portability), và **Safety** (mới bổ sung năm 2023). |
| **ISO/IEC 25023:2016** | Measurement of system and software product quality (SQuaRE) | https://www.iso.org/standard/35747.html | Xác minh tóm tắt công khai & nhóm phép đo chuẩn | Cung cấp công thức đo độ trễ, thông lượng, tỷ lệ lỗi, phục hồi, độ phủ kiểm thử. Đối chiếu sang ISO/IEC 25010:2023: nhóm phép đo *Usability* ánh xạ sang *Interaction Capability*; *Portability* ánh xạ sang *Flexibility*; nhóm *Safety* bổ sung phép đo an toàn AI (Selective Risk, MILR, Emergency FNR, Fail-safe rate). |
| **ISO/IEC/IEEE 29148:2018** | Systems and software engineering — Life cycle processes — Requirements engineering | https://www.iso.org/standard/72089.html | Xác minh tóm tắt công khai | Chuẩn hóa cách phân biệt **Yêu cầu chức năng (FR)**, **Yêu cầu phi chức năng (NFR)**, **Ràng buộc thiết kế (Constraint)** và **Tiêu chí nghiệm thu kiểm chứng được (Verifiable Acceptance Criteria)**. |
| **OWASP API Security Top 10:2023** | 2023 Edition (API1–API10) | https://owasp.org/API-Security/ | Toàn văn công khai | Đối chiếu kiểm soát bảo mật REST API: API1 BOLA, API2 Broken Authentication, API3 Mass Assignment/BOPLA, API4 Rate Limit/Upload Size, API5 BFLA, API8 Misconfiguration. |
| **OWASP ASVS** | Application Security Verification Standard (v4.0.3) | https://owasp.org/projects/asvs/ | Toàn văn công khai | Kiểm soát băm mật khẩu `bcrypt`, quản lý phiên JWT Refresh Rotation, chặn SQLi/Path Traversal, tiêu đề HTTP bảo mật, không lộ stack trace/secret. |
| **OWASP MASVS** | Mobile Application Security Verification Standard (v2.x) | https://mas.owasp.org/ | Toàn văn công khai | Lưu trữ token di động bằng `expo-secure-store` (MASVS-STORAGE), không dùng `AsyncStorage` cho JWT, không nhúng mô hình/secret trong ứng dụng di động. |
| **WCAG 2.2** | W3C Recommendation (05/10/2023), mức tham chiếu AA | https://www.w3.org/TR/WCAG22/ | Toàn văn công khai | Tham chiếu độ tương phản chữ thường $\ge 4{,}5:1$ (chữ lớn $\ge 3{,}0:1$), nhãn trường nhập, `:focus-visible`, cấu trúc heading, không truyền đạt trạng thái chỉ bằng màu sắc. |

---

## 2. Phân biệt Yêu cầu Chức năng, Yêu cầu Phi chức năng và Ràng buộc Thiết kế (ISO/IEC/IEEE 29148:2018)

1. **Yêu cầu Chức năng (Functional Requirements — FR):** Các luồng nghiệp vụ cư dân (gửi phản ánh tự nhiên, theo dõi, bổ sung, đánh giá, dịch vụ), Ban quản lý (Dashboard, AI Review Center, tách nhiều Work Orders, quản lý cư dân/căn hộ/tòa nhà/bộ phận/thông báo/thống kê/Audit Log), và Nhân viên bộ phận (tiếp nhận, xử lý, đính kèm ảnh trước/sau, yêu cầu điều chuyển, hoàn thành) — đặc tả chi tiết trong [SYSTEM_DESIGN_AND_SRS.md](SYSTEM_DESIGN_AND_SRS.md).
2. **Ràng buộc Thiết kế bất biến (Frozen Design Constraints):**
   - Bảo toàn nguyên vẹn bộ dữ liệu `dataset-6000-v1` (SHA-256 `f9616ff735ea843623f2600794f8b3fef82839bfe1fc0a5f85c1c934e39f7261`), checkpoint `phobert_mt_4200_seed42`, `calibrator.json` và chính sách định tuyến khóa `tau_route = 0.98`, `tau_emergency = 0.50`.
   - Không dùng quy tắc từ khóa, đếm dấu câu, đếm liên từ hay ánh xạ cứng loại sự cố → bộ phận thay thế PhoBERT.
   - Không nhúng PhoBERT vào Mobile App hoặc trình duyệt Web.
3. **Yêu cầu Phi chức năng & Chất lượng Tổng thể (QA-FUN & NFR theo 9 đặc tính ISO/IEC 25010:2023 + Observability):**

---

## 3. Danh mục Chi tiết Yêu cầu Chất lượng (P0 & P1)

### 3.1. Functional Suitability — Tính phù hợp chức năng (`QA-FUN`, đặc tính tổng thể)
- **QA-FUN-01 (P0):** 100% yêu cầu chức năng bắt buộc trong đề cương và Goal đã chốt có ánh xạ tới mã nguồn, test case và bằng chứng trong Ma trận Truy xuất Yêu cầu (RTM); công khai số test chưa chạy/fail/blocked.
- **QA-FUN-02 (P0):** Toàn bộ luồng nghiệp vụ trọng yếu (Kịch bản A–H) thực thi đúng vai trò, đúng dữ liệu và đúng State Machine 10 trạng thái; không còn màn hình tĩnh hay mock data trong luồng vận hành thật.
- **QA-FUN-03 (P0):** Biên nhận phản ánh, Work Orders (gồm luồng 1 phản ánh → nhiều Work Orders), thông báo, lịch sử trạng thái, thống kê và xuất CSV/Excel khớp 100% với CSDL; đối chiếu Inference Parity tách biệt với chất lượng tổng quát hóa AI.

### 3.2. Performance Efficiency — Hiệu năng & sử dụng tài nguyên (`NFR-PERF`)
- **NFR-PERF-01 (P0):** API truy vấn nghiệp vụ phân trang (`GET /incidents`, `GET /apartments`) đạt P95 $\le 1.000\text{ ms}$ tại 10 người dùng ảo (warm, môi trường thử nghiệm RTX 3050 Ti / RAM 16 GB).
- **NFR-PERF-02 (P0):** API gửi phản ánh `POST /api/incidents` cấp biên nhận sau khi lưu DB bền vững; P95 `time_to_receipt` $\le 1.000\text{ ms}$ tại 10 VUs; báo cáo tách biệt toàn bộ thời gian phản hồi đồng bộ kèm AI (`server_http_ms` / `client_e2e_http_ms`).
- **NFR-PERF-03 (P0):** P95 thời gian từ tiếp nhận tới quyết định định tuyến hoàn tất (`time_to_routing`) $\le 3.000\text{ ms}$ ở mức 1 VU trên GPU FP16 warm với input hợp lệ ($\le 128$ BPE tokens).
- **NFR-PERF-04 (P0):** Thử tải đồng thời 1 / 5 / 10 / 20 VUs (tối thiểu 300 request warm/cấu hình, tỷ lệ 70% read / 30% write cho mức đa người dùng). Tại 10 VUs: tỷ lệ lỗi ngoài dự kiến $\le 1\%$, không mất phản ánh đã cấp biên nhận, không sinh công việc trùng. Mức 20 VUs xác định điểm bão hòa và hành vi suy giảm.
- **NFR-PERF-05 (P0):** Báo cáo P50/P95/P99, Mean, Std, Min, Max, Throughput, Error Rate, RAM và VRAM; không OOM hay crash trong mọi lần thử bắt buộc. *(Ghi chú: phép thử ổn định kéo dài 30 phút liên tục ghi rõ trạng thái thực tế trong [NFR_TEST_REPORT.md](NFR_TEST_REPORT.md)).*
- **NFR-PERF-06 (P1):** Đo riêng CPU FP32 fallback, Cold Start, Upload ảnh (nhỏ & lớn) và thời gian mở màn hình Web chính trên trình duyệt thật (mục tiêu P95 $\le 3.000\text{ ms}$ trên mạng cục bộ); không dùng Expo Web thay số liệu native Android/iOS.

### 3.3. Reliability — Độ tin cậy, chịu lỗi & phục hồi (`NFR-REL`)
- **NFR-REL-01 (P0):** 0 bản ghi phản ánh bị mất sau khi đã cấp biên nhận trong các kịch bản lỗi AI, retry và khởi động lại dịch vụ; biên nhận chỉ trả về sau khi transaction DB commit thành công.
- **NFR-REL-02 (P0):** `Idempotency-Key` cùng cư dân + cùng payload → replay trả đúng bản ghi gốc, 0 Work Order trùng; cùng key + payload khác → trả `409 Conflict`; khác cư dân → cách ly hoàn toàn; xử lý an toàn tranh chấp đồng thời (`IntegrityError`).
- **NFR-REL-03 (P0):** Khi dịch vụ AI gián đoạn (`simulated_unavailable` hoặc lỗi runtime): không sinh dự đoán giả, không mặc định `is_emergency = False` (gán `NULL`), chuyển hàng đợi Ban quản lý (`pending_manager_review`, `routing_mode = ai_unavailable`).
- **NFR-REL-04 (P0):** Kiểm thử Foreign Key, Unique Constraint, Transaction Rollback, Alembic migration `upgrade/downgrade`, Backup trực tuyến SQLite và Restore kiểm chứng toàn vẹn (`PRAGMA integrity_check = ok`, `0` lỗi FK, khớp số dòng); đo RTO thực tế (mục tiêu demo $\le 10$ phút) và công bố RPO theo cơ chế snapshot.
- **NFR-REL-05 (P1):** Endpoint `/api/health` báo trạng thái DB, AI Engine, thiết bị, và SHA-256 tập dữ liệu; không tuyên bố uptime dài hạn chưa đo.

### 3.4. Security — Bảo mật, phân quyền & quyền riêng tư (`NFR-SEC`)
- **NFR-SEC-01 (P0):** 100% ca kiểm thử truy cập trái quyền (anonymous `401`, JWT hết hạn/sai chữ ký `401`, cư dân khác căn hộ `403`, nhân viên khác bộ phận `403`, BQL ngoài tòa nhà `403`, nhân viên gọi API quản trị `403`) bị chặn đúng hợp đồng API, không lộ payload/ảnh.
- **NFR-SEC-02 (P0):** Mật khẩu băm `bcrypt` (cost 12), Access JWT (30 phút) + Refresh Token Rotation (lưu SHA-256 hash trong DB, thu hồi khi logout/đổi mật khẩu), Mobile dùng `expo-secure-store`, tiêu đề HTTP bảo mật (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`), CORS giới hạn nguồn, không lộ secret/token trong log hay mã nguồn.
- **NFR-SEC-03 (P0):** Chặn SQL Injection, Mass Assignment (`extra="forbid"`), Path Traversal, Upload giả mạo định dạng (kiểm tra magic bytes JPEG/PNG/WEBP + giới hạn 5 MB), Rate Limiting (`429`) và không trả stack trace khi lỗi 500.
- **NFR-SEC-04 (P0):** Quét tĩnh và quét phụ thuộc bằng `Bandit`, `pip-audit`, `npm audit`; xử lý lỗi mã nguồn và phân loại minh bạch mọi phát hiện dependency (tách runtime vs dev/CLI).
- **NFR-SEC-05 (P0):** Thu thập tối thiểu dữ liệu cá nhân, ảnh chỉ tải qua endpoint có JWT & kiểm tra BOLA, ẩn danh tập độc lập và dữ liệu seed demo.

### 3.5. Compatibility — Tương thích & liên thông (`NFR-COMP`)
- **NFR-COMP-01 (P0):** Web và Mobile dùng chung REST API `/api/*`, schema và vòng đời trạng thái; kiểm chứng đồng bộ dữ liệu thực tế không hardcode.
- **NFR-COMP-02 (P0):** Kiểm thử Web thực tế trên Google Chrome và Microsoft Edge tại các kích thước màn hình `1280px`, `768px`, `360px` (0 tràn ngang, 0 lỗi tải tài nguyên/JS, tải CSV thành công).
- **NFR-COMP-03 (P0):** Kiểm thử React Native + Expo trên thiết bị/emulator Android thật; PostgreSQL, Docker và iOS chỉ đánh `PASS` khi chạy thực tế trên đúng môi trường tương ứng (nếu thiếu thiết bị/SDK → `BLOCKED` hoặc `NOT_APPLICABLE` minh bạch).
- **NFR-COMP-04 (P0):** Hỗ trợ đầy đủ tiếng Việt UTF-8 chuẩn NFC, xuất CSV UTF-8 BOM / Excel `.xlsx`, và **Inference Parity** 100% giữa pipeline nghiên cứu và Backend triển khai.

### 3.6. Interaction Capability — Khả năng tương tác & trải nghiệm (`NFR-UX`)
- **NFR-UX-01 (P0):** Giao diện tiếng Việt thống nhất, có Loading/Empty/Error state, Form Validation, phân quyền điều hướng, nút chức năng hoạt động thật, không mất nội dung đang nhập khi lỗi gửi.
- **NFR-UX-02 (P0):** Cư dân gửi phản ánh tự nhiên không bị ép chọn trước loại sự cố hay bộ phận; BQL sử dụng AI Review Center trực quan; Nhân viên thao tác vòng đời công việc rõ ràng.
- **NFR-UX-03 (P0):** Tham chiếu WCAG 2.2 mức AA trên Web (tương phản $\ge 4{,}5:1$ / $3{,}0:1$, nhãn đầu vào, `:focus-visible`, `lang="vi"`, cấu trúc `h1`, badge kèm văn bản không chỉ dựa màu sắc).
- **NFR-UX-04 (P1):** Kiểm thử khả năng sử dụng (Usability Test) với 5–8 người dùng thật nếu có tình nguyện viên; nếu chưa thực hiện ghi `BLOCKED` (tuyệt đối không tự bịa điểm SUS).

### 3.7. Maintainability — Khả năng bảo trì (`NFR-MAINT`)
- **NFR-MAINT-01 (P0):** Kiến trúc Modular Monolith tách rõ lớp API, dịch vụ nghiệp vụ (`state_machine`), truy cập dữ liệu (`models`/`db`), bảo mật (`core`), và AI (`ai/engine.py`).
- **NFR-MAINT-02 (P0):** `tsc --noEmit`, `vite build`, `pytest`, `vitest`, `jest` và `bandit` chạy sạch; có `requirements.txt`, `package-lock.json`, `.env.example`, Alembic migration và hướng dẫn tái lập.
- **NFR-MAINT-03 (P0):** Đo line & branch coverage bằng `pytest-cov` và `jest --coverage`; mục tiêu đề xuất $\ge 80\%$ line coverage cho các module lõi Backend (`state_machine`, `security`, `engine`, `session`, `main`, `models`, `schemas`) và công khai trung thực coverage từng module kèm nhánh chưa phủ.
- **NFR-MAINT-04 (P1):** Quy trình kiểm thử hồi quy tái lập bằng câu lệnh tự động và hướng dẫn cài đặt đầy đủ.

### 3.8. Flexibility — Khả năng thích ứng, mở rộng & triển khai (`NFR-FLEX`)
- **NFR-FLEX-01 (P0):** Toàn bộ URL API, `DATABASE_URL`, đường dẫn lưu tệp, cổng, thiết bị `AI_DEVICE` (`auto|cuda|cpu`) cấu hình qua biến môi trường (`.env.example`), không sửa mã nguồn khi triển khai.
- **NFR-FLEX-02 (P0):** Tái lập khởi động sạch trên môi trường mục tiêu chính thức (Windows + Python CUDA venv + SQLite WAL + VnCoreNLP + Vite + Expo).
- **NFR-FLEX-03 (P1):** Kiểm thử phân trang/lọc và thống kê trên CSDL tải tách biệt gồm **1.000 hồ sơ cư dân và 5.000 phản ánh demo**.
- **NFR-FLEX-04 (P0):** Cho phép thêm/sửa tòa nhà, căn hộ, cư dân, bộ phận nghiệp vụ mới (`ai_label = NULL`) mà **không** mở rộng 6 nhãn đầu ra AI đã đóng băng.

### 3.9. Safety — An toàn vận hành & kiểm soát rủi ro AI (`NFR-SAFE`)
- **NFR-SAFE-01 (P0):** Kiểm thử bằng fixture kiểm soát xác minh 100% ca `multiple`, `insufficient`, `none`, `low_confidence`, `token_overflow` chuyển Ban quản lý (`manual_bql`), không rò rỉ sang tự động giao việc.
- **NFR-SAFE-02 (P0):** Phản ánh khẩn cấp ($P_{\text{cal}}(\text{emergency}) \ge 0{,}50$ hoặc nhãn `emergency`) được ưu tiên tiếp nhận ngay cả khi chuyển thủ công; khi AI lỗi hoặc `token_overflow = True` (không phát hiện khẩn cấp trong phần đầu), `is_emergency` mang giá trị `NULL` (chưa xác định), tuyệt đối không mặc định `False`.
- **NFR-SAFE-03 (P0):** Bảng `incident_predictions` và `routing_decisions` bất biến (append-only); lưu đầy đủ xác suất hiệu chuẩn, phiên bản mô hình/chính sách, quyết định điều chỉnh của BQL, người thực hiện, thời điểm và lý do.
- **NFR-SAFE-04 (P0):** Xác minh SHA-256 `dataset-6000-v1` và các tạo phẩm mô hình đóng băng; Inference Parity đạt trên fixture độc lập; không tối ưu mô hình hay ngưỡng trên tập Test hoặc tập độc lập.
- **NFR-SAFE-05 (P0):** Công bố đồng thời Coverage, Selective Risk, MILR, Emergency FNR, số ca OOS lọt qua, mẫu số và cận trên bất định Clopper–Pearson theo cụm kịch bản; giải thích rõ hạn chế khi tập ngoài chỉ có `2/122` ca tự động định tuyến (cận trên Clopper–Pearson 95% lên tới `77,64%`), không tuyên bố chính xác 100% hay rủi ro 0% ngoài thực tế.

### 3.10. Observability & Data Integrity — Khả năng truy vết xuyên suốt (`NFR-OBS`, hỗ trợ xuyên đặc tính)
- **NFR-OBS-01 (P0):** Mỗi yêu cầu HTTP mang mã tương quan `X-Request-ID`, liên kết vào `audit_logs.details.request_id`, phản ánh, dự đoán và công việc; không ghi mật khẩu/JWT vào log.
- **NFR-OBS-02 (P0):** Số liệu Dashboard khớp chính xác 100% với bản ghi CSDL thời gian thực, tách biệt hoàn toàn với số liệu nghiên cứu tại `/analytics/research-summary`.
- **NFR-OBS-03 (P1):** Endpoint `/api/health`, đo độ trễ theo giai đoạn (`timing_ms`), trạng thái lỗi AI và hướng dẫn xử lý sự cố trong [DEPLOYMENT_AND_USER_GUIDE.md](DEPLOYMENT_AND_USER_GUIDE.md).
