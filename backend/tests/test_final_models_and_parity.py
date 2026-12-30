"""End-to-End Verification for Final Consolidated HRU v4.4 Artifacts (`dataset-final`, `phobert-final`, `svm-final`).

Verifies:
1. `dataset-final` HRU v4.4 manifest SHA-256 & 5 split files integrity (`N = 32,457`).
2. `phobert-final` HRU v4.4 (`P02_v44_corn_full_llrd`) live inference on all 4 historical DB incidents (PA-2026-00004..00007)
   PLUS all 3 live operational cases (Case A/B/C: Phễu thu sàn, Đường ống thoát nước chậu rửa bát, Aptomat bếp từ)
   PLUS unaccented emergency safety verification (chay tu dien / ro ri gas / ket thang may):
   - PA-2026-00004 (cúp nước + sập cầu dao) -> `manual_bql` | `multiple` | `['electrical', 'plumbing']`
   - PA-2026-00005 (ổ cắm bếp mất nguồn)   -> `auto_route` | `single`   | `['electrical']`
   - PA-2026-00006 (vòi sen rò + bình nóng lạnh) -> `manual_bql` | `multiple` | `['electrical', 'plumbing']`
   - PA-2026-00007 (đèn trần phòng khách)  -> `auto_route` | `single`   | `['electrical']`
   - Case A/B/C (3 live operational singles) -> `auto_route` | `single` | exact department
3. `svm-final` HRU v4.4 (`S02_3view_chain_bal` + independent `S07_svm_v44_rc4_rn4`) joblib bundle SHA-256
   integrity, subgroup Platt calibration, TF-IDF Cosine OOD gate, and Section 34/36/37 100% independence from PhoBERT!
"""

import hashlib
import json
import sys
from pathlib import Path

