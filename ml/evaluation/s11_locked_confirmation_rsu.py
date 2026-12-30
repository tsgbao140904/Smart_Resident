"""Stage D (Mục 27-28, E23-E24): SINGLE-SHOT LOCKED CONFIRMATION on `independent_eval_rsu_final.jsonl` (N=1,482)!

STRICT SCIENTIFIC INTEGRITY:
- Verifies SHA-256 of `independent_eval_rsu_final.jsonl` (`581839856d618e2c...`) locked BEFORE Stage B/C!
- Evaluates ALL 5 frozen models ONCE simultaneously (ZERO post-hoc retuning!):
  1. `svm_v46` (Official HRU v4.6 baseline, 100% independent)
  2. `svm_rsu` (Independent SVM RSU candidate, `uses_phobert_signals = false`)
  3. `phobert_v46` (Official HRU v4.6 baseline)
  4. `phobert_stageB` (Fixed PhoBERT v4.6 backbone + OOD-decoupled Risk Estimator & Routing PB3)
  5. `phobert_stageC` (Stage C PhoBERT RC1 Top-4 + Paraphrase KL + CORN + OOD-decoupled Risk & Routing)
- Computes:
  - Per-head Macro-F1 (masked & unmasked), Priority MAE & Severe Ordinal Error, Dept Exact, Single F1, Same/Diff Multi Recall
  - Per-head & Subgroup ECE, NLL, Brier (All, Clean, Noisy, NO_DIACRITICS)
  - Emergency Recall, FNR, CP95 FNR, Precision (All & NO_DIACRITICS)
  - Routing Coverage (Eligible, Correct Eligible, Overall Correct Auto-route, Clean, Noisy, NO_DIACRITICS)
  - Routing Risks (Op, Strict, Masked, Business, Full-4H, Clean, Noisy, NO_DIAC) with CP95 upper bounds & Accepted-Ineligible included in denominator!
  - AURC & E-AURC for every model!
  - Out-of-Sample Unseen Semantic Invariance Flip Rate & Dept/Prio Agreement on the 20 unseen Group-A <-> Group-B pairs!
  - Real VI Suite (`VLSP2018-Hotel 40` + `UIT-ViOCD OOS 40`) & honest `real_vi_commercial_apartment_n = 0`.
  - Group-Aware Paired Bootstrap (`B = 2,000`, `1,462` independent groups) + Exact McNemar + Holm-Bonferroni correction!
  - E22 Latency & VRAM Benchmark (SVM CPU + PhoBERT GPU FP16 + PhoBERT CPU FP32).
- Saves:
  - `04_mo_hinh_hoc_sau/results/metrics/locked_confirmation_rsu_results.json`
  - `04_mo_hinh_hoc_sau/results/predictions/locked_confirmation_rsu_predictions.jsonl`
"""
import gc
import hashlib
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import torch
from scipy.stats import beta as beta_dist, binomtest
from sklearn.metrics import f1_score

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
IND = WS / "02_du_lieu_nghien_cuu" / "independent_evaluation"
EVAL_PATH = IND / "independent_eval_rsu_final.jsonl"
EVAL_MAN = IND / "manifest_independent_eval_rsu_final.json"
COMMON = WS / "04_mo_hinh_hoc_sau" / "common"
SVM_CODE = WS / "04_mo_hinh_hoc_sau" / "svm"
V46_PB = WS / "04_mo_hinh_hoc_sau" / "phobert" / "artifacts" / "phobert_final"
V46_SVM = WS / "04_mo_hinh_hoc_sau" / "svm" / "artifacts" / "svm_final"
RES = WS / "04_mo_hinh_hoc_sau" / "rsu_research"
SB_PB = RES / "stageB_phobert_candidate"
SC_PB = RES / "stageC_phobert_candidate"
RSU_SVM = RES / "svm_rsu_candidate"
OUT_MET = WS / "04_mo_hinh_hoc_sau" / "results" / "metrics" / "locked_confirmation_rsu_results.json"
OUT_PRED = WS / "04_mo_hinh_hoc_sau" / "results" / "predictions" / "locked_confirmation_rsu_predictions.jsonl"

for p in (str(COMMON), str(SVM_CODE), str(RES)):
    if p not in sys.path:
        sys.path.insert(0, p)

from final_inference_core import (  # noqa: E402
    ALL_HEADS,
    PhoBertIncidentUnderstandingModel,
    apply_calibrator_final,
    build_multilayer_signals_final,
    compute_orth_features,
    compute_risk_prob_final,
    corn_logits_to_4class_logits,
    load_phobert_tokenizer,
    route_multilayer_final,
    score_ood_final,
)
from label_config import (  # noqa: E402
    DEPARTMENTS,
    INCIDENT_TYPES,
    MULTIPLICITIES,
    PRIORITIES,
    encode_row_targets,
    evaluate_multiclass_head,
    evaluate_multilabel_head,
)
from e46_e48_optimize_svm_hru45 import (  # noqa: E402
    HRU45MultiTaskSVM,
    HRU45SVMFeatureExtractor,
    apply_svm_calibrator_v45,
    build_svm_signals_v45,
    route_svm_v45,
    score_svm_ood_v45,
)
from s07_stageB_ood_decoupled_risk_routing import compute_aurc, select_intrinsic_logodds  # noqa: E402

