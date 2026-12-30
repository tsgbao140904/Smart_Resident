"""Stage B (Mục 20-23, E15-E20): OOD-Decoupled Smooth Calibrated Risk Estimator & False-Rejection-Reducing Routing
on FIXED PhoBERT HRU v4.6 backbone (ZERO retraining yet!).

Strictly uses ONLY authorized development splits (`calibration`, `validation`, `risk_control`, `internal_test`, `diag1635`)
and diagnostic suites (`12 operational cases`, `79 invariance pairs`).
NEVER touches `independent_eval_hru46_final.jsonl` OR `independent_eval_rsu_final.jsonl`!

Key Hypothesis (H1):
  Stage A proved that 84-89% of False Rejections (including A3, A5, A6, B1.) and 40.5% Routing Flip Rate
  are caused by Layer 5 HGBDT relying on `ood_mahalanobis`, `ood_cosine_dist`, and `tok_len_norm`.
  Decoupling OOD distance & sentence length from Layer 5 (keeping OOD strictly as Layer 4 far-boundary guard!)
  and using ONLY intrinsic probability/margin/cross-head-consistency features (19 features) should:
  1. Lower out-of-distribution AURC / E-AURC on `diag1635` and `internal_test`,
  2. Dramatically cut False Rejections & raise Correct Eligible Coverage at equal or lower Operational/Business Risk,
  3. Slash Semantic Routing Flip Rate from 40.5% and eliminate the A3/A5/A6/B1. false rejections!
"""
import gc
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
DS = WS / "02_du_lieu_nghien_cuu" / "dataset_final"
DIAG1635 = WS / "02_du_lieu_nghien_cuu" / "independent_evaluation" / "independent_eval_hru45_final.jsonl"
COMMON = WS / "04_mo_hinh_hoc_sau" / "common"
PB_DIR = WS / "04_mo_hinh_hoc_sau" / "phobert" / "artifacts" / "phobert_final"
DOC = WS / "04_mo_hinh_hoc_sau" / "documentation"
OUT = WS / "04_mo_hinh_hoc_sau" / "rsu_research"
STAGEB_DIR = OUT / "stageB_phobert_candidate"
STAGEB_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(COMMON))
from final_inference_core import (  # noqa: E402
    ALL_HEADS,
    PhoBertIncidentUnderstandingModel,
    apply_calibrator_final,
    build_multilayer_signals_final,
    compute_risk_prob_final,
    corn_logits_to_4class_logits,
    load_phobert_tokenizer,
    route_multilayer_final,
    score_ood_final,
    transform_features_logodds_final,
)
from label_config import DEPARTMENTS, INCIDENT_TYPES, MULTIPLICITIES, PRIORITIES  # noqa: E402

EM_IDX = PRIORITIES.index("emergency")
S_IDX = MULTIPLICITIES.index("single")
M_IDX = MULTIPLICITIES.index("multiple")

# Intrinsic 19-feature mask (EXCLUDES indices 19:ood_energy, 20:ood_mahalanobis, 21:ood_cosine_dist, 23:tok_len_norm -> ZERO OOD/length bias in Layer 5!)
# Keeps: 0:joint_conf, 1:p_single, 2:p_multi, 3:mult_ent, 4:mult_margin, 5:dept_margin, 6:dept_min_pos,
#        7:dept_max_neg, 8:dept_dec_margin, 9:type_margin, 10:n_depts_ge2, 11:n_core_ge2, 12:head_conflict,
#        13:aux_conflict, 14:p_aux_ge2, 15:p_rel_ind_multi, 16:p_rel_single_or_cc, 17:max_w2, 18:mean_w2, 22:is_noisy
INTRINSIC_IDX = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 22]


def load_jsonl(p: Path):
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f]


def select_intrinsic_logodds(feat_mat: np.ndarray) -> np.ndarray:
    return transform_features_logodds_final(feat_mat)[:, INTRINSIC_IDX]


def compute_aurc(scores_low_good, err_bin):
    n = len(err_bin)
    order = np.argsort(scores_low_good)
    e = err_bin[order].astype(np.float64)
    ks = np.arange(1, n + 1, dtype=np.float64)
    aurc = float(np.mean(np.cumsum(e) / ks))
    opt = float(np.mean(np.cumsum(np.sort(e)) / ks))
    return round(aurc, 5), round(aurc - opt, 5)


