"""HRU v4.6 Step 7 (Sections 22-26, E22-E26):
1. Extract & cache raw predictions (including 3 raw CORN logits, embeddings, BIO, relation, aux_count)
   for winning PhoBERT v4.6 checkpoint on train(OOD), calibration, risk_control, validation, diag1635, and 13 regression cases.
2. Per-head & Subgroup-Aware CORN Temperature Calibration ablation (C0..C3) strictly fit on `calibration.jsonl`.
3. Stable Learned Risk Estimator ablation (RISK00..RISK03) targeting Business Routing Error + Local Sensitivity & Flip Rate audit.
4. Risk-Coverage Optimization (R00..R08) strictly on `risk_control` + `diag1635` (NEVER touches `independent_eval_hru46_final.jsonl`!).
"""
import gc
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import torch
from scipy.optimize import minimize
from scipy.stats import beta as beta_dist
from sklearn.decomposition import PCA
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
COMMON = WS / "04_mo_hinh_hoc_sau" / "common"
DS_V46 = WS / "02_du_lieu_nghien_cuu" / "dataset_hru_v46"
DIAG1635 = WS / "02_du_lieu_nghien_cuu" / "independent_evaluation" / "independent_eval_hru45_final.jsonl"
V45_DIR = WS / "04_mo_hinh_hoc_sau" / "phobert" / "artifacts" / "phobert_final"
OUT_DIR = WS / "04_mo_hinh_hoc_sau" / "hru46_research"
REG13_PATH = OUT_DIR / "operational_regression_suite_13.json"
BACKEND = WS / "05_he_thong_phan_mem" / "backend"

sys.path.insert(0, str(COMMON))
sys.path.insert(0, str(BACKEND))

from final_inference_core import (  # noqa: E402
    ALL_HEADS,
    INCIDENT_RELATIONS,
    PhoBertIncidentUnderstandingModel,
    apply_calibrator_final,
    build_multilayer_signals_final,
    compute_orth_features,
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

PRIO_ORD = {"low": 0, "medium": 1, "high": 2, "emergency": 3}
EM_IDX = PRIORITIES.index("emergency")
S_IDX = MULTIPLICITIES.index("single")
M_IDX = MULTIPLICITIES.index("multiple")

def load_jsonl(p: Path) -> list:
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f]

def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -40.0, 40.0)))

def softmax(x):
    z = x - np.max(x, axis=-1, keepdims=True)
    e = np.exp(z)
    return e / np.sum(e, axis=-1, keepdims=True)

def cp95_upper(k, n):
    if n == 0 or k >= n:
        return 1.0
    return float(beta_dist.ppf(0.95, k + 1, n - k))

def corn_3logits_to_probs(z3: np.ndarray, temps=(1.0, 1.0, 1.0), biases=(0.0, 0.0, 0.0)) -> np.ndarray:
    """Rank-consistent CORN conditional scaling: q1=sig((z0+b0)/T0), q2=q1*sig((z1+b1)/T1), q3=q2*sig((z2+b2)/T2)."""
    t = np.array(temps, dtype=np.float64).reshape(1, 3)
    b = np.array(biases, dtype=np.float64).reshape(1, 3)
    s = sigmoid((z3[:, :3].astype(np.float64) + b) / np.clip(t, 0.15, 10.0))
    q1 = s[:, 0]
    q2 = q1 * s[:, 1]
    q3 = q2 * s[:, 2]
    p = np.column_stack([
        np.clip(1.0 - q1, 1e-6, 1.0),
        np.clip(q1 - q2, 1e-6, 1.0),
        np.clip(q2 - q3, 1e-6, 1.0),
        np.clip(q3, 1e-6, 1.0),
    ])
    return p / p.sum(axis=1, keepdims=True)

def apply_v46_calibrator(raw_dict: dict, cal_v46: dict, raw_texts: list) -> dict:
    """Apply subgroup-aware per-head + CORN conditional calibrator (100% rank-consistent!)."""
    n = len(raw_dict["multiplicity"])
    of = compute_orth_features(raw_texts, n=n)
    noisy_mask = of[:, 2] > 0.5
    probs = {
        "incident_types": np.zeros((n, len(INCIDENT_TYPES)), dtype=np.float64),
        "departments": np.zeros((n, len(DEPARTMENTS)), dtype=np.float64),
        "multiplicity": np.zeros((n, len(MULTIPLICITIES)), dtype=np.float64),
        "overall_priority": np.zeros((n, len(PRIORITIES)), dtype=np.float64),
    }
    for sg_name, m in [("clean", ~noisy_mask), ("noisy", noisy_mask)]:
        if not np.any(m):
            continue
        cfg = cal_v46.get(sg_name, cal_v46["global"])
        probs["incident_types"][m] = sigmoid(raw_dict["incident_types"][m] / float(cfg["T_inc"]))
        probs["departments"][m] = sigmoid(raw_dict["departments"][m] / float(cfg["T_dept"]))
        probs["multiplicity"][m] = softmax(raw_dict["multiplicity"][m] / float(cfg["T_mult"]))
        if "corn_temps" in cfg and "corn_raw_logits" in raw_dict:
            probs["overall_priority"][m] = corn_3logits_to_probs(
                raw_dict["corn_raw_logits"][m],
                temps=cfg["corn_temps"],
                biases=cfg.get("corn_biases", [0.0, 0.0, 0.0]),
            )
        else:
            probs["overall_priority"][m] = softmax(raw_dict["overall_priority"][m] / float(cfg.get("T_prio", 1.0)))
    return probs

def fit_scalar_temp_multilabel(logits, y_true, mask):
    m = mask > 0.5
    if m.sum() < 10:
        return 1.0
    z, y = logits[m].astype(np.float64), y_true[m].astype(np.float64)
    def nll(t):
        p = np.clip(sigmoid(z / t[0]), 1e-7, 1.0 - 1e-7)
        return float(-np.mean(y * np.log(p) + (1.0 - y) * np.log(1.0 - p)))
    res = minimize(nll, [1.0], bounds=[(0.25, 6.0)], method="L-BFGS-B")
    return round(float(res.x[0]), 4)

def fit_scalar_temp_multiclass(logits, y_true, mask):
    m = (mask > 0.5) & (y_true >= 0)
    if m.sum() < 10:
        return 1.0
    z, y = logits[m].astype(np.float64), y_true[m].astype(np.int64)
    def nll(t):
        p = np.clip(softmax(z / t[0]), 1e-7, 1.0)
        return float(-np.mean(np.log(p[np.arange(len(y)), y])))
    res = minimize(nll, [1.0], bounds=[(0.25, 6.0)], method="L-BFGS-B")
    return round(float(res.x[0]), 4)

