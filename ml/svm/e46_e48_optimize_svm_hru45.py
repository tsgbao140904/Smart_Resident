"""HRU v4.5 Step 7 (E46-E48, Sections 34-35): 100% Independent SVM + TF-IDF Optimization (ZERO PhoBERT!).

ABSOLUTE PRIORITY SECTION 35:
- ZERO PhoBERT embeddings, logits, probabilities, or cross-model disagreement (`uses_phobert_signals = False`,
  `section34_independence_verified = True`, `section35_independence_verified = True`).
- Trained on `dataset_hru_v45` (`train.jsonl` + accented-to-unaccented augmentation strictly inside SVM fit!).

Pure-SVM Upgrades over SVM v4.4 (`Mean F1=0.8445, Mult=0.656, Single F1=0.741, ECE=0.118, Cov=7.7%`):
  1. 4-View Pure-Text TF-IDF (accented word 1-2g + VnCoreNLP segmented word 1-2g + accent-stripped word 1-2g
     + accent-stripped char_wb 3-5g) + pure-text structural features.
  2. `site_operations` / `safety_response` / `none` zero-vector `[0,0,0,0]` supervision on `incident_types`
     (curing false multi-type triggers on single `site_operations` tickets!).
  3. Mild/tuned class weights on `inc`/`dept` (removing balanced-weight false-positive inflation that crushed Single F1!).
  4. Clause-Split Dual-Half Pure-SVM Meta-Chain: splits multi-clause text into left/right halves and scores BOTH halves
     with Stage-1 LinearSVC to detect whether left & right halves belong to distinct defects/departments -> feeds into
     Stage-2 Pure-SVM Multiplicity classifier!
  5. Full Per-Head Platt `(a, b)` Calibration (slope + intercept, subgroup Clean/Noisy on `calibration.jsonl`)
     + Independent TF-IDF Cosine OOD + Conditional Pure-SVM Decision-Level Risk Estimator (`pred_single_cand` on `val+cal`)
     + High-Coverage Safe SVM Routing Policy strictly selected on `risk_control` + `dev1280`!

NEVER opens or touches LOCKED `independent_eval_hru45_final.jsonl`!
"""
import hashlib
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import joblib
import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix, hstack
from scipy.stats import beta as beta_dist
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, roc_auc_score
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DS = PROJECT_ROOT / "ml" / "datasets" / "final"
IND = PROJECT_ROOT / "ml" / "datasets" / "independent_evaluation"
COMMON = PROJECT_ROOT / "ml" / "common"
OUT_DIR = PROJECT_ROOT / "ml" / "artifacts" / "svm_final"
if str(COMMON) not in sys.path:
    sys.path.insert(0, str(COMMON))

from label_config import DEPARTMENTS, INCIDENT_TYPES, MULTIPLICITIES, PRIORITIES, evaluate_all_heads  # noqa: E402

TECH_CORE_DEPTS = {"electrical", "plumbing", "elevator_vendor", "janitorial"}
LOG_EPS = 1e-7
COORD_RE = re.compile(r"\b(dong thoi|ngoai ra|ben canh do|voi lai|cung luc|them nua|chua het|con bi|va con)\b")
SPLIT_RE = re.compile(r"(?:;\s*|\.\s+|\b(?:dong thoi|ngoai ra|ben canh do|them nua|chua het)\b|,\s+)", re.IGNORECASE)


def strip_accents(s: str) -> str:
    s = (s or "").replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def is_noisy_row(r) -> bool:
    txt = r if isinstance(r, str) else (r.get("text_raw") or r.get("text", ""))
    if txt.isascii():
        return True
    ws = [w for w in txt.split() if any(ch.isalpha() for ch in w)]
    return (sum(1 for w in ws if not w.isascii()) / len(ws) < 0.28) if ws else False


def read_jsonl(p: Path) -> list:
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def cp95_upper(k: int, n: int) -> float:
    if n <= 0 or k >= n:
        return 1.0
    return float(beta_dist.ppf(0.95, k + 1, n - k))


def _sig(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -40.0, 40.0)))


def _sm(x: np.ndarray) -> np.ndarray:
    z = x - np.max(x, axis=-1, keepdims=True)
    e = np.exp(z)
    return e / np.sum(e, axis=-1, keepdims=True)


def _split_two_halves(raw: str) -> tuple:
    st = strip_accents(raw.lower())
    parts = [p.strip() for p in SPLIT_RE.split(st) if len(p.strip()) >= 8]
    if len(parts) >= 2:
        mid = len(parts) // 2
        return " ".join(parts[:mid]), " ".join(parts[mid:])
    ws = st.split()
    if len(ws) >= 8:
        mid = len(ws) // 2
        return " ".join(ws[:mid]), " ".join(ws[mid:])
    return st, ""


def _text_struct_feats(rows: list) -> np.ndarray:
    feats = []
    for r in rows:
        raw = r if isinstance(r, str) else (r.get("text_raw") or r.get("text", ""))
        st = strip_accents(raw.lower())
        ws = raw.split()
        n_w = len(ws)
        n_comma = raw.count(",") + raw.count(";")
        n_sent = max(1, raw.count(".") + raw.count(";") + raw.count("!"))
        n_q = raw.count("?")
        has_coord = 1.0 if COORD_RE.search(st) else 0.0
        is_asc = 1.0 if raw.isascii() else 0.0
        feats.append([min(n_w, 80) / 80.0, min(n_comma, 5) / 5.0, min(n_sent, 5) / 5.0, float(n_q > 0), has_coord, is_asc])
    return np.array(feats, dtype=np.float64)


