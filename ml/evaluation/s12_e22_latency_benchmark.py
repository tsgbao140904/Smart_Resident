"""E22 Latency, Memory & VRAM Benchmark (Mục 26) for Smart Residence Deployment Readiness.
Measures p50/p95/p99 inference latency (single-sample sequential, excluding VnCoreNLP startup),
model artifact disk size, and GPU peak VRAM for:
- SVM RSU (CPU)
- PhoBERT Stage C (GPU FP16 & CPU FP32)
- PhoBERT v4.6 (GPU FP16)
Saves `04_mo_hinh_hoc_sau/rsu_research/s12_e22_latency_benchmark.json`.
"""
import gc
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import torch

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
COMMON = WS / "04_mo_hinh_hoc_sau" / "common"
SVM_CODE = WS / "04_mo_hinh_hoc_sau" / "svm"
RES = WS / "04_mo_hinh_hoc_sau" / "rsu_research"
V46_PB = WS / "04_mo_hinh_hoc_sau" / "phobert" / "artifacts" / "phobert_final"
SC_PB = RES / "stageC_phobert_candidate"
RSU_SVM = RES / "svm_rsu_candidate"
EVAL_PATH = WS / "02_du_lieu_nghien_cuu" / "independent_evaluation" / "independent_eval_rsu_final.jsonl"

for p in (str(COMMON), str(SVM_CODE), str(RES)):
    if p not in sys.path:
        sys.path.insert(0, p)

from final_inference_core import (  # noqa: E402
    ALL_HEADS, PhoBertIncidentUnderstandingModel, apply_calibrator_final,
    build_multilayer_signals_final, corn_logits_to_4class_logits,
    load_phobert_tokenizer, route_multilayer_final, score_ood_final,
)
from e46_e48_optimize_svm_hru45 import (  # noqa: E402
    HRU45MultiTaskSVM, HRU45SVMFeatureExtractor, apply_svm_calibrator_v45,
    build_svm_signals_v45, route_svm_v45, score_svm_ood_v45,
)
from s07_stageB_ood_decoupled_risk_routing import select_intrinsic_logodds  # noqa: E402


def bench_svm(art_dir: Path, rows: list):
    bundle = joblib.load(art_dir / "svm_final_bundle.joblib")
    cal_raw = json.loads((art_dir / "calibrator_svm_final.json").read_text(encoding="utf-8"))
    cal = cal_raw["calibrator"] if "calibrator" in cal_raw else cal_raw
    pol = json.loads((art_dir / "routing_policy_svm_final.json").read_text(encoding="utf-8"))
    cents = np.load(art_dir / "svm_tfidf_ood_centroids.npy")
    fe, m = bundle["feature_extractor"], bundle["model"]

    # Warmup 5
    for r in rows[:5]:
        X = fe.transform([r])
        sc = m.decision_scores(X, [r], fe)
        pr = apply_svm_calibrator_v45(sc, [r], cal)
        od = score_svm_ood_v45(X, sc["multiplicity"], cents)
        sg = build_svm_signals_v45(sc, pr, od, [r])
        rp = bundle["risk_lr"].predict_proba(bundle["risk_scaler"].transform(sg["feat_mat"]))[:, 1]
        _ = route_svm_v45(pr, sg, rp, pol)

    lats = []
    for r in rows[:100]:
        t0 = time.perf_counter()
        X = fe.transform([r])
        sc = m.decision_scores(X, [r], fe)
        pr = apply_svm_calibrator_v45(sc, [r], cal)
        od = score_svm_ood_v45(X, sc["multiplicity"], cents)
        sg = build_svm_signals_v45(sc, pr, od, [r])
        rp = bundle["risk_lr"].predict_proba(bundle["risk_scaler"].transform(sg["feat_mat"]))[:, 1]
        _ = route_svm_v45(pr, sg, rp, pol)
        lats.append((time.perf_counter() - t0) * 1000.0)

    sz = sum(f.stat().st_size for f in art_dir.rglob("*") if f.is_file()) / (1024 * 1024)
    return {
        "n_samples": len(lats), "device": "cpu",
        "p50_ms": round(float(np.percentile(lats, 50)), 2),
        "p95_ms": round(float(np.percentile(lats, 95)), 2),
        "p99_ms": round(float(np.percentile(lats, 99)), 2),
        "mean_ms": round(float(np.mean(lats)), 2),
        "artifact_mb": round(sz, 2),
    }


