"""Shared label vocabularies, target encoding and evaluation metrics for SVM and PhoBERT Multi-task models."""

import math
from collections import Counter

import numpy as np


INCIDENT_TYPES = ("electricity", "water", "elevator", "sanitation")
PRIORITIES = ("low", "medium", "high", "emergency")
MULTIPLICITIES = ("single", "multiple", "insufficient", "none")
DEPARTMENTS = (
    "electrical",
    "plumbing",
    "elevator_vendor",
    "janitorial",
    "site_operations",
    "safety_response",
)

LABEL_MAPPING = {
    "incident_types": list(INCIDENT_TYPES),
    "overall_priority": list(PRIORITIES),
    "multiplicity": list(MULTIPLICITIES),
    "departments": list(DEPARTMENTS),
}

HEAD_KINDS = {
    "incident_types": "multilabel",
    "overall_priority": "multiclass",
    "multiplicity": "multiclass",
    "departments": "multilabel",
}

LOG_EPS = 1e-12


def encode_row_targets(row):
    """Encode targets and masks of one dataset-6000-v1 row into numeric arrays."""
    t = row["targets"]
    m = row["masks"]

    inc_vec = [0.0] * len(INCIDENT_TYPES)
    if m["incident_types"] and t["incident_types"] is not None:
        for lbl in t["incident_types"]:
            inc_vec[INCIDENT_TYPES.index(lbl)] = 1.0

    prio_idx = PRIORITIES.index(t["overall_priority"]) if (m["overall_priority"] and t["overall_priority"] is not None) else -100
    mult_idx = MULTIPLICITIES.index(t["multiplicity"]) if (m["multiplicity"] and t["multiplicity"] is not None) else -100

    dept_vec = [0.0] * len(DEPARTMENTS)
    if m["departments"] and t["departments"] is not None:
        for lbl in t["departments"]:
            dept_vec[DEPARTMENTS.index(lbl)] = 1.0

    return {
        "incident_types": inc_vec,
        "incident_types_mask": 1.0 if m["incident_types"] else 0.0,
        "overall_priority": prio_idx,
        "overall_priority_mask": 1.0 if (m["overall_priority"] and prio_idx >= 0) else 0.0,
        "multiplicity": mult_idx,
        "multiplicity_mask": 1.0 if (m["multiplicity"] and mult_idx >= 0) else 0.0,
        "departments": dept_vec,
        "departments_mask": 1.0 if m["departments"] else 0.0,
    }


def _safe_div(a, b):
    return float(a) / float(b) if b else 0.0


def compute_ece_bins(confidences, correctness, n_bins=15):
    """Compute equal-width 15-bin Expected Calibration Error and reliability bin summary."""
    conf = np.asarray(confidences, dtype=np.float64)
    corr = np.asarray(correctness, dtype=np.float64)
    n = len(conf)
    if n == 0:
        return {"ece": None, "n": 0, "bins": []}
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bins_out = []
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        if i == n_bins - 1:
            mask = (conf >= lo) & (conf <= hi)
        else:
            mask = (conf >= lo) & (conf < hi)
        cnt = int(mask.sum())
        if cnt > 0:
            avg_conf = float(conf[mask].mean())
            avg_acc = float(corr[mask].mean())
            ece += (cnt / n) * abs(avg_acc - avg_conf)
            bins_out.append({"bin_lo": round(lo, 4), "bin_hi": round(hi, 4), "n": cnt, "confidence": avg_conf, "accuracy": avg_acc})
        else:
            bins_out.append({"bin_lo": round(lo, 4), "bin_hi": round(hi, 4), "n": 0, "confidence": None, "accuracy": None})
    return {"ece": float(ece), "n": n, "bins": bins_out}


