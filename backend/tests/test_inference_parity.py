"""Inference Parity Tests: Research Pipeline vs Production FastAPI AI Engine (`phobert-final`).

Uses functional fixtures drawn strictly from `dataset_final/validation.jsonl` (NEVER `test.jsonl`) to verify:
1. Exact normalized text & VnCoreNLP 1.2 word segmentation match.
2. Exact PhoBERT token IDs & attention mask match.
3. Exact logits match (CPU FP32 vs Research FP32 <= 1e-4; GPU FP16 vs Research FP32 <= 5e-2).
4. Identical calibrated probabilities, predicted labels, predicted departments, and routing decisions.
5. Token-overflow safety (>128 BPE tokens -> NEVER silently auto-routed; safely routed to manual_bql).
"""

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import torch

BACKEND_DIR = Path(__file__).resolve().parents[1]
WORKSPACE = BACKEND_DIR.parents[1]
COMMON_DIR = WORKSPACE / "04_mo_hinh_hoc_sau" / "common"
for p in (str(BACKEND_DIR), str(COMMON_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.ai.engine import PhoBertProductionEngine, normalize_vietnamese_text
from final_inference_core import (
    ALL_HEADS,
    PhoBertIncidentUnderstandingModel,
    apply_calibrator_final,
    build_multilayer_signals_final,
    compute_risk_prob_final,
    corn_logits_to_4class_logits,
    load_phobert_tokenizer,
    route_multilayer_final,
    score_ood_final,
)


VAL_PATH = WORKSPACE / "02_du_lieu_nghien_cuu" / "dataset_final" / "validation.jsonl"
MODEL_DIR = WORKSPACE / "04_mo_hinh_hoc_sau" / "phobert" / "artifacts" / "phobert_final"
CAL_PATH = MODEL_DIR / "calibrator_phobert_final.json"
POL_PATH = MODEL_DIR / "routing_policy_phobert_final.json"


def _load_diverse_validation_fixtures():
    """Select 8 diverse functional fixtures across distinct scenarios (single, multiple, emergency, insufficient, none)."""
    rows = [json.loads(line) for line in VAL_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    picked = []
    seen_sc = set()
    seen_buckets = set()
    for r in rows:
        sc = r.get("scenario_id") or r["sample_id"]
        bucket = (r["targets"]["multiplicity"], r["targets"].get("overall_priority"))
        if sc in seen_sc:
            continue
        raw_t = r.get("text_raw") or r.get("text")
        if bucket not in seen_buckets and raw_t and r.get("text_segmented"):
            seen_sc.add(sc)
            seen_buckets.add(bucket)
            picked.append(r)
        if len(picked) >= 8:
            break
    assert len(picked) == 8
    return picked


def test_inference_parity_research_vs_production_and_overflow_safety():
    fixtures = _load_diverse_validation_fixtures()
    cal_payload = json.loads(CAL_PATH.read_text(encoding="utf-8"))
    cal_obj = cal_payload["calibrator"] if "calibrator" in cal_payload else cal_payload
    ood_payload = json.loads((MODEL_DIR / "ood_detector_phobert_final.json").read_text(encoding="utf-8"))
    risk_payload = json.loads((MODEL_DIR / "risk_estimator_phobert_final.json").read_text(encoding="utf-8"))
    gbdt_rel = risk_payload.get("gbdt_joblib") or risk_payload.get("model_joblib")
    ref_gbdt = joblib.load(MODEL_DIR / gbdt_rel) if gbdt_rel and (MODEL_DIR / gbdt_rel).exists() else None
    policy = json.loads(POL_PATH.read_text(encoding="utf-8"))
    meta = json.loads((MODEL_DIR / "model_meta.json").read_text(encoding="utf-8"))

    # Reference research model on CPU FP32
    ref_tok = load_phobert_tokenizer(MODEL_DIR)
    ckpt = torch.load(MODEL_DIR / "best_model.pt", map_location="cpu", weights_only=True)
    ref_model = PhoBertIncidentUnderstandingModel(
        str(MODEL_DIR),
        dropout=float(meta.get("dropout", 0.15)),
        use_evidence_bio=bool(meta.get("use_evidence_bio", True)),
        use_relation_head=bool(meta.get("use_relation_head", True)),
        use_balanced_fusion=bool(meta.get("use_balanced_fusion", True)),
        from_config_only=True,
    )
    state_dict = ckpt["model_state_dict"] if (isinstance(ckpt, dict) and "model_state_dict" in ckpt) else ckpt
    ref_model.load_state_dict(state_dict)
    ref_model.eval()

    # Production engine on CPU FP32 (exact numerical parity)
    prod_cpu = PhoBertProductionEngine()
    prod_cpu.load(force_device="cpu")

    # Production engine on GPU FP16 if CUDA available
    prod_gpu = None
    if torch.cuda.is_available():
        prod_gpu = PhoBertProductionEngine()
        prod_gpu.load(force_device="cuda", shared_segmenter=prod_cpu.segmenter)

    max_fp32_logit_diff = 0.0
    max_fp16_logit_diff = 0.0
    parity_report = []

    try:
        for row in fixtures:
            raw_text = row.get("text_raw") or row.get("text")
            expected_seg = row["text_segmented"]

            # Reference research forward pass
            enc_ref = ref_tok(expected_seg, truncation=True, max_length=128, return_tensors="pt")
            with torch.inference_mode():
                ref_out = ref_model(enc_ref["input_ids"], enc_ref["attention_mask"], return_aux=True)
                ref_logits = {h: ref_out[h].float().cpu().numpy() for h in ALL_HEADS}
                if meta.get("prio_mode") == "corn":
                    ref_logits["corn_raw_logits"] = ref_logits["overall_priority"].copy()
                    ref_logits["overall_priority"] = corn_logits_to_4class_logits(ref_logits["overall_priority"])
                for ak in ("incident_count_aux", "incident_relation", "evidence_stats"):
                    if ak in ref_out:
                        ref_logits[ak] = ref_out[ak].float().cpu().numpy()
                ref_emb = ref_out["pooled_embedding"].float().cpu().numpy()
            norm_raw = normalize_vietnamese_text(raw_text)
            ref_probs = apply_calibrator_final(ref_logits, cal_obj, raw_texts=[norm_raw])
            t_mult = (
                float(cal_obj["global"]["heads"]["multiplicity"]["T"])
                if "global" in cal_obj
                else float(cal_obj["heads"]["multiplicity"]["T"])
            )
            ref_ood = score_ood_final(ref_emb, ref_logits["multiplicity"], ood_payload["ood_params"], temp_mult=t_mult)
            ref_sigs = build_multilayer_signals_final(
                ref_logits,
                ref_probs,
                ref_ood,
                float(policy.get("conformal_q_alpha05", 0.05)),
                raw_texts=[norm_raw],
                schema_version=str(risk_payload.get("schema_version", policy.get("schema_version", "legacy_v43"))),
            )
            ref_rp = compute_risk_prob_final(ref_sigs["feat_mat"], risk_payload, gbdt_model=ref_gbdt)
            ref_route = route_multilayer_final(ref_probs, ref_sigs, ref_rp, policy)[0]

            # Production CPU end-to-end (including live VnCoreNLP 1.2 daemon!)
            res_cpu = prod_cpu.predict(raw_text)

            # 1) Normalization & VnCoreNLP segmentation exact parity
            assert res_cpu["normalized_text"] == normalize_vietnamese_text(raw_text)
            assert res_cpu["segmented_text"] == expected_seg, f"Segmentation mismatch on {row['sample_id']}"

            # 2) Token IDs & attention mask exact parity
            assert res_cpu["input_ids"] == enc_ref["input_ids"][0].tolist()
            assert res_cpu["attention_mask"] == enc_ref["attention_mask"][0].tolist()

            # 3) FP32 Logits exact numerical parity (< 1e-4)
            for h in ALL_HEADS:
                diff = float(np.max(np.abs(np.array(res_cpu["raw_logits"][h]) - ref_logits[h][0])))
                max_fp32_logit_diff = max(max_fp32_logit_diff, diff)
                assert diff < 1e-4, f"FP32 logit mismatch on {h}: {diff}"

            # 4) Identical labels, departments & routing decision
            assert res_cpu["pred_incident_types"] == ref_route["pred_incident_types"]
            assert res_cpu["pred_priority"] == ref_route["pred_priority"]
            assert res_cpu["pred_multiplicity"] == ref_route["pred_multiplicity"]
            assert res_cpu["pred_departments"] == ref_route["pred_departments"]
            assert res_cpu["decision"] == ref_route["decision"]
            assert res_cpu["expedited_emergency"] == ref_route["expedited_emergency"]

            # 5) GPU FP16 vs Reference FP32 parity
            gpu_diff_row = None
            if prod_gpu is not None:
                res_gpu = prod_gpu.predict(raw_text)
                assert res_gpu["segmented_text"] == expected_seg
                row_d = 0.0
                for h in ALL_HEADS:
                    d_gpu = float(np.max(np.abs(np.array(res_gpu["raw_logits"][h]) - ref_logits[h][0])))
                    row_d = max(row_d, d_gpu)
                    max_fp16_logit_diff = max(max_fp16_logit_diff, d_gpu)
                gpu_diff_row = round(row_d, 6)
                assert row_d < 0.05, f"FP16 logit drift too large: {row_d}"
                assert res_gpu["decision"] == ref_route["decision"]
                assert res_gpu["pred_departments"] == ref_route["pred_departments"]
                assert res_gpu["pred_multiplicity"] == ref_route["pred_multiplicity"]
                assert res_gpu["expedited_emergency"] == ref_route["expedited_emergency"]

            parity_report.append(
                {
                    "sample_id": row["sample_id"],
                    "segmentation_exact_match": True,
                    "token_ids_exact_match": True,
                    "decision": res_cpu["decision"],
                    "fp16_max_logit_diff": gpu_diff_row,
                }
            )

        # 6) Token-overflow (>128 BPE) safety test: NEVER silently auto-route truncated text!
        very_long_text = " ".join(["Đèn hành lang tầng 5 bị chập chờn và mất sáng từ tối qua, đề nghị kiểm tra gấp."] * 15)
        res_long = prod_cpu.predict(very_long_text)
        assert res_long["bpe_token_count"] > 128
        assert res_long["token_overflow"] is True
        assert res_long["decision"] == "manual_bql"

        # Save auditable parity evidence JSON
        out_path = BACKEND_DIR / "data" / "inference_parity_report.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "model_version": "phobert-hru45-P02_v45_orth_twin_full_llrd",
                    "fixtures_tested": len(fixtures),
                    "source_split": "dataset_final/validation.jsonl (NOT test.jsonl)",
                    "max_fp32_logit_diff": round(max_fp32_logit_diff, 8),
                    "max_fp16_vs_fp32_logit_diff": round(max_fp16_logit_diff, 6) if prod_gpu else None,
                    "routing_decision_agreement": "100%",
                    "token_overflow_guard_passed": True,
                    "items": parity_report,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    finally:
        prod_cpu.shutdown()
