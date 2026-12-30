# Smart Residence

## Giới thiệu

Smart Residence là hệ thống quản lý cư dân chung cư, hỗ trợ cư dân gửi phản ánh về sự cố và theo dõi quá trình xử lý. Hệ thống sử dụng mô hình PhoBERT để phân loại phản ánh, xác định bộ phận phụ trách và hỗ trợ tự động phân công công việc. Ban quản lý có thể xem xét các phản ánh chưa đủ điều kiện tự động phân công, phân tách nhiều sự cố, theo dõi tiến độ, hạn xử lý (SLA) và quản lý công việc của từng bộ phận.

## Chức năng chính

- **Cổng cư dân (Ứng dụng di động React Native + Expo):**
  - Đăng nhập, xem hồ sơ căn hộ, thông báo từ Ban quản lý và gửi yêu cầu dịch vụ hành chính.
  - Gửi phản ánh sự cố bằng tiếng Việt tự nhiên kèm hình ảnh minh họa (không bắt buộc cư dân chọn sẵn danh mục).
  - Theo dõi trạng thái, bộ phận phụ trách, thời hạn xử lý dự kiến, trao đổi trực tiếp, bổ sung thông tin và đánh giá kết quả sau khi hoàn thành.
- **Cổng Ban quản lý (Website React + TypeScript):**
  - **Tổng quan:** Theo dõi tổng hợp cư dân, căn hộ, phản ánh mới, công việc đang xử lý và tỷ lệ đúng hạn.
  - **Xem xét phản ánh:** Tiếp nhận các phản ánh nhiều sự cố độc lập, thiếu thông tin hoặc chưa đủ độ tin cậy để Ban quản lý xác nhận, phân tách thành nhiều công việc và phân công cho các bộ phận liên quan.
  - **Quản lý phản ánh & Quản lý công việc:** Theo dõi xuyên suốt từ lúc cư dân gửi đến khi đóng hồ sơ, kèm **đồng hồ đếm ngược thời hạn xử lý (SLA)** và bộ lọc theo tình trạng hạn xử lý.
  - **Quản lý căn hộ, Quản lý cư dân & Bộ phận xử lý:** Quản lý tài khoản cá nhân tách biệt cho từng nhân viên theo bộ phận, phân quyền theo vai trò và phạm vi tòa nhà.
  - **Thống kê & Nhật ký hoạt động:** Theo dõi chỉ số vận hành và nhật ký thao tác theo từng tài khoản.
- **Cổng nhân viên bộ phận (Website React + TypeScript):**
  - Mỗi nhân viên đăng nhập bằng tài khoản cá nhân thuộc bộ phận mình; hệ thống tự động cách ly dữ liệu giữa các bộ phận.
  - Tiếp nhận công việc, theo dõi thời hạn xử lý, cập nhật tiến độ, gửi đề nghị điều chuyển bộ phận khi cần và báo cáo hoàn thành kèm hình ảnh minh chứng.
- **Phân loại và định tuyến phản ánh bằng học sâu (PhoBERT):**
  - Dự đoán đồng thời 4 đầu ra: loại sự cố, mức độ ưu tiên, số lượng sự cố độc lập và bộ phận phụ trách.
  - Tự động phân công các phản ánh đơn sự cố đạt đầy đủ điều kiện kiểm soát rủi ro; chuyển các trường hợp nhiều sự cố độc lập, thiếu thông tin, ngoài phạm vi hoặc rủi ro cao sang Ban quản lý xem xét.
  - Cảnh báo ưu tiên khẩn cấp độc lập với quyết định định tuyến tự động.

## Công nghệ sử dụng

| Thành phần | Công nghệ |
|---|---|
| Backend API | Python 3.10+, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2 |
| Cơ sở dữ liệu | PostgreSQL 17+ (`psycopg` 3) |
| Website Quản lý & Nhân viên | React 18, TypeScript, Vite 6, TanStack Query |
| Ứng dụng Cư dân | React Native, Expo Router, TypeScript |
| Mô hình Học sâu | PyTorch, Hugging Face Transformers (`vinai/phobert-base`), VnCoreNLP 1.2 (tách từ tiếng Việt), Scikit-learn |
| Mô hình Đối chứng | SVM + TF-IDF (độc lập hoàn toàn với PhoBERT) |

## Kiến trúc hệ thống

```text
[Resident Mobile (Expo)]     [Management & Employee Web (React/Vite)]
            \                               /
             \   REST API (/api/*, JWT)    /
              v                           v
        +-----------------------------------------+
        |       Backend API (FastAPI)             |
        |  Auth/RBAC · Incidents · Work Orders    |
        |  SLA Engine · Audit Logs · AI Service   |
        +-------------------+---------------------+
                            |
           +----------------+----------------+
           v                                 v
  [PostgreSQL 17+]            [PhoBERT Inference Pipeline]
  (31 bảng: 30 bảng nghiệp vụ  VnCoreNLP 1.2 -> PhoBERT
   + alembic_version)          Multi-task -> Calibration
                               -> Selective Routing
```