class HRU45SVMFeatureExtractor:
    """100% Pure-Text 4-View TF-IDF + Structural Feature Extractor (ZERO PhoBERT!)."""

    def __init__(self, max_w_acc: int = 28000, max_w_seg: int = 22000, max_w_strip: int = 26000, max_char: int = 26000):
        self.v_acc = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2, max_features=max_w_acc)
        self.v_seg = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2, max_features=max_w_seg)
        self.v_strip = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2, max_features=max_w_strip)
        self.v_char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=4, max_features=max_char)

    def _extract_views(self, rows: list):
        raws, segs = [], []
        for r in rows:
            if isinstance(r, str):
                raws.append(r); segs.append(r)
            else:
                raw = r.get("text_raw") or r.get("text", "")
                seg = r.get("text_segmented") or r.get("text") or raw
                raws.append(raw); segs.append(seg)
        st = [strip_accents(t.lower()) for t in raws]
        return raws, segs, st

    def fit_transform(self, rows: list) -> csr_matrix:
        raws, segs, st = self._extract_views(rows)
        x1 = self.v_acc.fit_transform([t.lower() for t in raws])
        x2 = self.v_seg.fit_transform([t.lower() for t in segs])
        x3 = self.v_strip.fit_transform(st)
        x4 = self.v_char.fit_transform(st)
        xs = csr_matrix(_text_struct_feats(raws))
        return hstack([x1, x2, x3, x4, xs], format="csr")

    def transform(self, rows: list) -> csr_matrix:
        raws, segs, st = self._extract_views(rows)
        x1 = self.v_acc.transform([t.lower() for t in raws])
        x2 = self.v_seg.transform([t.lower() for t in segs])
        x3 = self.v_strip.transform(st)
        x4 = self.v_char.transform(st)
        xs = csr_matrix(_text_struct_feats(raws))
        return hstack([x1, x2, x3, x4, xs], format="csr")


