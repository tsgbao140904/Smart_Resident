"""High-Reliability Incident Understanding PhoBERT Architecture (`PhoBertIncidentUnderstandingModel`).

Pure Transformer Encoder (`vinai/phobert-base`, ZERO CNN/GRU/LSTM, ZERO hardcoded keyword rules):
- Shared PhoBERT Encoder + Last-4-Layer Weighted Fusion
- 5 Task-Specific Attention Poolers (`incident_types`, `overall_priority`, `multiplicity`, `departments`, `aux_count`)
- Optional Token-Level Incident Evidence Extraction Head (`BIO`: O, B-INC1, I-INC1, B-INC2, I-INC2)
  with Evidence-Guided Dual-Span Pooling (e1, e2, peak/mean evidence mass)
- Optional Incident Relation Classification Head (`single_clear`, `symptom_of`, `cause_consequence`,
  `independent_multi`, `none_or_uncertain`) operating on `[r_rel, e1, e2, |e1-e2|]`
- Balanced-Dimension Bottleneck Cross-Head Fusion (fixes RC-2 where 1,536-dim hidden drowned 4-dim p_inc!)
- Exposes exact embeddings & evidence/relation outputs for 6-Layer Reliable Selective Routing (Section 36)!
"""
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import Dataset
from transformers import AutoConfig, AutoModel

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
COMMON_DIR = WS / "04_mo_hinh_hoc_sau" / "common"
if str(COMMON_DIR) not in sys.path:
    sys.path.insert(0, str(COMMON_DIR))

from final_inference_core import ALL_HEADS, AUX_COUNT_CLASSES, HEAD_NUM_CLASSES, TaskAttentionPooler  # noqa: E402
from label_config import encode_row_targets  # noqa: E402

INCIDENT_RELATIONS = ("single_clear", "symptom_of", "cause_consequence", "independent_multi", "none_or_uncertain")
REL_TO_IDX = {r: i for i, r in enumerate(INCIDENT_RELATIONS)}
NUM_REL_CLASSES = len(INCIDENT_RELATIONS)
NUM_BIO_CLASSES = 5  # 0=O, 1=B-INC1, 2=I-INC1, 3=B-INC2, 4=I-INC2


def align_word_bio_to_phobert_bpe(text_segmented: str, word_bio: List[int], tokenizer, max_length: int = 128) -> Tuple[List[int], List[int], List[int]]:
    """Tokenize VnCoreNLP segmented words one-by-one to preserve EXACT word->BPE BIO alignment!
    Matches `tokenizer(text_segmented)` token IDs while tagging the first BPE piece of each word
    and assigning I-tag (or -100 ignore) to continuation subwords.
    """
    words = text_segmented.split()
    has_valid_bio = bool(word_bio) and len(word_bio) == len(words)

    enc = tokenizer(text_segmented, truncation=True, max_length=max_length, padding=False, return_attention_mask=True)
    input_ids = enc["input_ids"]
    attn_mask = enc["attention_mask"]

    if not has_valid_bio:
        return input_ids, attn_mask, [-100] * len(input_ids)

    # Map word-level BIO tags onto BPE pieces
    bio_bpe = [-100]  # <s>
    for w, tag in zip(words, word_bio):
        sub_ids = tokenizer.encode(w, add_special_tokens=False)
        if not sub_ids:
            continue
        for si in range(len(sub_ids)):
            if len(bio_bpe) >= len(input_ids) - 1:
                break
            if si == 0:
                bio_bpe.append(int(tag))
            else:
                # Continuation subword: I-INC1 if B/I-INC1, I-INC2 if B/I-INC2, else O
                if tag in (1, 2):
                    bio_bpe.append(2)
                elif tag in (3, 4):
                    bio_bpe.append(4)
                else:
                    bio_bpe.append(0)
    # Pad/trim to exact len(input_ids) with -100 for </s>
    while len(bio_bpe) < len(input_ids):
        bio_bpe.append(-100)
    bio_bpe = bio_bpe[: len(input_ids)]
    bio_bpe[-1] = -100  # </s>
    return input_ids, attn_mask, bio_bpe


class ResidentReportHRUDataset(Dataset):
    """Dataset for `dataset-hru-v4` supporting all 4 primary heads + aux_count + incident_relation + BIO evidence spans."""

    def __init__(self, rows: list, tokenizer, max_length: int = 128):
        self.rows = rows
        self.items = []
        for r in rows:
            t = encode_row_targets(r)
            targets_raw = r["targets"]
            masks_raw = r.get("masks", {})

            cnt = targets_raw.get("incident_count_aux")
            if cnt is None:
                m = targets_raw["multiplicity"]
                cnt = 0 if m == "none" else (1 if m == "single" else (2 if m == "multiple" else -100))
            cnt_mask = 0.0 if (cnt is None or cnt < 0) else 1.0
            cnt_val = 0 if cnt_mask == 0.0 else min(int(cnt), 3)

            rel_str = targets_raw.get("incident_relation", "single_clear")
            rel_val = REL_TO_IDX.get(rel_str, 0)
            rel_mask = 1.0 if masks_raw.get("incident_relation", True) else 0.0

            word_bio = r.get("evidence_bio_tags", [])
            bio_valid = bool(masks_raw.get("evidence_bio", False)) and bool(word_bio)
            inp_ids, attn_m, bio_bpe = align_word_bio_to_phobert_bpe(
                r["text"], word_bio if bio_valid else [], tokenizer, max_length=max_length
            )

            self.items.append({
                "sample_id": r["sample_id"],
                "counterfactual_group_id": r.get("counterfactual_group_id"),
                "input_ids": inp_ids,
                "attention_mask": attn_m,
                "incident_types": t["incident_types"],
                "incident_types_mask": t["incident_types_mask"],
                "overall_priority": t["overall_priority"],
                "overall_priority_mask": t["overall_priority_mask"],
                "multiplicity": t["multiplicity"],
                "multiplicity_mask": t["multiplicity_mask"],
                "departments": t["departments"],
                "departments_mask": t["departments_mask"],
                "incident_count_aux": cnt_val,
                "incident_count_aux_mask": cnt_mask,
                "incident_relation": rel_val,
                "incident_relation_mask": rel_mask,
                "evidence_bio": bio_bpe,
                "evidence_bio_mask": 1.0 if bio_valid else 0.0,
            })

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, idx: int) -> dict:
        return self.items[idx]