def bench_phobert(art_dir: Path, rows: list, device_str: str, n_runs: int = 100):
    device = torch.device(device_str)
    tok_dir = V46_PB / "tokenizer" if (V46_PB / "tokenizer").exists() else V46_PB
    tok = load_phobert_tokenizer(tok_dir)
    mod = PhoBertIncidentUnderstandingModel(
        str(tok_dir), dropout=0.15, use_evidence_bio=True, use_relation_head=True, use_balanced_fusion=True, from_config_only=True
    ).to(device)
    ck = torch.load(art_dir / "best_model.pt", map_location=device, weights_only=True)
    mod.load_state_dict(ck["model_state_dict"] if isinstance(ck, dict) and "model_state_dict" in ck else ck)
    mod.eval()

    cal_p = json.loads((art_dir / "calibrator_phobert_final.json").read_text(encoding="utf-8"))
    cal_obj = cal_p["calibrator"] if "calibrator" in cal_p else cal_p
    ood_p = json.loads((art_dir / "ood_detector_phobert_final.json").read_text(encoding="utf-8"))["ood_params"]
    rk_meta = json.loads((art_dir / "risk_estimator_phobert_final.json").read_text(encoding="utf-8"))
    gb_rel = rk_meta.get("gbdt_joblib") or rk_meta.get("model_joblib")
    gb_obj = joblib.load(art_dir / gb_rel) if gb_rel else None
    pol = json.loads((art_dir / "routing_policy_phobert_final.json").read_text(encoding="utf-8"))
    t_mult = float(cal_obj["global"]["heads"]["multiplicity"]["T"])

    def one(r):
        txt_s = r.get("text_segmented") or r["text_raw"]
        enc = tok([txt_s], truncation=True, max_length=128, padding=True, return_tensors="pt")
        with torch.inference_mode(), torch.amp.autocast("cuda", dtype=torch.float16, enabled=(device.type == "cuda")):
            out = mod(enc["input_ids"].to(device), enc["attention_mask"].to(device), return_aux=True)
        raw = {h: out[h].float().cpu().numpy() for h in ALL_HEADS}
        raw["corn_raw_logits"] = raw["overall_priority"].copy()
        raw["overall_priority"] = corn_logits_to_4class_logits(raw["overall_priority"])
        for ak in ("incident_count_aux", "incident_relation", "evidence_stats", "pooled_embedding"):
            raw[ak] = out[ak].float().cpu().numpy()
        cp = apply_calibrator_final(raw, cal_obj, raw_texts=[r["text_raw"]])
        od = score_ood_final(raw["pooled_embedding"], raw["multiplicity"], ood_p, temp_mult=t_mult)
        sg = build_multilayer_signals_final(raw, cp, od, float(pol["conformal_q_alpha05"]), raw_texts=[r["text_raw"]], schema_version="hru_v44_decision_correctness")
        if rk_meta.get("estimator_type") == "intrinsic_logodds_hgbdt_d2":
            rp = gb_obj.predict_proba(select_intrinsic_logodds(sg["feat_mat"]))[:, 1].astype(np.float64)
        else:
            rp = gb_obj.predict_proba(sg["feat_mat"])[:, 1].astype(np.float64)
        _ = route_multilayer_final(cp, sg, rp, pol)

    for r in rows[:5]:
        one(r)
    if device.type == "cuda":
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()

    lats = []
    for r in rows[:n_runs]:
        if device.type == "cuda":
            torch.cuda.synchronize()
        t0 = time.perf_counter()
        one(r)
        if device.type == "cuda":
            torch.cuda.synchronize()
        lats.append((time.perf_counter() - t0) * 1000.0)

    vram_mb = round(torch.cuda.max_memory_allocated() / (1024 * 1024), 2) if device.type == "cuda" else 0.0
    sz = (art_dir / "best_model.pt").stat().st_size / (1024 * 1024)
    del mod
    gc.collect()
    if device.type == "cuda":
        torch.cuda.empty_cache()

    return {
        "n_samples": len(lats), "device": device_str,
        "p50_ms": round(float(np.percentile(lats, 50)), 2),
        "p95_ms": round(float(np.percentile(lats, 95)), 2),
        "p99_ms": round(float(np.percentile(lats, 99)), 2),
        "mean_ms": round(float(np.mean(lats)), 2),
        "peak_vram_mb": vram_mb,
        "ckpt_mb": round(sz, 2),
    }


def main():
    with open(EVAL_PATH, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f][:100]
    res = {
        "svm_rsu_cpu": bench_svm(RSU_SVM, rows),
        "phobert_stageC_cuda_fp16": bench_phobert(SC_PB, rows, "cuda", n_runs=100) if torch.cuda.is_available() else None,
        "phobert_stageC_cpu_fp32": bench_phobert(SC_PB, rows, "cpu", n_runs=30),
    }
    (RES / "s12_e22_latency_benchmark.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print("[E22 LATENCY BENCHMARK]", json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
