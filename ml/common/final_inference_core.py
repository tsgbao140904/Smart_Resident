"""Standalone Production & Research Core for `phobert-final` and `svm-final`.

100% self-contained inside `04_mo_hinh_hoc_sau/common/` — ZERO imports from any legacy
`phien_ban_v2/`, `phien_ban_v21/`, or root v1 training/calibration scripts!
"""

import os
import random
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import Dataset
from transformers import AutoConfig, AutoModel, PhobertTokenizer

COMMON_DIR = Path(__file__).resolve().parent
if str(COMMON_DIR) not in sys.path:
    sys.path.insert(0, str(COMMON_DIR))

from label_config import (  # noqa: E402
    DEPARTMENTS,
    INCIDENT_TYPES,
    MULTIPLICITIES,
    PRIORITIES,
    encode_row_targets,
)

ALL_HEADS = ("incident_types", "overall_priority", "multiplicity", "departments")
HEAD_NUM_CLASSES = {
    "incident_types": len(INCIDENT_TYPES),
    "overall_priority": len(PRIORITIES),
    "multiplicity": len(MULTIPLICITIES),
    "departments": len(DEPARTMENTS),
}
AUX_COUNT_CLASSES = 4
INCIDENT_RELATIONS = ("single_clear", "symptom_of", "cause_consequence", "independent_multi", "none_or_uncertain")
NUM_REL_CLASSES = len(INCIDENT_RELATIONS)
NUM_BIO_CLASSES = 5
TECH_CORE_DEPTS = {"electrical", "plumbing", "elevator_vendor", "janitorial"}
LOG_EPS = 1e-7
FINAL_DATASET_MANIFEST_SHA256 = "c4f67febd8eadb419dccb68e9b15a6d4cd7cc5e7cca5606e24ff684306cba1c1"


def corn_3logits_to_probs_final(
    raw_prio_logits: np.ndarray,
    temps=(1.0, 1.0, 1.0),
    biases=(0.0, 0.0, 0.0),
) -> np.ndarray:
    """Rank-consistent CORN conditional calibration (HRU v4.6): q1=sig((z0+b0)/T0), q2=q1*sig((z1+b1)/T1), q3=q2*sig((z2+b2)/T2)."""
    t = np.clip(np.array(temps, dtype=np.float64).reshape(1, 3), 0.15, 10.0)
    b = np.array(biases, dtype=np.float64).reshape(1, 3)
    z = np.clip((raw_prio_logits[:, :3].astype(np.float64) + b) / t, -30.0, 30.0)
    s = 1.0 / (1.0 + np.exp(-z))
    q1 = s[:, 0]
    q2 = q1 * s[:, 1]
    q3 = q2 * s[:, 2]
    p = np.column_stack([
        np.clip(1.0 - q1, 1e-6, 1.0),
        np.clip(q1 - q2, 1e-6, 1.0),
        np.clip(q2 - q3, 1e-6, 1.0),
        np.clip(q3, 1e-6, 1.0),
    ])
    return (p / p.sum(axis=1, keepdims=True)).astype(np.float64)


def transform_features_logodds_final(feat_mat: np.ndarray) -> np.ndarray:
    """Smooth [0.01, 0.99] bounded log-odds transform for HRU v4.6 stable Risk Estimator (eliminates Case 3 step cliffs)."""
    X = feat_mat.astype(np.float64).copy()
    for c in (0, 1, 2, 5, 6, 7, 9, 14, 15, 16, 17):
        p = np.clip(X[:, c], 1e-2, 1.0 - 1e-2)
        X[:, c] = np.log(p / (1.0 - p))
    return X


def corn_logits_to_4class_logits(raw_prio_logits: np.ndarray) -> np.ndarray:
    """CORN (Shi, Cao & Raschka 2023): convert 3 conditional ordinal logits (y>=1, y>=2|y>=1, y>=3|y>=2) to rank-consistent 4-class log-probs."""
    z = np.clip(raw_prio_logits[:, :3], -30.0, 30.0)
    s = 1.0 / (1.0 + np.exp(-z))
    q1 = s[:, 0]
    q2 = q1 * s[:, 1]
    q3 = q2 * s[:, 2]
    p = np.column_stack([
        np.clip(1.0 - q1, 1e-6, 1.0),
        np.clip(q1 - q2, 1e-6, 1.0),
        np.clip(q2 - q3, 1e-6, 1.0),
        np.clip(q3, 1e-6, 1.0),
    ])
    p = p / p.sum(axis=1, keepdims=True)
    return np.log(p).astype(np.float32)


def compute_orth_features(raw_texts: Optional[list], n: int = 1) -> np.ndarray:
    """Pure orthographic metadata (ZERO semantic keywords!): [is_ascii, diac_ratio, is_noisy_orth]."""
    if raw_texts is None:
        return np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float64), (n, 1))
    feats = []
    for item in raw_texts:
        txt = item if isinstance(item, str) else (item.get("text_raw") or item.get("text", ""))
        is_asc = 1.0 if txt.isascii() else 0.0
        ws = [w for w in txt.split() if any(ch.isalpha() for ch in w)]
        dr = (sum(1 for w in ws if not w.isascii()) / len(ws)) if ws else 1.0
        noisy = 1.0 if (is_asc > 0.5 or dr < 0.28) else 0.0
        feats.append([is_asc, dr, noisy])
    return np.array(feats, dtype=np.float64)


def set_deterministic_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)


def load_phobert_tokenizer(tokenizer_dir) -> PhobertTokenizer:
    return PhobertTokenizer.from_pretrained(
        str(tokenizer_dir),
        local_files_only=True,
        clean_up_tokenization_spaces=False,
    )


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -40.0, 40.0)))


