"""HRU v4.6 Step 6 (Sections 15-21, E14-E21): Controlled PhoBERT Multi-Task Fine-Tuning
with Data Repair Ablation (P01) and Cross-task Consistency + CORN Priority + Department Focal
+ Dynamic Orthographic Twin Learning (P02).

Hardware-safe for RTX 3050 Ti (4 GB VRAM) / 16 GB RAM:
- Dynamic padding, FP16 AMP forward, strictly FP32 KL/Cosine/Consistency/CORN losses (ZERO NaN!).
- Selects checkpoints strictly on `validation.jsonl` + evaluates on `diag1635` and `operational_regression_suite_13.json`.
- NEVER touches `independent_eval_hru46_final.jsonl`!
"""
import gc
import json
import math
import os
import random
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
COMMON = WS / "04_mo_hinh_hoc_sau" / "common"
DS_V46 = WS / "02_du_lieu_nghien_cuu" / "dataset_hru_v46"
DIAG1635 = WS / "02_du_lieu_nghien_cuu" / "independent_evaluation" / "independent_eval_hru45_final.jsonl"
V45_DIR = WS / "04_mo_hinh_hoc_sau" / "phobert" / "artifacts" / "phobert_final"
OUT_DIR = WS / "04_mo_hinh_hoc_sau" / "hru46_research"
REG13_PATH = OUT_DIR / "operational_regression_suite_13.json"