## Yêu cầu môi trường

- **Hệ điều hành đã kiểm chứng:** Windows 10/11 (x64). *(Linux/macOS sử dụng cùng lệnh Python/Node.js và đường dẫn tương đối, nhưng quy trình kiểm thử cài đặt mới chính thức được xác minh trên Windows.)*
- **Python:** 3.10 trở lên (khuyến nghị tạo môi trường ảo riêng; hỗ trợ GPU NVIDIA CUDA hoặc chạy CPU).
- **Node.js:** 20 LTS trở lên (đi kèm `npm`).
- **PostgreSQL:** Phiên bản 17 trở lên (cần `psql` hoặc quyền tạo database/role).
- **Java (JDK/JRE):** Java 11+ trong `PATH` (dùng cho bộ tách từ tiếng Việt `VnCoreNLP-1.2.jar`).

## Cài đặt

### 1. Clone repository

```powershell
git clone <REPOSITORY_URL>
cd smart-residence
```

### 2. Cấu hình môi trường

Sao chép các tệp cấu hình mẫu và cập nhật thông tin kết nối phù hợp với máy của bạn:

```powershell
Copy-Item .env.example backend\.env
Copy-Item management-web\.env.example management-web\.env
Copy-Item resident-mobile\.env.example resident-mobile\.env
```

Mở `backend\.env` và điền:
- `DATABASE_URL` và `MIGRATION_DATABASE_URL` (chuỗi kết nối PostgreSQL).
- `JWT_SECRET_KEY` (chuỗi ngẫu nhiên tối thiểu 32 ký tự).
- `AI_MODEL_DIR`, `AI_CALIBRATOR_PATH`, `AI_POLICY_PATH`, `VNCORENLP_JAR_PATH`.

### 3. Thiết lập PostgreSQL

Tạo cơ sở dữ liệu và tài khoản ứng dụng (khuyến nghị giữ thư mục dữ liệu `PGDATA` bên ngoài repository mã nguồn):

```sql
-- Chạy bằng tài khoản quản trị PostgreSQL (psql -U postgres)
CREATE ROLE sr_migrator LOGIN PASSWORD 'CHANGE_ME_STRONG_PASSWORD';
CREATE ROLE sr_app LOGIN PASSWORD 'CHANGE_ME_STRONG_PASSWORD';
CREATE DATABASE smart_residence OWNER sr_migrator;
```

Chạy migration Alembic và khởi tạo dữ liệu mẫu:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
```

**Hoặc nạp nhanh toàn bộ lược đồ (31 bảng) và dữ liệu khởi tạo mẫu trực tiếp từ tệp SQL:**

```powershell
psql -U sr_migrator -d smart_residence -v ON_ERROR_STOP=1 -f database/smart_residence.sql
```

*(Tệp `database/smart_residence.sql` tương thích với `psql`, pgAdmin 4, DBeaver và DataGrip. Khi khởi động FastAPI lần đầu, hệ thống cũng tự kiểm tra idempotent để không chèn trùng dữ liệu mẫu.)*

### 4. Chuẩn bị mô hình AI, SVM đối chứng và VnCoreNLP

Các tệp trọng số nhị phân lớn và dữ liệu huấn luyện có nguồn học thuật (`VLSP 2018 ABSA Hotel`, `UIT-ViOCD`) **không được commit trực tiếp lên kho Git công khai** (được loại trừ trong `.gitignore`). Trên máy mới, giải nén gói phát hành artifact (`smart-residence-ml-artifacts-v1.zip`) vào thư mục `ml/artifacts/` theo cấu trúc sau (chi tiết xem [ml/README.md](ml/README.md)):

```text
ml/artifacts/
├── phobert_final/
│   ├── best_model.pt
│   ├── config.json, vocab.txt, bpe.codes
│   ├── calibrator_phobert_final.json
│   ├── ood_detector_phobert_final.json
│   ├── risk_estimator_phobert_final.json
│   ├── risk_estimator_stageB.joblib
│   └── routing_policy_phobert_final.json
├── svm_final/
│   ├── svm_final_bundle.joblib
│   ├── calibrator_svm_final.json
│   ├── routing_policy_svm_final.json
│   └── svm_tfidf_ood_centroids.npy
└── vncorenlp/
    ├── VnCoreNLP-1.2.jar
    └── models/wordsegmenter/