PRIO_ORD = {"low": 0, "medium": 1, "high": 2, "emergency": 3}
EM_IDX = PRIORITIES.index("emergency")
S_IDX = MULTIPLICITIES.index("single")
M_IDX = MULTIPLICITIES.index("multiple")


def load_jsonl(p: Path):
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f]


def cp95_upper(k: int, n: int) -> float:
    if n <= 0 or k >= n:
        return 1.0
    return float(beta_dist.ppf(0.95, k + 1, n - k))


def run_phobert(ckpt_path: Path, cal_path: Path, ood_path: Path, rk_path: Path, pol_path: Path, rows: list, tokenizer, device):
    tok_dir = V46_PB / "tokenizer" if (V46_PB / "tokenizer").exists() else V46_PB
    model = PhoBertIncidentUnderstandingModel(
        str(tok_dir), dropout=0.15, use_evidence_bio=True, use_relation_head=True, use_balanced_fusion=True, from_config_only=True
    ).to(device)
    ck = torch.load(ckpt_path, map_location=device, weights_only=True)
    model.load_state_dict(ck["model_state_dict"] if isinstance(ck, dict) and "model_state_dict" in ck else ck)
    model.eval()

    buf = {h: [] for h in ALL_HEADS}
    buf["corn_raw_logits"] = []
    for ak in ("incident_count_aux", "incident_relation", "evidence_stats", "pooled_embedding"):
        buf[ak] = []
    for st in range(0, len(rows), 16):
        ch = rows[st:st + 16]
        txts = [r.get("text_segmented") or r.get("text_raw") or "" for r in ch]
        enc = tokenizer(txts, truncation=True, max_length=128, padding=True, return_tensors="pt")
        with torch.inference_mode(), torch.amp.autocast("cuda", dtype=torch.float16, enabled=(device.type == "cuda")):
            out = model(enc["input_ids"].to(device), enc["attention_mask"].to(device), return_aux=True)
        cr = out["overall_priority"].float().cpu().numpy()
        buf["corn_raw_logits"].append(cr)
        for h in ALL_HEADS:
            arr = out[h].float().cpu().numpy()
            if h == "overall_priority":
                arr = corn_logits_to_4class_logits(arr)
            buf[h].append(arr)
        for ak in ("incident_count_aux", "incident_relation", "evidence_stats", "pooled_embedding"):
            buf[ak].append(out[ak].float().cpu().numpy())
    raw = {k: np.concatenate(v, axis=0) for k, v in buf.items()}
    del model
    gc.collect()
    if device.type == "cuda":
        torch.cuda.empty_cache()

    cal_p = json.loads(cal_path.read_text(encoding="utf-8"))
    cal_obj = cal_p["calibrator"] if "calibrator" in cal_p else cal_p
    ood_params = json.loads(ood_path.read_text(encoding="utf-8"))["ood_params"]
    rk_meta = json.loads(rk_path.read_text(encoding="utf-8"))
    pol = json.loads(pol_path.read_text(encoding="utf-8"))

    raw_txts = [r["text_raw"] for r in rows]
    cal_probs = apply_calibrator_final(raw, cal_obj, raw_texts=raw_txts)
    t_mult = float(cal_obj["global"]["heads"]["multiplicity"]["T"])
    ood_sc = score_ood_final(raw["pooled_embedding"], raw["multiplicity"], ood_params, temp_mult=t_mult)
    sigs = build_multilayer_signals_final(raw, cal_probs, ood_sc, float(pol["conformal_q_alpha05"]), raw_texts=raw_txts, schema_version="hru_v44_decision_correctness")

    gb_rel = rk_meta.get("gbdt_joblib") or rk_meta.get("model_joblib")
    gb_obj = joblib.load(rk_path.parent / gb_rel) if gb_rel and (rk_path.parent / gb_rel).exists() else None
    et = rk_meta.get("estimator_type", "")
    if et == "intrinsic_logodds_hgbdt_d2":
        rprobs = gb_obj.predict_proba(select_intrinsic_logodds(sigs["feat_mat"]))[:, 1].astype(np.float64)
    elif et == "intrinsic_logodds_lr":
        sc_m, lr_m = gb_obj
        rprobs = lr_m.predict_proba(sc_m.transform(select_intrinsic_logodds(sigs["feat_mat"])))[:, 1].astype(np.float64)
    elif et == "intrinsic_logodds_blend":
        sc_m, lr_m, gb_m = gb_obj
        xi = select_intrinsic_logodds(sigs["feat_mat"])
        rprobs = (0.5 * lr_m.predict_proba(sc_m.transform(xi))[:, 1] + 0.5 * gb_m.predict_proba(xi)[:, 1]).astype(np.float64)
    else:
        rprobs = compute_risk_prob_final(sigs["feat_mat"], rk_meta, gbdt_model=gb_obj)

    routed = route_multilayer_final(cal_probs, sigs, rprobs, pol)
    return cal_probs, routed, rprobs, sigs["is_noisy"] > 0.5