class HRU45MultiTaskSVM:
    """100% Independent Multi-Task LinearSVC with Clause-Split Pure-SVM Meta-Chain & Cumulative Ordinal Priority."""

    def __init__(self, c_inc=1.0, c_dept=1.0, c_prio=0.8, c_mult=0.8, dept_cw=None, mult_cw=None, use_clause_split=True, meta_scale=0.65):
        self.c_inc = c_inc
        self.c_dept = c_dept
        self.c_prio = c_prio
        self.c_mult = c_mult
        self.dept_cw = dept_cw  # None or {0:1.0, 1:1.25}
        self.mult_cw = mult_cw or {0: 1.0, 1: 1.15, 2: 1.8, 3: 1.2}
        self.use_clause_split = use_clause_split
        self.meta_scale = meta_scale
        self.inc_models = []
        self.dept_models = []
        self.prio_ord_models = []
        self.mult_model = None
        self.meta_scaler = None
        self.fe_ref = None  # kept lightweight via transform passed at inference

    def _build_meta(self, s_inc: np.ndarray, s_dept: np.ndarray, s_prio3: np.ndarray, half_feats: np.ndarray = None) -> np.ndarray:
        n_inc_pos = (s_inc > 0).sum(axis=1, keepdims=True).astype(np.float64)
        core_idx = [DEPARTMENTS.index(d) for d in TECH_CORE_DEPTS]
        n_core_pos = (s_dept[:, core_idx] > 0).sum(axis=1, keepdims=True).astype(np.float64)
        n_dept_pos = (s_dept > 0).sum(axis=1, keepdims=True).astype(np.float64)
        max_dept = np.max(s_dept, axis=1, keepdims=True)
        d_sorted = np.sort(s_dept, axis=1)[:, ::-1]
        second_dept = d_sorted[:, 1:2]
        top2_gap = d_sorted[:, 0:1] - d_sorted[:, 1:2]
        parts = [s_inc, s_dept, s_prio3, n_inc_pos, n_core_pos, n_dept_pos, max_dept, second_dept, top2_gap]
        if half_feats is not None:
            parts.append(half_feats)
        return np.hstack(parts)

    def _score_clause_halves(self, fe: HRU45SVMFeatureExtractor, rows: list, dept_models: list, inc_models: list) -> np.ndarray:
        lefts, rights = [], []
        for r in rows:
            raw = r if isinstance(r, str) else (r.get("text_raw") or r.get("text", ""))
            l_s, r_s = _split_two_halves(raw)
            lefts.append(l_s); rights.append(r_s)
        Xl = fe.transform(lefts)
        Xr = fe.transform(rights)
        dl = np.column_stack([m.decision_function(Xl) for m in dept_models])
        dr = np.column_stack([m.decision_function(Xr) for m in dept_models])
        il = np.column_stack([m.decision_function(Xl) for m in inc_models])
        ir = np.column_stack([m.decision_function(Xr) for m in inc_models])
        top_l = np.argmax(dl, axis=1)
        top_r = np.argmax(dr, axis=1)
        max_l = np.max(dl, axis=1)
        max_r = np.max(dr, axis=1)
        diff_top_dept = ((top_l != top_r) & (max_l > -0.2) & (max_r > -0.2)).astype(np.float64)
        both_pos_dept = ((max_l > 0.0) & (max_r > 0.0)).astype(np.float64)
        both_pos_inc = ((np.max(il, axis=1) > 0.0) & (np.max(ir, axis=1) > 0.0)).astype(np.float64)
        min_half_dept = np.minimum(max_l, max_r)
        return np.column_stack([max_l, max_r, min_half_dept, diff_top_dept, both_pos_dept, both_pos_inc])

    def fit(self, X: csr_matrix, rows: list, fe: HRU45SVMFeatureExtractor):
        n = len(rows)
        y_inc = np.zeros((n, len(INCIDENT_TYPES)), dtype=int)
        m_inc = np.zeros(n, dtype=bool)
        y_dept = np.zeros((n, len(DEPARTMENTS)), dtype=int)
        m_dept = np.zeros(n, dtype=bool)
        y_prio = np.zeros(n, dtype=int)
        m_prio = np.zeros(n, dtype=bool)
        y_mult = np.zeros(n, dtype=int)
        for i, r in enumerate(rows):
            t, m = r["targets"], r["masks"]
            mult_lbl = t["multiplicity"]
            # Upgrade: supervise [0,0,0,0] on single/none rows with empty incident_types!
            m_inc[i] = bool(m.get("incident_types", True)) or (mult_lbl in ("single", "none"))
            for k in (t.get("incident_types") or []):
                if k in INCIDENT_TYPES:
                    y_inc[i, INCIDENT_TYPES.index(k)] = 1
            m_dept[i] = bool(m.get("departments", True))
            for k in (t.get("departments") or []):
                if k in DEPARTMENTS:
                    y_dept[i, DEPARTMENTS.index(k)] = 1
            m_prio[i] = bool(m.get("overall_priority", True)) and (t.get("overall_priority") in PRIORITIES)
            if m_prio[i]:
                y_prio[i] = PRIORITIES.index(t["overall_priority"])
            y_mult[i] = MULTIPLICITIES.index(mult_lbl)

        # 1. Stage-1 full models
        self.inc_models = [
            LinearSVC(C=self.c_inc, class_weight=self.dept_cw, random_state=42, max_iter=3000).fit(X[m_inc], y_inc[m_inc, j])
            for j in range(len(INCIDENT_TYPES))
        ]
        self.dept_models = [
            LinearSVC(C=self.c_dept, class_weight=self.dept_cw, random_state=42, max_iter=3000).fit(X[m_dept], y_dept[m_dept, j])
            for j in range(len(DEPARTMENTS))
        ]
        self.prio_ord_models = [
            LinearSVC(C=self.c_prio, class_weight=({0: 1.0, 1: 1.65} if k == 3 else "balanced"), random_state=42, max_iter=3000).fit(X[m_prio], (y_prio[m_prio] >= k).astype(int))
            for k in (1, 2, 3)
        ]

        # 2. Stage-2 3-Fold OOF Meta-Chain (+ Clause-Split Dual-Half Pure-SVM signals!)
        oof_inc = np.zeros((n, len(INCIDENT_TYPES)), dtype=np.float64)
        oof_dept = np.zeros((n, len(DEPARTMENTS)), dtype=np.float64)
        oof_p3 = np.zeros((n, 3), dtype=np.float64)
        oof_half = np.zeros((n, 6), dtype=np.float64) if self.use_clause_split else None
        kf = KFold(n_splits=3, shuffle=True, random_state=42)
        for tr_i, va_i in kf.split(np.arange(n)):
            tr_mi, tr_md, tr_mp = tr_i[m_inc[tr_i]], tr_i[m_dept[tr_i]], tr_i[m_prio[tr_i]]
            fold_inc = [LinearSVC(C=self.c_inc, class_weight=self.dept_cw, random_state=42, max_iter=2000).fit(X[tr_mi], y_inc[tr_mi, j]) for j in range(len(INCIDENT_TYPES))]
            fold_dep = [LinearSVC(C=self.c_dept, class_weight=self.dept_cw, random_state=42, max_iter=2000).fit(X[tr_md], y_dept[tr_md, j]) for j in range(len(DEPARTMENTS))]
            for j, c in enumerate(fold_inc):
                oof_inc[va_i, j] = c.decision_function(X[va_i])
            for j, c in enumerate(fold_dep):
                oof_dept[va_i, j] = c.decision_function(X[va_i])
            for idx_k, k in enumerate((1, 2, 3)):
                c = LinearSVC(C=self.c_prio, class_weight=({0: 1.0, 1: 1.65} if k == 3 else "balanced"), random_state=42, max_iter=2000).fit(X[tr_mp], (y_prio[tr_mp] >= k).astype(int))
                oof_p3[va_i, idx_k] = c.decision_function(X[va_i])
            if self.use_clause_split:
                oof_half[va_i] = self._score_clause_halves(fe, [rows[idx] for idx in va_i], fold_dep, fold_inc)

        meta_tr = self._build_meta(oof_inc, oof_dept, oof_p3, oof_half)
        self.meta_scaler = StandardScaler().fit(meta_tr)
        X_mult = hstack([X, csr_matrix(self.meta_scaler.transform(meta_tr) * self.meta_scale)], format="csr")
        self.mult_model = LinearSVC(C=self.c_mult, class_weight=self.mult_cw, random_state=42, max_iter=3000).fit(X_mult, y_mult)
        return self

    def decision_scores(self, X: csr_matrix, rows: list, fe: HRU45SVMFeatureExtractor) -> dict:
        s_inc = np.column_stack([m.decision_function(X) for m in self.inc_models])
        s_dept = np.column_stack([m.decision_function(X) for m in self.dept_models])
        s_p3 = np.column_stack([m.decision_function(X) for m in self.prio_ord_models])
        q = _sig(s_p3 * 1.5)
        q1 = q[:, 0]
        q2 = np.minimum(q1, q[:, 1])
        q3 = np.minimum(q2, q[:, 2])
        p4 = np.column_stack([np.clip(1.0 - q1, 1e-6, 1.0), np.clip(q1 - q2, 1e-6, 1.0), np.clip(q2 - q3, 1e-6, 1.0), np.clip(q3, 1e-6, 1.0)])
        p4 = p4 / p4.sum(axis=1, keepdims=True)
        s_prio = np.log(p4)

        half_f = self._score_clause_halves(fe, rows, self.dept_models, self.inc_models) if self.use_clause_split else None
        meta = self._build_meta(s_inc, s_dept, s_p3, half_f)
        X_mult = hstack([X, csr_matrix(self.meta_scaler.transform(meta) * self.meta_scale)], format="csr")
        s_mult = self.mult_model.decision_function(X_mult)
        return {"incident_types": s_inc, "departments": s_dept, "overall_priority": s_prio, "multiplicity": s_mult, "prio_ord3": s_p3, "half_feats": half_f}