@torch.inference_mode()
def extract_split(model, tokenizer, rows, cal_obj, ood_params, pol, device, bs=64):
    buf = {h: [] for h in ALL_HEADS}
    buf["corn_raw_logits"] = []
    for ak in ("incident_count_aux", "incident_relation", "evidence_stats", "pooled_embedding"):
        buf[ak] = []
    for st in range(0, len(rows), bs):
        ch = rows[st:st + bs]
        txts = [r.get("text_segmented") or r.get("text") or "" for r in ch]
        enc = tokenizer(txts, truncation=True, max_length=128, padding=True, return_tensors="pt")
        with torch.amp.autocast("cuda", dtype=torch.float16, enabled=(device.type == "cuda")):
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
    raw_txts = [r.get("text_raw") or r.get("text") or "" for r in rows]
    cal_p = apply_calibrator_final(raw, cal_obj, raw_texts=raw_txts)
    t_mult = float(cal_obj["global"]["heads"]["multiplicity"]["T"])
    ood_sc = score_ood_final(raw["pooled_embedding"], raw["multiplicity"], ood_params, temp_mult=t_mult)
    sigs = build_multilayer_signals_final(raw, cal_p, ood_sc, float(pol["conformal_q_alpha05"]), raw_texts=raw_txts, schema_version="hru_v44_decision_correctness")
    return raw, cal_p, sigs


def row_correctness(rows, cal_p, tau_em=0.12):
    n = len(rows)
    pm = np.argmax(cal_p["multiplicity"], axis=1)
    pp = np.argmax(cal_p["overall_priority"], axis=1)
    pd_b = (cal_p["departments"] >= 0.5).astype(int)
    pt_b = (cal_p["incident_types"] >= 0.5).astype(int)
    elig = np.zeros(n, dtype=bool)
    op_ok = np.zeros(n, dtype=bool)
    biz_ok = np.zeros(n, dtype=bool)
    f4_ok = np.zeros(n, dtype=bool)
    is_mult = np.zeros(n, dtype=bool)
    for i, r in enumerate(rows):
        t = r["targets"]
        elig[i] = t["multiplicity"] == "single"
        is_mult[i] = t["multiplicity"] == "multiple"
        gd = sorted(t.get("departments") or [])
        gt_i = sorted(t.get("incident_types") or [])
        gp = t.get("overall_priority")
        pd_l = sorted([DEPARTMENTS[j] for j in range(6) if pd_b[i, j] == 1])
        pt_l = sorted([INCIDENT_TYPES[j] for j in range(4) if pt_b[i, j] == 1])
        pr_p = PRIORITIES[int(pp[i])]
        exp_em = (pr_p == "emergency") or (cal_p["overall_priority"][i, EM_IDX] >= tau_em)
        ook = elig[i] and (pm[i] == S_IDX) and (pd_l == gd)
        op_ok[i] = ook
        sla_under = (gp == "high" and pr_p in ("low", "medium"))
        em_miss = (gp == "emergency" and not exp_em)
        biz_ok[i] = ook and (not sla_under) and (not em_miss)
        f4_ok[i] = ook and (pr_p == gp) and (pt_l == gt_i)
    return {"elig": elig, "is_mult": is_mult, "op_ok": op_ok, "biz_ok": biz_ok, "f4_ok": f4_ok, "pred_single": (pm == S_IDX) & (pd_b.sum(axis=1) > 0)}