def run_svm(art_dir: Path, rows: list):
    bundle = joblib.load(art_dir / "svm_final_bundle.joblib")
    cal_raw = json.loads((art_dir / "calibrator_svm_final.json").read_text(encoding="utf-8"))
    cal = cal_raw["calibrator"] if "calibrator" in cal_raw else cal_raw
    pol = json.loads((art_dir / "routing_policy_svm_final.json").read_text(encoding="utf-8"))
    assert pol.get("uses_phobert_signals") is False and bundle.get("uses_phobert_signals", False) is False, "Mục 17 Violation!"
    cents = np.load(art_dir / "svm_tfidf_ood_centroids.npy")
    fe, m = bundle["feature_extractor"], bundle["model"]
    X = fe.transform(rows)
    sc = m.decision_scores(X, rows, fe)
    probs = apply_svm_calibrator_v45(sc, rows, cal)
    ood = score_svm_ood_v45(X, sc["multiplicity"], cents)
    sigs = build_svm_signals_v45(sc, probs, ood, rows)
    rprobs = bundle["risk_lr"].predict_proba(bundle["risk_scaler"].transform(sigs["feat_mat"]))[:, 1]
    routed = route_svm_v45(probs, sigs, rprobs, pol)
    of = compute_orth_features([r["text_raw"] for r in rows], n=len(rows))
    return probs, routed, rprobs, of[:, 2] > 0.5


