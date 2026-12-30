# Định danh và Nguồn gốc Mô hình AI (Model Naming & Provenance)

## 1. Ánh xạ tên trình bày chuẩn và phiên bản kỹ thuật chính thức

| Tên trình bày (Báo cáo & Tài liệu chính) | Phiên bản kỹ thuật nội bộ | Tệp artifact chính thức & SHA-256 (rút gọn) | Ghi chú |
|---|---|---|---|
| **PhoBERT** *(hoặc PhoBERT Fine-tuning đa nhiệm)* | Backbone `HRU v4.6` (`phobert-hru46-P02_v46_cons_prio_dept_llrd`) + Risk Estimator & Routing Policy `RSU Stage B` (`RB4_intrinsic_hgbdt_biz_no_ood` + `PB3_no_ood_c18_n08`) | `best_model.pt` (`b77fb365...`) · `calibrator_phobert_final.json` (`5285f6cf...`) · `ood_detector_phobert_final.json` (`b19555ab...`) · `risk_estimator_stageB.joblib` (`f9c8a271...`) · `routing_policy_phobert_final.json` (`dd32e698...`) | Tích hợp vận hành chính thức trong Smart Residence Backend |
| **SVM + TF-IDF** *(hoặc SVM)* | `svm-rsu-SM01_v46_base_rsu` + `SM_R01_ultra_safe` (`uses_phobert_signals = false`) | `svm_final_bundle.joblib` (`3c2e6bac...`) · `calibrator_svm_final.json` (`e33edb98...`) · `routing_policy_svm_final.json` (`3c2c8e71...`) · `svm_tfidf_ood_centroids.npy` (`45c127df...`) | Mô hình học máy truyền thống đối chứng, 100% độc lập với PhoBERT |
| **Bộ dữ liệu phản ánh cư dân chung cư** *(hoặc Bộ dữ liệu chính thức)* | `dataset-final` (`N = 38.689` mẫu, 5 tập tách theo kịch bản) | `manifest.json` (`c4f67febd8eadb41...`) | Bộ dữ liệu huấn luyện/hiệu chuẩn/kiểm soát rủi ro chính thức (bất biến) |
| **Tập kiểm thử xác nhận độc lập** | `independent-eval-rsu-final` (`N = 1.482`, `1.462` nhóm độc lập) | `independent_eval_rsu_final.jsonl` (`581839856d618e2c...`) | Khóa trước thực nghiệm, đánh giá đúng 1 lần duy nhất (`zero retuning`) |

## 2. Kết quả đối chứng chính thức trên tập xác nhận khóa (`N = 1.482`)

| Chỉ số | SVM + TF-IDF | PhoBERT | Chênh lệch / Ý nghĩa |
|---|---:|---:|---|
| Mean Macro-F1 (4 đầu ra) | `84,53%` | **`93,30%`** | `+8,77 pp` (`p = 0,0005`) |
| Incident Types Macro-F1 | `95,30%` | **`96,40%`** | `+1,10 pp` |
| Priority Macro-F1 | `85,10%` | **`88,60%`** | `+3,50 pp` |
| Multiplicity Macro-F1 | `62,80%` | **`92,30%`** | `+29,50 pp` |
| Department Macro-F1 (Exact Match) | `95,00%` (`86,70%`) | **`95,90%`** (**`92,10%`**) | `+0,90 pp` (`+5,40 pp`) |
| NO_DIACRITICS Mean Macro-F1 | `83,14%` | **`87,73%`** | `+4,59 pp` |
| Mean 4-Head ECE (càng thấp càng tốt) | `0,0572` | **`0,0233`** | Hiệu chuẩn tốt hơn `2,5×` |
| Correct Eligible Auto-Routing Coverage | `26,36%` | **`66,45%`** | `+40,09 pp` (`p = 6,23e-73`) |
| Clean / NO_DIACRITICS Coverage | `27,5%` / `24,1%` | **`81,7%`** / **`41,5%`** | Cao hơn vượt trội |
| Operational Risk (CP95 Upper) | `0,00%` (`1,06%`) | **`0,42%`** (`1,08%`) | Cả hai `<= 1,0%` (`CP95 <= 2,0%`) |
| Business Risk (CP95 Upper) | `0,00%` (`1,06%`) | `1,26%` (`2,19%`) | Đã bao gồm lỗi hạ mức SLA |
| Full Four-Head Risk | `8,87%` | `10,92%` | Sai ít nhất 1 trong 4 đầu ra |
| Multi-Incident Leakage (MILR) | `0 / 340` (`0,00%`) | **`0 / 340`** (`0,00%`) | `0` rò rỉ đa sự cố |
| Emergency Policy Recall / Precision | `100,0%` / `94,87%` | `95,50%` / `85,48%` | SVM mạnh từ khóa; PhoBERT hiểu ngữ nghĩa |
| Latency p95 / Footprint | `8,72 ms` CPU / `9,4 MB` | `38,61 ms` GPU (`65,9 ms` CPU) / `549 MB` | Đều vượt xa ngưỡng SLA `500 ms` |

## 3. Lưu ý diễn giải khoa học bắt buộc

- **Mean Macro-F1 không phải Accuracy** và **Coverage không phải Accuracy**.
- **Operational Routing Accuracy = `99,58%`** (`1 - 0,42%`) chỉ là tỷ lệ đúng bộ phận và đơn sự cố trên nhóm ca **được tự động phân công**, KHÔNG phải độ chính xác đồng thời cả 4 đầu ra (`Full Four-Head Risk = 10,92%`).
- **`0%` lỗi quan sát trên SVM** ở phạm vi `N = 282` ca được chấp nhận không đồng nghĩa `0%` rủi ro tuyệt đối (`CP95 Upper = 1,06%`).
- `real_vi_commercial_apartment_n = 0` → chưa có bằng chứng kiểm chứng thương mại ngoài trường không giám sát.