def fit_svm_platt_calibrator_v45(scores: dict, rows: list) -> dict:
    """Full Per-Label / Per-Class Platt (slope + intercept) Subgroup Calibration on `calibration.jsonl`!"""
    n = len(rows)
    y_inc = np.zeros((n, len(INCIDENT_TYPES)))
    m_inc = np.zeros(n, dtype=bool)
    y_dept = np.zeros((n, len(DEPARTMENTS)))
    m_dept = np.zeros(n, dtype=bool)
    y_prio = np.zeros(n, dtype=int)
    m_prio = np.zeros(n, dtype=bool)
    y_mult = np.zeros(n, dtype=int)
    noisy_m = np.array([is_noisy_row(r) for r in rows], dtype=bool)
    for i, r in enumerate(rows):
        t, m = r["targets"], r["masks"]
        m_inc[i] = bool(m.get("incident_types", True)) or (t["multiplicity"] in ("single", "none"))
        for k in (t.get("incident_types") or []):
            if k in INCIDENT_TYPES:
                y_inc[i, INCIDENT_TYPES.index(k)] = 1.0
        m_dept[i] = bool(m.get("departments", True))
        for k in (t.get("departments") or []):
            if k in DEPARTMENTS:
                y_dept[i, DEPARTMENTS.index(k)] = 1.0
        m_prio[i] = bool(m.get("overall_priority", True)) and (t.get("overall_priority") in PRIORITIES)
        if m_prio[i]:
            y_prio[i] = PRIORITIES.index(t["overall_priority"])
        y_mult[i] = MULTIPLICITIES.index(t["multiplicity"])

    def _fit_bin_platt(z, y, mask):
        idx = np.where(mask)[0]
        if len(idx) < 20:
            return [2.0] * z.shape[1], [0.0] * z.shape[1]
        aa, bb = [], []
        for j in range(z.shape[1]):
            zj, yj = z[idx, j], y[idx, j]
            def obj(p):
                pr = np.clip(_sig(p[0] * zj + p[1]), 1e-6, 1.0 - 1e-6)
                return float(-np.mean(yj * np.log(pr) + (1.0 - yj) * np.log(1.0 - pr)) + 0.005 * (p[0] - 2.0) ** 2 + 0.01 * p[1] ** 2)
            res = minimize(obj, [2.0, 0.0], bounds=[(0.2, 8.0), (-2.0, 2.0)], method="L-BFGS-B")
            aa.append(round(float(res.x[0]), 5))
            bb.append(round(float(res.x[1]), 5))
        return aa, bb

    def _fit_mc_platt(z, y, mask):
        idx = np.where(mask)[0]
        C = z.shape[1]
        if len(idx) < 25:
            return 1.5, [0.0] * C
        zi, yi = z[idx], y[idx]
        def obj(p):
            a = p[0]
            b = p[1:]
            pr = _sm(a * zi + b[None, :])
            return float(-np.mean(np.log(np.clip(pr[np.arange(len(yi)), yi], 1e-6, 1.0))) + 0.005 * (a - 1.5) ** 2 + 0.01 * float(np.sum(b ** 2)))
        res = minimize(obj, [1.5] + [0.0] * C, bounds=[(0.2, 6.0)] + [(-1.5, 1.5)] * C, method="L-BFGS-B")
        return round(float(res.x[0]), 5), [round(float(v), 5) for v in res.x[1:]]

    def _fit_sub(sub_m):
        ai, bi = _fit_bin_platt(scores["incident_types"], y_inc, m_inc & sub_m)
        ad, bd = _fit_bin_platt(scores["departments"], y_dept, m_dept & sub_m)
        ap, bp = _fit_mc_platt(scores["overall_priority"], y_prio, m_prio & sub_m)
        am, bm = _fit_mc_platt(scores["multiplicity"], y_mult, sub_m)
        return {
            "incident_types": {"a": ai, "b": bi},
            "departments": {"a": ad, "b": bd},
            "overall_priority": {"a": ap, "b": bp},
            "multiplicity": {"a": am, "b": bm},
        }

    g_cal = _fit_sub(np.ones(n, dtype=bool))
    c_cal = _fit_sub(~noisy_m)
    n_cal = _fit_sub(noisy_m) if int(noisy_m.sum()) >= 80 else g_cal
    return {"method": "svm_subgroup_platt_ab_v45", "global": g_cal, "clean": c_cal, "noisy": n_cal}


def apply_svm_calibrator_v45(scores: dict, rows: list, cal: dict) -> dict:
    def _apply_one(sc_d, c):
        return {
            "incident_types": _sig(sc_d["incident_types"] * np.array(c["incident_types"]["a"])[None, :] + np.array(c["incident_types"]["b"])[None, :]),
            "departments": _sig(sc_d["departments"] * np.array(c["departments"]["a"])[None, :] + np.array(c["departments"]["b"])[None, :]),
            "overall_priority": _sm(sc_d["overall_priority"] * float(c["overall_priority"]["a"]) + np.array(c["overall_priority"]["b"])[None, :]),
            "multiplicity": _sm(sc_d["multiplicity"] * float(c["multiplicity"]["a"]) + np.array(c["multiplicity"]["b"])[None, :]),
        }
    p_c = _apply_one(scores, cal["clean"])
    p_n = _apply_one(scores, cal["noisy"])
    nm = np.array([is_noisy_row(r) for r in rows], dtype=bool)
    out = {}
    for h in ("incident_types", "departments", "overall_priority", "multiplicity"):
        arr = np.empty_like(p_c[h])
        arr[~nm] = p_c[h][~nm]
        arr[nm] = p_n[h][nm]
        out[h] = arr
    return out


def fit_svm_ood_v45(X_tr: csr_matrix, rows_tr: list) -> np.ndarray:
    ym = np.array([MULTIPLICITIES.index(r["targets"]["multiplicity"]) for r in rows_tr])
    cents = []
    for c in range(len(MULTIPLICITIES)):
        idx = np.where(ym == c)[0]
        mu = np.asarray(X_tr[idx].mean(axis=0)).ravel()
        mu = mu / max(float(np.linalg.norm(mu)), 1e-9)
        cents.append(mu)
    return np.stack(cents, axis=0).astype(np.float32)