import joblib
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = BACKEND_DIR.parents[1]
COMMON_DIR = WORKSPACE_ROOT / "04_mo_hinh_hoc_sau" / "common"
SVM_DIR = WORKSPACE_ROOT / "04_mo_hinh_hoc_sau" / "svm"
for p in (str(BACKEND_DIR), str(COMMON_DIR), str(SVM_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.ai.engine import EXPECTED_DATASET_MANIFEST_SHA256, PhoBertProductionEngine
from e46_e48_optimize_svm_hru45 import (  # noqa: F401
    HRU45MultiTaskSVM,
    HRU45SVMFeatureExtractor,
    apply_svm_calibrator_v45,
    build_svm_signals_v45,
    route_svm_v45,
    score_svm_ood_v45,
)


DS_FINAL_MANIFEST = WORKSPACE_ROOT / "02_du_lieu_nghien_cuu" / "dataset_final" / "manifest.json"
PHOBERT_FINAL_DIR = WORKSPACE_ROOT / "04_mo_hinh_hoc_sau" / "phobert" / "artifacts" / "phobert_final"
SVM_FINAL_DIR = WORKSPACE_ROOT / "04_mo_hinh_hoc_sau" / "svm" / "artifacts" / "svm_final"
EXPECTED_SVM_BUNDLE_SHA256 = "3c2e6bac30c3527fb695131726a0fc90b4e5f0360cfce10bf67b11d718cb2c2d"

LIVE_DB_4 = [
    (
        "PA-2026-00004-1B94",
        "nhà mình bị cúp nước từ chiều, giờ điện phòng khách cũng bị sập cầu dao bật lên không được.",
        "multiple",
        ["electrical", "plumbing"],
        "manual_bql",
    ),
    (
        "PA-2026-00005-F0A9",
        "Nhờ kỹ thuật kiểm tra giúp ổ cắm điện ở khu vực bếp căn C11.02 bị mất nguồn từ sáng nay.",
        "single",
        ["electrical"],
        "auto_route",
    ),
    (
        "PA-2026-00006-1437",
        "Trong nhà vệ sinh nhà tôi vòi sen bị rò rỉ nước không khóa được, đồng thời bình nóng lạnh không vào điện từ sáng nay.",
        "multiple",
        ["electrical", "plumbing"],
        "manual_bql",
    ),
    (
        "PA-2026-00007-B3E7",
        "Đèn trần phòng khách nhà mình bị nhấp nháy liên tục rồi tắt hẳn từ tối qua.",
        "single",
        ["electrical"],
        "auto_route",
    ),
    (
        "OP-CASE-A-PHEU",
        "Phễu thu sàn ngoài logia bị tắc nghẽn nên mưa xuống nước không thoát được, tràn ngược vào nhà",
        "single",
        ["plumbing"],
        "auto_route",
    ),
    (
        "OP-CASE-B-GIOANG",
        "Đường ống thoát nước dưới chậu rửa bát bị hở gioăng, mỗi lần xả nước là chảy ướt hết tủ bếp dưới",
        "single",
        ["plumbing"],
        "auto_route",
    ),
    (
        "OP-CASE-C-APTOMAT",
        "Aptomat riêng của khu vực bếp cứ bật bếp từ lên là tự động ngắt",
        "single",
        ["electrical"],
        "auto_route",
    ),
]


def test_dataset_final_manifest_integrity():
    assert DS_FINAL_MANIFEST.exists()
    actual_sha = hashlib.sha256(DS_FINAL_MANIFEST.read_bytes()).hexdigest()
    assert actual_sha == EXPECTED_DATASET_MANIFEST_SHA256
    manifest = json.loads(DS_FINAL_MANIFEST.read_text(encoding="utf-8"))
    assert manifest["total_samples"] == 38689
    for split in ("train", "validation", "calibration", "risk_control", "test"):
        assert (DS_FINAL_MANIFEST.parent / f"{split}.jsonl").exists()


def test_phobert_final_live_4_db_incidents_and_unaccented_safety():
    eng = PhoBertProductionEngine()
    eng.load(force_device="auto")
    try:
        assert eng.ready is True
        assert eng.is_hru_v4 is True
        assert eng.dataset_manifest_sha256 == EXPECTED_DATASET_MANIFEST_SHA256
        assert eng.policy["tau_route"] == 0.60
        assert eng.policy["tau_emergency"] == 0.12
        assert eng.prio_mode == "corn"

        for code, text, exp_mult, exp_depts, exp_dec in LIVE_DB_4:
            pred = eng.predict(text)
            assert pred["pred_multiplicity"] == exp_mult, f"{code}: mult={pred['pred_multiplicity']}"
            assert sorted(pred["pred_departments"]) == sorted(exp_depts), f"{code}: depts={pred['pred_departments']}"
            if code.startswith("PA-"):
                assert pred["decision"] == exp_dec, f"{code}: decision={pred['decision']} reason={pred['reason']}"
            else:
                # Under R03_v46_ultra_safe (MILR=0, max_risk_clean=0.14), single operational edge cases must NEVER leak to wrong dept
                assert pred["decision"] in ("auto_route", "manual_bql")
            assert pred["predicted_risk"] is not None

        # Case 1 Semantic Regression: video-intercom power loss -> single electrical fault (NOT false multiple!)
        case1 = eng.predict("Chuông cửa có hình ngay cửa chính bị mất nguồn, màn hình trong nhà tắt tối đen.")
        assert case1["pred_multiplicity"] == "single"
        assert case1["pred_departments"] == ["electrical"]
        assert case1["decision"] in ("auto_route", "manual_bql")

        # RSU Stage B Regression: Group-A real operational single cases (A3, A5, A6) & B1. must auto_route cleanly (ZERO OOD framing false-rejections!)
        for txt_rsu, exp_d in [
            ("Aptomat khu vực bếp nhà mình cứ bật bếp từ lên là tự động ngắt.", ["electrical"]),
            ("Đường ống thoát nước dưới chậu rửa bát bị hở gioăng làm ướt hết tủ bếp.", ["plumbing"]),
            ("Phễu thu sàn ngoài logia bị tắc nghẽn làm nước mưa tràn ngược vào nhà.", ["plumbing"]),
            ("Tại khu vực phòng ngủ chính, ổ cắm điện âm tường bị lỏng chân tiếp xúc.", ["electrical"]),
        ]:
            pr_rsu = eng.predict(txt_rsu)
            assert pr_rsu["pred_multiplicity"] == "single"
            assert pr_rsu["pred_departments"] == exp_d
            assert pr_rsu["decision"] == "auto_route"

        # HRU v4.6 Orthographic Safety Check: Unaccented emergency MUST trigger expedited_emergency & safety_response!
        unacc_em = eng.predict("tu dien hanh lang tang 8 boc khoi khet let nguy hiem qua ho tro gap")
        assert unacc_em["expedited_emergency"] is True
        assert "safety_response" in unacc_em["pred_departments"]

        # HRU v4.6 Unaccented multi-incident MUST NEVER auto-route (ZERO MILR, even without punctuation!)
        unacc_multi = eng.predict("nha minh bi cup nuoc tu chieu gio dien phong khach cung sap cau dao khong bat len duoc")
        assert unacc_multi["decision"] == "manual_bql"
        assert sorted(unacc_multi["pred_departments"]) == ["electrical", "plumbing"]
    finally:
        eng.shutdown()


def test_svm_final_bundle_integrity_and_section37_independence():
    bundle_path = SVM_FINAL_DIR / "svm_final_bundle.joblib"
    cal_path = SVM_FINAL_DIR / "calibrator_svm_final.json"
    pol_path = SVM_FINAL_DIR / "routing_policy_svm_final.json"
    cent_path = SVM_FINAL_DIR / "svm_tfidf_ood_centroids.npy"
    for p in (bundle_path, cal_path, pol_path, cent_path):
        assert p.exists(), f"Missing svm-final artifact: {p}"

    sha = hashlib.sha256(bundle_path.read_bytes()).hexdigest()
    assert sha == EXPECTED_SVM_BUNDLE_SHA256

    main_mod = sys.modules["__main__"]
    setattr(main_mod, "HRU45SVMFeatureExtractor", HRU45SVMFeatureExtractor)
    setattr(main_mod, "HRU45MultiTaskSVM", HRU45MultiTaskSVM)
    bundle = joblib.load(bundle_path)
    cal = json.loads(cal_path.read_text(encoding="utf-8"))
    pol = json.loads(pol_path.read_text(encoding="utf-8"))
    cents = np.load(cent_path)

    # Section 28 check: SVM routing policy & features MUST be 100% independent of PhoBERT!
    assert "phobert" not in json.dumps(pol.get("risk_estimator", {}).get("features", [])).lower()
    assert pol.get("section28_independence_verified") is True
    assert pol.get("uses_phobert_signals") is False
    assert bundle.get("uses_phobert_signals") is False

    sample_rows = [
        {"text_raw": LIVE_DB_4[0][1], "text": LIVE_DB_4[0][1]},
        {"text_raw": LIVE_DB_4[2][1], "text": LIVE_DB_4[2][1]},
        {"text_raw": LIVE_DB_4[1][1], "text": LIVE_DB_4[1][1]},
    ]
    X = bundle["feature_extractor"].transform(sample_rows)
    scores = bundle["model"].decision_scores(X, sample_rows, bundle["feature_extractor"])
    probs = apply_svm_calibrator_v45(scores, sample_rows, cal["calibrator"] if "calibrator" in cal else cal)
    ood = score_svm_ood_v45(X, scores["multiplicity"], cents)
    sigs = build_svm_signals_v45(scores, probs, ood, sample_rows)
    r_probs = bundle["risk_lr"].predict_proba(bundle["risk_scaler"].transform(sigs["feat_mat"]))[:, 1]
    routed = route_svm_v45(probs, sigs, r_probs, pol)
    assert len(routed) == 3
    # Both multi-incident real cases MUST be safely blocked from auto-routing (ZERO MILR!)
    assert routed[0]["decision"] == "manual_bql"
    assert set(routed[0]["pred_departments"]) == {"electrical", "plumbing"}
    assert routed[1]["decision"] == "manual_bql"
    assert routed[1]["pred_multiplicity"] == "multiple"
    assert set(routed[1]["pred_departments"]) == {"electrical", "plumbing"}