```

Tải `VnCoreNLP-1.2.jar` cùng thư mục `models/wordsegmenter` từ kho lưu trữ chính thức [vncorenlp/VnCoreNLP](https://github.com/vncorenlp/VnCoreNLP) nếu chưa có trong gói artifact. Lưu ý: Backend tự động xử lý trường hợp thư mục cài đặt chứa dấu tiếng Việt hoặc khoảng trắng khi chạy `VnCoreNLP-1.2.jar`. Sau đó kiểm tra tính toàn vẹn SHA-256 và kiểm thử suy luận thực tế:

```powershell
python ml\verify_artifacts.py
python ml\verify_artifacts.py --full-parity
```

### 5. Cài đặt Management Web

```powershell
cd management-web
npm ci
```

### 6. Cài đặt Resident Mobile

```powershell
cd resident-mobile
npm ci
```

> **Lưu ý khi chạy trên điện thoại vật lý:** Không sử dụng `127.0.0.1` trong `resident-mobile\.env`. Hãy thay `EXPO_PUBLIC_API_BASE_URL` bằng địa chỉ IP mạng LAN của máy đang chạy Backend (ví dụ `http://192.168.1.15:8000/api`) và đảm bảo tường lửa cho phép cổng `8000`.

## Khởi chạy hệ thống

### Cách 1: Khởi chạy từng thành phần (khuyến nghị khi phát triển)

1. **Backend FastAPI (cổng 8000):**
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
2. **Management Web (cổng 5173):**
   ```powershell
   cd management-web
   npm run dev
   ```
3. **Resident Mobile (Expo):**
   ```powershell
   cd resident-mobile
   npx expo start
   ```

### Cách 2: Sử dụng script hỗ trợ trên Windows

```powershell
.\scripts\start-all.ps1            # Khởi chạy Backend + Management Web
.\scripts\start-all.ps1 -WithMobile # Khởi chạy thêm Resident Mobile
.\scripts\stop-all.ps1             # Dừng các tiến trình dev (không dừng PostgreSQL)
```

### Kiểm tra hệ thống hoạt động

- Kiểm tra sức khỏe Backend: mở `http://127.0.0.1:8000/api/health` — kết quả trả về `"database": "connected"` và `"ai_engine": {"ready": true}`.
- Mở Website Quản lý & Nhân viên: `http://localhost:5173`.
- Quét mã QR từ Expo trên điện thoại (cùng mạng Wi-Fi LAN) hoặc nhấn `w` để mở bản Web của ứng dụng cư dân.

## Tài khoản thử nghiệm (dữ liệu seed mặc định)

| Vai trò | Tên đăng nhập | Mật khẩu | Ghi chú |
|---|---|---|---|
| Ban quản lý (Tòa A & B) | `manager_a` | `Manager@123` | Nguyễn Văn Minh |
| Ban quản lý (Tòa B) | `manager_b` | `Manager@123` | Lê Thị Bình |
| Quản trị kỹ thuật | `admin` | `Admin@123` | Phạm Minh Quân |
| Nhân viên Kỹ thuật Điện | `emp_elec` | `Employee@123` | Trần Văn Nam (`DEPT_ELEC`) |
| Nhân viên Cấp thoát nước | `emp_plumb` | `Employee@123` | Phạm Quang Huy (`DEPT_PLUMB`) |
| Nhân viên Thang máy | `emp_elev` | `Employee@123` | Hoàng Thanh Tùng (`DEPT_ELEV`) |
| Nhân viên Vệ sinh | `emp_janit` | `Employee@123` | Vũ Thị Mai (`DEPT_JANIT`) |
| Nhân viên Vận hành | `emp_ops` | `Employee@123` | Bùi Quốc Khánh (`DEPT_OPS`) |
| Nhân viên An ninh & PCCC | `emp_safety` | `Employee@123` | Đỗ Văn Hùng (`DEPT_SAFE`) |
| Cư dân (Căn A-0501) | `resident_a1` | `Resident@123` | Nguyễn Minh Anh |
| Cư dân (Căn A-0802) | `resident_a2` | `Resident@123` | Lê Thị Thu Hà |
| Cư dân (Căn B-0301) | `resident_b1` | `Resident@123` | Võ Hoàng Nam |

> Đổi toàn bộ mật khẩu mặc định trước khi triển khai ở môi trường thực tế. Mỗi nhân viên có tài khoản cá nhân riêng; Ban quản lý có thể quản lý danh sách bộ phận và nhân viên trong mục **Bộ phận xử lý**.

## Kiểm thử

```powershell
# 1. Backend (Unit SLA + Integration + RBAC + AI Parity)
cd backend
.\.venv\Scripts\python.exe -m pytest -q

# 2. Management Web (Vitest + TypeScript + Production Build)
cd management-web
npm test -- --run
npm run build

# 3. Resident Mobile (TypeScript + Jest)
cd resident-mobile
npx tsc --noEmit
npm test -- --watchAll=false
```

## Cấu trúc dự án

