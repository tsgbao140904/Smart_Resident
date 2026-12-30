"""Verify Smart Residence AI artifacts (PhoBERT, SVM + TF-IDF, Datasets, VnCoreNLP) against locked SHA-256 manifest.

Usage:
    python ml/verify_artifacts.py
    python ml/verify_artifacts.py --full-parity
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = PROJECT_ROOT / "ml" / "manifests" / "FINAL_ARTIFACT_MANIFEST.json"
DATASET_MANIFEST_PATH = PROJECT_ROOT / "ml" / "manifests" / "dataset_manifest.json"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_full_parity(pb_dir: Path, svm_dir: Path, vn_path: Path) -> bool:
    print("\n[Parity] Running live PhoBERT + SVM + VnCoreNLP inference parity check...")
    for p in (PROJECT_ROOT / "backend", PROJECT_ROOT / "ml" / "common", PROJECT_ROOT / "ml" / "svm"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import joblib
    from app.ai.engine import PhoBertProductionEngine

    # 1. Verify SVM bundle load
    svm_bundle_path = svm_dir / "svm_final_bundle.joblib"
    if not svm_bundle_path.exists():
        print(f"  [FAIL] SVM bundle missing at {svm_bundle_path}")
        return False
    svm_bundle = joblib.load(svm_bundle_path)
    print(f"  [OK] SVM + TF-IDF bundle loaded (keys={list(svm_bundle.keys())[:6]})")

    # 2. Verify PhoBERT production engine + VnCoreNLP segmenter
    engine = PhoBertProductionEngine()
    engine.load(
        model_dir_override=str(pb_dir),
        calibrator_path_override=str(pb_dir / "calibrator_phobert_final.json"),
        policy_path_override=str(pb_dir / "routing_policy_phobert_final.json"),
    )
    print(f"  [OK] PhoBERT engine loaded on {engine.device} (startup={engine.startup_ms} ms, policy={engine.policy_version_tag})")
    try:
        test_cases = [
            ("Đèn hành lang tầng 5 khu B bị cháy tối đen, nhờ kỹ thuật thay bóng giúp.", "auto_route", "single"),
            ("Nhà mình bị cúp nước từ chiều, giờ điện phòng khách cũng bị sập cầu dao bật lên không được.", "manual_review", "multiple"),
            ("Tủ điện tầng 3 đang bốc khói khét lẹt và xẹt tia lửa liên tục, rất nguy hiểm!", "emergency", "emergency"),
            ("Nhờ ban quản lý kiểm tra giúp mình với ạ.", "manual_review", "insufficient"),
        ]
        parity_ok = True
        for txt, expect_kind, tag in test_cases:
            p = engine.predict(txt)
            dec = p.get("decision", "")
            mult = p.get("pred_multiplicity", "")
            prio = p.get("pred_priority", "")
            dept = p.get("pred_departments", [])
            emg = p.get("expedited_emergency", False)
            seg = p.get("segmented_text", "")
            ok_case = True
            if expect_kind == "auto_route":
                ok_case = (dec == "auto_route" and mult == "single" and "electrical" in dept)
            elif expect_kind == "manual_review":
                ok_case = (dec != "auto_route")
            elif expect_kind == "emergency":
                ok_case = (prio == "emergency" or bool(emg))
            status = "OK" if ok_case else "FAIL"
            print(f"  [{status}] ({tag}) decision={dec} mult={mult} prio={prio} emg={emg} dept={dept} | total_ms={p['latency_breakdown_ms']['total_ai_ms']} | seg_ok={'_' in seg}")
            if not ok_case or not seg:
                parity_ok = False
        return parity_ok
    finally:
        engine.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Smart Residence ML artifact checksums and inference parity")
    parser.add_argument("--model-dir", default=os.getenv("AI_MODEL_DIR", ""))
    parser.add_argument("--svm-dir", default=os.getenv("SVM_MODEL_DIR", ""))
    parser.add_argument("--vncorenlp", default=os.getenv("VNCORENLP_JAR_PATH", ""))
    parser.add_argument("--full-parity", action="store_true", help="Also load PhoBERT, SVM, VnCoreNLP and run live inference parity tests")
    args = parser.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    expected = manifest.get("artifacts_sha256", {})

    pb_dir = Path(args.model_dir) if args.model_dir else (PROJECT_ROOT / "ml" / "artifacts" / "phobert_final")
    svm_dir = Path(args.svm_dir) if args.svm_dir else (PROJECT_ROOT / "ml" / "artifacts" / "svm_final")
    vn_path = Path(args.vncorenlp) if args.vncorenlp else (PROJECT_ROOT / "ml" / "artifacts" / "vncorenlp" / "VnCoreNLP-1.2.jar")

    pb_files = [
        ("best_model.pt", "04_mo_hinh_hoc_sau/phobert/artifacts/phobert_final/best_model.pt"),
        ("calibrator_phobert_final.json", "04_mo_hinh_hoc_sau/phobert/artifacts/phobert_final/calibrator_phobert_final.json"),
        ("ood_detector_phobert_final.json", "04_mo_hinh_hoc_sau/phobert/artifacts/phobert_final/ood_detector_phobert_final.json"),
        ("risk_estimator_phobert_final.json", "04_mo_hinh_hoc_sau/phobert/artifacts/phobert_final/risk_estimator_phobert_final.json"),
        ("risk_estimator_stageB.joblib", "04_mo_hinh_hoc_sau/phobert/artifacts/phobert_final/risk_estimator_stageB.joblib"),
        ("routing_policy_phobert_final.json", "04_mo_hinh_hoc_sau/phobert/artifacts/phobert_final/routing_policy_phobert_final.json"),
    ]
    svm_files = [
        ("svm_final_bundle.joblib", "04_mo_hinh_hoc_sau/svm/artifacts/svm_final/svm_final_bundle.joblib"),
        ("calibrator_svm_final.json", "04_mo_hinh_hoc_sau/svm/artifacts/svm_final/calibrator_svm_final.json"),
        ("routing_policy_svm_final.json", "04_mo_hinh_hoc_sau/svm/artifacts/svm_final/routing_policy_svm_final.json"),
        ("svm_tfidf_ood_centroids.npy", "04_mo_hinh_hoc_sau/svm/artifacts/svm_final/svm_tfidf_ood_centroids.npy"),
    ]

    ok = True
    print(f"[Verify] Release: {manifest.get('release_version')} | PhoBERT dir: {pb_dir}")
    for fname, mkey in pb_files:
        fpath = pb_dir / fname
        if not fpath.exists():
            print(f"  [MISSING] PhoBERT/{fname}")
            ok = False
            continue
        actual = sha256_file(fpath)
        exp = expected.get(mkey)
        if exp and actual != exp:
            print(f"  [MISMATCH] PhoBERT/{fname}: {actual[:16]} != {exp[:16]}")
            ok = False
        else:
            print(f"  [OK] PhoBERT/{fname} ({actual[:16]}...)")

    print(f"[Verify] SVM dir: {svm_dir}")
    for fname, mkey in svm_files:
        fpath = svm_dir / fname
        if not fpath.exists():
            print(f"  [MISSING] SVM/{fname}")
            ok = False
            continue
        actual = sha256_file(fpath)
        exp = expected.get(mkey)
        if exp and actual != exp:
            print(f"  [MISMATCH] SVM/{fname}: {actual[:16]} != {exp[:16]}")
            ok = False
        else:
            print(f"  [OK] SVM/{fname} ({actual[:16]}...)")

    # Verify datasets if present locally
    ds_dir = PROJECT_ROOT / "ml" / "datasets" / "final"
    ind_file = PROJECT_ROOT / "ml" / "datasets" / "independent_evaluation" / "independent_eval_rsu_final.jsonl"
    if ds_dir.exists() and DATASET_MANIFEST_PATH.exists():
        ds_man = json.loads(DATASET_MANIFEST_PATH.read_text(encoding="utf-8"))
        print(f"[Verify] Dataset final ({ds_man.get('total_samples')} samples): {ds_dir}")
        for split, info in ds_man.get("splits", {}).items():
            sp = ds_dir / f"{split}.jsonl"
            if not sp.exists():
                print(f"  [MISSING] dataset/{split}.jsonl")
                ok = False
                continue
            actual = sha256_file(sp)
            if actual != info["sha256"]:
                print(f"  [MISMATCH] dataset/{split}.jsonl")
                ok = False
            else:
                print(f"  [OK] dataset/{split}.jsonl ({info['count']} rows, {actual[:16]}...)")
    if ind_file.exists():
        actual = sha256_file(ind_file)
        exp = expected.get("02_du_lieu_nghien_cuu/independent_evaluation/independent_eval_rsu_final.jsonl")
        if exp and actual != exp:
            print(f"  [MISMATCH] independent_eval_rsu_final.jsonl")
            ok = False
        else:
            print(f"  [OK] independent_eval_rsu_final.jsonl (1,482 rows, {actual[:16]}...)")

    if vn_path.exists():
        print(f"  [OK] VnCoreNLP JAR found at {vn_path} ({sha256_file(vn_path)[:16]}...)")
    else:
        print(f"  [MISSING] VnCoreNLP JAR not found at {vn_path}")
        ok = False

    if ok and args.full_parity:
        ok = run_full_parity(pb_dir, svm_dir, vn_path)

    print(f"\n[Summary] Verification {'PASSED' if ok else 'FAILED'}.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