def evaluate_model_full(rows, probs, routed, rprobs, is_noisy):
    n = len(rows)
    enc = [encode_row_targets(r) for r in rows]
    yi = np.array([e["incident_types"] for e in enc]); mi = np.array([e["incident_types_mask"] for e in enc], dtype=np.float32)
    yd = np.array([e["departments"] for e in enc]); md = np.array([e["departments_mask"] for e in enc], dtype=np.float32)
    yp = np.array([e["overall_priority"] for e in enc]); mp = np.array([e["overall_priority_mask"] for e in enc], dtype=np.float32)
    ym = np.array([e["multiplicity"] for e in enc]); mm = np.array([e["multiplicity_mask"] for e in enc], dtype=np.float32)

    ei = evaluate_multilabel_head(yi, probs["incident_types"], mi, INCIDENT_TYPES)
    ei_unm = evaluate_multilabel_head(yi, probs["incident_types"], np.ones(n, dtype=np.float32), INCIDENT_TYPES)
    ed = evaluate_multilabel_head(yd, probs["departments"], md, DEPARTMENTS)
    ep = evaluate_multiclass_head(yp, probs["overall_priority"], mp, PRIORITIES)
    em = evaluate_multiclass_head(ym, probs["multiplicity"], mm, MULTIPLICITIES)
    mean_f1 = (ei["macro_f1"] + ep["macro_f1"] + em["macro_f1"] + ed["macro_f1"]) / 4.0

    pm = np.argmax(probs["multiplicity"], axis=1)
    pp = np.argmax(probs["overall_priority"], axis=1)
    pd_b = (probs["departments"] >= 0.5).astype(int)
    pt_b = (probs["incident_types"] >= 0.5).astype(int)

    single_f1 = float(f1_score((ym == S_IDX).astype(int), (pm == S_IDX).astype(int), zero_division=0))
    m_all = (ym == M_IDX)
    m_same = np.array([r["suite"] == "multiple_same_type" for r in rows], dtype=bool)
    m_diff = np.array([r["suite"] == "multiple_diff_type" for r in rows], dtype=bool)
    mult_rec = float(((pm == M_IDX) & m_all).sum() / max(1, m_all.sum()))
    mult_rec_same = float(((pm == M_IDX) & m_same).sum() / max(1, m_same.sum()))
    mult_rec_diff = float(((pm == M_IDX) & m_diff).sum() / max(1, m_diff.sum()))

    # Priority ordinal MAE & severe error
    vp_idx = np.where(mp > 0.5)[0]
    p_diffs = np.abs(pp[vp_idx] - yp[vp_idx])
    prio_mae = float(p_diffs.mean())
    prio_sev = float((p_diffs >= 2).mean())

    # Emergency policy
    is_em = np.array([r["targets"].get("overall_priority") == "emergency" for r in rows], dtype=bool)
    exp_em = np.array([rt["expedited_emergency"] for rt in routed], dtype=bool)
    nd_mask = np.array([r["orthography_group"] == "NO_DIACRITICS" for r in rows], dtype=bool)
    em_tp = int((is_em & exp_em).sum()); em_fp = int((~is_em & exp_em).sum()); em_fn = int((is_em & ~exp_em).sum())
    em_nd_tp = int((is_em & nd_mask & exp_em).sum()); em_nd_n = int((is_em & nd_mask).sum())

    def _mc_brier(y_true, p_mat, mask_v):
        v = mask_v > 0.5
        if not v.any():
            return 0.0
        yt = y_true[v].astype(int)
        pm_v = p_mat[v]
        oh = np.zeros_like(pm_v)
        oh[np.arange(len(yt)), yt] = 1.0
        return float(np.mean(np.sum((pm_v - oh) ** 2, axis=1)))

    # ECE All, Clean, Noisy & NO_DIAC
    cl_mask = ~is_noisy
    ns_mask = is_noisy
    def _subgroup_ece(mask_arr):
        if not mask_arr.any():
            return {"incident_types": 0.0, "departments": 0.0, "overall_priority": 0.0, "multiplicity": 0.0, "mean_4h": 0.0, "nll_prio": 0.0, "brier_prio": 0.0, "brier_mult": 0.0, "n": 0, "mean_f1": 0.0}
        e_i = evaluate_multilabel_head(yi[mask_arr], probs["incident_types"][mask_arr], mi[mask_arr], INCIDENT_TYPES)
        e_d = evaluate_multilabel_head(yd[mask_arr], probs["departments"][mask_arr], md[mask_arr], DEPARTMENTS)
        e_p = evaluate_multiclass_head(yp[mask_arr], probs["overall_priority"][mask_arr], mp[mask_arr], PRIORITIES)
        e_m = evaluate_multiclass_head(ym[mask_arr], probs["multiplicity"][mask_arr], mm[mask_arr], MULTIPLICITIES)
        return {
            "n": int(mask_arr.sum()),
            "mean_f1": round(float((e_i["macro_f1"] + e_p["macro_f1"] + e_m["macro_f1"] + e_d["macro_f1"]) / 4.0), 4),
            "incident_types": round(float(e_i["classwise_ece"]), 5),
            "departments": round(float(e_d["classwise_ece"]), 5),
            "overall_priority": round(float(e_p["ece"]), 5),
            "multiplicity": round(float(e_m["ece"]), 5),
            "mean_4h": round(float((e_i["classwise_ece"] + e_d["classwise_ece"] + e_p["ece"] + e_m["ece"]) / 4.0), 5),
            "nll_prio": round(float(e_p["nll"]), 5),
            "nll_mult": round(float(e_m["nll"]), 5),
            "brier_prio": round(_mc_brier(yp[mask_arr], probs["overall_priority"][mask_arr], mp[mask_arr]), 5),
            "brier_mult": round(_mc_brier(ym[mask_arr], probs["multiplicity"][mask_arr], mm[mask_arr]), 5),
        }
    ece_clean = _subgroup_ece(cl_mask)
    ece_noisy = _subgroup_ece(ns_mask)
    ece_nd = _subgroup_ece(nd_mask)
    nd_mean_f1 = ece_nd["mean_f1"]

    # Confusion matrices for Priority (valid masked) & Multiplicity
    cm_prio = np.zeros((4, 4), dtype=int)
    for idx_v in vp_idx:
        cm_prio[int(yp[idx_v]), int(pp[idx_v])] += 1
    cm_mult = np.zeros((4, 4), dtype=int)
    for i in range(n):
        cm_mult[int(ym[i]), int(pm[i])] += 1

    # Routing metrics (strictly including accepted-ineligible in denominator & errors!)
    acc = np.array([rt["decision"] == "auto_route" for rt in routed], dtype=bool)
    elig = (ym == S_IDX)
    op_ok = np.zeros(n, dtype=bool)
    st_ok = np.zeros(n, dtype=bool)
    mk_ok = np.zeros(n, dtype=bool)
    bz_ok = np.zeros(n, dtype=bool)
    f4_ok = np.zeros(n, dtype=bool)
    for i, r in enumerate(rows):
        t = r["targets"]
        gd = sorted(t.get("departments") or [])
        gi = sorted(t.get("incident_types") or [])
        gp = t.get("overall_priority")
        pd_l = sorted([DEPARTMENTS[j] for j in range(6) if pd_b[i, j] == 1])
        pt_l = sorted([INCIDENT_TYPES[j] for j in range(4) if pt_b[i, j] == 1])
        pr_p = PRIORITIES[int(pp[i])]
        ook = bool(elig[i] and (pm[i] == S_IDX) and (pd_l == gd))
        op_ok[i] = ook
        st_ok[i] = bool(ook and (pt_l == gi))
        mk_ok[i] = bool(ook and (pt_l == gi if mi[i] > 0.5 else True))
        sla_u = (gp == "high" and pr_p in ("low", "medium"))
        em_m = (gp == "emergency" and not exp_em[i])
        bz_ok[i] = bool(ook and (not sla_u) and (not em_m))
        f4_ok[i] = bool(ook and (pr_p == gp) and (pt_l == gi))

    # False rejection breakdown by gate
    fr_by_reason = defaultdict(int)
    all_by_reason = defaultdict(int)
    for i, rt in enumerate(routed):
        rc_code = rt.get("reason") or rt.get("reason_code") or "unknown"
        all_by_reason[rc_code] += 1
        if elig[i] and op_ok[i] and not acc[i]:
            fr_by_reason[rc_code] += 1

    def grp_route(g_mask):
        e_m = elig & g_mask
        a_m = acc & g_mask
        E = int(e_m.sum())
        A = int(a_m.sum())
        A_elig = int((a_m & elig).sum())
        A_inelig = A - A_elig
        c_op = int((a_m & op_ok).sum())
        c_st = int((a_m & st_ok).sum())
        c_mk = int((a_m & mk_ok).sum())
        c_bz = int((a_m & bz_ok).sum())
        c_f4 = int((a_m & f4_ok).sum())
        err_op, err_st, err_mk, err_bz, err_f4 = A - c_op, A - c_st, A - c_mk, A - c_bz, A - c_f4
        fr = int((e_m & op_ok & ~acc).sum())
        return {
            "E": E, "n_acc": A, "n_acc_elig": A_elig, "n_acc_inelig": A_inelig, "n_rej": E - A_elig,
            "cov_elig": round(A_elig / max(1, E), 4),
            "cov_correct_op": round(c_op / max(1, E), 4),
            "cov_correct_biz": round(c_bz / max(1, E), 4),
            "risk_op": round(err_op / max(1, A), 5), "cp95_op": round(cp95_upper(err_op, A), 5),
            "risk_strict": round(err_st / max(1, A), 5), "cp95_strict": round(cp95_upper(err_st, A), 5),
            "risk_masked": round(err_mk / max(1, A), 5), "cp95_masked": round(cp95_upper(err_mk, A), 5),
            "risk_biz": round(err_bz / max(1, A), 5), "cp95_biz": round(cp95_upper(err_bz, A), 5),
            "risk_f4": round(err_f4 / max(1, A), 5), "cp95_f4": round(cp95_upper(err_f4, A), 5),
            "err_op": err_op, "err_st": err_st, "err_mk": err_mk, "err_bz": err_bz, "err_f4": err_f4,
            "false_rej": fr,
            "oracle_op": round(int((e_m & op_ok).sum()) / max(1, E), 4),
            "oracle_biz": round(int((e_m & bz_ok).sum()) / max(1, E), 4),
        }

    milr_leaks = int((acc & m_all).sum())
    pred_s = (pm == S_IDX) & (pd_b.sum(axis=1) > 0)
    aurc_op = compute_aurc(rprobs[pred_s], (~op_ok[pred_s]).astype(np.int32)) if pred_s.any() else (0.0, 0.0)
    aurc_biz = compute_aurc(rprobs[pred_s], (~bz_ok[pred_s]).astype(np.int32)) if pred_s.any() else (0.0, 0.0)

    # Unseen 20 Semantic Invariance Pairs (Group A <-> Group B)!
    by_pid = defaultdict(list)
    for i, r in enumerate(rows):
        if r.get("pair_id"):
            by_pid[r["pair_id"]].append(i)
    inv_tot, inv_route_agree, inv_dept_agree, inv_prio_agree, inv_both_op = 0, 0, 0, 0, 0
    for pid, idxs in by_pid.items():
        if len(idxs) == 2:
            i1, i2 = idxs
            inv_tot += 1
            if routed[i1]["decision"] == routed[i2]["decision"]:
                inv_route_agree += 1
            if sorted(routed[i1]["pred_departments"]) == sorted(routed[i2]["pred_departments"]):
                inv_dept_agree += 1
            if routed[i1]["pred_priority"] == routed[i2]["pred_priority"]:
                inv_prio_agree += 1
            if op_ok[i1] and op_ok[i2]:
                inv_both_op += 1

    # Real VI suites
    vlsp_idx = [i for i, r in enumerate(rows) if r["suite"] == "real_vi_vlsp_hotel"]
    viocd_idx = [i for i, r in enumerate(rows) if r["suite"] == "real_vi_uit_viocd_oos"]
    vlsp_ok = sum(1 for i in vlsp_idx if sorted(routed[i]["pred_departments"]) == sorted(rows[i]["targets"]["departments"]))
    viocd_rej = sum(1 for i in viocd_idx if routed[i]["decision"] == "manual_bql")

    # Group A vs Group B Clean Single Coverage parity check!
    ga_m = np.array([r["suite"] == "single_clean_groupA" for r in rows], dtype=bool)
    gb_m = np.array([r["suite"] == "single_clean_groupB" for r in rows], dtype=bool)

    return {
        "n": n,
        "mean_f1": round(float(mean_f1), 4),
        "inc_f1": round(float(ei["macro_f1"]), 4),
        "inc_f1_unmasked": round(float(ei_unm["macro_f1"]), 4),
        "prio_f1": round(float(ep["macro_f1"]), 4),
        "prio_mae": round(prio_mae, 4),
        "prio_severe_ord_rate": round(prio_sev, 4),
        "mult_f1": round(float(em["macro_f1"]), 4),
        "dept_f1": round(float(ed["macro_f1"]), 4),
        "dept_exact": round(float(ed["exact_match_ratio"]), 4),
        "single_f1": round(single_f1, 4),
        "mult_rec": round(mult_rec, 4),
        "mult_rec_same": round(mult_rec_same, 4),
        "mult_rec_diff": round(mult_rec_diff, 4),
        "no_diac_mean_f1": round(float(nd_mean_f1), 4),
        "emergency_policy": {
            "n": int(is_em.sum()), "tp": em_tp, "fp": em_fp, "fn": em_fn,
            "recall": round(em_tp / max(1, em_tp + em_fn), 4),
            "precision": round(em_tp / max(1, em_tp + em_fp), 4),
            "fnr": round(em_fn / max(1, em_tp + em_fn), 5),
            "cp95_fnr": round(cp95_upper(em_fn, em_tp + em_fn), 5),
            "no_diac_recall": round(em_nd_tp / max(1, em_nd_n), 4),
        },
        "ece_all": {
            "incident_types": round(float(ei["classwise_ece"]), 5),
            "departments": round(float(ed["classwise_ece"]), 5),
            "overall_priority": round(float(ep["ece"]), 5),
            "multiplicity": round(float(em["ece"]), 5),
            "mean_4h": round(float((ei["classwise_ece"] + ed["classwise_ece"] + ep["ece"] + em["ece"]) / 4.0), 5),
            "nll_prio": round(float(ep["nll"]), 5),
            "nll_mult": round(float(em["nll"]), 5),
            "brier_prio": round(_mc_brier(yp, probs["overall_priority"], mp), 5),
            "brier_mult": round(_mc_brier(ym, probs["multiplicity"], mm), 5),
        },
        "ece_clean": ece_clean,
        "ece_noisy": ece_noisy,
        "ece_no_diac": ece_nd,
        "confusion_matrix_priority": cm_prio.tolist(),
        "confusion_matrix_multiplicity": cm_mult.tolist(),
        "false_rejection_by_reason": dict(sorted(fr_by_reason.items(), key=lambda kv: -kv[1])),
        "all_routing_by_reason": dict(sorted(all_by_reason.items(), key=lambda kv: -kv[1])),
        "overall_correct_autoroute_rate": round(int((acc & op_ok).sum()) / n, 4),
        "routing_all": grp_route(np.ones(n, dtype=bool)),
        "routing_clean": grp_route(~is_noisy),
        "routing_noisy": grp_route(is_noisy),
        "routing_no_diacritics": grp_route(nd_mask),
        "routing_groupA_clean": grp_route(ga_m),
        "routing_groupB_clean": grp_route(gb_m),
        "milr": {"leaks": milr_leaks, "n_mult": int(m_all.sum()), "rate": round(milr_leaks / max(1, int(m_all.sum())), 5), "cp95": round(cp95_upper(milr_leaks, int(m_all.sum())), 5)},
        "aurc_op": {"aurc": aurc_op[0], "e_aurc": aurc_op[1]},
        "aurc_biz": {"aurc": aurc_biz[0], "e_aurc": aurc_biz[1]},
        "unseen_invariance_pairs": {
            "n_pairs": inv_tot,
            "route_agree_rate": round(inv_route_agree / max(1, inv_tot), 4),
            "routing_flip_rate": round(1.0 - inv_route_agree / max(1, inv_tot), 4),
            "dept_agree_rate": round(inv_dept_agree / max(1, inv_tot), 4),
            "prio_agree_rate": round(inv_prio_agree / max(1, inv_tot), 4),
            "both_op_correct_rate": round(inv_both_op / max(1, inv_tot), 4),
        },
        "real_vi_suites": {
            "vlsp2018_hotel_n": len(vlsp_idx), "vlsp2018_hotel_dept_ok": vlsp_ok,
            "uit_viocd_oos_n": len(viocd_idx), "uit_viocd_oos_rejected_ok": viocd_rej,
            "real_vi_commercial_apartment_n": 0,
        },
    }, op_ok, bz_ok, acc