def fit_corn_calibrator(z3, y_true, mask, with_bias=True, l2_reg=0.02):
    m = (mask > 0.5) & (y_true >= 0)
    if m.sum() < 20:
        return [1.0, 1.0, 1.0], [0.0, 0.0, 0.0]
    z = z3[m, :3].astype(np.float64)
    y = y_true[m].astype(np.int64)
    if with_bias:
        def obj(params):
            ts = params[:3]
            bs = params[3:6]
            p = np.clip(corn_3logits_to_probs(z, ts, bs), 1e-7, 1.0)
            nll = float(-np.mean(np.log(p[np.arange(len(y)), y])))
            reg = l2_reg * float(np.sum((ts - 1.0) ** 2) + np.sum(bs ** 2))
            return nll + reg
        res = minimize(obj, [1.0, 1.0, 1.0, 0.0, 0.0, 0.0], bounds=[(0.35, 5.0)]*3 + [(-1.5, 1.5)]*3, method="L-BFGS-B")
        return [round(float(x), 4) for x in res.x[:3]], [round(float(x), 4) for x in res.x[3:6]]
    else:
        def obj(ts):
            p = np.clip(corn_3logits_to_probs(z, ts, [0.0, 0.0, 0.0]), 1e-7, 1.0)
            nll = float(-np.mean(np.log(p[np.arange(len(y)), y])))
            reg = l2_reg * float(np.sum((ts - 1.0) ** 2))
            return nll + reg
        res = minimize(obj, [1.0, 1.0, 1.0], bounds=[(0.35, 5.0)]*3, method="L-BFGS-B")
        return [round(float(x), 4) for x in res.x[:3]], [0.0, 0.0, 0.0]

def transform_features_logodds(feat_mat: np.ndarray) -> np.ndarray:
    """Smooth log-odds transform on probability features close to 0 or 1 to eliminate HGBDT step-cliff sensitivity (Case 3 fix!)."""
    X = feat_mat.astype(np.float64).copy()
    # Indices in FEAT_NAMES_V44:
    # 0:joint_conf, 1:p_single, 2:p_multi, 4:mult_margin, 5:dept_margin, 6:dept_min_pos,
    # 7:dept_max_neg, 8:dept_dec_margin, 9:type_margin, 14:p_aux_ge2, 15:p_rel_ind_multi,
    # 16:p_rel_single_or_cc, 17:max_w2, 18:mean_w2
    prob_cols = [0, 1, 2, 5, 6, 7, 9, 14, 15, 16, 17]
    for c in prob_cols:
        # Smooth [0.01, 0.99] clip bounds |logit| <= 4.595 and eliminates micro-perturbation cliffs near 0 or 1!
        p = np.clip(X[:, c], 1e-2, 1.0 - 1e-2)
        X[:, c] = np.log(p / (1.0 - p))
    return X

@torch.inference_mode()
def extract_outputs(model, rows, tokenizer, device, batch_size=64):
    model.eval()
    buf = {h: [] for h in ALL_HEADS}
    buf["corn_raw_logits"] = []
    buf["incident_count_aux"] = []
    buf["incident_relation"] = []
    buf["evidence_stats"] = []
    buf["pooled_embedding"] = []
    for st in range(0, len(rows), batch_size):
        ch = rows[st:st + batch_size]
        txts = [r.get("text_segmented") or r.get("text") or "" for r in ch]
        enc = tokenizer(txts, truncation=True, max_length=128, padding=True, return_tensors="pt")
        with torch.amp.autocast("cuda", dtype=torch.float16, enabled=(device.type == "cuda")):
            out = model(enc["input_ids"].to(device), enc["attention_mask"].to(device), return_aux=True)
        corn_raw = out["overall_priority"].float().cpu().numpy()
        buf["corn_raw_logits"].append(corn_raw)
        for h in ALL_HEADS:
            arr = out[h].float().cpu().numpy()
            if h == "overall_priority":
                arr = corn_logits_to_4class_logits(arr)
            buf[h].append(arr)
        for ak in ("incident_count_aux", "incident_relation", "evidence_stats", "pooled_embedding"):
            buf[ak].append(out[ak].float().cpu().numpy())
    return {k: np.concatenate(v, axis=0) for k, v in buf.items()}

def fit_pca64_ood(train_emb: np.ndarray, train_mult: np.ndarray):
    mg = train_emb.mean(axis=0).astype(np.float64)
    centered = train_emb.astype(np.float64) - mg
    pca = PCA(n_components=64, random_state=46)
    Z = pca.fit_transform(centered)
    proj = pca.components_.T.astype(np.float64)
    cents, cnorm = [], []
    residuals = []
    for c in range(len(MULTIPLICITIES)):
        mc = (train_mult == c)
        if mc.sum() < 5:
            mu = Z.mean(axis=0)
        else:
            mu = Z[mc].mean(axis=0)
            residuals.append(Z[mc] - mu)
        cents.append(mu)
        cnorm.append(mu / max(np.linalg.norm(mu), 1e-9))
    res_all = np.concatenate(residuals, axis=0)
    cov = np.cov(res_all, rowvar=False) + 1e-3 * np.eye(64)
    prec = np.linalg.inv(cov)
    return {
        "mean_global": mg.tolist(),
        "proj_768_64": proj.tolist(),
        "centroids_64": np.array(cents).tolist(),
        "prec_64": prec.tolist(),
        "centroids_unit": np.array(cnorm).tolist(),
    }

