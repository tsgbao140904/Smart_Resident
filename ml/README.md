# Smart Residence — Mô-đun Trí tuệ Nhân tạo và Tái lập Thực nghiệm (`ml/`)

Thư mục `ml/` tập hợp toàn bộ mã nguồn huấn luyện, hiệu chuẩn, định tuyến chọn lọc, đánh giá khóa độc lập và kiểm tra tính toàn vẹn SHA-256 cho hai mô hình độc lập của hệ thống Smart Residence:

1. **PhoBERT** (mô hình học sâu chính thức phục vụ vận hành Backend — kiến trúc đa nhiệm 4 đầu ra có nhận thức thứ bậc CORN cho mức ưu tiên, tách đặc trưng theo từng đầu ra, hiệu chuẩn xác suất và định tuyến chọn lọc tách biệt OOD).
2. **SVM + TF-IDF** (mô hình học máy tuyến tính đối chứng hoàn toàn độc lập, không dùng tín hiệu từ PhoBERT).

## 1. Cấu trúc thư mục

```text
ml/
├── common/                 # Core inference & schema chuẩn hóa dùng chung cho Backend
├── data_processing/        # Mã nguồn xây dựng và kiểm toán bộ dữ liệu (38.689 mẫu)
├── phobert/                # Kiến trúc mạng, huấn luyện, hiệu chuẩn và bộ ước lượng rủi ro PhoBERT
├── svm/                    # Mã nguồn tối ưu, hiệu chuẩn và định tuyến độc lập SVM + TF-IDF
├── evaluation/             # Đánh giá khóa độc lập (N = 1.482), đo độ trễ và bất biến ngữ nghĩa
├── inference/              # Phiên bản lõi suy luận độc lập đối chiếu SHA-256
├── manifests/              # Manifest SHA-256 chính thức (được theo dõi trong Git)
├── datasets/               # [Gitignored] Bộ dữ liệu chính thức (38.689 mẫu) & tập xác nhận (1.482 mẫu)
├── artifacts/              # [Gitignored] Trọng số PhoBERT, SVM + TF-IDF và VnCoreNLP JAR
├── verify_artifacts.py     # Công cụ kiểm tra SHA-256 và kiểm thử parity suy luận
└── README.md
```

## 2. Chính sách phân phối tệp nhị phân lớn & dữ liệu trên Git công khai

Theo tiêu chuẩn quản lý mã nguồn chuyên nghiệp và tuân thủ giấy phép học thuật:
- **KHÔNG** commit trực tiếp tệp trọng số lớn (`best_model.pt` ~540 MB, `svm_final_bundle.joblib`, `VnCoreNLP-1.2.jar`) và các tệp dữ liệu có chứa nguồn học thuật phi thương mại (`VLSP 2018 ABSA Hotel`, `UIT-ViOCD`) vào lịch sử Git.
- Chỉ đưa mã nguồn, kịch bản đánh giá và `ml/manifests/FINAL_ARTIFACT_MANIFEST.json` vào Git.
- **Cách khôi phục gói Artifact trên máy mới:**
  1. Tải gói `smart-residence-ml-artifacts-v1.zip` (chứa `ml/artifacts/phobert_final/`, `ml/artifacts/svm_final/`, `ml/artifacts/vncorenlp/`) từ trang phát hành GitHub Release / kho lưu trữ nội bộ của đồ án và giải nén vào `smart-residence/ml/artifacts/`.
  2. (Tùy chọn khi chạy lại đánh giá thực nghiệm) Giải nén `dataset_final` vào `ml/datasets/final/` và `independent_eval_rsu_final.jsonl` vào `ml/datasets/independent_evaluation/`.
  3. Xác minh toàn vẹn SHA-256 và kiểm thử suy luận:

```powershell
python ml/verify_artifacts.py
python ml/verify_artifacts.py --full-parity
```

## 3. Khóa phiên bản mô hình chính thức

- **PhoBERT (tên trình bày chuẩn):** Backbone đa nhiệm 4 đầu ra + chính sách định tuyến chọn lọc phiên bản cuối (`tau_route = 0.60`, `tau_emergency = 0.12`).
- **SVM + TF-IDF (tên trình bày chuẩn):** Bộ phân loại One-vs-Rest tuyến tính độc lập (`uses_phobert_signals = false`).
- **Kết quả xác nhận khóa một lần (`N = 1.482`):** Lưu tại `ml/manifests/locked_confirmation_rsu_results.json`.