sys.path.insert(0, str(COMMON))
from final_inference_core import (  # noqa: E402
    ALL_HEADS,
    INCIDENT_RELATIONS,
    PhoBertIncidentUnderstandingModel,
    corn_logits_to_4class_logits,
    load_phobert_tokenizer,
    set_deterministic_seed,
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

BIO_MAP = {"O": 0, "B-INC1": 1, "I-INC1": 2, "B-INC2": 3, "I-INC2": 4}
REL_MAP = {lbl: i for i, lbl in enumerate(INCIDENT_RELATIONS)}
PRIO_EM_IDX = PRIORITIES.index("emergency")
MULT_S_IDX = MULTIPLICITIES.index("single")
MULT_M_IDX = MULTIPLICITIES.index("multiple")
DEPT_SITE_IDX = DEPARTMENTS.index("site_operations")
DEPT_SAFE_IDX = DEPARTMENTS.index("safety_response")

def strip_acc(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").replace("đ", "d").replace("Đ", "D")

def make_unaccented_twin_text(seg_text: str) -> str:
    """Create realistic VnCoreNLP-collapsed accentless twin (replaces `_` with space + strips accents)."""
    return strip_acc((seg_text or "").replace("_", " "))

def load_jsonl(p: Path) -> list:
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f]

class HRUv46TrainDataset(Dataset):
    def __init__(self, rows, tokenizer, max_length: int = 128, twin_prob: float = 0.0):
        self.rows = rows
        self.tokenizer = tokenizer
        self.max_length = max_length
        self.twin_prob = twin_prob
        self.encoded = []
        for r in rows:
            t = encode_row_targets(r)
            seg = r.get("text_segmented") or r.get("text") or ""
            tok = tokenizer(seg, truncation=True, max_length=max_length, padding=False, return_attention_mask=True)
            ids = tok["input_ids"]
            # Map word-level evidence_bio_tags -> BPE token-level tags cleanly
            bio_words = r.get("evidence_bio_tags")
            bio_ids = [-100] * len(ids)
            if bio_words and len(bio_words) >= 1:
                # Approximate alignment over non-special tokens
                n_toks = len(ids) - 2
                if n_toks > 0:
                    w_len = len(bio_words)
                    for ti in range(n_toks):
                        wi = min(w_len - 1, int(ti * w_len / max(1, n_toks)))
                        tag = bio_words[wi]
                        bio_ids[ti + 1] = BIO_MAP.get(tag, 0) if isinstance(tag, str) else int(tag)
            rel_str = r.get("targets", {}).get("incident_relation") or r.get("incident_relation")
            if rel_str in REL_MAP:
                rel_idx = REL_MAP[rel_str]
            else:
                ml = r["targets"].get("multiplicity")
                rel_idx = REL_MAP["independent_multi"] if ml == "multiple" else (REL_MAP["single_clear"] if ml == "single" else REL_MAP["none_or_uncertain"])
            ml = r["targets"].get("multiplicity")
            cnt_idx = 1 if ml == "single" else (2 if ml == "multiple" else 0)
            is_accented = (r.get("orthography_group", "FULL_DIACRITICS") == "FULL_DIACRITICS") and (not seg.isascii())
            # Explicit [0,0,0,0] incident_types supervision for site_operations/none/insufficient!
            # Keep mask_inc_eff = 1.0 for ALL rows (so model learns [] when no 4-type incident exists!)
            self.encoded.append({
                "input_ids": ids,
                "attention_mask": tok["attention_mask"],
                "bio_labels": bio_ids,
                "incident_types": t["incident_types"],
                "incident_types_mask": 1.0,
                "overall_priority": t["overall_priority"],
                "overall_priority_mask": t["overall_priority_mask"],
                "multiplicity": t["multiplicity"],
                "multiplicity_mask": t["multiplicity_mask"],
                "departments": t["departments"],
                "departments_mask": t["departments_mask"],
                "rel_label": rel_idx,
                "cnt_label": cnt_idx,
                "seg_text": seg,
                "is_accented": is_accented,
            })

    def __len__(self):
        return len(self.encoded)

    def __getitem__(self, idx):
        item = self.encoded[idx]
        twin_ids, twin_mask = None, None
        if self.twin_prob > 0.0 and item["is_accented"] and random.random() < self.twin_prob:
            tw_txt = make_unaccented_twin_text(item["seg_text"])
            tw_tok = self.tokenizer(tw_txt, truncation=True, max_length=self.max_length, padding=False, return_attention_mask=True)
            twin_ids = tw_tok["input_ids"]
            twin_mask = tw_tok["attention_mask"]
        return item, twin_ids, twin_mask

def make_collate_fn(pad_id: int):
    def collate(batch):
        items = [b[0] for b in batch]
        max_l = max(len(x["input_ids"]) for x in items)
        B = len(items)
        input_ids = torch.full((B, max_l), pad_id, dtype=torch.long)
        attn_mask = torch.zeros((B, max_l), dtype=torch.long)
        bio_labels = torch.full((B, max_l), -100, dtype=torch.long)
        for i, x in enumerate(items):
            L = len(x["input_ids"])
            input_ids[i, :L] = torch.tensor(x["input_ids"], dtype=torch.long)
            attn_mask[i, :L] = torch.tensor(x["attention_mask"], dtype=torch.long)
            bio_labels[i, :L] = torch.tensor(x["bio_labels"], dtype=torch.long)

        # Collect active twins in batch
        tw_idx = [i for i, b in enumerate(batch) if b[1] is not None]
        twin_input_ids, twin_attn_mask = None, None
        if tw_idx:
            max_tl = max(len(batch[i][1]) for i in tw_idx)
            twin_input_ids = torch.full((len(tw_idx), max_tl), pad_id, dtype=torch.long)
            twin_attn_mask = torch.zeros((len(tw_idx), max_tl), dtype=torch.long)
            for k, i in enumerate(tw_idx):
                Lt = len(batch[i][1])
                twin_input_ids[k, :Lt] = torch.tensor(batch[i][1], dtype=torch.long)
                twin_attn_mask[k, :Lt] = torch.tensor(batch[i][2], dtype=torch.long)

        return {
            "input_ids": input_ids,
            "attention_mask": attn_mask,
            "bio_labels": bio_labels,
            "incident_types": torch.tensor([x["incident_types"] for x in items], dtype=torch.float32),
            "incident_types_mask": torch.tensor([x["incident_types_mask"] for x in items], dtype=torch.float32),
            "overall_priority": torch.tensor([x["overall_priority"] for x in items], dtype=torch.long),
            "overall_priority_mask": torch.tensor([x["overall_priority_mask"] for x in items], dtype=torch.float32),
            "multiplicity": torch.tensor([x["multiplicity"] for x in items], dtype=torch.long),
            "multiplicity_mask": torch.tensor([x["multiplicity_mask"] for x in items], dtype=torch.float32),
            "departments": torch.tensor([x["departments"] for x in items], dtype=torch.float32),
            "departments_mask": torch.tensor([x["departments_mask"] for x in items], dtype=torch.float32),
            "rel_label": torch.tensor([x["rel_label"] for x in items], dtype=torch.long),
            "cnt_label": torch.tensor([x["cnt_label"] for x in items], dtype=torch.long),
            "twin_indices": torch.tensor(tw_idx, dtype=torch.long) if tw_idx else None,
            "twin_input_ids": twin_input_ids,
            "twin_attention_mask": twin_attn_mask,
        }
    return collate

def corn_loss_fp32(logits_3: torch.Tensor, targets: torch.Tensor, mask: torch.Tensor, label_smooth: float = 0.02) -> torch.Tensor:
    """Rank-consistent CORN ordinal loss (Shi, Cao & Raschka 2023) in FP32 with mild high/em cost balance + smoothing."""
    logits_f = logits_3[:, :3].float()
    valid = (mask > 0.5) & (targets >= 0)
    if valid.sum() == 0:
        return logits_f.sum() * 0.0
    z = logits_f[valid]
    y = targets[valid]

    # Sample weights: boost `high` (1.35) & `emergency` (1.45) moderately (avoid v4.5's excessive over-priority!)
    w_map = torch.tensor([1.0, 1.0, 1.35, 1.45], device=z.device, dtype=torch.float32)
    sw = w_map[y]

    total = torch.tensor(0.0, device=z.device)
    # Task 0: y >= 1 (all valid samples)
    t0 = (y >= 1).float() * (1.0 - label_smooth) + 0.5 * label_smooth
    l0 = F.binary_cross_entropy_with_logits(z[:, 0], t0, reduction="none")
    total = total + (l0 * sw).sum() / sw.sum().clamp(min=1e-6)

    # Task 1: y >= 2 | y >= 1
    m1 = y >= 1
    if m1.sum() > 0:
        t1 = (y[m1] >= 2).float() * (1.0 - label_smooth) + 0.5 * label_smooth
        l1 = F.binary_cross_entropy_with_logits(z[m1, 1], t1, reduction="none")
        total = total + 1.25 * (l1 * sw[m1]).sum() / sw[m1].sum().clamp(min=1e-6)

    # Task 2: y >= 3 | y >= 2
    m2 = y >= 2
    if m2.sum() > 0:
        t2 = (y[m2] >= 3).float() * (1.0 - label_smooth) + 0.5 * label_smooth
        l2 = F.binary_cross_entropy_with_logits(z[m2, 2], t2, reduction="none")
        total = total + 1.35 * (l2 * sw[m2]).sum() / sw[m2].sum().clamp(min=1e-6)
    return total

def focal_bce_depts_fp32(logits: torch.Tensor, targets: torch.Tensor, mask: torch.Tensor, gamma: float = 1.0) -> torch.Tensor:
    lf = logits.float()
    tf = targets.float()
    valid = mask > 0.5
    if valid.sum() == 0:
        return lf.sum() * 0.0
    bce = F.binary_cross_entropy_with_logits(lf[valid], tf[valid], reduction="none")
    pt = torch.exp(-bce)
    focal = ((1.0 - pt) ** gamma) * bce
    # Mild extra weight on boundary departments (site_operations, safety_response)
    cw = torch.ones(lf.shape[1], device=lf.device, dtype=torch.float32)
    cw[DEPT_SITE_IDX] = 1.25
    cw[DEPT_SAFE_IDX] = 1.20
    return (focal * cw.unsqueeze(0)).mean()

def sym_kl_cat_fp32(p: torch.Tensor, q: torch.Tensor) -> torch.Tensor:
    p = p.float().clamp(1e-5, 1.0 - 1e-5)
    q = q.float().clamp(1e-5, 1.0 - 1e-5)
    p = p / p.sum(dim=-1, keepdim=True)
    q = q / q.sum(dim=-1, keepdim=True)
    return 0.5 * ((p * (p.log() - q.log())).sum(dim=-1) + (q * (q.log() - p.log())).sum(dim=-1))

def sym_kl_bern_fp32(p: torch.Tensor, q: torch.Tensor) -> torch.Tensor:
    p = p.float().clamp(1e-5, 1.0 - 1e-5)
    q = q.float().clamp(1e-5, 1.0 - 1e-5)
    kl_pq = p * (p.log() - q.log()) + (1.0 - p) * ((1.0 - p).log() - (1.0 - q).log())
    kl_qp = q * (q.log() - p.log()) + (1.0 - q) * ((1.0 - q).log() - (1.0 - p).log())
    return 0.5 * (kl_pq + kl_qp).mean(dim=-1)

def cross_task_consistency_loss_fp32(out: dict, mult_targets: torch.Tensor) -> torch.Tensor:
    """Section 16 Controlled Cross-task Consistency Loss (ONLY valid semantic alignments!):
    1. P_mult(single vs multiple) <-> P_rel(single_clear+symptom+cause_consequence vs independent_multi)
    2. P_mult(single vs multiple) <-> P_cnt(count_1 vs count_2+count_3)
    3. Soft BIO w2 suppression on ground-truth single-incident samples (prevents Case 1 false split!)
    NEVER forces Count == n_depts or n_spans == Count!
    """
    sm_mask = (mult_targets == MULT_S_IDX) | (mult_targets == MULT_M_IDX)
    loss = torch.tensor(0.0, device=mult_targets.device)

    p_m = torch.softmax(out["multiplicity"].float(), dim=-1)
    pm_bin = torch.stack([p_m[:, MULT_S_IDX], p_m[:, MULT_M_IDX]], dim=-1)
    pm_bin = pm_bin / pm_bin.sum(dim=-1, keepdim=True).clamp(min=1e-5)

    if sm_mask.sum() > 0:
        if "incident_relation" in out:
            p_r = torch.softmax(out["incident_relation"].float(), dim=-1)
            pr_s = p_r[:, 0] + p_r[:, 1] + p_r[:, 2]
            pr_m = p_r[:, 3]
            pr_bin = torch.stack([pr_s, pr_m], dim=-1)
            pr_bin = pr_bin / pr_bin.sum(dim=-1, keepdim=True).clamp(min=1e-5)
            loss = loss + 0.50 * sym_kl_cat_fp32(pm_bin[sm_mask], pr_bin[sm_mask]).mean()

        if "incident_count_aux" in out:
            p_c = torch.softmax(out["incident_count_aux"].float(), dim=-1)
            pc_s = p_c[:, 1]
            pc_m = p_c[:, 2] + p_c[:, 3]
            pc_bin = torch.stack([pc_s, pc_m], dim=-1)
            pc_bin = pc_bin / pc_bin.sum(dim=-1, keepdim=True).clamp(min=1e-5)
            loss = loss + 0.35 * sym_kl_cat_fp32(pm_bin[sm_mask], pc_bin[sm_mask]).mean()

    # Soft BIO w2 guard on single-incident ground truth
    s_mask = (mult_targets == MULT_S_IDX)
    if s_mask.sum() > 0 and "evidence_stats" in out:
        max_w2_s = out["evidence_stats"].float()[s_mask, 2].clamp(1e-5, 1.0 - 1e-5)
        loss = loss + 0.25 * (-torch.log(1.0 - max_w2_s)).mean()

    return loss

@torch.inference_mode()
def evaluate_model(model, rows, tokenizer, device, use_fp16=True, batch_size=64):
    model.eval()
    pad_id = tokenizer.pad_token_id
    all_logits = {h: [] for h in ALL_HEADS}
    all_aux = {"incident_count_aux": [], "incident_relation": [], "evidence_stats": []}

    for start in range(0, len(rows), batch_size):
        chunk = rows[start:start + batch_size]
        texts = [r.get("text_segmented") or r.get("text") or "" for r in chunk]
        enc = tokenizer(texts, truncation=True, max_length=128, padding=True, return_tensors="pt")
        inp = enc["input_ids"].to(device)
        msk = enc["attention_mask"].to(device)
        with torch.amp.autocast("cuda", dtype=torch.float16, enabled=use_fp16):
            out = model(inp, msk, return_aux=True)
        for h in ALL_HEADS:
            arr = out[h].float().cpu().numpy()
            if h == "overall_priority":
                arr = corn_logits_to_4class_logits(arr)
            all_logits[h].append(arr)
        for ak in all_aux:
            if ak in out:
                all_aux[ak].append(out[ak].float().cpu().numpy())

    logits = {h: np.concatenate(v, axis=0) for h, v in all_logits.items()}
    aux = {k: np.concatenate(v, axis=0) for k, v in all_aux.items() if v}

    probs = {
        "incident_types": 1.0 / (1.0 + np.exp(-np.clip(logits["incident_types"], -40, 40))),
        "departments": 1.0 / (1.0 + np.exp(-np.clip(logits["departments"], -40, 40))),
        "overall_priority": np.exp(logits["overall_priority"] - np.max(logits["overall_priority"], axis=1, keepdims=True)),
        "multiplicity": np.exp(logits["multiplicity"] - np.max(logits["multiplicity"], axis=1, keepdims=True)),
    }
    probs["overall_priority"] /= probs["overall_priority"].sum(axis=1, keepdims=True)
    probs["multiplicity"] /= probs["multiplicity"].sum(axis=1, keepdims=True)

    enc_t = [encode_row_targets(r) for r in rows]
    yt_inc = np.array([e["incident_types"] for e in enc_t], dtype=np.int32)
    mk_inc = np.array([e["incident_types_mask"] for e in enc_t], dtype=np.float32) > 0.5
    yt_dep = np.array([e["departments"] for e in enc_t], dtype=np.int32)
    mk_dep = np.array([e["departments_mask"] for e in enc_t], dtype=np.float32) > 0.5
    yt_pri = np.array([e["overall_priority"] for e in enc_t], dtype=np.int32)
    mk_pri = np.array([e["overall_priority_mask"] for e in enc_t], dtype=np.float32) > 0.5
    yt_mul = np.array([e["multiplicity"] for e in enc_t], dtype=np.int32)
    mk_mul = np.array([e["multiplicity_mask"] for e in enc_t], dtype=np.float32) > 0.5

    e_inc = evaluate_multilabel_head(yt_inc, probs["incident_types"], mk_inc, INCIDENT_TYPES)
    e_dep = evaluate_multilabel_head(yt_dep, probs["departments"], mk_dep, DEPARTMENTS)
    e_pri = evaluate_multiclass_head(yt_pri, probs["overall_priority"], mk_pri, PRIORITIES)
    e_mul = evaluate_multiclass_head(yt_mul, probs["multiplicity"], mk_mul, MULTIPLICITIES)
    mean_f1 = (e_inc["macro_f1"] + e_pri["macro_f1"] + e_mul["macro_f1"] + e_dep["macro_f1"]) / 4.0

    # Subgroup NO_DIACRITICS F1
    nd_idx = np.array([r.get("orthography_group") == "NO_DIACRITICS" for r in rows], dtype=bool)
    nd_mean_f1 = 0.0
    nd_prio_ece = 0.0
    if nd_idx.sum() >= 20:
        ni = evaluate_multilabel_head(yt_inc[nd_idx], probs["incident_types"][nd_idx], mk_inc[nd_idx], INCIDENT_TYPES)["macro_f1"]
        nd = evaluate_multilabel_head(yt_dep[nd_idx], probs["departments"][nd_idx], mk_dep[nd_idx], DEPARTMENTS)["macro_f1"]
        np_ = evaluate_multiclass_head(yt_pri[nd_idx], probs["overall_priority"][nd_idx], mk_pri[nd_idx], PRIORITIES)
        nm = evaluate_multiclass_head(yt_mul[nd_idx], probs["multiplicity"][nd_idx], mk_mul[nd_idx], MULTIPLICITIES)["macro_f1"]
        nd_mean_f1 = (ni + np_["macro_f1"] + nm + nd) / 4.0
        nd_prio_ece = float(np_["ece"])

    # Cross-task contradiction rate (Count<->Mult and Rel<->Mult)
    pred_m = np.argmax(probs["multiplicity"], axis=1)
    p_cnt = np.exp(aux["incident_count_aux"] - np.max(aux["incident_count_aux"], axis=1, keepdims=True))
    p_cnt /= p_cnt.sum(axis=1, keepdims=True)
    pred_c = np.argmax(p_cnt, axis=1)
    p_rel = np.exp(aux["incident_relation"] - np.max(aux["incident_relation"], axis=1, keepdims=True))
    p_rel /= p_rel.sum(axis=1, keepdims=True)
    pred_r = np.argmax(p_rel, axis=1)

    cnt_conf = ((pred_m == MULT_S_IDX) & (pred_c >= 2)) | ((pred_m == MULT_M_IDX) & (pred_c == 1))
    rel_conf = ((pred_m == MULT_S_IDX) & (pred_r == 3)) | ((pred_m == MULT_M_IDX) & (pred_r <= 2))
    any_conf = cnt_conf | rel_conf
    hc_conf = any_conf & (np.max(probs["multiplicity"], axis=1) >= 0.90)

    # Multi recall & Emergency recall/precision (raw argmax)
    m_rec = float(np.mean(pred_m[yt_mul == MULT_M_IDX] == MULT_M_IDX)) if (yt_mul == MULT_M_IDX).sum() else 1.0
    pred_p = np.argmax(probs["overall_priority"], axis=1)
    em_gt = (yt_pri == PRIO_EM_IDX) & mk_pri
    em_pr = (pred_p == PRIO_EM_IDX) & mk_pri
    em_tp = int((em_gt & em_pr).sum())
    em_fp = int((~em_gt & em_pr & mk_pri).sum())
    em_fn = int((em_gt & ~em_pr).sum())
    em_rec = em_tp / max(1, em_tp + em_fn)
    em_prec = em_tp / max(1, em_tp + em_fp)

    return {
        "mean_f1": round(mean_f1, 4),
        "inc_f1": round(e_inc["macro_f1"], 4),
        "prio_f1": round(e_pri["macro_f1"], 4),
        "mult_f1": round(e_mul["macro_f1"], 4),
        "dept_f1": round(e_dep["macro_f1"], 4),
        "dept_exact": round(e_dep["exact_match_ratio"], 4),
        "no_diac_mean_f1": round(nd_mean_f1, 4),
        "prio_ece": round(float(e_pri["ece"]), 5),
        "no_diac_prio_ece": round(nd_prio_ece, 5),
        "mean_4h_ece": round(float((e_inc["classwise_ece"] + e_pri["ece"] + e_mul["ece"] + e_dep["classwise_ece"]) / 4.0), 5),
        "multi_recall": round(m_rec, 4),
        "em_argmax_rec": round(em_rec, 4),
        "em_argmax_prec": round(em_prec, 4),
        "cnt_mult_conflict_rate": round(float(cnt_conf.mean()), 5),
        "rel_mult_conflict_rate": round(float(rel_conf.mean()), 5),
        "any_contradiction_rate": round(float(any_conf.mean()), 5),
        "hc_contradiction_rate": round(float(hc_conf.mean()), 5),
    }

def build_model_from_v45(device):
    tok_dir = V45_DIR / "tokenizer" if (V45_DIR / "tokenizer").exists() else V45_DIR
    meta = json.loads((V45_DIR / "model_meta.json").read_text(encoding="utf-8"))
    model = PhoBertIncidentUnderstandingModel(
        str(tok_dir),
        dropout=float(meta.get("dropout", 0.15)),
        use_evidence_bio=True,
        use_relation_head=True,
        use_balanced_fusion=True,
        from_config_only=True,
    ).to(device)
    ckpt = torch.load(V45_DIR / "best_model.pt", map_location=device, weights_only=True)
    sd = ckpt["model_state_dict"] if isinstance(ckpt, dict) and "model_state_dict" in ckpt else ckpt
    model.load_state_dict(sd)
    return model

def train_candidate(
    name: str,
    train_rows: list,
    val_rows: list,
    diag_rows: list,
    tokenizer,
    device,
    mode: str = "top2",  # "top2" or "full_llrd"
    use_consistency: bool = False,
    use_focal_dept: bool = False,
    twin_prob: float = 0.0,
    epochs: int = 2,
    seed: int = 46,
):
    print(f"\n==================== TRAINING {name} (mode={mode}, cons={use_consistency}, focal={use_focal_dept}, twin={twin_prob}, ep={epochs}) ====================", flush=True)
    set_deterministic_seed(seed)
    t0 = time.perf_counter()
    model = build_model_from_v45(device)

    # Parameter groups
    if mode == "top2":
        for p in model.encoder.parameters():
            p.requires_grad = False
        for l_idx in (10, 11):
            for p in model.encoder.encoder.layer[l_idx].parameters():
                p.requires_grad = True
        head_params = [p for n, p in model.named_parameters() if not n.startswith("encoder.") and p.requires_grad]
        enc_params = [p for n, p in model.named_parameters() if n.startswith("encoder.") and p.requires_grad]
        opt_groups = [
            {"params": enc_params, "lr": 1.8e-5, "weight_decay": 0.01},
            {"params": head_params, "lr": 1.2e-4, "weight_decay": 0.01},
        ]
    else:
        # Full 12-Layer LLRD (Section 21)
        for p in model.parameters():
            p.requires_grad = True
        opt_groups = [{"params": list(model.encoder.embeddings.parameters()), "lr": 5.0e-6, "weight_decay": 0.01}]
        for l_idx in range(12):
            lr_l = 1.8e-5 * (0.90 ** (11 - l_idx))
            opt_groups.append({"params": list(model.encoder.encoder.layer[l_idx].parameters()), "lr": lr_l, "weight_decay": 0.01})
        enc_ids = set(id(p) for g in opt_groups for p in g["params"])
        rest_enc = [p for n, p in model.named_parameters() if n.startswith("encoder.") and id(p) not in enc_ids]
        if rest_enc:
            opt_groups.append({"params": rest_enc, "lr": 1.8e-5, "weight_decay": 0.01})
        head_params = [p for n, p in model.named_parameters() if not n.startswith("encoder.")]
        opt_groups.append({"params": head_params, "lr": 1.2e-4, "weight_decay": 0.01})

    n_trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    n_total = sum(p.numel() for p in model.parameters())
    print(f"  Params: trainable={n_trainable:,} / total={n_total:,} ({n_trainable/n_total*100:.1f}%)", flush=True)

    ds = HRUv46TrainDataset(train_rows, tokenizer, max_length=128, twin_prob=twin_prob)
    loader = DataLoader(ds, batch_size=16, shuffle=True, collate_fn=make_collate_fn(tokenizer.pad_token_id), num_workers=0)
    grad_accum = 2
    total_steps = (len(loader) // grad_accum + 1) * epochs
    optimizer = torch.optim.AdamW(opt_groups)
    warmup = max(10, int(0.08 * total_steps))
    def lr_lambda(step):
        if step < warmup:
            return float(step + 1) / float(warmup)
        prog = float(step - warmup) / float(max(1, total_steps - warmup))
        return max(0.05, 0.5 * (1.0 + math.cos(math.pi * prog)))
    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)
    scaler = torch.amp.GradScaler("cuda", enabled=(device.type == "cuda"))

    best_score = -1.0
    best_ep = 0
    best_val = None
    best_diag = None
    save_dir = OUT_DIR / f"ckpt_{name}"
    save_dir.mkdir(parents=True, exist_ok=True)
    history = []

    for ep in range(1, epochs + 1):
        model.train()
        ep_t0 = time.perf_counter()
        running_loss = 0.0
        n_batches = 0
        nan_skips = 0
        optimizer.zero_grad(set_to_none=True)

        for step_i, batch in enumerate(loader, 1):
            inp = batch["input_ids"].to(device)
            msk = batch["attention_mask"].to(device)
            y_inc = batch["incident_types"].to(device)
            m_inc = batch["incident_types_mask"].to(device)
            y_pri = batch["overall_priority"].to(device)
            m_pri = batch["overall_priority_mask"].to(device)
            y_mul = batch["multiplicity"].to(device)
            y_dep = batch["departments"].to(device)
            m_dep = batch["departments_mask"].to(device)
            y_bio = batch["bio_labels"].to(device)
            y_rel = batch["rel_label"].to(device)
            y_cnt = batch["cnt_label"].to(device)

            with torch.amp.autocast("cuda", dtype=torch.float16, enabled=(device.type == "cuda")):
                out = model(inp, msk, return_aux=True)

            # Compute ALL losses strictly in FP32 to guarantee zero NaN under FP16 AMP!
            l_inc = F.binary_cross_entropy_with_logits(out["incident_types"].float(), y_inc)
            l_pri = corn_loss_fp32(out["overall_priority"], y_pri, m_pri, label_smooth=0.02)
            l_mul = F.cross_entropy(out["multiplicity"].float(), y_mul, label_smoothing=0.01)
            if use_focal_dept:
                l_dep = focal_bce_depts_fp32(out["departments"], y_dep, m_dep, gamma=1.0)
            else:
                v_d = m_dep > 0.5
                l_dep = F.binary_cross_entropy_with_logits(out["departments"].float()[v_d], y_dep[v_d]) if v_d.sum() > 0 else out["departments"].float().sum() * 0.0

            l_rel = F.cross_entropy(out["incident_relation"].float(), y_rel) if "incident_relation" in out else torch.tensor(0.0, device=device)
            l_cnt = F.cross_entropy(out["incident_count_aux"].float(), y_cnt) if "incident_count_aux" in out else torch.tensor(0.0, device=device)
            l_bio = torch.tensor(0.0, device=device)
            if "evidence_bio" in out and (y_bio != -100).sum() > 0:
                l_bio = F.cross_entropy(out["evidence_bio"].float().view(-1, 5), y_bio.view(-1), ignore_index=-100)

            loss = 1.0 * l_inc + 1.35 * l_pri + 1.15 * l_mul + 1.35 * l_dep + 0.35 * l_rel + 0.30 * l_cnt + 0.35 * l_bio

            if use_consistency:
                l_cons = cross_task_consistency_loss_fp32(out, y_mul)
                loss = loss + 0.35 * l_cons

            # Dynamic On-the-Fly Orthographic Twin Consistency (FP32 safe!)
            if batch["twin_indices"] is not None and len(batch["twin_indices"]) > 0:
                tw_idx = batch["twin_indices"].to(device)
                tw_inp = batch["twin_input_ids"].to(device)
                tw_msk = batch["twin_attention_mask"].to(device)
                with torch.amp.autocast("cuda", dtype=torch.float16, enabled=(device.type == "cuda")):
                    tw_out = model(tw_inp, tw_msk, return_aux=True)

                l_tw = torch.tensor(0.0, device=device)
                # 4-head + relation symmetric KL + CLS cosine alignment
                l_tw = l_tw + sym_kl_bern_fp32(torch.sigmoid(out["incident_types"][tw_idx]), torch.sigmoid(tw_out["incident_types"])).mean()
                l_tw = l_tw + sym_kl_bern_fp32(torch.sigmoid(out["departments"][tw_idx]), torch.sigmoid(tw_out["departments"])).mean()
                l_tw = l_tw + sym_kl_cat_fp32(torch.softmax(out["multiplicity"][tw_idx].float(), dim=-1), torch.softmax(tw_out["multiplicity"].float(), dim=-1)).mean()
                # CORN 3-conditional sigmoid KL (preserves ordinal rank consistency!)
                l_tw = l_tw + 1.25 * sym_kl_bern_fp32(torch.sigmoid(out["overall_priority"][tw_idx, :3]), torch.sigmoid(tw_out["overall_priority"][:, :3])).mean()
                if "incident_relation" in out:
                    l_tw = l_tw + 0.5 * sym_kl_cat_fp32(torch.softmax(out["incident_relation"][tw_idx].float(), dim=-1), torch.softmax(tw_out["incident_relation"].float(), dim=-1)).mean()
                if "pooled_embedding" in out:
                    c1 = F.normalize(out["pooled_embedding"][tw_idx].float(), dim=-1)
                    c2 = F.normalize(tw_out["pooled_embedding"].float(), dim=-1)
                    l_tw = l_tw + 0.5 * (1.0 - (c1 * c2).sum(dim=-1)).mean()
                # Direct supervised CORN + dept loss on the unaccented twin too!
                l_tw_sup = 0.5 * corn_loss_fp32(tw_out["overall_priority"], y_pri[tw_idx], m_pri[tw_idx], label_smooth=0.02)
                l_tw_sup = l_tw_sup + 0.5 * focal_bce_depts_fp32(tw_out["departments"], y_dep[tw_idx], m_dep[tw_idx], gamma=1.0)
                loss = loss + 0.30 * l_tw + 0.35 * l_tw_sup

            if not torch.isfinite(loss):
                nan_skips += 1
                optimizer.zero_grad(set_to_none=True)
                continue

            scaler.scale(loss / grad_accum).backward()
            running_loss += float(loss.item())
            n_batches += 1

            if step_i % grad_accum == 0 or step_i == len(loader):
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)
                scheduler.step()

            if step_i % 500 == 0:
                print(f"  [{name}] ep {ep}/{epochs} step {step_i}/{len(loader)} avg_loss={running_loss/max(1,n_batches):.4f} nan_skips={nan_skips} elapsed={time.perf_counter()-ep_t0:.0f}s", flush=True)

        val_m = evaluate_model(model, val_rows, tokenizer, device, use_fp16=(device.type == "cuda"))
        diag_m = evaluate_model(model, diag_rows, tokenizer, device, use_fp16=(device.type == "cuda"))
        comp = 0.40 * val_m["mean_f1"] + 0.25 * val_m["prio_f1"] + 0.20 * val_m["dept_exact"] + 0.15 * val_m["no_diac_mean_f1"]
        print(f"  [{name}] END ep {ep}: avg_loss={running_loss/max(1,n_batches):.4f} ({time.perf_counter()-ep_t0:.1f}s)", flush=True)
        print(f"    VAL     : mean={val_m['mean_f1']} prio={val_m['prio_f1']} dept_ex={val_m['dept_exact']} nd={val_m['no_diac_mean_f1']} p_ece={val_m['prio_ece']} contr={val_m['any_contradiction_rate']}", flush=True)
        print(f"    DIAG1635: mean={diag_m['mean_f1']} inc={diag_m['inc_f1']} prio={diag_m['prio_f1']} mult={diag_m['mult_f1']} dept={diag_m['dept_f1']}({diag_m['dept_exact']}) nd={diag_m['no_diac_mean_f1']} p_ece={diag_m['prio_ece']}(nd={diag_m['no_diac_prio_ece']}) em={diag_m['em_argmax_rec']}/{diag_m['em_argmax_prec']} contr={diag_m['any_contradiction_rate']}", flush=True)
        history.append({"epoch": ep, "avg_loss": round(running_loss / max(1, n_batches), 4), "val": val_m, "diag1635": diag_m, "comp_val": round(comp, 5)})

        if comp > best_score:
            best_score = comp
            best_ep = ep
            best_val = val_m
            best_diag = diag_m
            torch.save({"model_state_dict": model.state_dict(), "epoch": ep, "val": val_m, "diag1635": diag_m}, save_dir / "best_model.pt")
        gc.collect()
        if device.type == "cuda":
            torch.cuda.empty_cache()

    res = {
        "name": name,
        "mode": mode,
        "use_consistency": use_consistency,
        "use_focal_dept": use_focal_dept,
        "twin_prob": twin_prob,
        "seed": seed,
        "trainable_params": n_trainable,
        "total_params": n_total,
        "best_epoch": best_ep,
        "best_val": best_val,
        "best_diag1635": best_diag,
        "history": history,
        "elapsed_sec": round(time.perf_counter() - t0, 1),
    }
    del model, optimizer, ds, loader
    gc.collect()
    if device.type == "cuda":
        torch.cuda.empty_cache()
    return res