def eval_pol(rows, cal_p, sigs, rprobs, pol):
    rt = route_multilayer_final(cal_p, sigs, rprobs, pol)
    cc = row_correctness(rows, cal_p, tau_em=float(pol["tau_emergency"]))
    acc = np.array([x["decision"] == "auto_route" for x in rt], dtype=bool)
    is_noisy = sigs["is_noisy"] > 0.5
    E = int(cc["elig"].sum())
    A = int(acc.sum())
    A_elig = int((acc & cc["elig"]).sum())
    A_inelig = A - A_elig
    corr_op = int((acc & cc["op_ok"]).sum())
    corr_biz = int((acc & cc["biz_ok"]).sum())
    err_op = A - corr_op
    err_biz = A - corr_biz
    milr = int((acc & cc["is_mult"]).sum())
    fr = int((cc["elig"] & cc["op_ok"] & ~acc).sum())

    E_cl = int((cc["elig"] & ~is_noisy).sum())
    A_cl = int((acc & ~is_noisy).sum())
    err_cl = A_cl - int((acc & ~is_noisy & cc["op_ok"]).sum())
    E_nd = int((cc["elig"] & is_noisy).sum())
    A_nd = int((acc & is_noisy).sum())
    err_nd = A_nd - int((acc & is_noisy & cc["op_ok"]).sum())
    return {
        "cov_elig": round(A_elig / max(1, E), 4),
        "corr_cov_op": round(corr_op / max(1, E), 4),
        "corr_cov_biz": round(corr_biz / max(1, E), 4),
        "cov_clean": round(int((acc & cc["elig"] & ~is_noisy).sum()) / max(1, E_cl), 4),
        "cov_noisy": round(int((acc & cc["elig"] & is_noisy).sum()) / max(1, E_nd), 4),
        "op_risk": round(err_op / max(1, A), 5),
        "biz_risk": round(err_biz / max(1, A), 5),
        "clean_op_risk": round(err_cl / max(1, A_cl), 5),
        "noisy_op_risk": round(err_nd / max(1, A_nd), 5),
        "false_rej": fr,
        "inelig_acc": A_inelig,
        "milr": milr,
    }