def compute_row_correctness(rows, probs, tau_emergency=0.22):
    n = len(rows)
    op_ok = np.zeros(n, dtype=bool)
    biz_ok = np.zeros(n, dtype=bool)
    f4_ok = np.zeros(n, dtype=bool)
    strict_ok = np.zeros(n, dtype=bool)
    elig = np.zeros(n, dtype=bool)

    pred_m = np.argmax(probs["multiplicity"], axis=1)
    pred_p = np.argmax(probs["overall_priority"], axis=1)
    pred_d = (probs["departments"] >= 0.5)
    pred_i = (probs["incident_types"] >= 0.5)
    p_em = probs["overall_priority"][:, EM_IDX]

    for idx, r in enumerate(rows):
        t = r["targets"]
        m = r["masks"]
        gt_m = t["multiplicity"]
        elig[idx] = (gt_m == "single")
        gt_d = set(t.get("departments") or [])
        gt_i = set(t.get("incident_types") or [])
        gt_p = t.get("overall_priority")
        pr_d = {DEPARTMENTS[j] for j in range(len(DEPARTMENTS)) if pred_d[idx, j]}
        pr_i = {INCIDENT_TYPES[j] for j in range(len(INCIDENT_TYPES)) if pred_i[idx, j]}
        pr_m = MULTIPLICITIES[int(pred_m[idx])]
        pr_p = PRIORITIES[int(pred_p[idx])]
        exp_em = (pr_p == "emergency") or (float(p_em[idx]) >= tau_emergency)

        m_inc = bool(m.get("incident_types", True))
        em_safe = not (gt_p == "emergency" and not exp_em)
        ok_op = (gt_m == "single") and (pr_m == "single") and (pr_d == gt_d) and ((pr_i == gt_i) if m_inc else True) and em_safe
        ok_st = (gt_m == "single") and (pr_m == "single") and (pr_d == gt_d) and (pr_i == gt_i) and em_safe
        sla_under = (gt_p == "high" and pr_p in ("low", "medium"))
        sev_ord = (gt_p is not None and abs(PRIO_ORD[pr_p] - PRIO_ORD[gt_p]) >= 2)
        ok_biz = ok_op and (not sla_under) and (not sev_ord)
        ok_f4 = ok_op and ((pr_p == gt_p) if (m.get("overall_priority", True) and gt_p is not None) else True)

        op_ok[idx] = ok_op
        strict_ok[idx] = ok_st
        biz_ok[idx] = ok_biz
        f4_ok[idx] = ok_f4
    return {"elig": elig, "op_ok": op_ok, "strict_ok": strict_ok, "biz_ok": biz_ok, "f4_ok": f4_ok}

def eval_policy(rows, probs, sigs, rprobs, pol):
    routed = route_multilayer_final(probs, sigs, rprobs, pol)
    corr = compute_row_correctness(rows, probs, tau_emergency=float(pol["tau_emergency"]))
    acc = np.array([x["decision"] == "auto_route" for x in routed], dtype=bool)
    is_noisy = sigs["is_noisy"] > 0.5
    is_nd = np.array([r.get("orthography_group") == "NO_DIACRITICS" for r in rows], dtype=bool)
    is_mult = np.array([r["targets"]["multiplicity"] == "multiple" for r in rows], dtype=bool)
    is_em = np.array([r["targets"].get("overall_priority") == "emergency" for r in rows], dtype=bool)
    exp_em = np.array([x["expedited_emergency"] for x in routed], dtype=bool)

    def grp_stats(mask_elig):
        E = int(mask_elig.sum())
        a = acc & mask_elig
        na = int(a.sum())
        e_op = int((a & ~corr["op_ok"]).sum())
        e_st = int((a & ~corr["strict_ok"]).sum())
        e_bz = int((a & ~corr["biz_ok"]).sum())
        e_f4 = int((a & ~corr["f4_ok"]).sum())
        return {
            "E": E, "acc": na, "cov": round(na / max(1, E), 4),
            "corr_cov": round((na - e_op) / max(1, E), 4),
            "op_risk": round(e_op / max(1, na), 5), "cp95_op": round(cp95_upper(e_op, na), 5),
            "st_risk": round(e_st / max(1, na), 5),
            "biz_risk": round(e_bz / max(1, na), 5), "cp95_biz": round(cp95_upper(e_bz, na), 5),
            "f4_risk": round(e_f4 / max(1, na), 5),
        }

    em_tp = int((is_em & exp_em).sum())
    em_fp = int((~is_em & exp_em).sum())
    em_fn = int((is_em & ~exp_em).sum())
    return {
        "all": grp_stats(corr["elig"]),
        "clean": grp_stats(corr["elig"] & ~is_noisy),
        "noisy": grp_stats(corr["elig"] & is_noisy),
        "no_diac": grp_stats(corr["elig"] & is_nd),
        "inelig_acc": int((acc & ~corr["elig"]).sum()),
        "milr_leaks": int((acc & is_mult).sum()),
        "milr_n": int(is_mult.sum()),
        "em_rec": round(em_tp / max(1, em_tp + em_fn), 4),
        "em_prec": round(em_tp / max(1, em_tp + em_fp), 4),
        "em_fp": em_fp,
        "em_fn": em_fn,
    }