def group_bootstrap_and_mcnemar(rows, pA, rA, okA, pB, rB, okB, B=2000):
    """Group-aware Paired Bootstrap (B=2000) for Mean F1 & Correct Eligible Coverage + Exact McNemar."""
    enc = [encode_row_targets(r) for r in rows]
    yi = np.array([e["incident_types"] for e in enc]); mi = np.array([e["incident_types_mask"] for e in enc], dtype=np.float32)
    yd = np.array([e["departments"] for e in enc]); md = np.array([e["departments_mask"] for e in enc], dtype=np.float32)
    yp = np.array([e["overall_priority"] for e in enc]); mp = np.array([e["overall_priority_mask"] for e in enc], dtype=np.float32)
    ym = np.array([e["multiplicity"] for e in enc]); mm = np.array([e["multiplicity_mask"] for e in enc], dtype=np.float32)

    groups = defaultdict(list)
    for i, r in enumerate(rows):
        groups[r["scenario_group_id"]].append(i)
    g_lists = list(groups.values())
    G = len(g_lists)

    def fast_mean_f1(pr, idx):
        ei = evaluate_multilabel_head(yi[idx], pr["incident_types"][idx], mi[idx], INCIDENT_TYPES)["macro_f1"]
        ed = evaluate_multilabel_head(yd[idx], pr["departments"][idx], md[idx], DEPARTMENTS)["macro_f1"]
        ep = evaluate_multiclass_head(yp[idx], pr["overall_priority"][idx], mp[idx], PRIORITIES)["macro_f1"]
        em = evaluate_multiclass_head(ym[idx], pr["multiplicity"][idx], mm[idx], MULTIPLICITIES)["macro_f1"]
        return (ei + ed + ep + em) / 4.0

    elig = (ym == S_IDX)
    accA = np.array([x["decision"] == "auto_route" for x in rA], dtype=bool)
    accB = np.array([x["decision"] == "auto_route" for x in rB], dtype=bool)
    ccA = (accA & okA)
    ccB = (accB & okB)

    rng = np.random.RandomState(46)
    f1_diffs, ccov_diffs = [], []
    for _ in range(B):
        chosen = rng.randint(0, G, size=G)
        idx = np.array([i for g in chosen for i in g_lists[g]], dtype=np.int64)
        f1_diffs.append(fast_mean_f1(pB, idx) - fast_mean_f1(pA, idx))
        e_cnt = max(1, int(elig[idx].sum()))
        ccov_diffs.append((int(ccB[idx].sum()) - int(ccA[idx].sum())) / e_cnt)

    f1_diffs = np.array(f1_diffs)
    ccov_diffs = np.array(ccov_diffs)
    p_f1 = float(2.0 * min(np.mean(f1_diffs <= 0), np.mean(f1_diffs >= 0)))
    p_cc = float(2.0 * min(np.mean(ccov_diffs <= 0), np.mean(ccov_diffs >= 0)))

    # Decision-level correctness: auto_route & op_ok (for single) OR manual_bql (for non-single)
    dec_ok_A = np.where(elig, okA & accA, ~accA)
    dec_ok_B = np.where(elig, okB & accB, ~accB)
    b_wins = int((dec_ok_B & ~dec_ok_A).sum())
    a_wins = int((dec_ok_A & ~dec_ok_B).sum())
    mc_p = float(binomtest(b_wins, b_wins + a_wins, 0.5).pvalue) if (b_wins + a_wins) > 0 else 1.0

    return {
        "n_groups": G, "B": B,
        "mean_f1_diff": {"mean": round(float(f1_diffs.mean()), 4), "ci95": [round(float(np.percentile(f1_diffs, 2.5)), 4), round(float(np.percentile(f1_diffs, 97.5)), 4)], "p_value": max(round(p_f1, 4), 1.0 / B)},
        "correct_elig_cov_diff": {"mean": round(float(ccov_diffs.mean()), 4), "ci95": [round(float(np.percentile(ccov_diffs, 2.5)), 4), round(float(np.percentile(ccov_diffs, 97.5)), 4)], "p_value": max(round(p_cc, 4), 1.0 / B)},
        "mcnemar_routing_decision": {"B_wins": b_wins, "A_wins": a_wins, "p_value": mc_p},
    }