class DynamicPaddingHRUCollator:
    def __init__(self, pad_token_id: int):
        self.pad_token_id = pad_token_id

    def __call__(self, batch: list) -> dict:
        max_len = max(len(x["input_ids"]) for x in batch)
        inp, msk, bio = [], [], []
        for x in batch:
            p = max_len - len(x["input_ids"])
            inp.append(x["input_ids"] + [self.pad_token_id] * p)
            msk.append(x["attention_mask"] + [0] * p)
            bio.append(x["evidence_bio"] + [-100] * p)
        return {
            "sample_ids": [x["sample_id"] for x in batch],
            "cf_group_ids": [x["counterfactual_group_id"] for x in batch],
            "input_ids": torch.tensor(inp, dtype=torch.long),
            "attention_mask": torch.tensor(msk, dtype=torch.long),
            "incident_types": torch.tensor(np.array([x["incident_types"] for x in batch]), dtype=torch.float32),
            "incident_types_mask": torch.tensor([x["incident_types_mask"] for x in batch], dtype=torch.float32),
            "overall_priority": torch.tensor([x["overall_priority"] for x in batch], dtype=torch.long),
            "overall_priority_mask": torch.tensor([x["overall_priority_mask"] for x in batch], dtype=torch.float32),
            "multiplicity": torch.tensor([x["multiplicity"] for x in batch], dtype=torch.long),
            "multiplicity_mask": torch.tensor([x["multiplicity_mask"] for x in batch], dtype=torch.float32),
            "departments": torch.tensor(np.array([x["departments"] for x in batch]), dtype=torch.float32),
            "departments_mask": torch.tensor([x["departments_mask"] for x in batch], dtype=torch.float32),
            "incident_count_aux": torch.tensor([x["incident_count_aux"] for x in batch], dtype=torch.long),
            "incident_count_aux_mask": torch.tensor([x["incident_count_aux_mask"] for x in batch], dtype=torch.float32),
            "incident_relation": torch.tensor([x["incident_relation"] for x in batch], dtype=torch.long),
            "incident_relation_mask": torch.tensor([x["incident_relation_mask"] for x in batch], dtype=torch.float32),
            "evidence_bio": torch.tensor(bio, dtype=torch.long),
            "evidence_bio_mask": torch.tensor([x["evidence_bio_mask"] for x in batch], dtype=torch.float32),
        }


class PhoBertIncidentUnderstandingModel(nn.Module):
    """Unified Event-Aware + Incident Evidence Extraction + Incident Relation Learning PhoBERT Architecture."""

    def __init__(
        self,
        model_dir: str,
        dropout: float = 0.15,
        use_evidence_bio: bool = True,
        use_relation_head: bool = True,
        use_balanced_fusion: bool = True,
        from_config_only: bool = False,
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

        # Layer 1: Token-level Incident Evidence Extraction Head (BIO: O, B-INC1, I-INC1, B-INC2, I-INC2)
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

        # Layer 2: Incident Relation Classification Head (5 classes)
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

        # Balanced-Dimension Bottleneck Cross-Head Fusion (fixes RC-2!)
        if self.use_balanced_fusion:
            self.mult_hidden_proj = nn.Sequential(nn.LayerNorm(H * 2), nn.Dropout(dropout), nn.Linear(H * 2, 128), nn.GELU())
            struct_dim = HEAD_NUM_CLASSES["incident_types"] + AUX_COUNT_CLASSES
            if self.use_relation_head:
                struct_dim += NUM_REL_CLASSES
            if self.use_evidence_bio:
                struct_dim += 4  # [max_w1, mean_w1, max_w2, mean_w2]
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

        logits_bio = None
        ev_stats = None
        e1_p, e2_p = None, None
        if self.use_evidence_bio and self.bio_head is not None:
            logits_bio = self.bio_head(fused)  # [B, L, 5]
            p_bio = torch.softmax(logits_bio, dim=-1)
            tok_mask = attention_mask.float()
            w1 = (p_bio[:, :, 1] + p_bio[:, :, 2]) * tok_mask  # INC1 probability per token
            w2 = (p_bio[:, :, 3] + p_bio[:, :, 4]) * tok_mask  # INC2+ probability per token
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
            )  # [B, 4]

        logits_rel = None
        p_rel = None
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