```text
smart-residence/
├── backend/            # FastAPI API, SQLAlchemy models, Alembic migrations, AI engine, SLA service, pytest
├── management-web/     # Website React + TypeScript cho Ban quản lý và Nhân viên bộ phận
├── resident-mobile/    # Ứng dụng di động React Native + Expo cho Cư dân
├── ml/                 # Mã nguồn huấn luyện/đánh giá PhoBERT & SVM, lõi suy luận, manifest SHA-256 và verify_artifacts.py
├── docs/               # Đặc tả hệ thống, kiến trúc, kế hoạch sao lưu/phục hồi PostgreSQL, hướng dẫn sử dụng, SLA
├── scripts/            # Script khởi chạy, dừng dịch vụ và kiểm thử E2E
├── deployment/         # Cấu hình Docker Compose tham khảo
└── .github/workflows/  # Cấu hình CI kiểm tra build và unit tests
```

## Tài liệu

- [Mô-đun AI và tái lập thực nghiệm](ml/README.md)
- [Đặc tả hệ thống (SRS)](docs/SYSTEM_DESIGN_AND_SRS.md)
- [Kiến trúc Backend](docs/BACKEND_ARCHITECTURE.md) và [Kiến trúc Frontend](docs/FRONTEND_ARCHITECTURE.md)
- [Cơ sở dữ liệu PostgreSQL](docs/POSTGRESQL_ARCHITECTURE_AND_SCHEMA.md) và [Kế hoạch sao lưu & diễn tập phục hồi](docs/POSTGRESQL_BACKUP_AND_CUTOVER_PLAN.md)
- [Hướng dẫn sử dụng](docs/USER_GUIDE.md)
- [Quy định thời hạn xử lý (SLA)](docs/SLA_SPECIFICATION.md)
- [Chuẩn thuật ngữ tiếng Việt](docs/VIETNAMESE_TERMINOLOGY_GUIDE.md)
- [Định danh và nguồn gốc mô hình AI](docs/MODEL_NAMING_AND_PROVENANCE.md)

## Xử lý lỗi thường gặp

- **Không kết nối được PostgreSQL:** Kiểm tra dịch vụ PostgreSQL đang chạy (`pg_isready -h 127.0.0.1 -p 5432`) và thông tin `DATABASE_URL` trong `backend\.env`.
- **Lỗi khởi động VnCoreNLP:** Kiểm tra đã cài Java (`java -version`), đúng đường dẫn `VNCORENLP_JAR_PATH`, và có đủ thư mục `models/wordsegmenter` cạnh tệp JAR.
- **Điện thoại không gọi được API:** Kiểm tra `EXPO_PUBLIC_API_BASE_URL` đang dùng IP LAN (không dùng `127.0.0.1`), điện thoại và máy tính chung mạng Wi-Fi, và Backend chạy với `--host 0.0.0.0`.
- **Docker Compose:** Tệp `deployment/docker-compose.yml` là cấu hình tham khảo; chưa kiểm chứng chạy trọn bộ trên máy không cài Docker Desktop.

## Giới hạn của hệ thống

- Hệ thống được xây dựng và kiểm chứng trong phạm vi đồ án tốt nghiệp; dữ liệu huấn luyện chủ yếu là dữ liệu sinh có kiểm soát kết hợp nguồn công khai (chưa có nhật ký cư dân thu thập trực tiếp từ chung cư thương mại đang vận hành).
- Mô hình học sâu chỉ phân tích văn bản tiếng Việt (ảnh chụp hiện trường phục vụ lưu trữ và đối chiếu thủ công).
- Độ bao phủ tự động định tuyến trên văn bản không dấu và tỷ lệ thu hồi cảnh báo khẩn cấp không dấu cần tiếp tục cải thiện cùng vai trò giám sát bắt buộc của Ban quản lý trước khi vận hành thương mại không giám sát.
- Ứng dụng di động đã kiểm thử TypeScript và Jest tự động, chưa thực hiện kiểm thử thực địa trên thiết bị Android/iOS vật lý và khảo sát người dùng thực tế.

## Giấy phép và nguồn tham khảo

- Quyền sử dụng mã nguồn thuộc quyền sở hữu của tác giả đồ án tốt nghiệp; chưa áp dụng giấy phép nguồn mở công khai cho đến khi chủ sở hữu quyết định.
- Mô hình nền: [VinAI PhoBERT](https://github.com/VinAIResearch/PhoBERT) (`vinai/phobert-base`) và bộ tách từ [VnCoreNLP](https://github.com/vncorenlp/VnCoreNLP).

## Tác giả

- **Sinh viên thực hiện:** Thái Sinh Gia Bảo (MSV: `4551190003`) — Trường Đại học Quy Nhơn.
- **Đề tài:** *Xây dựng hệ thống phân loại và định tuyến phản ánh của cư dân chung cư sử dụng mô hình học sâu*.