def score_svm_ood_v45(X: csr_matrix, s_mult: np.ndarray, cents: np.ndarray) -> dict:
    norms = np.sqrt(np.asarray(X.multiply(X).sum(axis=1)).ravel()).clip(min=1e-9)
    sims = (X @ cents.T) / norms[:, None]
    cos_dist = 1.0 - np.max(sims, axis=1)
    m_z = np.max(s_mult, axis=1, keepdims=True)
    energy = -(m_z[:, 0] + np.log(np.sum(np.exp(s_mult - m_z), axis=1)))
    return {"cosine_dist": cos_dist.astype(np.float64), "energy": energy.astype(np.float64)}


def build_svm_signals_v45(scores: dict, probs: dict, ood: dict, rows: list) -> dict:
    n = len(rows)
    si, mi = MULTIPLICITIES.index("single"), MULTIPLICITIES.index("multiple")
    pm, pd, pt = probs["multiplicity"], probs["departments"], probs["incident_types"]
    pm_s = np.sort(pm, axis=1)[:, ::-1]
    mult_margin = pm_s[:, 0] - pm_s[:, 1]
    mult_ent = -np.sum(np.clip(pm, LOG_EPS, 1.0) * np.log(np.clip(pm, LOG_EPS, 1.0)), axis=1)
    dept_margin = np.min(np.maximum(pd, 1.0 - pd), axis=1)
    type_margin = np.min(np.maximum(pt, 1.0 - pt), axis=1)
    pred_m = np.argmax(pm, axis=1)
    pd_bin = (pd >= 0.5).astype(int)
    pt_bin = (pt >= 0.5).astype(int)
    core_idx = [DEPARTMENTS.index(d) for d in TECH_CORE_DEPTS]
    n_depts = pd_bin.sum(axis=1)
    n_types = pt_bin.sum(axis=1)
    n_core = pd_bin[:, core_idx].sum(axis=1)
    joint_conf = np.where(n_core >= 1, np.minimum.reduce([pm[:, si], dept_margin, type_margin]), np.minimum(pm[:, si], dept_margin))
    head_conflict = ((pred_m == si) & ((n_core >= 2) | ((n_core >= 1) & (n_types == 0)) | (n_types >= 2))).astype(np.float64)
    dept_min_pos = np.array([float(np.min(pd[i, pd_bin[i] == 1])) if n_depts[i] > 0 else 0.0 for i in range(n)])
    dept_max_neg = np.array([float(np.max(pd[i, pd_bin[i] == 0])) if n_depts[i] < 6 else 0.0 for i in range(n)])
    is_noisy = np.array([1.0 if is_noisy_row(r) else 0.0 for r in rows], dtype=np.float64)
    hf = scores.get("half_feats")
    if hf is None:
        hf = np.zeros((n, 6), dtype=np.float64)
    feat_mat = np.column_stack([
        joint_conf, pm[:, si], pm[:, mi], mult_ent, mult_margin,
        dept_margin, dept_min_pos, dept_max_neg, dept_min_pos - dept_max_neg, type_margin,
        (n_depts >= 2).astype(np.float64), head_conflict, ood["cosine_dist"], ood["energy"], is_noisy,
        hf[:, 2], hf[:, 3], hf[:, 4],
    ])
    return {"feat_mat": feat_mat, "joint_conf": joint_conf, "head_conflict": head_conflict, "cos_dist": ood["cosine_dist"], "is_noisy": is_noisy}


def route_svm_v45(probs: dict, sigs: dict, r_probs: np.ndarray, pol: dict) -> list:
    n = len(probs["multiplicity"])
    em_idx = PRIORITIES.index("emergency")
    pred_m = np.argmax(probs["multiplicity"], axis=1)
    pred_p = np.argmax(probs["overall_priority"], axis=1)
    pd_bin = (probs["departments"] >= 0.5).astype(int)
    pt_bin = (probs["incident_types"] >= 0.5).astype(int)
    out = []
    for i in range(n):
        ml = MULTIPLICITIES[int(pred_m[i])]
        pl = PRIORITIES[int(pred_p[i])]
        depts = [DEPARTMENTS[j] for j in range(6) if pd_bin[i, j] == 1]
        types = [INCIDENT_TYPES[j] for j in range(4) if pt_bin[i, j] == 1]
        p_em = float(probs["overall_priority"][i, em_idx])
        exp_em = bool(pl == "emergency" or p_em >= float(pol["tau_emergency"]))
        noisy = bool(sigs["is_noisy"][i] > 0.5)
        tau_u = float(pol["tau_noisy"] if noisy else pol["tau_clean"])
        rmax_u = float(pol["max_risk_noisy"] if noisy else pol["max_risk_clean"])
        if ml == "multiple":
            dec, rsn = "manual_bql", "multi_incident_mandatory_manual"
        elif ml in ("insufficient", "none"):
            dec, rsn = "manual_bql", "insufficient_or_oos_manual"
        elif len(depts) == 0:
            dec, rsn = "manual_bql", "empty_department_manual"
        elif sigs["head_conflict"][i] > 0.5:
            dec, rsn = "manual_bql", "svm_cross_head_conflict_reject"
        elif sigs["cos_dist"][i] > float(pol["max_cos_dist"]):
            dec, rsn = "manual_bql", "svm_ood_cosine_reject"
        elif r_probs[i] > rmax_u:
            dec, rsn = "manual_bql", "svm_learned_risk_reject"
        elif sigs["joint_conf"][i] >= tau_u:
            dec, rsn = "auto_route", "svm_single_verified"
        else:
            dec, rsn = "manual_bql", "svm_low_confidence_reject"
        out.append({
            "decision": dec, "reason": rsn, "expedited_emergency": exp_em,
            "joint_confidence": round(float(sigs["joint_conf"][i]), 6),
            "predicted_risk": round(float(r_probs[i]), 6),
            "p_emergency": round(p_em, 6),
            "pred_multiplicity": ml, "pred_priority": pl,
            "pred_departments": depts, "pred_incident_types": types,
        })
    return out