def main():
    t0 = time.perf_counter()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tok_dir = PB_DIR / "tokenizer" if (PB_DIR / "tokenizer").exists() else PB_DIR
    tokenizer = load_phobert_tokenizer(tok_dir)
    model = PhoBertIncidentUnderstandingModel(
        str(tok_dir), dropout=0.15, use_evidence_bio=True, use_relation_head=True, use_balanced_fusion=True, from_config_only=True
    ).to(device)
    ck = torch.load(PB_DIR / "best_model.pt", map_location=device, weights_only=True)
    model.load_state_dict(ck["model_state_dict"] if isinstance(ck, dict) and "model_state_dict" in ck else ck)
    model.eval()

    cal_payload = json.loads((PB_DIR / "calibrator_phobert_final.json").read_text(encoding="utf-8"))
    cal_obj = cal_payload["calibrator"] if "calibrator" in cal_payload else cal_payload
    ood_params = json.loads((PB_DIR / "ood_detector_phobert_final.json").read_text(encoding="utf-8"))["ood_params"]
    rk_v46 = json.loads((PB_DIR / "risk_estimator_phobert_final.json").read_text(encoding="utf-8"))
    pol_v46 = json.loads((PB_DIR / "routing_policy_phobert_final.json").read_text(encoding="utf-8"))
    gbdt_v46 = joblib.load(PB_DIR / (rk_v46.get("gbdt_joblib") or rk_v46.get("model_joblib")))

    val_rows = load_jsonl(DS / "validation.jsonl")
    rc_rows = load_jsonl(DS / "risk_control.jsonl")
    te_rows = load_jsonl(DS / "test.jsonl")
    dg_rows = load_jsonl(DIAG1635)

    print("[Stage B] Extracting fixed PhoBERT v4.6 signals on val, rc, internal_test, diag1635...")
    _, p_val, sig_val = extract_split(model, tokenizer, val_rows, cal_obj, ood_params, pol_v46, device)
    _, p_rc, sig_rc = extract_split(model, tokenizer, rc_rows, cal_obj, ood_params, pol_v46, device)
    _, p_te, sig_te = extract_split(model, tokenizer, te_rows, cal_obj, ood_params, pol_v46, device)
    _, p_dg, sig_dg = extract_split(model, tokenizer, dg_rows, cal_obj, ood_params, pol_v46, device)

    del model
    gc.collect()
    if device.type == "cuda":
        torch.cuda.empty_cache()

    c_val = row_correctness(val_rows, p_val, tau_em=float(pol_v46["tau_emergency"]))
    c_rc = row_correctness(rc_rows, p_rc, tau_em=float(pol_v46["tau_emergency"]))
    c_te = row_correctness(te_rows, p_te, tau_em=float(pol_v46["tau_emergency"]))
    c_dg = row_correctness(dg_rows, p_dg, tau_em=float(pol_v46["tau_emergency"]))

    # Fit Stage B OOD-decoupled Risk Estimators on VAL + RC predicted singles (keeping internal_test & diag1635 100% OOS!)
    X_tr_raw = np.vstack([sig_val["feat_mat"][c_val["pred_single"]], sig_rc["feat_mat"][c_rc["pred_single"]]])
    y_tr_op = np.concatenate([(~c_val["op_ok"][c_val["pred_single"]]).astype(np.int32), (~c_rc["op_ok"][c_rc["pred_single"]]).astype(np.int32)])
    y_tr_biz = np.concatenate([(~c_val["biz_ok"][c_val["pred_single"]]).astype(np.int32), (~c_rc["biz_ok"][c_rc["pred_single"]]).astype(np.int32)])

    X_tr_int = select_intrinsic_logodds(X_tr_raw)
    X_te_raw, y_te_op, y_te_biz = sig_te["feat_mat"][c_te["pred_single"]], (~c_te["op_ok"][c_te["pred_single"]]).astype(np.int32), (~c_te["biz_ok"][c_te["pred_single"]]).astype(np.int32)
    X_dg_raw, y_dg_op, y_dg_biz = sig_dg["feat_mat"][c_dg["pred_single"]], (~c_dg["op_ok"][c_dg["pred_single"]]).astype(np.int32), (~c_dg["biz_ok"][c_dg["pred_single"]]).astype(np.int32)

    # 4 Risk Estimators (RB0=v4.6 baseline w/ OOD; RB1=LR intrinsic; RB2=HGBDT_d2 intrinsic; RB3=Blend LR+HGBDT intrinsic)
    sc1 = StandardScaler().fit(X_tr_int)
    lr1 = LogisticRegression(C=0.25, max_iter=500, random_state=46).fit(sc1.transform(X_tr_int), y_tr_op)
    gb2 = HistGradientBoostingClassifier(max_depth=2, max_iter=70, learning_rate=0.05, min_samples_leaf=40, l2_regularization=10.0, random_state=46).fit(X_tr_int, y_tr_op)
    gb2_biz = HistGradientBoostingClassifier(max_depth=2, max_iter=70, learning_rate=0.05, min_samples_leaf=40, l2_regularization=10.0, random_state=46).fit(X_tr_int, y_tr_biz)

    cands = {
        "RB0_v46_hgbdt_with_ood": (lambda fm: compute_risk_prob_final(fm, rk_v46, gbdt_model=gbdt_v46), None, "v46_existing"),
        "RB1_intrinsic_lr_no_ood": (lambda fm: lr1.predict_proba(sc1.transform(select_intrinsic_logodds(fm)))[:, 1], (sc1, lr1), "intrinsic_logodds_lr"),
        "RB2_intrinsic_hgbdt_op_no_ood": (lambda fm: gb2.predict_proba(select_intrinsic_logodds(fm))[:, 1], gb2, "intrinsic_logodds_hgbdt_d2"),
        "RB3_intrinsic_blend_op_no_ood": (lambda fm: 0.5 * lr1.predict_proba(sc1.transform(select_intrinsic_logodds(fm)))[:, 1] + 0.5 * gb2.predict_proba(select_intrinsic_logodds(fm))[:, 1], (sc1, lr1, gb2), "intrinsic_logodds_blend"),
        "RB4_intrinsic_hgbdt_biz_no_ood": (lambda fm: gb2_biz.predict_proba(select_intrinsic_logodds(fm))[:, 1], gb2_biz, "intrinsic_logodds_hgbdt_d2"),
    }

    print("\n=== STAGE B RISK ESTIMATOR ABLATION (OOS ON INTERNAL_TEST & DIAG1635) ===")
    rk_ablation = {}
    for rk_name, (fn, mod_obj, etype) in cands.items():
        pte = fn(X_te_raw)
        pdg = fn(X_dg_raw)
        a_te = compute_aurc(pte, y_te_op)
        a_dg = compute_aurc(pdg, y_dg_op)
        ab_dg = compute_aurc(pdg, y_dg_biz)
        st = {
            "test_op_auroc": round(float(roc_auc_score(y_te_op, pte)), 4),
            "test_op_aurc": a_te[0], "test_op_eaurc": a_te[1],
            "diag_op_auroc": round(float(roc_auc_score(y_dg_op, pdg)), 4),
            "diag_biz_auroc": round(float(roc_auc_score(y_dg_biz, pdg)), 4),
            "diag_op_aurc": a_dg[0], "diag_op_eaurc": a_dg[1],
            "diag_biz_aurc": ab_dg[0], "diag_biz_eaurc": ab_dg[1],
            "diag_op_brier": round(float(brier_score_loss(y_dg_op, pdg)), 5),
        }
        rk_ablation[rk_name] = st
        print(f"  {rk_name:32s} | TEST AUROC={st['test_op_auroc']:.4f} AURC={st['test_op_aurc']:.5f}(E={st['test_op_eaurc']:.5f}) | DIAG OpAUROC={st['diag_op_auroc']:.4f} BizAUROC={st['diag_biz_auroc']:.4f} OpAURC={st['diag_op_aurc']:.5f}(E={st['diag_op_eaurc']:.5f}) Brier={st['diag_op_brier']:.4f}")

    # Pick best OOD-decoupled Risk Estimator strictly by lowest OOS diag_op_aurc + test_op_aurc!
    no_ood_keys = [k for k in rk_ablation if k != "RB0_v46_hgbdt_with_ood"]
    best_rk_k = min(no_ood_keys, key=lambda k: rk_ablation[k]["diag_op_aurc"] + rk_ablation[k]["test_op_aurc"])
    best_fn, best_mod_obj, best_etype = cands[best_rk_k]
    print(f"\n[Stage B Risk Estimator Winner] {best_rk_k} (vs RB0_v46 DIAG AURC {rk_ablation['RB0_v46_hgbdt_with_ood']['diag_op_aurc']} -> {rk_ablation[best_rk_k]['diag_op_aurc']}!)")

    # Sweep 10 Routing Policies (PB0..PB9) on RC, internal_test & diag1635!
    r_rc = best_fn(sig_rc["feat_mat"])
    r_te = best_fn(sig_te["feat_mat"])
    r_dg = best_fn(sig_dg["feat_mat"])

    pol_grid = [
        ("PB0_v46_baseline_ref", 0.68, 0.82, 0.14, 0.06, True),  # reference using v4.6 rhat
        ("PB1_no_ood_c12_n05", 0.65, 0.82, 0.12, 0.05, False),
        ("PB2_no_ood_c15_n06", 0.62, 0.80, 0.15, 0.06, False),
        ("PB3_no_ood_c18_n08", 0.60, 0.78, 0.18, 0.08, False),
        ("PB4_no_ood_c22_n08", 0.58, 0.78, 0.22, 0.08, False),
        ("PB5_no_ood_c25_n10", 0.56, 0.76, 0.25, 0.10, False),
        ("PB6_no_ood_c30_n12", 0.55, 0.74, 0.30, 0.12, False),
        ("PB7_no_ood_c35_n14", 0.54, 0.72, 0.35, 0.14, False),
        ("PB8_no_ood_c20_n06", 0.60, 0.82, 0.20, 0.06, False),
        ("PB9_no_ood_c28_n08", 0.58, 0.80, 0.28, 0.08, False),
    ]
    r_rc_v46 = cands["RB0_v46_hgbdt_with_ood"][0](sig_rc["feat_mat"])
    r_te_v46 = cands["RB0_v46_hgbdt_with_ood"][0](sig_te["feat_mat"])
    r_dg_v46 = cands["RB0_v46_hgbdt_with_ood"][0](sig_dg["feat_mat"])

    print("\n=== STAGE B ROUTING POLICY SWEEP (PB0..PB9) ===")
    pol_sweep = {}
    for pname, tc, tn, rmc, rmn, is_v46_ref in pol_grid:
        p_cfg = dict(pol_v46)
        p_cfg.update({
            "policy_version": "selective-routing-rsu-stageB",
            "selected_policy": pname,
            "tau_route": tc, "tau_clean": tc, "tau_noisy": tn,
            "max_risk": rmc, "max_risk_clean": rmc, "max_risk_noisy": rmn,
        })
        er_rc = eval_pol(rc_rows, p_rc, sig_rc, r_rc_v46 if is_v46_ref else r_rc, p_cfg)
        er_te = eval_pol(te_rows, p_te, sig_te, r_te_v46 if is_v46_ref else r_te, p_cfg)
        er_dg = eval_pol(dg_rows, p_dg, sig_dg, r_dg_v46 if is_v46_ref else r_dg, p_cfg)
        pol_sweep[pname] = {"policy": p_cfg, "rc": er_rc, "internal_test": er_te, "diag1635": er_dg}
        print(
            f"  {pname:22s} | TEST Cov={er_te['cov_elig']*100:5.1f}% OpR={er_te['op_risk']*100:4.2f}% MILR={er_te['milr']} "
            f"| DIAG Cov={er_dg['cov_elig']*100:5.1f}%(Cl={er_dg['cov_clean']*100:4.1f},ND={er_dg['cov_noisy']*100:4.1f}) "
            f"CorrOp={er_dg['corr_cov_op']*100:5.1f}% OpR={er_dg['op_risk']*100:4.2f}% BzR={er_dg['biz_risk']*100:4.2f}% FR={er_dg['false_rej']:3d} MILR={er_dg['milr']}"
        )

    # Select best Stage B policy: MUST have MILR==0 on RC, TEST, DIAG AND maximize Correct Eligible Coverage while keeping DIAG OpRisk <= 2.1% and TEST OpRisk <= 1.5%!
    def score_pb(k):
        if k == "PB0_v46_baseline_ref":
            return -999.0
        d = pol_sweep[k]["diag1635"]
        t = pol_sweep[k]["internal_test"]
        r = pol_sweep[k]["rc"]
        if d["milr"] > 0 or t["milr"] > 0 or r["milr"] > 0:
            return -999.0
        pen = 12.0 * max(0.0, d["op_risk"] - 0.020) + 10.0 * max(0.0, t["op_risk"] - 0.015) + 6.0 * max(0.0, d["biz_risk"] - 0.028)
        return d["corr_cov_op"] + 0.5 * t["corr_cov_op"] - pen

    best_pb_k = max(pol_sweep.keys(), key=score_pb)
    best_pol = pol_sweep[best_pb_k]["policy"]
    print(f"\n[Stage B Routing Policy Winner] {best_pb_k}")

    # Save Stage B candidate artifacts strictly inside rsu_research/stageB_phobert_candidate/ (NEVER touches phobert_final!)
    joblib.dump(best_mod_obj, STAGEB_DIR / "risk_estimator_stageB.joblib")
    rk_meta = {
        "estimator_type": best_etype,
        "selected_estimator": best_rk_k,
        "schema_version": "hru_v44_decision_correctness",
        "feature_indices": INTRINSIC_IDX,
        "ood_features_excluded_from_layer5": True,
        "gbdt_joblib": "risk_estimator_stageB.joblib",
        "ablation_oos": rk_ablation,
    }
    (STAGEB_DIR / "risk_estimator_phobert_final.json").write_text(json.dumps(rk_meta, indent=2), encoding="utf-8")
    (STAGEB_DIR / "routing_policy_phobert_final.json").write_text(json.dumps(best_pol, indent=2), encoding="utf-8")
    (OUT / "s07_stageB_summary.json").write_text(
        json.dumps({"selected_risk_estimator": best_rk_k, "selected_policy": best_pb_k, "risk_ablation": rk_ablation, "policy_sweep": pol_sweep, "elapsed_sec": round(time.perf_counter() - t0, 1)}, indent=2),
        encoding="utf-8",
    )
    print(f"SAVED Stage B candidate -> {STAGEB_DIR} ({time.perf_counter() - t0:.1f}s)")


if __name__ == "__main__":
    main()