def _softmax(x: np.ndarray) -> np.ndarray:
    z = x - np.max(x, axis=-1, keepdims=True)
    e = np.exp(z)
    return e / np.sum(e, axis=-1, keepdims=True)


def compute_joint_confidence(probs: dict) -> np.ndarray:
    """Joint Selective Confidence:
      s(x) = min( P_cal(mult=single),
                  min_c max(P_cal(dept_c), 1 - P_cal(dept_c)),
                  min_t max(P_cal(type_t), 1 - P_cal(type_t)) )
    """
    single_idx = MULTIPLICITIES.index("single")
    p_single = probs["multiplicity"][:, single_idx]
    p_dept_margin = np.min(np.maximum(probs["departments"], 1.0 - probs["departments"]), axis=1)
    p_type_margin = np.min(np.maximum(probs["incident_types"], 1.0 - probs["incident_types"]), axis=1)
    return np.minimum.reduce([p_single, p_dept_margin, p_type_margin]).astype(np.float64)


class ResidentReportDataset(Dataset):
    """Dataset wrapping *.model.jsonl rows (ONLY text_segmented, targets, masks — zero metadata leak)."""

    def __init__(self, rows, tokenizer, max_length: int = 128):
        self.rows = rows
        self.tokenizer = tokenizer
        self.max_length = max_length
        self.encoded_targets = [encode_row_targets(r) for r in rows]
        self.tokenized = [
            tokenizer(
                r["text"],
                truncation=True,
                max_length=max_length,
                padding=False,
                return_attention_mask=True,
            )
            for r in rows
        ]

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, idx: int) -> dict:
        row = self.rows[idx]
        tok = self.tokenized[idx]
        t = self.encoded_targets[idx]
        return {
            "sample_id": row["sample_id"],
            "input_ids": tok["input_ids"],
            "attention_mask": tok["attention_mask"],
            "incident_types": t["incident_types"],
            "incident_types_mask": t["incident_types_mask"],
            "overall_priority": t["overall_priority"],
            "overall_priority_mask": t["overall_priority_mask"],
            "multiplicity": t["multiplicity"],
            "multiplicity_mask": t["multiplicity_mask"],
            "departments": t["departments"],
            "departments_mask": t["departments_mask"],
        }


class DynamicPaddingCollator:
    """Pads each mini-batch dynamically to the longest sequence in that batch (<= max_length)."""

    def __init__(self, pad_token_id: int):
        self.pad_token_id = pad_token_id

    def __call__(self, batch):
        max_len = max(len(item["input_ids"]) for item in batch)
        input_ids, attention_mask = [], []
        for item in batch:
            pad_n = max_len - len(item["input_ids"])
            input_ids.append(item["input_ids"] + [self.pad_token_id] * pad_n)
            attention_mask.append(item["attention_mask"] + [0] * pad_n)

        return {
            "sample_ids": [item["sample_id"] for item in batch],
            "input_ids": torch.tensor(input_ids, dtype=torch.long),
            "attention_mask": torch.tensor(attention_mask, dtype=torch.long),
            "incident_types": torch.tensor([item["incident_types"] for item in batch], dtype=torch.float32),
            "incident_types_mask": torch.tensor([item["incident_types_mask"] for item in batch], dtype=torch.float32),
            "overall_priority": torch.tensor([item["overall_priority"] for item in batch], dtype=torch.long),
            "overall_priority_mask": torch.tensor([item["overall_priority_mask"] for item in batch], dtype=torch.float32),
            "multiplicity": torch.tensor([item["multiplicity"] for item in batch], dtype=torch.long),
            "multiplicity_mask": torch.tensor([item["multiplicity_mask"] for item in batch], dtype=torch.float32),
            "departments": torch.tensor([item["departments"] for item in batch], dtype=torch.float32),
            "departments_mask": torch.tensor([item["departments_mask"] for item in batch], dtype=torch.float32),
        }