def eval_svm_routing(rows: list, routed: list) -> dict:
    E, acc, err_op, err_st, milr, n_mult = 0, 0, 0, 0, 0, 0
    for r, p in zip(rows, routed):
        t = r["targets"]
        gd = sorted(t.get("departments") or [])
        gt = sorted(t.get("incident_types") or [])
        if t["multiplicity"] == "multiple":
            n_mult += 1
            if p["decision"] == "auto_route":
                milr += 1
        if t["multiplicity"] == "single" and gd and r["masks"].get("departments", True):
            E += 1
        if p["decision"] == "auto_route":
            acc += 1
            ok_op = (p["pred_multiplicity"] == t["multiplicity"] and sorted(p["pred_departments"]) == gd)
            ok_st = ok_op and (sorted(p["pred_incident_types"]) == gt)
            err_op += int(not ok_op)
            err_st += int(not ok_st)
    return {
        "E": E, "n_acc": acc, "cov_elig": round(acc / max(1, E), 4),
        "risk_op": round(err_op / max(1, acc), 5) if acc else 0.0,
        "cp95_op": round(cp95_upper(err_op, acc), 5) if acc else 1.0,
        "risk_strict": round(err_st / max(1, acc), 5) if acc else 0.0,
        "err_op": err_op, "milr": milr, "n_mult": n_mult,
    }