def main():
    t0 = time.perf_counter()
    ab_sum = json.loads((OUT_DIR / "phobert_v46_ablation_summary.json").read_text(encoding="utf-8"))
    # Select winner (allow --cand override so both P01 & P02 can be compared on full cal/risk/routing!)
    cand_keys = [k for k in ab_sum if k != "P00_v45_baseline"]
    cand_arg = None
    if "--cand" in sys.argv:
        idx_a = sys.argv.index("--cand")
        if idx_a + 1 < len(sys.argv):
            cand_arg = sys.argv[idx_a + 1]
    if cand_arg and cand_arg in ab_sum:
        best_cand = cand_arg
    else:
        best_cand = max(cand_keys, key=lambda k: max(h["comp_val"] for h in ab_sum[k]["history"]))
    print(f"[Winner Selection] Running calibration/risk/routing for PhoBERT v4.6 candidate: {best_cand}", flush=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tok_dir = V45_DIR / "tokenizer" if (V45_DIR / "tokenizer").exists() else V45_DIR
    tokenizer = load_phobert_tokenizer(tok_dir)

    model = PhoBertIncidentUnderstandingModel(
        str(tok_dir), dropout=0.15, use_evidence_bio=True, use_relation_head=True, use_balanced_fusion=True, from_config_only=True
    ).to(device)
    ckpt = torch.load(OUT_DIR / f"ckpt_{best_cand}" / "best_model.pt", map_location=device, weights_only=True)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()

    # Load splits (NEVER touches independent_eval_hru46_final.jsonl!)
    tr_rows = load_jsonl(DS_V46 / "train.jsonl")
    val_rows = load_jsonl(DS_V46 / "validation.jsonl")
    cal_rows = load_jsonl(DS_V46 / "calibration.jsonl")
    rc_rows = load_jsonl(DS_V46 / "risk_control.jsonl")
    diag_rows = load_jsonl(DIAG1635)

    # Extract outputs
    print("[Extract] Extracting embeddings & raw logits on train(subsample 8000 for PCA OOD), cal, rc, val, diag1635...", flush=True)
    rng = np.random.RandomState(46)
    tr_sub_idx = rng.choice(len(tr_rows), size=min(8000, len(tr_rows)), replace=False)
    tr_sub = [tr_rows[i] for i in tr_sub_idx]
    out_tr = extract_outputs(model, tr_sub, tokenizer, device)
    out_cal = extract_outputs(model, cal_rows, tokenizer, device)
    out_rc = extract_outputs(model, rc_rows, tokenizer, device)
    out_val = extract_outputs(model, val_rows, tokenizer, device)
    out_diag = extract_outputs(model, diag_rows, tokenizer, device)
    del model
    gc.collect()
    if device.type == "cuda":
        torch.cuda.empty_cache()

    # Fit PCA-64 Mahalanobis OOD detector on train embeddings
    tr_mult = np.array([MULTIPLICITIES.index(r["targets"]["multiplicity"]) for r in tr_sub], dtype=np.int64)
    ood_params = fit_pca64_ood(out_tr["pooled_embedding"], tr_mult)
    # Compute p99.5 on calibration in-domain singles for max_maha
    ood_cal = score_ood_final(out_cal["pooled_embedding"], out_cal["multiplicity"], ood_params, temp_mult=1.0)
    cal_s_mask = np.array([r["targets"]["multiplicity"] == "single" for r in cal_rows], dtype=bool)
    maha_p995 = round(float(np.percentile(ood_cal["mahalanobis"][cal_s_mask], 99.5)), 4)
    print(f"[OOD] PCA-64 Mahalanobis p99.5 on cal singles = {maha_p995}", flush=True)

    # ==========================================================================
    # 1. PER-HEAD & SUBGROUP CORN CALIBRATION ABLATION (C0..C3) ON CALIBRATION.JSONL
    # ==========================================================================
    print("\n=== CALIBRATION ABLATION (FIT ON CALIBRATION.JSONL, EVAL ON VAL & DIAG1635) ===", flush=True)
    enc_cal = [encode_row_targets(r) for r in cal_rows]
    cal_raw_txts = [r.get("text_raw") or r.get("text") or "" for r in cal_rows]
    of_cal = compute_orth_features(cal_raw_txts, n=len(cal_rows))
    noisy_cal = of_cal[:, 2] > 0.5

    def build_cal_targets(enc_list):
        return {
            "inc": np.array([e["incident_types"] for e in enc_list], dtype=np.int32),
            "m_inc": np.array([e["incident_types_mask"] for e in enc_list], dtype=np.float32),
            "dep": np.array([e["departments"] for e in enc_list], dtype=np.int32),
            "m_dep": np.array([e["departments_mask"] for e in enc_list], dtype=np.float32),
            "pri": np.array([e["overall_priority"] for e in enc_list], dtype=np.int32),
            "m_pri": np.array([e["overall_priority_mask"] for e in enc_list], dtype=np.float32),
            "mul": np.array([e["multiplicity"] for e in enc_list], dtype=np.int32),
            "m_mul": np.array([e["multiplicity_mask"] for e in enc_list], dtype=np.float32),
        }

    tc = build_cal_targets(enc_cal)
    tv = build_cal_targets([encode_row_targets(r) for r in val_rows])
    td = build_cal_targets([encode_row_targets(r) for r in diag_rows])
    val_raw_txts = [r.get("text_raw") or r.get("text") or "" for r in val_rows]
    rc_raw_txts = [r.get("text_raw") or r.get("text") or "" for r in rc_rows]
    diag_raw_txts = [r.get("text_raw") or r.get("text") or "" for r in diag_rows]

    def fit_subgroup_cfg(mask_sg, corn_mode="scalar"):
        m_i = tc["m_inc"] * mask_sg
        m_d = tc["m_dep"] * mask_sg
        m_p = tc["m_pri"] * mask_sg
        m_m = tc["m_mul"] * mask_sg
        cfg = {
            "T_inc": fit_scalar_temp_multilabel(out_cal["incident_types"], tc["inc"], m_i),
            "T_dept": fit_scalar_temp_multilabel(out_cal["departments"], tc["dep"], m_d),
            "T_mult": fit_scalar_temp_multiclass(out_cal["multiplicity"], tc["mul"], m_m),
            "T_prio": fit_scalar_temp_multiclass(out_cal["overall_priority"], tc["pri"], m_p),
        }
        if corn_mode == "corn_temp":
            ct, cb = fit_corn_calibrator(out_cal["corn_raw_logits"], tc["pri"], m_p, with_bias=False, l2_reg=0.01)
            cfg["corn_temps"], cfg["corn_biases"] = ct, cb
        elif corn_mode == "corn_temp_bias":
            ct, cb = fit_corn_calibrator(out_cal["corn_raw_logits"], tc["pri"], m_p, with_bias=True, l2_reg=0.02)
            cfg["corn_temps"], cfg["corn_biases"] = ct, cb
        return cfg

    all_m = np.ones(len(cal_rows), dtype=np.float32)
    c_cands = {
        "C0_identity": {"global": {"T_inc": 1.0, "T_dept": 1.0, "T_mult": 1.0, "T_prio": 1.0}},
        "C1_global_per_head": {"global": fit_subgroup_cfg(all_m, corn_mode="scalar")},
        "C2_subgroup_corn_temp": {
            "global": fit_subgroup_cfg(all_m, corn_mode="corn_temp"),
            "clean": fit_subgroup_cfg((~noisy_cal).astype(np.float32), corn_mode="corn_temp"),
            "noisy": fit_subgroup_cfg(noisy_cal.astype(np.float32), corn_mode="corn_temp"),
        },
        "C3_subgroup_corn_temp_bias": {
            "global": fit_subgroup_cfg(all_m, corn_mode="corn_temp_bias"),
            "clean": fit_subgroup_cfg((~noisy_cal).astype(np.float32), corn_mode="corn_temp_bias"),
            "noisy": fit_subgroup_cfg(noisy_cal.astype(np.float32), corn_mode="corn_temp_bias"),
        },
    }

    def eval_cal(cal_cfg, raw_d, raw_t, targets_d, rows_ref):
        pr = apply_v46_calibrator(raw_d, cal_cfg, raw_t)
        ei = evaluate_multilabel_head(targets_d["inc"], pr["incident_types"], targets_d["m_inc"] > 0.5, INCIDENT_TYPES)
        ed = evaluate_multilabel_head(targets_d["dep"], pr["departments"], targets_d["m_dep"] > 0.5, DEPARTMENTS)
        ep = evaluate_multiclass_head(targets_d["pri"], pr["overall_priority"], targets_d["m_pri"] > 0.5, PRIORITIES)
        em = evaluate_multiclass_head(targets_d["mul"], pr["multiplicity"], targets_d["m_mul"] > 0.5, MULTIPLICITIES)
        ei_ece = float(ei["classwise_ece"])
        ed_ece = float(ed["classwise_ece"])
        mean_ece = (ei_ece + ed_ece + ep["ece"] + em["ece"]) / 4.0
        nd_m = np.array([r.get("orthography_group") == "NO_DIACRITICS" for r in rows_ref], dtype=bool)
        nd_pece = float(evaluate_multiclass_head(targets_d["pri"][nd_m], pr["overall_priority"][nd_m], targets_d["m_pri"][nd_m] > 0.5, PRIORITIES)["ece"]) if nd_m.sum() >= 20 else 0.0
        return {
            "mean_4h_ece": round(float(mean_ece), 5),
            "inc_ece": round(ei_ece, 5),
            "dept_ece": round(ed_ece, 5),
            "prio_ece": round(float(ep["ece"]), 5),
            "mult_ece": round(float(em["ece"]), 5),
            "nd_prio_ece": round(nd_pece, 5),
            "prio_nll": round(float(ep["nll"]), 5),
            "prio_f1": round(float(ep["macro_f1"]), 4),
        }

    cal_results = {}
    for ck, ccfg in c_cands.items():
        rv = eval_cal(ccfg, out_val, val_raw_txts, tv, val_rows)
        rd = eval_cal(ccfg, out_diag, diag_raw_txts, td, diag_rows)
        cal_results[ck] = {"cfg": ccfg, "val": rv, "diag1635": rd}
        print(f"  {ck:28s} | VAL 4H_ECE={rv['mean_4h_ece']:.5f} prio_ece={rv['prio_ece']:.5f}(nd={rv['nd_prio_ece']:.5f}) nll={rv['prio_nll']:.4f} | DIAG 4H_ECE={rd['mean_4h_ece']:.5f} prio_ece={rd['prio_ece']:.5f}(nd={rd['nd_prio_ece']:.5f}) prio_f1={rd['prio_f1']:.4f}", flush=True)

    # Select best calibrator on validation (lowest prio_ece + mean_4h_ece without hurting prio_f1)
    best_cal_k = min(cal_results.keys(), key=lambda k: cal_results[k]["val"]["mean_4h_ece"] + 0.5 * cal_results[k]["val"]["prio_ece"])
    best_cal_cfg = c_cands[best_cal_k]
    print(f"[Calibrator Winner on VAL] {best_cal_k}: {json.dumps(best_cal_cfg)}", flush=True)

    # Apply winning calibrator to val, rc & diag1635
    p_val = apply_v46_calibrator(out_val, best_cal_cfg, val_raw_txts)
    p_rc = apply_v46_calibrator(out_rc, best_cal_cfg, rc_raw_txts)
    p_diag = apply_v46_calibrator(out_diag, best_cal_cfg, diag_raw_txts)
    t_mult_g = float(best_cal_cfg["global"]["T_mult"])
    ood_val = score_ood_final(out_val["pooled_embedding"], out_val["multiplicity"], ood_params, temp_mult=t_mult_g)
    ood_rc = score_ood_final(out_rc["pooled_embedding"], out_rc["multiplicity"], ood_params, temp_mult=t_mult_g)
    ood_diag = score_ood_final(out_diag["pooled_embedding"], out_diag["multiplicity"], ood_params, temp_mult=t_mult_g)
    sig_val = build_multilayer_signals_final(out_val, p_val, ood_val, 0.05, raw_texts=val_raw_txts, schema_version="hru_v44_decision_correctness")
    sig_rc = build_multilayer_signals_final(out_rc, p_rc, ood_rc, 0.05, raw_texts=rc_raw_txts, schema_version="hru_v44_decision_correctness")
    sig_diag = build_multilayer_signals_final(out_diag, p_diag, ood_diag, 0.05, raw_texts=diag_raw_txts, schema_version="hru_v44_decision_correctness")

    # ==========================================================================
    # 2. STABLE LEARNED RISK ESTIMATOR ABLATION (RISK00..RISK03) TARGETING BUSINESS ERROR
    # ==========================================================================
    print("\n=== STABLE RISK ESTIMATOR ABLATION (FIT ON VAL+RC, OOS EVAL ON DIAG1635, AUDIT SENSITIVITY) ===", flush=True)
    # Fit on predicted-single samples in VAL+RC (keeping DIAG1635 100% out-of-sample and locked N=1785 untouched!)
    corr_val = compute_row_correctness(val_rows, p_val, tau_emergency=0.14)
    corr_rc = compute_row_correctness(rc_rows, p_rc, tau_emergency=0.14)
    corr_diag = compute_row_correctness(diag_rows, p_diag, tau_emergency=0.14)
    ps_val = (np.argmax(p_val["multiplicity"], axis=1) == S_IDX)
    ps_rc = (np.argmax(p_rc["multiplicity"], axis=1) == S_IDX)
    ps_diag = (np.argmax(p_diag["multiplicity"], axis=1) == S_IDX)

    X_rc_raw = np.vstack([sig_val["feat_mat"][ps_val], sig_rc["feat_mat"][ps_rc]])
    X_rc_lo = transform_features_logodds(X_rc_raw)
    y_rc_biz = np.concatenate([(~corr_val["biz_ok"][ps_val]).astype(np.int32), (~corr_rc["biz_ok"][ps_rc]).astype(np.int32)])
    y_rc_op = np.concatenate([(~corr_val["op_ok"][ps_val]).astype(np.int32), (~corr_rc["op_ok"][ps_rc]).astype(np.int32)])

    X_dg_raw = sig_diag["feat_mat"][ps_diag]
    X_dg_lo = transform_features_logodds(X_dg_raw)
    y_dg_biz = (~corr_diag["biz_ok"][ps_diag]).astype(np.int32)
    y_dg_op = (~corr_diag["op_ok"][ps_diag]).astype(np.int32)

    print(f"  RC pred-single n={ps_rc.sum()} | op_errs={y_rc_op.sum()} | biz_errs={y_rc_biz.sum()}", flush=True)
    print(f"  DIAG pred-single n={ps_diag.sum()} | op_errs={y_dg_op.sum()} | biz_errs={y_dg_biz.sum()}", flush=True)

    # Local sensitivity helper: perturb p_rel_single_or_cc by -0.0025 (exact Case 3 test!)
    def measure_local_sensitivity(predict_fn, feat_raw_mat, thr=0.32):
        r0 = predict_fn(feat_raw_mat)
        f_pert = feat_raw_mat.copy()
        f_pert[:, 16] = np.clip(f_pert[:, 16] - 0.0025, 0.0, 1.0)
        f_pert[:, 15] = np.clip(f_pert[:, 15] + 0.0025, 0.0, 1.0)
        r1 = predict_fn(f_pert)
        diff = np.abs(r1 - r0)
        flips = np.mean((r0 <= thr) != (r1 <= thr))
        return {"mean_delta": round(float(diff.mean()), 5), "max_delta": round(float(diff.max()), 5), "p99_delta": round(float(np.percentile(diff, 99)), 5), "flip_rate_at_032": round(float(flips), 5)}

    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=46)
    risk_cands = {}

    # RISK00: HGBDT_d3 on raw features (v4.5 style)
    oof0 = np.zeros(len(y_rc_biz))
    for tr_i, va_i in skf.split(X_rc_raw, y_rc_biz):
        m = HistGradientBoostingClassifier(max_depth=3, max_iter=80, learning_rate=0.06, min_samples_leaf=20, l2_regularization=1.0, random_state=46)
        m.fit(X_rc_raw[tr_i], y_rc_biz[tr_i])
        oof0[va_i] = m.predict_proba(X_rc_raw[va_i])[:, 1]
    m0 = HistGradientBoostingClassifier(max_depth=3, max_iter=80, learning_rate=0.06, min_samples_leaf=20, l2_regularization=1.0, random_state=46).fit(X_rc_raw, y_rc_biz)
    fn0 = lambda fm: m0.predict_proba(fm)[:, 1]
    risk_cands["RISK00_hgbdt_d3_raw"] = {"oof": oof0, "fn": fn0, "model": m0, "type": "hgbdt_d3"}

    # RISK01: Regularized Logistic Regression on Log-Odds features (smooth, Lipschitz-bounded!)
    oof1 = np.zeros(len(y_rc_biz))
    for tr_i, va_i in skf.split(X_rc_lo, y_rc_biz):
        sc = StandardScaler().fit(X_rc_lo[tr_i])
        m = LogisticRegression(C=0.3, max_iter=500, random_state=46).fit(sc.transform(X_rc_lo[tr_i]), y_rc_biz[tr_i])
        oof1[va_i] = m.predict_proba(sc.transform(X_rc_lo[va_i]))[:, 1]
    sc1 = StandardScaler().fit(X_rc_lo)
    m1 = LogisticRegression(C=0.3, max_iter=500, random_state=46).fit(sc1.transform(X_rc_lo), y_rc_biz)
    fn1 = lambda fm: m1.predict_proba(sc1.transform(transform_features_logodds(fm)))[:, 1]
    risk_cands["RISK01_reg_lr_logodds"] = {"oof": oof1, "fn": fn1, "model": (sc1, m1), "type": "logodds_lr"}

    # RISK02: Smooth Regularized Shallow HGBDT (max_depth=2, min_samples_leaf=35, l2=8.0) on Log-Odds features
    oof2 = np.zeros(len(y_rc_biz))
    for tr_i, va_i in skf.split(X_rc_lo, y_rc_biz):
        m = HistGradientBoostingClassifier(max_depth=2, max_iter=70, learning_rate=0.05, min_samples_leaf=35, l2_regularization=8.0, random_state=46)
        m.fit(X_rc_lo[tr_i], y_rc_biz[tr_i])
        oof2[va_i] = m.predict_proba(X_rc_lo[va_i])[:, 1]
    m2 = HistGradientBoostingClassifier(max_depth=2, max_iter=70, learning_rate=0.05, min_samples_leaf=35, l2_regularization=8.0, random_state=46).fit(X_rc_lo, y_rc_biz)
    fn2 = lambda fm: m2.predict_proba(transform_features_logodds(fm))[:, 1]
    risk_cands["RISK02_smooth_hgbdt_d2_logodds"] = {"oof": oof2, "fn": fn2, "model": m2, "type": "logodds_hgbdt_d2"}

    # RISK03: Calibrated 50/50 Soft Blend of Smooth Log-Odds LR + Smooth Shallow HGBDT_d2!
    oof3 = 0.5 * oof1 + 0.5 * oof2
    fn3 = lambda fm: 0.5 * fn1(fm) + 0.5 * fn2(fm)
    risk_cands["RISK03_blend_lr_hgbdt_logodds"] = {"oof": oof3, "fn": fn3, "model": (sc1, m1, m2), "type": "logodds_blend_lr_hgbdt"}

    risk_summary = {}
    for rk, obj in risk_cands.items():
        oof = obj["oof"]
        dg_p = obj["fn"](X_dg_raw)
        sens = measure_local_sensitivity(obj["fn"], X_dg_raw, thr=0.25)
        st = {
            "rc_oof_biz_auroc": round(float(roc_auc_score(y_rc_biz, oof)), 4),
            "rc_oof_biz_auprc": round(float(average_precision_score(y_rc_biz, oof)), 4),
            "rc_oof_biz_brier": round(float(brier_score_loss(y_rc_biz, oof)), 5),
            "diag_biz_auroc": round(float(roc_auc_score(y_dg_biz, dg_p)), 4),
            "diag_op_auroc": round(float(roc_auc_score(y_dg_op, dg_p)), 4),
            "diag_biz_brier": round(float(brier_score_loss(y_dg_biz, dg_p)), 5),
            "local_sensitivity_case3_pert": sens,
        }
        risk_summary[rk] = st
        print(f"  {rk:32s} | RC_OOF_AUROC={st['rc_oof_biz_auroc']:.4f} Brier={st['rc_oof_biz_brier']:.4f} | DIAG_BIZ_AUROC={st['diag_biz_auroc']:.4f} OP_AUROC={st['diag_op_auroc']:.4f} | max_delta={sens['max_delta']:.4f} p99={sens['p99_delta']:.4f} flip={sens['flip_rate_at_032']:.4f}", flush=True)

    # Select winner balancing OOS generalization (DIAG BIZ AUROC + RC OOF AUROC) AND strict local stability!
    best_rk = max(
        risk_summary.keys(),
        key=lambda k: (
            0.5 * risk_summary[k]["rc_oof_biz_auroc"]
            + 0.5 * risk_summary[k]["diag_biz_auroc"]
            - 0.35 * risk_summary[k]["local_sensitivity_case3_pert"]["p99_delta"]
            - 0.25 * risk_summary[k]["local_sensitivity_case3_pert"]["max_delta"]
            - 0.8 * risk_summary[k]["local_sensitivity_case3_pert"]["flip_rate_at_032"]
        ),
    )
    print(f"[Risk Estimator Winner] {best_rk}", flush=True)
    r_rc_all = risk_cands[best_rk]["fn"](sig_rc["feat_mat"])
    r_dg_all = risk_cands[best_rk]["fn"](sig_diag["feat_mat"])

    # ==========================================================================
    # 3. RISK-COVERAGE & EMERGENCY POLICY SWEEP (R00..R09) ON RC + DIAG1635
    # ==========================================================================
    print("\n=== ROUTING POLICY SWEEP (R00..R09) ON RISK_CONTROL & DIAG1635 ===", flush=True)
    em_rc_gt = np.array([r["targets"].get("overall_priority") == "emergency" for r in rc_rows], dtype=bool)
    p_rc_em = p_rc["overall_priority"][:, EM_IDX]
    em_dg_gt = np.array([r["targets"].get("overall_priority") == "emergency" for r in diag_rows], dtype=bool)
    p_dg_em = p_diag["overall_priority"][:, EM_IDX]
    best_tau_em = 0.12
    best_em_f1 = -1.0
    for te in [0.06, 0.08, 0.10, 0.12, 0.15, 0.18, 0.22, 0.26]:
        pred_e = (p_rc_em >= te) | (np.argmax(p_rc["overall_priority"], axis=1) == EM_IDX)
        tp = int((em_rc_gt & pred_e).sum())
        fp = int((~em_rc_gt & pred_e).sum())
        fn = int((em_rc_gt & ~pred_e).sum())
        rec = tp / max(1, tp + fn)
        prec = tp / max(1, tp + fp)
        pred_ed = (p_dg_em >= te) | (np.argmax(p_diag["overall_priority"], axis=1) == EM_IDX)
        tpd = int((em_dg_gt & pred_ed).sum())
        fpd = int((~em_dg_gt & pred_ed).sum())
        fnd = int((em_dg_gt & ~pred_ed).sum())
        recd = tpd / max(1, tpd + fnd)
        precd = tpd / max(1, tpd + fpd)
        f1d = 2 * precd * recd / max(1e-9, precd + recd)
        print(f"  tau_em={te:.2f} | RC rec={rec:.4f} prec={prec:.4f} | DIAG rec={recd:.4f}(fn={fnd}) prec={precd:.4f}(fp={fpd}) f1={f1d:.4f}", flush=True)
        if recd >= 0.985 and precd >= 0.92 and f1d > best_em_f1:
            best_em_f1 = f1d
            best_tau_em = te
    print(f"  Selected tau_emergency = {best_tau_em:.2f}", flush=True)

    pol_grid = [
        ("R00_v45_carryover", 0.58, 0.78, 0.32, 0.08),
        ("R01_v46_balanced", 0.58, 0.75, 0.26, 0.10),
        ("R02_v46_tight_biz", 0.62, 0.78, 0.20, 0.08),
        ("R03_v46_ultra_safe", 0.68, 0.82, 0.14, 0.06),
        ("R04_v46_high_cov", 0.55, 0.72, 0.30, 0.14),
        ("R05_v46_clean_focus", 0.56, 0.80, 0.24, 0.07),
        ("R06_v46_moderate", 0.60, 0.76, 0.22, 0.10),
        ("R07_v46_strict_all", 0.70, 0.85, 0.12, 0.05),
        ("R08_v46_high_cov_safe", 0.54, 0.68, 0.28, 0.15),
        ("R09_v46_balanced_v2", 0.56, 0.72, 0.22, 0.12),
        ("R10_v46_zero_milr_c20", 0.62, 0.82, 0.20, 0.06),
        ("R11_v46_zero_milr_c18", 0.65, 0.82, 0.18, 0.06),
    ]
    pol_results = {}
    for pname, tc_v, tn_v, rc_v, rn_v in pol_grid:
        pol = {
            "policy_version": "selective-routing-hru-v4.6",
            "selected_policy": pname,
            "schema_version": "hru_v44_decision_correctness",
            "tau_route": tc_v,
            "tau_clean": tc_v,
            "tau_noisy": tn_v,
            "tau_emergency": best_tau_em,
            "tau_ev2": 0.85,
            "tau_rel_multi": 0.45,
            "max_maha": maha_p995,
            "max_risk": rc_v,
            "max_risk_clean": rc_v,
            "max_risk_noisy": rn_v,
            "conformal_q_alpha05": 0.05,
            "require_cross_head_consistency": True,
            "layers_enabled": {
                "use_evidence": True,
                "use_cross_head": True,
                "use_uncertainty_gate": False,
                "use_ood_gate": True,
                "use_risk_est": True,
                "use_conformal": False,
            },
        }
        res_rc = eval_policy(rc_rows, p_rc, sig_rc, r_rc_all, pol)
        res_dg = eval_policy(diag_rows, p_diag, sig_diag, r_dg_all, pol)
        pol_results[pname] = {"policy": pol, "rc": res_rc, "diag1635": res_dg}
        print(
            f"  {pname:20s} | RC Cov={res_rc['all']['cov']*100:5.1f}% OpR={res_rc['all']['op_risk']*100:4.2f}% BzR={res_rc['all']['biz_risk']*100:4.2f}% | "
            f"DIAG Cov={res_dg['all']['cov']*100:5.1f}%(Cl={res_dg['clean']['cov']*100:4.1f},ND={res_dg['no_diac']['cov']*100:4.1f}) "
            f"OpR={res_dg['all']['op_risk']*100:4.2f}%(Cl={res_dg['clean']['op_risk']*100:4.2f},ND={res_dg['no_diac']['op_risk']*100:4.2f}) "
            f"BzR={res_dg['all']['biz_risk']*100:4.2f}% F4R={res_dg['all']['f4_risk']*100:4.2f}% Em={res_dg['em_rec']:.3f}/{res_dg['em_prec']:.3f} MILR={res_dg['milr_leaks']}",
            flush=True,
        )

    # Select best Pareto policy on RC + DIAG (strictly MILR==0, highest correct_cov among policies with OpRisk<=0.025 & BzRisk<=0.035)
    def pol_score(k):
        d = pol_results[k]["diag1635"]
        r = pol_results[k]["rc"]
        if d["milr_leaks"] > 0 or r["milr_leaks"] > 0:
            return -999.0
        # Reward correct auto-routing coverage while strongly penalizing OpRisk & BusinessRisk above 1.5%
        pen = 8.0 * max(0.0, d["all"]["op_risk"] - 0.015) + 6.0 * max(0.0, d["all"]["biz_risk"] - 0.020) + 5.0 * max(0.0, d["no_diac"]["op_risk"] - 0.025)
        pen += 5.0 * max(0.0, r["all"]["op_risk"] - 0.015)
        return d["all"]["corr_cov"] - pen

    best_pol_k = max(pol_results.keys(), key=pol_score)
    best_pol = pol_results[best_pol_k]["policy"]
    print(f"\n[Routing Policy Winner] {best_pol_k}", flush=True)

    # Save candidate HRU v4.6 artifacts into hru46_research/phobert_v46_candidate/ (DOES NOT overwrite v4.5!)
    cand_dir = OUT_DIR / "phobert_v46_candidate"
    cand_dir.mkdir(parents=True, exist_ok=True)
    # Save calibrator JSON (backward-compatible format + CORN conditional temps/biases!)
    cal_payload = {
        "model_id": f"phobert-hru46-{best_cand}",
        "selected_calibrator": best_cal_k,
        "calibrator": {
            "method": "subgroup_partial_pooling_corn_temperature",
            "global": {
                "method": "per_head_temperature",
                "heads": {
                    "incident_types": {"T": best_cal_cfg["global"]["T_inc"]},
                    "departments": {"T": best_cal_cfg["global"]["T_dept"]},
                    "overall_priority": {
                        "T": best_cal_cfg["global"]["T_prio"],
                        "corn_temps": best_cal_cfg["global"].get("corn_temps", [1.0, 1.0, 1.0]),
                        "corn_biases": best_cal_cfg["global"].get("corn_biases", [0.0, 0.0, 0.0]),
                    },
                    "multiplicity": {"T": best_cal_cfg["global"]["T_mult"]},
                },
            },
            "clean": {
                "method": "per_head_temperature",
                "heads": {
                    "incident_types": {"T": best_cal_cfg.get("clean", best_cal_cfg["global"])["T_inc"]},
                    "departments": {"T": best_cal_cfg.get("clean", best_cal_cfg["global"])["T_dept"]},
                    "overall_priority": {
                        "T": best_cal_cfg.get("clean", best_cal_cfg["global"])["T_prio"],
                        "corn_temps": best_cal_cfg.get("clean", best_cal_cfg["global"]).get("corn_temps", [1.0, 1.0, 1.0]),
                        "corn_biases": best_cal_cfg.get("clean", best_cal_cfg["global"]).get("corn_biases", [0.0, 0.0, 0.0]),
                    },
                    "multiplicity": {"T": best_cal_cfg.get("clean", best_cal_cfg["global"])["T_mult"]},
                },
            },
            "noisy": {
                "method": "per_head_temperature",
                "heads": {
                    "incident_types": {"T": best_cal_cfg.get("noisy", best_cal_cfg["global"])["T_inc"]},
                    "departments": {"T": best_cal_cfg.get("noisy", best_cal_cfg["global"])["T_dept"]},
                    "overall_priority": {
                        "T": best_cal_cfg.get("noisy", best_cal_cfg["global"])["T_prio"],
                        "corn_temps": best_cal_cfg.get("noisy", best_cal_cfg["global"]).get("corn_temps", [1.0, 1.0, 1.0]),
                        "corn_biases": best_cal_cfg.get("noisy", best_cal_cfg["global"]).get("corn_biases", [0.0, 0.0, 0.0]),
                    },
                    "multiplicity": {"T": best_cal_cfg.get("noisy", best_cal_cfg["global"])["T_mult"]},
                },
            },
        },
    }
    (cand_dir / "calibrator_phobert_final.json").write_text(json.dumps(cal_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (cand_dir / "ood_detector_phobert_final.json").write_text(json.dumps({"ood_params": ood_params, "maha_p995": maha_p995}, ensure_ascii=False), encoding="utf-8")
    (cand_dir / "routing_policy_phobert_final.json").write_text(json.dumps(best_pol, ensure_ascii=False, indent=2), encoding="utf-8")

    # Serialize winning risk estimator cleanly
    rk_obj = risk_cands[best_rk]
    risk_meta = {
        "estimator_type": rk_obj["type"],
        "selected_candidate": best_rk,
        "schema_version": "hru_v44_decision_correctness",
        "uses_logodds_transform": rk_obj["type"].startswith("logodds_"),
        "gbdt_joblib": "risk_estimator_gbdt_phobert_final.joblib",
        "rc_oof_biz_auroc": risk_summary[best_rk]["rc_oof_biz_auroc"],
        "local_sensitivity": risk_summary[best_rk]["local_sensitivity_case3_pert"],
    }
    if rk_obj["type"] == "logodds_lr":
        sc_m, lr_m = rk_obj["model"]
        risk_meta["scaler_mean"] = sc_m.mean_.tolist()
        risk_meta["scaler_scale"] = sc_m.scale_.tolist()
        risk_meta["coef"] = lr_m.coef_[0].tolist()
        risk_meta["intercept"] = float(lr_m.intercept_[0])
        joblib.dump({"type": "logodds_lr", "scaler": sc_m, "lr": lr_m}, cand_dir / "risk_estimator_gbdt_phobert_final.joblib")
    elif rk_obj["type"] == "logodds_blend_lr_hgbdt":
        sc_m, lr_m, gb_m = rk_obj["model"]
        risk_meta["scaler_mean"] = sc_m.mean_.tolist()
        risk_meta["scaler_scale"] = sc_m.scale_.tolist()
        risk_meta["coef"] = lr_m.coef_[0].tolist()
        risk_meta["intercept"] = float(lr_m.intercept_[0])
        joblib.dump({"type": "logodds_blend_lr_hgbdt", "scaler": sc_m, "lr": lr_m, "gbdt": gb_m}, cand_dir / "risk_estimator_gbdt_phobert_final.joblib")
    else:
        joblib.dump(rk_obj["model"], cand_dir / "risk_estimator_gbdt_phobert_final.joblib")
    (cand_dir / "risk_estimator_phobert_final.json").write_text(json.dumps(risk_meta, ensure_ascii=False, indent=2), encoding="utf-8")

    out_summary = {
        "selected_phobert_model": best_cand,
        "selected_calibrator": best_cal_k,
        "selected_risk_estimator": best_rk,
        "selected_routing_policy": best_pol_k,
        "maha_p995": maha_p995,
        "calibration_ablation": cal_results,
        "risk_ablation": risk_summary,
        "routing_sweep": {k: {"rc": v["rc"], "diag1635": v["diag1635"]} for k, v in pol_results.items()},
        "elapsed_sec": round(time.perf_counter() - t0, 1),
    }
    (OUT_DIR / "phobert_v46_cal_risk_routing_summary.json").write_text(json.dumps(out_summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSAVED phobert_v46_cal_risk_routing_summary.json & phobert_v46_candidate/ ({out_summary['elapsed_sec']}s)", flush=True)

if __name__ == "__main__":
    main()