class TaskAttentionPooler(nn.Module):
    def __init__(self, hidden_size: int, dropout: float = 0.15):
        super().__init__()
        mid = max(hidden_size // 4, 128)
        self.attn = nn.Sequential(nn.Linear(hidden_size, mid), nn.Tanh(), nn.Linear(mid, 1))
        self.proj = nn.Sequential(
            nn.LayerNorm(hidden_size * 2),
            nn.Dropout(dropout),
            nn.Linear(hidden_size * 2, hidden_size),
            nn.GELU(),
            nn.Dropout(dropout),
        )

    def forward(self, seq_h: torch.Tensor, cls_h: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        scores = self.attn(seq_h).squeeze(-1).masked_fill(attention_mask == 0, -1e4)
        weights = torch.softmax(scores, dim=-1).unsqueeze(-1)
        attended = torch.sum(seq_h * weights, dim=1)
        return self.proj(torch.cat([cls_h, attended], dim=-1))


class PhoBertEventAwareFinalModel(nn.Module):
    """Official `phobert-final` Pure Transformer Event-Aware Multi-task Architecture
    (Last-4-Layer Weighted Fusion + 5 Task-Specific Attention Poolers + Aux Count Head + Cross-Head Fusion).
    """

    def __init__(
        self,
        model_dir: str,
        dropout: float = 0.15,
        use_aux_count: bool = True,
        use_cross_head_fusion: bool = True,
        from_config_only: bool = True,
    ):
        super().__init__()
        self.active_heads = ALL_HEADS
        self.use_aux_count = bool(use_aux_count)
        self.use_cross_head_fusion = bool(use_cross_head_fusion)

        self.config = AutoConfig.from_pretrained(str(model_dir), local_files_only=True)
        self.config.output_hidden_states = True
        self.encoder = (
            AutoModel.from_config(self.config)
            if from_config_only
            else AutoModel.from_pretrained(str(model_dir), config=self.config, local_files_only=True)
        )

        H = self.config.hidden_size
        self.num_fusion_layers = 4
        self.layer_weights = nn.Parameter(torch.zeros(self.num_fusion_layers))

        self.pool_inc = TaskAttentionPooler(H, dropout=dropout)
        self.pool_prio = TaskAttentionPooler(H, dropout=dropout)
        self.pool_mult = TaskAttentionPooler(H, dropout=dropout)
        self.pool_dept = TaskAttentionPooler(H, dropout=dropout)
        self.pool_cnt = TaskAttentionPooler(H, dropout=dropout) if self.use_aux_count else None

        self.head_inc = nn.Linear(H, HEAD_NUM_CLASSES["incident_types"])
        self.head_prio = nn.Linear(H, HEAD_NUM_CLASSES["overall_priority"])
        self.head_cnt = nn.Linear(H, AUX_COUNT_CLASSES) if self.use_aux_count else None

        if self.use_cross_head_fusion:
            mult_in = H + HEAD_NUM_CLASSES["incident_types"] + (AUX_COUNT_CLASSES + H if self.use_aux_count else 0)
            self.mult_fuse = nn.Sequential(
                nn.LayerNorm(mult_in),
                nn.Dropout(dropout),
                nn.Linear(mult_in, H // 2),
                nn.GELU(),
                nn.Dropout(dropout),
                nn.Linear(H // 2, HEAD_NUM_CLASSES["multiplicity"]),
            )
            dept_in = (
                H
                + HEAD_NUM_CLASSES["incident_types"]
                + HEAD_NUM_CLASSES["overall_priority"]
                + HEAD_NUM_CLASSES["multiplicity"]
            )
            self.dept_fuse = nn.Sequential(
                nn.LayerNorm(dept_in),
                nn.Dropout(dropout),
                nn.Linear(dept_in, H // 2),
                nn.GELU(),
                nn.Dropout(dropout),
                nn.Linear(H // 2, HEAD_NUM_CLASSES["departments"]),
            )
        else:
            self.mult_fuse = nn.Linear(H, HEAD_NUM_CLASSES["multiplicity"])
            self.dept_fuse = nn.Linear(H, HEAD_NUM_CLASSES["departments"])

    def _fuse_layers(self, hidden_states: Tuple[torch.Tensor, ...]) -> torch.Tensor:
        last4 = torch.stack(hidden_states[-self.num_fusion_layers:], dim=0)
        w = torch.softmax(self.layer_weights, dim=0).view(-1, 1, 1, 1)
        return torch.sum(last4 * w, dim=0)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor, return_aux: bool = False) -> dict:
        outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask, output_hidden_states=True)
        fused = self._fuse_layers(outputs.hidden_states)
        cls_h = fused[:, 0, :]

        r_inc = self.pool_inc(fused, cls_h, attention_mask)
        r_prio = self.pool_prio(fused, cls_h, attention_mask)
        r_mult = self.pool_mult(fused, cls_h, attention_mask)
        r_dept = self.pool_dept(fused, cls_h, attention_mask)

        logits_inc = self.head_inc(r_inc)
        logits_prio = self.head_prio(r_prio)

        logits_cnt, r_cnt = None, None
        if self.use_aux_count:
            r_cnt = self.pool_cnt(fused, cls_h, attention_mask)
            logits_cnt = self.head_cnt(r_cnt)

        if self.use_cross_head_fusion:
            p_inc = torch.sigmoid(logits_inc)
            if self.use_aux_count:
                p_cnt = torch.softmax(logits_cnt, dim=-1)
                logits_mult = self.mult_fuse(torch.cat([r_mult, r_cnt, p_inc, p_cnt], dim=-1))
            else:
                logits_mult = self.mult_fuse(torch.cat([r_mult, p_inc], dim=-1))
            logits_dept = self.dept_fuse(
                torch.cat(
                    [r_dept, p_inc, torch.softmax(logits_prio, dim=-1), torch.softmax(logits_mult, dim=-1)],
                    dim=-1,
                )
            )
        else:
            logits_mult = self.mult_fuse(r_mult)
            logits_dept = self.dept_fuse(r_dept)

        out = {
            "incident_types": logits_inc,
            "overall_priority": logits_prio,
            "multiplicity": logits_mult,
            "departments": logits_dept,
        }
        if return_aux and self.use_aux_count:
            out["incident_count_aux"] = logits_cnt
        return out


def apply_calibrator_final(logits: dict, cal: dict, raw_texts: Optional[list] = None) -> dict:
    method = cal.get("method", "per_head_temperature")

    def _apply_single(sub_cal: dict) -> dict:
        m = sub_cal.get("method", "per_head_temperature")
        pr = {}
        for head in ("incident_types", "departments", "overall_priority", "multiplicity"):
            z = logits[head]
            hp = sub_cal["heads"][head]
            if head == "overall_priority" and "corn_temps" in hp and "corn_raw_logits" in logits:
                pr[head] = corn_3logits_to_probs_final(
                    logits["corn_raw_logits"],
                    temps=hp["corn_temps"],
                    biases=hp.get("corn_biases", [0.0, 0.0, 0.0]),
                )
                continue
            if m == "vector_scaling":
                zc = z * np.array(hp["w"], dtype=np.float64)[None, :] + np.array(hp["b"], dtype=np.float64)[None, :]
            elif "T_vec" in hp:
                zc = z / np.array(hp["T_vec"], dtype=np.float64)[None, :]
            else:
                zc = z / float(hp["T"])
            pr[head] = _sigmoid(zc) if head in ("incident_types", "departments") else _softmax(zc)
        return pr

    if method in ("subgroup_partial_pooling_temperature", "subgroup_partial_pooling_corn_temperature"):
        if raw_texts is None:
            probs = _apply_single(cal["global"])
        else:
            p_clean = _apply_single(cal["clean"])
            p_noisy = _apply_single(cal["noisy"])
            noisy_m = compute_orth_features(raw_texts, n=len(logits["multiplicity"]))[:, 2] > 0.5
            probs = {}
            for head in ("incident_types", "departments", "overall_priority", "multiplicity"):
                arr = np.empty_like(p_clean[head])
                arr[~noisy_m] = p_clean[head][~noisy_m]
                arr[noisy_m] = p_noisy[head][noisy_m]
                probs[head] = arr
    else:
        probs = _apply_single(cal)

    if "incident_count_aux" in logits:
        probs["incident_count_aux"] = _softmax(logits["incident_count_aux"])
    return probs


def route_predictions_final(
    probs: dict,
    tau_route: float,
    tau_emergency: float = 0.20,
    require_cross_head_consistency: bool = True,
) -> list:
    n = probs["multiplicity"].shape[0]
    em_idx = PRIORITIES.index("emergency")
    pred_mult_idx = np.argmax(probs["multiplicity"], axis=1)
    pred_prio_idx = np.argmax(probs["overall_priority"], axis=1)
    pred_depts_bin = (probs["departments"] >= 0.5).astype(int)
    pred_types_bin = (probs["incident_types"] >= 0.5).astype(int)
    scores = compute_joint_confidence(probs)

    decisions = []
    for i in range(n):
        mult_lbl = MULTIPLICITIES[int(pred_mult_idx[i])]
        prio_lbl = PRIORITIES[int(pred_prio_idx[i])]
        dept_lbls = [DEPARTMENTS[j] for j in range(len(DEPARTMENTS)) if pred_depts_bin[i, j] == 1]
        type_lbls = [INCIDENT_TYPES[j] for j in range(len(INCIDENT_TYPES)) if pred_types_bin[i, j] == 1]
        p_em = float(probs["overall_priority"][i, em_idx])
        expedited = bool(prio_lbl == "emergency" or p_em >= tau_emergency)
        conf = float(scores[i])
        tech_depts = [d for d in dept_lbls if d in TECH_CORE_DEPTS]
        head_conflict = mult_lbl == "single" and (
            len(type_lbls) >= 2 or len(tech_depts) >= 2 or len(type_lbls) == 0
        )

        if mult_lbl == "multiple":
            decision, reason = "manual_bql", "multi_incident_mandatory_manual"
        elif mult_lbl in ("insufficient", "none"):
            decision, reason = "manual_bql", "insufficient_or_oos_manual"
        elif len(dept_lbls) == 0:
            decision, reason = "manual_bql", "empty_department_manual"
        elif require_cross_head_consistency and head_conflict:
            decision, reason = "manual_bql", "cross_head_disagreement_reject"
        elif conf >= tau_route:
            decision, reason = "auto_route", "single_incident_high_confidence"
        else:
            decision, reason = "manual_bql", "low_confidence_reject"

        decisions.append(
            {
                "decision": decision,
                "reason": reason,
                "expedited_emergency": expedited,
                "joint_confidence": round(conf, 6),
                "p_emergency": round(p_em, 6),
                "pred_multiplicity": mult_lbl,
                "pred_priority": prio_lbl,
                "pred_departments": dept_lbls,
                "pred_incident_types": type_lbls,
                "head_conflict": bool(head_conflict),
            }
        )
    return decisions


class PhoBertIncidentUnderstandingModel(nn.Module):
    """Official `phobert-final` v4.0 High-Reliability Incident Understanding Pure Transformer Architecture
    (Last-4 Fusion + Token BIO Evidence Head + 5-Class Incident Relation Head + Balanced Bottleneck Cross-Head Fusion).
    """

    def __init__(
        self,
        model_dir: str,
        dropout: float = 0.15,
        use_evidence_bio: bool = True,
        use_relation_head: bool = True,
        use_balanced_fusion: bool = True,
        from_config_only: bool = True,
    ):
        super().__init__()
        self.active_heads = ALL_HEADS
        self.use_evidence_bio = bool(use_evidence_bio)
        self.use_relation_head = bool(use_relation_head)
        self.use_balanced_fusion = bool(use_balanced_fusion)

        self.config = AutoConfig.from_pretrained(str(model_dir), local_files_only=True)
        self.config.output_hidden_states = True
        self.encoder = (
            AutoModel.from_config(self.config)
            if from_config_only
            else AutoModel.from_pretrained(str(model_dir), config=self.config, local_files_only=True)
        )

        H = self.config.hidden_size
        self.num_fusion_layers = 4
        self.layer_weights = nn.Parameter(torch.zeros(self.num_fusion_layers))

        self.pool_inc = TaskAttentionPooler(H, dropout=dropout)
        self.pool_prio = TaskAttentionPooler(H, dropout=dropout)
        self.pool_mult = TaskAttentionPooler(H, dropout=dropout)
        self.pool_dept = TaskAttentionPooler(H, dropout=dropout)
        self.pool_cnt = TaskAttentionPooler(H, dropout=dropout)

        self.head_inc = nn.Linear(H, HEAD_NUM_CLASSES["incident_types"])
        self.head_prio = nn.Linear(H, HEAD_NUM_CLASSES["overall_priority"])
        self.head_cnt = nn.Linear(H, AUX_COUNT_CLASSES)

        if self.use_evidence_bio:
            self.bio_head = nn.Sequential(
                nn.LayerNorm(H),
                nn.Dropout(dropout),
                nn.Linear(H, H // 4),
                nn.GELU(),
                nn.Linear(H // 4, NUM_BIO_CLASSES),
            )
            self.ev_proj = nn.Sequential(nn.LayerNorm(H), nn.Linear(H, 128), nn.GELU())
        else:
            self.bio_head = None
            self.ev_proj = None

        if self.use_relation_head:
            self.pool_rel = TaskAttentionPooler(H, dropout=dropout)
            rel_in = H + (128 * 3 + 4 if self.use_evidence_bio else 0)
            self.head_rel = nn.Sequential(
                nn.LayerNorm(rel_in),
                nn.Dropout(dropout),
                nn.Linear(rel_in, H // 4),
                nn.GELU(),
                nn.Dropout(dropout),
                nn.Linear(H // 4, NUM_REL_CLASSES),
            )
        else:
            self.pool_rel = None
            self.head_rel = None

        if self.use_balanced_fusion:
            self.mult_hidden_proj = nn.Sequential(nn.LayerNorm(H * 2), nn.Dropout(dropout), nn.Linear(H * 2, 128), nn.GELU())
            struct_dim = HEAD_NUM_CLASSES["incident_types"] + AUX_COUNT_CLASSES
            if self.use_relation_head:
                struct_dim += NUM_REL_CLASSES
            if self.use_evidence_bio:
                struct_dim += 4
            self.struct_proj = nn.Sequential(nn.Linear(struct_dim, 64), nn.LayerNorm(64), nn.GELU())
            self.mult_fuse = nn.Sequential(
                nn.LayerNorm(128 + 64),
                nn.Dropout(dropout),
                nn.Linear(128 + 64, 96),
                nn.GELU(),
                nn.Linear(96, HEAD_NUM_CLASSES["multiplicity"]),
            )

            self.dept_hidden_proj = nn.Sequential(nn.LayerNorm(H), nn.Dropout(dropout), nn.Linear(H, 128), nn.GELU())
            dept_sig_dim = HEAD_NUM_CLASSES["incident_types"] + HEAD_NUM_CLASSES["overall_priority"] + HEAD_NUM_CLASSES["multiplicity"] + (NUM_REL_CLASSES if self.use_relation_head else 0)
            self.dept_sig_proj = nn.Sequential(nn.Linear(dept_sig_dim, 64), nn.LayerNorm(64), nn.GELU())
            self.dept_fuse = nn.Sequential(
                nn.LayerNorm(128 + 64),
                nn.Dropout(dropout),
                nn.Linear(128 + 64, 96),
                nn.GELU(),
                nn.Linear(96, HEAD_NUM_CLASSES["departments"]),
            )
        else:
            mult_in = H * 2 + HEAD_NUM_CLASSES["incident_types"] + AUX_COUNT_CLASSES
            self.mult_fuse = nn.Sequential(
                nn.LayerNorm(mult_in), nn.Dropout(dropout), nn.Linear(mult_in, H // 2), nn.GELU(), nn.Dropout(dropout),
                nn.Linear(H // 2, HEAD_NUM_CLASSES["multiplicity"]),
            )
            dept_in = H + HEAD_NUM_CLASSES["incident_types"] + HEAD_NUM_CLASSES["overall_priority"] + HEAD_NUM_CLASSES["multiplicity"]
            self.dept_fuse = nn.Sequential(
                nn.LayerNorm(dept_in), nn.Dropout(dropout), nn.Linear(dept_in, H // 2), nn.GELU(), nn.Dropout(dropout),
                nn.Linear(H // 2, HEAD_NUM_CLASSES["departments"]),
            )

    def _fuse_layers(self, hidden_states: Tuple[torch.Tensor, ...]) -> torch.Tensor:
        last4 = torch.stack(hidden_states[-self.num_fusion_layers :], dim=0)
        w = torch.softmax(self.layer_weights, dim=0).view(-1, 1, 1, 1)
        return torch.sum(last4 * w, dim=0)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor, return_aux: bool = False) -> Dict[str, torch.Tensor]:
        outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask, output_hidden_states=True)
        fused = self._fuse_layers(outputs.hidden_states)
        cls_h = fused[:, 0, :]

        r_inc = self.pool_inc(fused, cls_h, attention_mask)
        r_prio = self.pool_prio(fused, cls_h, attention_mask)
        r_mult = self.pool_mult(fused, cls_h, attention_mask)
        r_dept = self.pool_dept(fused, cls_h, attention_mask)
        r_cnt = self.pool_cnt(fused, cls_h, attention_mask)

        logits_inc = self.head_inc(r_inc)
        logits_prio = self.head_prio(r_prio)
        logits_cnt = self.head_cnt(r_cnt)

        p_inc = torch.sigmoid(logits_inc)
        p_cnt = torch.softmax(logits_cnt, dim=-1)
        p_prio = torch.softmax(logits_prio, dim=-1)

        logits_bio, ev_stats, e1_p, e2_p = None, None, None, None
        if self.use_evidence_bio and self.bio_head is not None and self.ev_proj is not None:
            logits_bio = self.bio_head(fused)
            p_bio = torch.softmax(logits_bio, dim=-1)
            tok_mask = attention_mask.float()
            w1 = (p_bio[:, :, 1] + p_bio[:, :, 2]) * tok_mask
            w2 = (p_bio[:, :, 3] + p_bio[:, :, 4]) * tok_mask
            tok_len = tok_mask.sum(dim=1, keepdim=True).clamp(min=1.0)
            e1_raw = torch.sum(fused * w1.unsqueeze(-1), dim=1) / w1.sum(dim=1, keepdim=True).clamp(min=1e-4)
            e2_raw = torch.sum(fused * w2.unsqueeze(-1), dim=1) / w2.sum(dim=1, keepdim=True).clamp(min=1e-4)
            e1_p = self.ev_proj(e1_raw)
            e2_p = self.ev_proj(e2_raw)
            ev_stats = torch.cat(
                [
                    w1.max(dim=1, keepdim=True).values,
                    w1.sum(dim=1, keepdim=True) / tok_len,
                    w2.max(dim=1, keepdim=True).values,
                    w2.sum(dim=1, keepdim=True) / tok_len,
                ],
                dim=-1,
            )

        logits_rel, p_rel = None, None
        if self.use_relation_head and self.head_rel is not None and self.pool_rel is not None:
            r_rel = self.pool_rel(fused, cls_h, attention_mask)
            if self.use_evidence_bio and e1_p is not None and e2_p is not None and ev_stats is not None:
                rel_feat = torch.cat([r_rel, e1_p, e2_p, torch.abs(e1_p - e2_p), ev_stats], dim=-1)
            else:
                rel_feat = r_rel
            logits_rel = self.head_rel(rel_feat)
            p_rel = torch.softmax(logits_rel, dim=-1)

        if self.use_balanced_fusion:
            mh = self.mult_hidden_proj(torch.cat([r_mult, r_cnt], dim=-1))
            sig_parts = [p_inc, p_cnt]
            if p_rel is not None:
                sig_parts.append(p_rel)
            if ev_stats is not None:
                sig_parts.append(ev_stats)
            ms = self.struct_proj(torch.cat(sig_parts, dim=-1))
            logits_mult = self.mult_fuse(torch.cat([mh, ms], dim=-1))

            p_mult = torch.softmax(logits_mult, dim=-1)
            dh = self.dept_hidden_proj(r_dept)
            dsig_parts = [p_inc, p_prio, p_mult]
            if p_rel is not None:
                dsig_parts.append(p_rel)
            ds = self.dept_sig_proj(torch.cat(dsig_parts, dim=-1))
            logits_dept = self.dept_fuse(torch.cat([dh, ds], dim=-1))
        else:
            logits_mult = self.mult_fuse(torch.cat([r_mult, r_cnt, p_inc, p_cnt], dim=-1))
            logits_dept = self.dept_fuse(torch.cat([r_dept, p_inc, p_prio, torch.softmax(logits_mult, dim=-1)], dim=-1))

        out = {
            "incident_types": logits_inc,
            "overall_priority": logits_prio,
            "multiplicity": logits_mult,
            "departments": logits_dept,
        }
        if return_aux:
            out["incident_count_aux"] = logits_cnt
            out["pooled_embedding"] = cls_h
            if logits_bio is not None:
                out["evidence_bio"] = logits_bio
                out["evidence_stats"] = ev_stats
            if logits_rel is not None:
                out["incident_relation"] = logits_rel
        return out


def score_ood_final(emb: np.ndarray, logits_mult: np.ndarray, ood_model: dict, temp_mult: float = 1.0) -> dict:
    """Compute Energy, PCA-64 Mahalanobis, and Cosine Distance OOD scores (PhoBERT-only, Section 37)."""
    e = emb.astype(np.float64)
    mg = np.array(ood_model["mean_global"], dtype=np.float64)
    proj = np.array(ood_model["proj_768_64"], dtype=np.float64)
    cents = np.array(ood_model["centroids_64"], dtype=np.float64)
    prec = np.array(ood_model["prec_64"], dtype=np.float64)
    cnorm = np.array(ood_model["centroids_unit"], dtype=np.float64)

    Z = (e - mg) @ proj
    maha_all = []
    for c in range(len(cents)):
        diff = Z - cents[c]
        d2 = np.sum((diff @ prec) * diff, axis=1)
        maha_all.append(np.sqrt(np.maximum(d2, 0.0)))
    maha_min = np.min(np.stack(maha_all, axis=1), axis=1)
    Zn = Z / np.linalg.norm(Z, axis=1, keepdims=True).clip(min=1e-9)
    cos_dist = 1.0 - np.max(Zn @ cnorm.T, axis=1)

    z_scaled = logits_mult / max(temp_mult, 1e-3)
    m_z = np.max(z_scaled, axis=1, keepdims=True)
    lse = m_z[:, 0] + np.log(np.sum(np.exp(z_scaled - m_z), axis=1))
    energy = -temp_mult * lse
    return {"mahalanobis": maha_min, "cosine_dist": cos_dist, "energy": energy}


def build_multilayer_signals_final(
    raw_logits: dict,
    cal_probs: dict,
    ood_scores: dict,
    conf_q: float,
    raw_texts: Optional[list] = None,
    schema_version: str = "hru_v44_decision_correctness",
) -> dict:
    """Extract all 6-layer + orthographic routing signals strictly from PhoBERT outputs (Section 34 & 37)."""
    n = len(cal_probs["multiplicity"])
    si, mi = MULTIPLICITIES.index("single"), MULTIPLICITIES.index("multiple")
    p_mult = cal_probs["multiplicity"]
    p_prio = cal_probs["overall_priority"]
    p_inc = cal_probs["incident_types"]
    p_dept = cal_probs["departments"]

    pm_sorted = np.sort(p_mult, axis=1)[:, ::-1]
    mult_margin = pm_sorted[:, 0] - pm_sorted[:, 1]
    mult_entropy = -np.sum(np.clip(p_mult, LOG_EPS, 1.0) * np.log(np.clip(p_mult, LOG_EPS, 1.0)), axis=1)
    prio_entropy = -np.sum(np.clip(p_prio, LOG_EPS, 1.0) * np.log(np.clip(p_prio, LOG_EPS, 1.0)), axis=1)
    dept_margin = np.min(np.maximum(p_dept, 1.0 - p_dept), axis=1)
    type_margin = np.min(np.maximum(p_inc, 1.0 - p_inc), axis=1)

    p_aux = _softmax(raw_logits["incident_count_aux"]) if "incident_count_aux" in raw_logits else np.zeros((n, 4))
    p_aux_ge2 = p_aux[:, 2] + p_aux[:, 3]
    p_rel = _softmax(raw_logits["incident_relation"]) if "incident_relation" in raw_logits else np.zeros((n, 5))
    p_rel_ind_multi = p_rel[:, 3]
    p_rel_single_or_cc = p_rel[:, 0] + p_rel[:, 1] + p_rel[:, 2]
    ev = raw_logits["evidence_stats"] if "evidence_stats" in raw_logits else np.zeros((n, 4))
    max_w2, mean_w2 = ev[:, 2], ev[:, 3]

    pred_mult_idx = np.argmax(p_mult, axis=1)
    pred_types_bin = (p_inc >= 0.5).astype(int)
    pred_depts_bin = (p_dept >= 0.5).astype(int)
    core_idx = [DEPARTMENTS.index(d) for d in TECH_CORE_DEPTS]
    n_depts = pred_depts_bin.sum(axis=1)
    n_types = pred_types_bin.sum(axis=1)
    n_core = pred_depts_bin[:, core_idx].sum(axis=1)
    aux_conflict = ((pred_mult_idx == si) & (np.argmax(p_aux, axis=1) >= 2)).astype(np.float64)
    conf_set_size = np.sum((1.0 - p_mult) <= conf_q, axis=1)
    of = compute_orth_features(raw_texts, n=n)

    if schema_version == "hru_v44_decision_correctness":
        # Taxonomy-exact joint confidence & cross-head consistency:
        # n_types==0 is ONLY a conflict when a tech-core department is predicted (NOT site_operations / safety_response!)
        joint_conf = np.where(
            n_core >= 1,
            np.minimum.reduce([p_mult[:, si], dept_margin, type_margin]),
            np.minimum(p_mult[:, si], dept_margin),
        ).astype(np.float64)
        head_conflict = ((pred_mult_idx == si) & ((n_core >= 2) | ((n_core >= 1) & (n_types == 0)) | (n_types >= 2))).astype(np.float64)
        dept_min_pos = np.array([float(np.min(p_dept[i, pred_depts_bin[i] == 1])) if n_depts[i] > 0 else 0.0 for i in range(n)])
        dept_max_neg = np.array([float(np.max(p_dept[i, pred_depts_bin[i] == 0])) if n_depts[i] < 6 else 0.0 for i in range(n)])
        dept_dec_margin = dept_min_pos - dept_max_neg
        if raw_texts is not None:
            tok_len_norm = np.array([min(len((t if isinstance(t, str) else (t.get("text_raw") or t.get("text", ""))).split()), 80) / 80.0 for t in raw_texts], dtype=np.float64)
        else:
            tok_len_norm = np.full(n, 0.25, dtype=np.float64)
        feat_mat = np.column_stack([
            joint_conf, p_mult[:, si], p_mult[:, mi], mult_entropy, mult_margin,
            dept_margin, dept_min_pos, dept_max_neg, dept_dec_margin,
            type_margin, (n_depts >= 2).astype(np.float64), (n_core >= 2).astype(np.float64),
            head_conflict, aux_conflict,
            p_aux_ge2, p_rel_ind_multi, p_rel_single_or_cc, max_w2, mean_w2,
            ood_scores["energy"], ood_scores["mahalanobis"], ood_scores["cosine_dist"], of[:, 2], tok_len_norm,
        ])
    else:
        joint_conf = compute_joint_confidence(cal_probs)
        head_conflict = ((pred_mult_idx == si) & ((n_types >= 2) | (n_core >= 2) | (n_types == 0))).astype(np.float64)
        feat_mat = np.column_stack([
            joint_conf, p_mult[:, si], p_mult[:, mi], mult_entropy, mult_margin, prio_entropy,
            dept_margin, type_margin, p_aux_ge2, p_rel_ind_multi, max_w2, mean_w2,
            head_conflict, aux_conflict, ood_scores["energy"], ood_scores["mahalanobis"],
            ood_scores["cosine_dist"], conf_set_size.astype(np.float64),
            of[:, 0], of[:, 1], of[:, 2],
        ])
    return {
        "feat_mat": feat_mat,
        "joint_conf": joint_conf,
        "mult_entropy": mult_entropy,
        "p_rel": p_rel,
        "p_rel_ind_multi": p_rel_ind_multi,
        "max_w2": max_w2,
        "head_conflict": head_conflict,
        "aux_conflict": aux_conflict,
        "mahalanobis": ood_scores["mahalanobis"],
        "energy": ood_scores["energy"],
        "conf_set_size": conf_set_size,
        "is_noisy": of[:, 2],
    }


INTRINSIC_RISK_INDICES = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 22]


def compute_risk_prob_final(feat_mat: np.ndarray, risk_payload: dict, gbdt_model=None) -> np.ndarray:
    et = risk_payload.get("estimator_type", "")
    if et == "hgbdt_d3" and gbdt_model is not None:
        return gbdt_model.predict_proba(feat_mat)[:, 1].astype(np.float64)
    if et == "intrinsic_logodds_hgbdt_d2" and gbdt_model is not None:
        idx = risk_payload.get("feature_indices") or INTRINSIC_RISK_INDICES
        return gbdt_model.predict_proba(transform_features_logodds_final(feat_mat)[:, idx])[:, 1].astype(np.float64)
    if et == "logodds_hgbdt_d2" and gbdt_model is not None:
        return gbdt_model.predict_proba(transform_features_logodds_final(feat_mat))[:, 1].astype(np.float64)
    if et == "logodds_lr" and gbdt_model is not None:
        sc, lr = gbdt_model
        return lr.predict_proba(sc.transform(transform_features_logodds_final(feat_mat)))[:, 1].astype(np.float64)
    if et == "logodds_blend_lr_hgbdt" and gbdt_model is not None:
        sc, lr, gb = gbdt_model
        x_lo = transform_features_logodds_final(feat_mat)
        return (0.5 * lr.predict_proba(sc.transform(x_lo))[:, 1] + 0.5 * gb.predict_proba(x_lo)[:, 1]).astype(np.float64)
    sc_mean = np.array(risk_payload["scaler_mean"], dtype=np.float64)
    sc_scale = np.array(risk_payload["scaler_scale"], dtype=np.float64)
    coef = np.array(risk_payload["coef"], dtype=np.float64)
    inter = float(risk_payload["intercept"])
    z_r = ((feat_mat - sc_mean) / sc_scale) @ coef + inter
    return _sigmoid(z_r)


def route_multilayer_final(cal_probs: dict, signals: dict, risk_probs: np.ndarray, policy: dict) -> list:
    """Execute the locked 6-layer subgroup-aware selective routing policy cleanly for `phobert-final` HRU v4.1."""
    n = len(cal_probs["multiplicity"])
    em_idx = PRIORITIES.index("emergency")
    pred_m = np.argmax(cal_probs["multiplicity"], axis=1)
    pred_p = np.argmax(cal_probs["overall_priority"], axis=1)
    pred_d_bin = (cal_probs["departments"] >= 0.5).astype(int)
    pred_t_bin = (cal_probs["incident_types"] >= 0.5).astype(int)

    le = policy.get("layers_enabled", {})
    tau_route = float(policy.get("tau_route", 0.97))
    tau_clean = float(policy.get("tau_clean", tau_route))
    tau_noisy = float(policy.get("tau_noisy", tau_route))
    tau_emergency = float(policy.get("tau_emergency", 0.20))
    use_ev = bool(le.get("use_evidence", False))
    tau_ev2 = float(policy.get("tau_ev2", 0.55))
    tau_rel_m = float(policy.get("tau_rel_multi", 0.45))
    use_ch = bool(le.get("use_cross_head", policy.get("require_cross_head_consistency", True)))
    use_unc = bool(le.get("use_uncertainty_gate", False))
    max_ent = float(policy.get("max_mult_entropy", 0.35))
    use_ood = bool(le.get("use_ood_gate", False))
    max_maha = float(policy.get("max_maha", 10.0))
    use_re = bool(le.get("use_risk_est", False))
    max_risk = float(policy.get("max_risk", 0.20))
    max_risk_clean = float(policy.get("max_risk_clean", max_risk))
    max_risk_noisy = float(policy.get("max_risk_noisy", max_risk))
    use_conf = bool(le.get("use_conformal", False))
    is_noisy_arr = signals.get("is_noisy", np.zeros(n, dtype=np.float64))

    out = []
    for i in range(n):
        mult_lbl = MULTIPLICITIES[int(pred_m[i])]
        prio_lbl = PRIORITIES[int(pred_p[i])]
        depts = [DEPARTMENTS[j] for j in range(len(DEPARTMENTS)) if pred_d_bin[i, j] == 1]
        types = [INCIDENT_TYPES[j] for j in range(len(INCIDENT_TYPES)) if pred_t_bin[i, j] == 1]
        p_em = float(cal_probs["overall_priority"][i, em_idx])
        expedited = bool(prio_lbl == "emergency" or p_em >= tau_emergency)
        conf = float(signals["joint_conf"][i])
        rhat = float(risk_probs[i])
        noisy = bool(is_noisy_arr[i] > 0.5)
        tau_u = tau_noisy if noisy else tau_clean
        rmax_u = max_risk_noisy if noisy else max_risk_clean
        hc = bool(signals["head_conflict"][i] > 0.5)
        rel_idx = int(np.argmax(signals["p_rel"][i])) if "p_rel" in signals else 0

        if mult_lbl == "multiple":
            dec, rsn = "manual_bql", "multi_incident_mandatory_manual"
        elif mult_lbl in ("insufficient", "none"):
            dec, rsn = "manual_bql", "insufficient_or_oos_manual"
        elif len(depts) == 0:
            dec, rsn = "manual_bql", "empty_department_manual"
        elif use_ev and (signals["max_w2"][i] >= tau_ev2 or signals["p_rel_ind_multi"][i] >= tau_rel_m):
            dec, rsn = "manual_bql", "layer1_evidence_or_relation_multi_reject"
        elif use_ch and (hc or signals["aux_conflict"][i] > 0.5):
            dec, rsn = "manual_bql", "layer2_cross_head_disagreement_reject"
        elif use_unc and signals["mult_entropy"][i] > max_ent:
            dec, rsn = "manual_bql", "layer3_high_entropy_reject"
        elif use_ood and signals["mahalanobis"][i] > max_maha:
            dec, rsn = "manual_bql", "layer4_ood_shift_reject"
        elif use_re and rhat > rmax_u:
            dec, rsn = "manual_bql", "layer5_subgroup_learned_risk_reject"
        elif use_conf and signals["conf_set_size"][i] > 1:
            dec, rsn = "manual_bql", "layer6_conformal_ambiguous_set_reject"
        elif conf >= tau_u:
            dec, rsn = "auto_route", "single_incident_subgroup_verified"
        else:
            dec, rsn = "manual_bql", "low_confidence_reject"

        out.append({
            "decision": dec,
            "reason": rsn,
            "expedited_emergency": expedited,
            "joint_confidence": round(conf, 6),
            "predicted_risk": round(rhat, 6),
            "p_emergency": round(p_em, 6),
            "pred_multiplicity": mult_lbl,
            "pred_priority": prio_lbl,
            "pred_departments": depts,
            "pred_incident_types": types,
            "pred_incident_relation": INCIDENT_RELATIONS[rel_idx],
            "ood_mahalanobis": round(float(signals["mahalanobis"][i]), 4),
            "head_conflict": hc,
        })
    return out