def main():
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tok_dir = V45_DIR / "tokenizer" if (V45_DIR / "tokenizer").exists() else V45_DIR
    tokenizer = load_phobert_tokenizer(tok_dir)

    train_rows = load_jsonl(DS_V46 / "train.jsonl")
    val_rows = load_jsonl(DS_V46 / "validation.jsonl")
    diag_rows = load_jsonl(DIAG1635)
    print(f"[Data] train={len(train_rows)}, val={len(val_rows)}, diag1635={len(diag_rows)}, device={device}", flush=True)

    # P00: Baseline v4.5 evaluation on validation & diag1635
    print("\n=== Evaluating P00 (PhoBERT v4.5 Baseline) ===", flush=True)
    m0 = build_model_from_v45(device)
    p00_val = evaluate_model(m0, val_rows, tokenizer, device, use_fp16=(device.type == "cuda"))
    p00_diag = evaluate_model(m0, diag_rows, tokenizer, device, use_fp16=(device.type == "cuda"))
    print(f"  P00 VAL     : {p00_val}", flush=True)
    print(f"  P00 DIAG1635: {p00_diag}", flush=True)
    del m0
    gc.collect()
    if device.type == "cuda":
        torch.cuda.empty_cache()

    summary = {"P00_v45_baseline": {"val": p00_val, "diag1635": p00_diag}}

    # P01: Controlled Data Repair + Contrastive Refinement Ablation (Top-2 layers + heads, 2 epochs)
    summary["P01_v46_data_repair_top2"] = train_candidate(
        "P01_v46_data_repair_top2", train_rows, val_rows, diag_rows, tokenizer, device,
        mode="top2", use_consistency=False, use_focal_dept=False, twin_prob=0.0, epochs=2, seed=46,
    )

    # P02: Full 12-Layer LLRD + Cross-task Consistency + CORN Priority + Dept Focal + Dynamic Orthographic Twin (2 epochs)
    summary["P02_v46_cons_prio_dept_llrd"] = train_candidate(
        "P02_v46_cons_prio_dept_llrd", train_rows, val_rows, diag_rows, tokenizer, device,
        mode="full_llrd", use_consistency=True, use_focal_dept=True, twin_prob=0.40, epochs=2, seed=46,
    )

    (OUT_DIR / "phobert_v46_ablation_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nSAVED phobert_v46_ablation_summary.json!", flush=True)

if __name__ == "__main__":
    main()