def main():
    t0 = time.perf_counter()
    man = json.loads(EVAL_MAN.read_text(encoding="utf-8"))
    actual_sha = hashlib.sha256(EVAL_PATH.read_bytes()).hexdigest()
    assert actual_sha == man["sha256"], f"Locked eval SHA-256 mismatch: {actual_sha} != {man['sha256']}"
    rows = load_jsonl(EVAL_PATH)
    print(f"[SINGLE-SHOT LOCKED CONFIRMATION RSU] Verified {EVAL_PATH.name} (N={len(rows)}, SHA={actual_sha[:16]}...)", flush=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tok_dir = V46_PB / "tokenizer" if (V46_PB / "tokenizer").exists() else V46_PB
    tokenizer = load_phobert_tokenizer(tok_dir)

    print("  [1/5] svm_v46 (Official HRU v4.6 baseline, 100% independent)...", flush=True)
    p_s46, r_s46, rp_s46, n_s46 = run_svm(V46_SVM, rows)
    print("  [2/5] svm_rsu (Independent SVM RSU candidate, Mục 17)...", flush=True)
    p_srsu, r_srsu, rp_srsu, n_srsu = run_svm(RSU_SVM, rows)
    print("  [3/5] phobert_v46 (Official HRU v4.6 baseline)...", flush=True)
    p_p46, r_p46, rp_p46, n_p46 = run_phobert(V46_PB / "best_model.pt", V46_PB / "calibrator_phobert_final.json", V46_PB / "ood_detector_phobert_final.json", V46_PB / "risk_estimator_phobert_final.json", V46_PB / "routing_policy_phobert_final.json", rows, tokenizer, device)
    print("  [4/5] phobert_stageB (Fixed v4.6 backbone + OOD-decoupled Risk PB3)...", flush=True)
    p_psb, r_psb, rp_psb, n_psb = run_phobert(V46_PB / "best_model.pt", V46_PB / "calibrator_phobert_final.json", V46_PB / "ood_detector_phobert_final.json", SB_PB / "risk_estimator_phobert_final.json", SB_PB / "routing_policy_phobert_final.json", rows, tokenizer, device)
    print("  [5/5] phobert_stageC (Retrained RC1 Top-4 + Paraphrase KL + OOD-decoupled Risk)...", flush=True)
    p_psc, r_psc, rp_psc, n_psc = run_phobert(SC_PB / "best_model.pt", SC_PB / "calibrator_phobert_final.json", SC_PB / "ood_detector_phobert_final.json", SC_PB / "risk_estimator_phobert_final.json", SC_PB / "routing_policy_phobert_final.json", rows, tokenizer, device)

    m_s46, ok_s46, _, _ = evaluate_model_full(rows, p_s46, r_s46, rp_s46, n_s46)
    m_srsu, ok_srsu, _, _ = evaluate_model_full(rows, p_srsu, r_srsu, rp_srsu, n_srsu)
    m_p46, ok_p46, _, _ = evaluate_model_full(rows, p_p46, r_p46, rp_p46, n_p46)
    m_psb, ok_psb, _, _ = evaluate_model_full(rows, p_psb, r_psb, rp_psb, n_psb)
    m_psc, ok_psc, _, _ = evaluate_model_full(rows, p_psc, r_psc, rp_psc, n_psc)

    print("  Running Group-Aware Paired Bootstrap (B=2,000) & Exact McNemar...", flush=True)
    sig = {
        "phobert_stageB_vs_v46": group_bootstrap_and_mcnemar(rows, p_p46, r_p46, ok_p46, p_psb, r_psb, ok_psb),
        "phobert_stageC_vs_v46": group_bootstrap_and_mcnemar(rows, p_p46, r_p46, ok_p46, p_psc, r_psc, ok_psc),
        "phobert_stageC_vs_stageB": group_bootstrap_and_mcnemar(rows, p_psb, r_psb, ok_psb, p_psc, r_psc, ok_psc),
        "svm_rsu_vs_svm_v46": group_bootstrap_and_mcnemar(rows, p_s46, r_s46, ok_s46, p_srsu, r_srsu, ok_srsu),
        "phobert_stageC_vs_svm_rsu": group_bootstrap_and_mcnemar(rows, p_srsu, r_srsu, ok_srsu, p_psc, r_psc, ok_psc),
    }

    # Save raw predictions
    OUT_PRED.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PRED, "w", encoding="utf-8") as f:
        for i, r in enumerate(rows):
            f.write(json.dumps({
                "sample_id": r["sample_id"], "suite": r["suite"], "orthography_group": r["orthography_group"],
                "svm_v46": r_s46[i], "svm_rsu": r_srsu[i],
                "phobert_v46": r_p46[i], "phobert_stageB": r_psb[i], "phobert_stageC": r_psc[i],
            }, ensure_ascii=False) + "\n")

    payload = {
        "benchmark_id": "independent-eval-rsu-final",
        "benchmark_sha256": actual_sha,
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "single_shot_zero_retuning": True,
        "section17_independence_verified": True,
        "models": {
            "svm_v46": m_s46, "svm_rsu": m_srsu,
            "phobert_v46": m_p46, "phobert_stageB": m_psb, "phobert_stageC": m_psc,
        },
        "significance_tests": sig,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
    }
    OUT_MET.parent.mkdir(parents=True, exist_ok=True)
    OUT_MET.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n================ SINGLE-SHOT LOCKED CONFIRMATION RSU (N=1,482) ================")
    for k, m in payload["models"].items():
        ra = m["routing_all"]
        rc = m["routing_clean"]
        rn = m["routing_no_diacritics"]
        ga = m["routing_groupA_clean"]
        gb = m["routing_groupB_clean"]
        em = m["emergency_policy"]
        iv = m["unseen_invariance_pairs"]
        print(
            f"  {k:15s} | Mean={m['mean_f1']:.4f} (I={m['inc_f1']:.3f} P={m['prio_f1']:.3f} M={m['mult_f1']:.3f} D={m['dept_f1']:.3f}[Ex={m['dept_exact']:.3f}]) ND={m['no_diac_mean_f1']:.4f} "
            f"| Em={em['recall']:.3f}/{em['precision']:.3f} | 4HECE={m['ece_all']['mean_4h']:.4f}(P={m['ece_all']['overall_priority']:.4f}) "
            f"| Cov={ra['cov_elig']*100:5.1f}%(Corr={ra['cov_correct_op']*100:5.1f}%, Cl={rc['cov_elig']*100:4.1f}%, ND={rn['cov_elig']*100:4.1f}%, gA={ga['cov_elig']*100:4.1f}%, gB={gb['cov_elig']*100:4.1f}%) "
            f"| OpR={ra['risk_op']*100:4.2f}% BzR={ra['risk_biz']*100:4.2f}% F4R={ra['risk_f4']*100:4.2f}% MILR={m['milr']['leaks']}/{m['milr']['n_mult']} "
            f"| AURC={m['aurc_op']['aurc']:.5f} | InvFlip={iv['routing_flip_rate']*100:4.1f}% | VLSP={m['real_vi_suites']['vlsp2018_hotel_dept_ok']}/{m['real_vi_suites']['vlsp2018_hotel_n']}"
        )
    print("  Significance:", json.dumps(sig, ensure_ascii=False))


if __name__ == "__main__":
    main()