def evaluate_multilabel_head(y_true, y_prob, mask, vocab, threshold=0.5):
    """Evaluate a multi-label head (masked) with Macro/Micro F1, Hamming, Exact Match, NLL, Brier, ECE."""
    m = np.asarray(mask, dtype=bool)
    yt = np.asarray(y_true, dtype=np.int32)[m]
    yp = np.clip(np.asarray(y_prob, dtype=np.float64)[m], LOG_EPS, 1.0 - LOG_EPS)
    yhat = (yp >= threshold).astype(np.int32)
    n = len(yt)
    if n == 0:
        return {"n": 0, "masked_out": int((~m).sum())}

    per_label = {}
    tp_tot = fp_tot = fn_tot = 0
    f1s = []
    classwise_eces = []
    for j, lbl in enumerate(vocab):
        tp = int(((yt[:, j] == 1) & (yhat[:, j] == 1)).sum())
        fp = int(((yt[:, j] == 0) & (yhat[:, j] == 1)).sum())
        fn = int(((yt[:, j] == 1) & (yhat[:, j] == 0)).sum())
        tn = n - tp - fp - fn
        prec = _safe_div(tp, tp + fp)
        rec = _safe_div(tp, tp + fn)
        f1 = _safe_div(2 * tp, 2 * tp + fp + fn)
        fnr = _safe_div(fn, tp + fn)
        cal = compute_ece_bins(yp[:, j], yt[:, j], n_bins=15)
        if cal["ece"] is not None:
            classwise_eces.append(cal["ece"])
        if tp + fn > 0:
            f1s.append(f1)
        tp_tot += tp
        fp_tot += fp
        fn_tot += fn
        per_label[lbl] = {
            "support": tp + fn,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "fnr": round(fnr, 4),
            "ece": round(cal["ece"], 5) if cal["ece"] is not None else None,
        }

    macro_f1 = float(np.mean(f1s)) if f1s else 0.0
    micro_prec = _safe_div(tp_tot, tp_tot + fp_tot)
    micro_rec = _safe_div(tp_tot, tp_tot + fn_tot)
    micro_f1 = _safe_div(2 * tp_tot, 2 * tp_tot + fp_tot + fn_tot)
    hamming = float((yt != yhat).mean())
    exact_match = float(np.all(yt == yhat, axis=1).mean())
    brier = float(np.mean((yp - yt) ** 2))
    nll = float(-np.mean(yt * np.log(yp) + (1.0 - yt) * np.log(1.0 - yp)))
    pooled_cal = compute_ece_bins(yp.reshape(-1), yt.reshape(-1), n_bins=15)

    return {
        "n": n,
        "masked_out": int((~m).sum()),
        "macro_f1": round(macro_f1, 4),
        "micro_f1": round(micro_f1, 4),
        "micro_precision": round(micro_prec, 4),
        "micro_recall": round(micro_rec, 4),
        "hamming_loss": round(hamming, 4),
        "exact_match_ratio": round(exact_match, 4),
        "brier_score": round(brier, 5),
        "nll": round(nll, 5),
        "ece_pooled": round(pooled_cal["ece"], 5),
        "classwise_ece": round(float(np.mean(classwise_eces)), 5) if classwise_eces else None,
        "reliability_bins": pooled_cal["bins"],
        "per_label": per_label,
    }


def evaluate_multiclass_head(y_true, y_prob, mask, vocab):
    """Evaluate a multi-class head (masked) with Macro/Micro F1, Accuracy, Confusion Matrix, NLL, Brier, ECE."""
    m = np.asarray(mask, dtype=bool)
    yt = np.asarray(y_true, dtype=np.int32)[m]
    yp = np.clip(np.asarray(y_prob, dtype=np.float64)[m], LOG_EPS, 1.0)
    yp = yp / yp.sum(axis=1, keepdims=True)
    yhat = np.argmax(yp, axis=1)
    n = len(yt)
    if n == 0:
        return {"n": 0, "masked_out": int((~m).sum())}

    k = len(vocab)
    cm = np.zeros((k, k), dtype=np.int32)
    for t_i, p_i in zip(yt, yhat):
        cm[t_i, p_i] += 1

    per_label = {}
    f1s = []
    classwise_eces = []
    for j, lbl in enumerate(vocab):
        tp = int(cm[j, j])
        fp = int(cm[:, j].sum() - tp)
        fn = int(cm[j, :].sum() - tp)
        tn = n - tp - fp - fn
        prec = _safe_div(tp, tp + fp)
        rec = _safe_div(tp, tp + fn)
        f1 = _safe_div(2 * tp, 2 * tp + fp + fn)
        fnr = _safe_div(fn, tp + fn)
        cal_c = compute_ece_bins(yp[:, j], (yt == j).astype(np.int32), n_bins=15)
        if cal_c["ece"] is not None:
            classwise_eces.append(cal_c["ece"])
        if tp + fn > 0:
            f1s.append(f1)
        per_label[lbl] = {
            "support": tp + fn,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "fnr": round(fnr, 4),
            "ece": round(cal_c["ece"], 5) if cal_c["ece"] is not None else None,
        }

    acc = float((yt == yhat).mean())
    macro_f1 = float(np.mean(f1s)) if f1s else 0.0
    onehot = np.eye(k, dtype=np.float64)[yt]
    brier = float(np.mean(np.sum((yp - onehot) ** 2, axis=1)))
    nll = float(-np.mean(np.log(np.clip(yp[np.arange(n), yt], LOG_EPS, 1.0))))
    top_conf = yp[np.arange(n), yhat]
    top_corr = (yt == yhat).astype(np.int32)
    top_cal = compute_ece_bins(top_conf, top_corr, n_bins=15)

    return {
        "n": n,
        "masked_out": int((~m).sum()),
        "accuracy": round(acc, 4),
        "macro_f1": round(macro_f1, 4),
        "brier_score": round(brier, 5),
        "nll": round(nll, 5),
        "ece": round(top_cal["ece"], 5),
        "classwise_ece": round(float(np.mean(classwise_eces)), 5) if classwise_eces else None,
        "reliability_bins": top_cal["bins"],
        "confusion_labels": list(vocab),
        "confusion_matrix": cm.tolist(),
        "per_label": per_label,
    }