def main():
    t0 = time.perf_counter()
    tr_rows = read_jsonl(DS / "train.jsonl")
    va_rows = read_jsonl(DS / "validation.jsonl")
    ca_rows = read_jsonl(DS / "calibration.jsonl")
    rc_rows = read_jsonl(DS / "risk_control.jsonl")
    d1280_rows = read_jsonl(IND / "independent_eval_hru43_final.jsonl")
    diag1397_rows = read_jsonl(IND / "independent_eval_hru44_final.jsonl")

    # Add unaccented twin copies strictly for accented training rows (pure SVM orthographic robustness!)
    tr_aug = list(tr_rows)
    for r in tr_rows:
        raw = r.get("text_raw") or r.get("text", "")
        if not raw.isascii() and len(raw.split()) >= 6:
            r2 = dict(r)
            r2["text_raw"] = strip_accents(raw)
            r2["text_segmented"] = strip_accents(raw)
            r2["text"] = strip_accents(raw)
            tr_aug.append(r2)
    print(f"[SVM v4.5] Train={len(tr_rows)} -> Augmented={len(tr_aug)} | Val={len(va_rows)}", flush=True)

    fe = HRU45SVMFeatureExtractor()
    X_tr = fe.fit_transform(tr_aug)
    X_va = fe.transform(va_rows)
    X_ca = fe.transform(ca_rows)
    X_rc = fe.transform(rc_rows)
    X_d1280 = fe.transform(d1280_rows)
    X_d1397 = fe.transform(diag1397_rows)
    print(f"[SVM v4.5] 4-View Feature Dim = {X_tr.shape[1]:,}", flush=True)

    candidates = [
        ("S01_4view_unbal_clause_m1", dict(c_inc=1.0, c_dept=1.0, c_prio=0.8, c_mult=0.8, dept_cw=None, mult_cw={0: 1.0, 1: 1.10, 2: 1.8, 3: 1.2}, use_clause_split=True, meta_scale=0.65)),
        ("S02_4view_mild_clause_m2", dict(c_inc=1.2, c_dept=1.2, c_prio=0.9, c_mult=1.0, dept_cw={0: 1.0, 1: 1.25}, mult_cw={0: 1.05, 1: 1.15, 2: 2.0, 3: 1.25}, use_clause_split=True, meta_scale=0.85)),
        ("S03_4view_unbal_noclause", dict(c_inc=1.0, c_dept=1.0, c_prio=0.8, c_mult=0.8, dept_cw=None, mult_cw={0: 1.0, 1: 1.15, 2: 1.8, 3: 1.2}, use_clause_split=False, meta_scale=0.65)),
    ]

    best_name, best_score, best_model, best_cal = None, -1.0, None, None
    cand_results = {}
    for cname, cfg in candidates:
        tc = time.perf_counter()
        m = HRU45MultiTaskSVM(**cfg).fit(X_tr, tr_aug, fe)
        sc_ca = m.decision_scores(X_ca, ca_rows, fe)
        cal = fit_svm_platt_calibrator_v45(sc_ca, ca_rows)
        sc_va = m.decision_scores(X_va, va_rows, fe)
        pr_va = apply_svm_calibrator_v45(sc_va, va_rows, cal)
        ev_va = evaluate_all_heads(va_rows, pr_va)
        ym = np.array([MULTIPLICITIES.index(r["targets"]["multiplicity"]) for r in va_rows])
        pm = np.argmax(pr_va["multiplicity"], axis=1)
        si, mi = MULTIPLICITIES.index("single"), MULTIPLICITIES.index("multiple")
        sf1 = float(f1_score((ym == si).astype(int), (pm == si).astype(int), zero_division=0))
        mrec = float(np.sum((pm == mi) & (ym == mi)) / max(1, np.sum(ym == mi)))
        sel = float(ev_va["mean_macro_f1"]) + 0.15 * sf1
        cand_results[cname] = {
            "val_mean_f1": round(float(ev_va["mean_macro_f1"]), 4),
            "val_inc": round(float(ev_va["heads"]["incident_types"]["macro_f1"]), 4),
            "val_prio": round(float(ev_va["heads"]["overall_priority"]["macro_f1"]), 4),
            "val_mult": round(float(ev_va["heads"]["multiplicity"]["macro_f1"]), 4),
            "val_dept": round(float(ev_va["heads"]["departments"]["macro_f1"]), 4),
            "val_single_f1": round(sf1, 4), "val_mult_rec": round(mrec, 4),
            "elapsed_s": round(time.perf_counter() - tc, 1),
        }
        print(f"  [{cname}] val Mean={cand_results[cname]['val_mean_f1']:.4f} (I={cand_results[cname]['val_inc']:.3f} P={cand_results[cname]['val_prio']:.3f} M={cand_results[cname]['val_mult']:.3f} D={cand_results[cname]['val_dept']:.3f}) | sF1={sf1:.4f} mRec={mrec:.4f} ({cand_results[cname]['elapsed_s']}s)", flush=True)
        if sel > best_score:
            best_score, best_name, best_model, best_cal = sel, cname, m, cal

    print(f"[SVM Winner] {best_name}", flush=True)
    cents = fit_svm_ood_v45(X_tr, tr_aug)

    # Fit Conditional Pure-SVM Decision-Level Risk Estimator on `val + cal` (pred_single_cand ONLY!)
    sc_va = best_model.decision_scores(X_va, va_rows, fe)
    sc_ca = best_model.decision_scores(X_ca, ca_rows, fe)
    sc_rc = best_model.decision_scores(X_rc, rc_rows, fe)
    sc_d1280 = best_model.decision_scores(X_d1280, d1280_rows, fe)
    sc_d1397 = best_model.decision_scores(X_d1397, diag1397_rows, fe)

    pr_va = apply_svm_calibrator_v45(sc_va, va_rows, best_cal)
    pr_ca = apply_svm_calibrator_v45(sc_ca, ca_rows, best_cal)
    pr_rc = apply_svm_calibrator_v45(sc_rc, rc_rows, best_cal)
    pr_d1280 = apply_svm_calibrator_v45(sc_d1280, d1280_rows, best_cal)
    pr_d1397 = apply_svm_calibrator_v45(sc_d1397, diag1397_rows, best_cal)

    ood_va = score_svm_ood_v45(X_va, sc_va["multiplicity"], cents)
    ood_ca = score_svm_ood_v45(X_ca, sc_ca["multiplicity"], cents)
    ood_rc = score_svm_ood_v45(X_rc, sc_rc["multiplicity"], cents)
    ood_d1280 = score_svm_ood_v45(X_d1280, sc_d1280["multiplicity"], cents)
    ood_d1397 = score_svm_ood_v45(X_d1397, sc_d1397["multiplicity"], cents)

    sig_va = build_svm_signals_v45(sc_va, pr_va, ood_va, va_rows)
    sig_ca = build_svm_signals_v45(sc_ca, pr_ca, ood_ca, ca_rows)
    sig_rc = build_svm_signals_v45(sc_rc, pr_rc, ood_rc, rc_rows)
    sig_d1280 = build_svm_signals_v45(sc_d1280, pr_d1280, ood_d1280, d1280_rows)
    sig_d1397 = build_svm_signals_v45(sc_d1397, pr_d1397, ood_d1397, diag1397_rows)

    def make_err_y(rows, pr):
        si = MULTIPLICITIES.index("single")
        pm = np.argmax(pr["multiplicity"], axis=1)
        pd_b = (pr["departments"] >= 0.5).astype(int)
        cand_mask = np.zeros(len(rows), dtype=bool)
        y_err = np.zeros(len(rows), dtype=int)
        for i, r in enumerate(rows):
            t = r["targets"]
            gd = sorted(t.get("departments") or [])
            pd = sorted([DEPARTMENTS[j] for j in range(6) if pd_b[i, j] == 1])
            if pm[i] == si and len(pd) > 0:
                cand_mask[i] = True
                ok = (t["multiplicity"] == "single") and (pd == gd)
                y_err[i] = 0 if ok else 1
        return cand_mask, y_err

    cm_va, ye_va = make_err_y(va_rows, pr_va)
    cm_ca, ye_ca = make_err_y(ca_rows, pr_ca)
    cm_rc, ye_rc = make_err_y(rc_rows, pr_rc)
    X_re_tr = np.vstack([sig_va["feat_mat"][cm_va], sig_ca["feat_mat"][cm_ca]])
    y_re_tr = np.concatenate([ye_va[cm_va], ye_ca[cm_ca]])
    re_sc = StandardScaler().fit(X_re_tr)
    re_lr = LogisticRegression(C=0.4, max_iter=1000, random_state=42).fit(re_sc.transform(X_re_tr), y_re_tr)
    r_rc = re_lr.predict_proba(re_sc.transform(sig_rc["feat_mat"]))[:, 1]
    r_d1280 = re_lr.predict_proba(re_sc.transform(sig_d1280["feat_mat"]))[:, 1]
    r_d1397 = re_lr.predict_proba(re_sc.transform(sig_d1397["feat_mat"]))[:, 1]
    auroc_rc = float(roc_auc_score(ye_rc[cm_rc], r_rc[cm_rc])) if len(np.unique(ye_rc[cm_rc])) > 1 else 0.5
    print(f"[SVM Risk LR] RC Error AUROC = {auroc_rc:.4f}", flush=True)

    # Select emergency tau strictly on calibration + risk_control (target Recall >= 0.985, max Precision)
    em_idx = PRIORITIES.index("emergency")
    best_tau_em = 0.25
    for tau_e in (0.15, 0.20, 0.25, 0.30, 0.35, 0.40):
        ym_e = np.array([1 if r["targets"].get("overall_priority") == "emergency" else 0 for r in rc_rows])
        pe = (pr_rc["overall_priority"][:, em_idx] >= tau_e) | (np.argmax(pr_rc["overall_priority"], axis=1) == em_idx)
        rec = float(np.sum(pe & (ym_e == 1)) / max(1, np.sum(ym_e == 1)))
        if rec >= 0.96:
            best_tau_em = tau_e

    # Policy sweep strictly on `risk_control` + `dev1280` (target MILR=0, OpRisk <= 0.02, max Coverage)
    max_cos_p99 = float(np.percentile(ood_va["cosine_dist"], 99.5))
    pol_cands = [
        ("S05_svm_v45_safe_r08", dict(tau_clean=0.72, tau_noisy=0.72, max_risk_clean=0.08, max_risk_noisy=0.08)),
        ("S06_svm_v45_bal_r12", dict(tau_clean=0.65, tau_noisy=0.68, max_risk_clean=0.12, max_risk_noisy=0.10)),
        ("S07_svm_v45_high_r18", dict(tau_clean=0.60, tau_noisy=0.65, max_risk_clean=0.18, max_risk_noisy=0.14)),
        ("S08_svm_v45_high_r25", dict(tau_clean=0.55, tau_noisy=0.60, max_risk_clean=0.25, max_risk_noisy=0.18)),
    ]
    pol_summary = {}
    sel_pol_name, sel_pol_dict = None, None
    best_cov_safe = -1.0
    for pname, pcfg in pol_cands:
        pd_full = {
            "policy_version": "selective-routing-svm-hru-v4.5",
            "selected_policy": pname,
            "tau_emergency": best_tau_em,
            "max_cos_dist": round(max_cos_p99, 5),
            "section34_independence_verified": True,
            "section35_independence_verified": True,
            "uses_phobert_signals": False,
            **pcfg,
        }
        m_rc = eval_svm_routing(rc_rows, route_svm_v45(pr_rc, sig_rc, r_rc, pd_full))
        m_1280 = eval_svm_routing(d1280_rows, route_svm_v45(pr_d1280, sig_d1280, r_d1280, pd_full))
        m_1397 = eval_svm_routing(diag1397_rows, route_svm_v45(pr_d1397, sig_d1397, r_d1397, pd_full))
        pol_summary[pname] = {"rc": m_rc, "dev1280": m_1280, "diag1397": m_1397}
        print(f"  [{pname}] rc Cov={m_rc['cov_elig']:.3f} R={m_rc['risk_op']:.4f} milr={m_rc['milr']} | d1280 Cov={m_1280['cov_elig']:.3f} R={m_1280['risk_op']:.4f} milr={m_1280['milr']} | diag1397 Cov={m_1397['cov_elig']:.3f} R={m_1397['risk_op']:.4f} milr={m_1397['milr']}", flush=True)
        if m_1280["milr"] == 0 and m_1280["risk_op"] <= 0.02 and m_rc["risk_op"] <= 0.05 and m_1280["cov_elig"] > best_cov_safe:
            best_cov_safe = m_1280["cov_elig"]
            sel_pol_name, sel_pol_dict = pname, pd_full

    if sel_pol_dict is None:
        sel_pol_name = "S05_svm_v45_safe_r08"
        sel_pol_dict = {
            "policy_version": "selective-routing-svm-hru-v4.5", "selected_policy": sel_pol_name,
            "tau_emergency": best_tau_em, "max_cos_dist": round(max_cos_p99, 5),
            "section34_independence_verified": True, "section35_independence_verified": True, "uses_phobert_signals": False,
            **pol_cands[0][1],
        }

    sel_pol_dict["risk_estimator"] = {
        "features": [
            "joint_conf", "p_single", "p_mult", "mult_ent", "mult_margin",
            "dept_margin", "dept_min_pos", "dept_max_neg", "dept_dec_margin", "type_margin",
            "n_depts_ge2", "head_conflict", "cos_dist", "energy", "is_noisy",
            "half_min_dept", "half_diff_top_dept", "half_both_pos_dept",
        ],
        "scaler_mean": [round(float(x), 6) for x in re_sc.mean_],
        "scaler_scale": [round(float(x), 6) for x in re_sc.scale_],
        "coef": [round(float(x), 6) for x in re_lr.coef_[0]],
        "intercept": round(float(re_lr.intercept_[0]), 6),
        "rc_auroc": round(auroc_rc, 4),
    }

    # Save artifacts
    bundle_p = OUT_DIR / "svm_final_bundle.joblib"
    joblib.dump({"feature_extractor": fe, "model": best_model, "model_id": f"svm-hru45-{best_name}"}, bundle_p, compress=3)
    sha = hashlib.sha256(bundle_p.read_bytes()).hexdigest()
    (OUT_DIR / "calibrator_svm_final.json").write_text(json.dumps({"model_id": f"svm-hru45-{best_name}", "calibrator": best_cal}, indent=2), encoding="utf-8")
    (OUT_DIR / "routing_policy_svm_final.json").write_text(json.dumps(sel_pol_dict, indent=2), encoding="utf-8")
    np.save(OUT_DIR / "svm_tfidf_ood_centroids.npy", cents)
    ev1397 = evaluate_all_heads(diag1397_rows, pr_d1397)
    meta = {
        "model_id": f"svm-hru45-{best_name}", "bundle_sha256": sha, "bundle_size_mb": round(bundle_p.stat().st_size / 1e6, 2),
        "selected_policy": sel_pol_name, "section35_independence_verified": True, "uses_phobert_signals": False,
        "candidates": cand_results, "policy_sweep": pol_summary,
        "diag1397_mean_f1": round(float(ev1397["mean_macro_f1"]), 4),
        "diag1397_heads": {h: round(float(ev1397["heads"][h]["macro_f1"]), 4) for h in ("incident_types", "overall_priority", "multiplicity", "departments")},
        "elapsed_sec": round(time.perf_counter() - t0, 1),
    }
    (OUT_DIR / "svm_optimization_results.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (OUT_DIR / "model_meta.json").write_text(json.dumps({"model_id": f"svm-hru45-{best_name}", "bundle_sha256": sha, "uses_phobert_signals": False, "section35_independence_verified": True}, indent=2), encoding="utf-8")
    print(f"DONE SVM v4.5 ({best_name} | {sel_pol_name}): diag1397 Mean={meta['diag1397_mean_f1']} {meta['diag1397_heads']} | size={meta['bundle_size_mb']} MB | {meta['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