def evaluate_all_heads(rows, probs_dict, active_heads=None, multilabel_threshold=0.5):
    """Evaluate all requested heads on a split given probability arrays."""
    if active_heads is None:
        active_heads = ("incident_types", "overall_priority", "multiplicity", "departments")
    encoded = [encode_row_targets(r) for r in rows]
    report = {"n": len(rows), "heads": {}}

    if "incident_types" in active_heads:
        yt = [e["incident_types"] for e in encoded]
        mk = [e["incident_types_mask"] for e in encoded]
        report["heads"]["incident_types"] = evaluate_multilabel_head(
            yt, probs_dict["incident_types"], mk, INCIDENT_TYPES, threshold=multilabel_threshold
        )

    if "overall_priority" in active_heads:
        yt = [e["overall_priority"] for e in encoded]
        mk = [e["overall_priority_mask"] for e in encoded]
        report["heads"]["overall_priority"] = evaluate_multiclass_head(
            yt, probs_dict["overall_priority"], mk, PRIORITIES
        )

    if "multiplicity" in active_heads:
        yt = [e["multiplicity"] for e in encoded]
        mk = [e["multiplicity_mask"] for e in encoded]
        report["heads"]["multiplicity"] = evaluate_multiclass_head(
            yt, probs_dict["multiplicity"], mk, MULTIPLICITIES
        )

    if "departments" in active_heads:
        yt = [e["departments"] for e in encoded]
        mk = [e["departments_mask"] for e in encoded]
        dept_rep = evaluate_multilabel_head(
            yt, probs_dict["departments"], mk, DEPARTMENTS, threshold=multilabel_threshold
        )
        # Also compute exact department match specifically on single-incident valid rows
        single_mask = [
            (r["targets"]["multiplicity"] == "single" and r["masks"]["departments"])
            for r in rows
        ]
        if any(single_mask):
            sm = np.asarray(single_mask, dtype=bool)
            yt_s = np.asarray(yt, dtype=np.int32)[sm]
            yhat_s = (np.asarray(probs_dict["departments"], dtype=np.float64)[sm] >= multilabel_threshold).astype(np.int32)
            dept_rep["single_incident_dept_exact_match"] = round(float(np.all(yt_s == yhat_s, axis=1).mean()), 4)
            dept_rep["single_incident_dept_n"] = int(sm.sum())
        report["heads"]["departments"] = dept_rep

    macro_vals = [report["heads"][h]["macro_f1"] for h in active_heads if "macro_f1" in report["heads"][h]]
    report["mean_macro_f1"] = round(float(np.mean(macro_vals)), 4) if macro_vals else 0.0
    if "multiplicity" in report["heads"] and "per_label" in report["heads"]["multiplicity"]:
        report["recall_multiple"] = report["heads"]["multiplicity"]["per_label"]["multiple"]["recall"]
    if "overall_priority" in report["heads"] and "per_label" in report["heads"]["overall_priority"]:
        report["recall_emergency"] = report["heads"]["overall_priority"]["per_label"]["emergency"]["recall"]
        report["fnr_emergency"] = report["heads"]["overall_priority"]["per_label"]["emergency"]["fnr"]
    if "departments" in report["heads"] and "exact_match_ratio" in report["heads"]["departments"]:
        report["department_exact_match"] = report["heads"]["departments"]["exact_match_ratio"]
    return report
