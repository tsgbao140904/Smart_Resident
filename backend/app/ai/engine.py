"""Production AI Inference Engine integrating `phobert-final` + VnCoreNLP 1.2 + Temperature Scaling + Selective Routing.

Loads official locked production artifacts from `04_mo_hinh_hoc_sau/phobert/artifacts/phobert_final/`:
- Dataset Manifest: `02_du_lieu_nghien_cuu/dataset_final/manifest.json` (SHA-256 verified)
- Checkpoint:       `best_model.pt` (`PhoBertEventAwareFinalModel`)
- Tokenizer:        `04_mo_hinh_hoc_sau/phobert/artifacts/phobert_final/`
- Calibrator:       `calibrator_phobert_final.json` (Per-Head Temperature Scaling)
- Policy:           `routing_policy_phobert_final.json` (`tau_route = 0.96`, `tau_emergency = 0.08`, `R06_full_6layer_v43`, CORN Ordinal Priority)
"""

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, Optional

import joblib
import torch

from app.core.config import PROJECT_ROOT, WORKSPACE_ROOT, settings


# Portable ML inference core: prefer monorepo `ml/common/`, fallback to sibling thesis workspace
AI_COMMON_DIR = (
    PROJECT_ROOT / "ml" / "common"
    if (PROJECT_ROOT / "ml" / "common").exists()
    else WORKSPACE_ROOT / "04_mo_hinh_hoc_sau" / "common"
)
if str(AI_COMMON_DIR) not in sys.path:
    sys.path.insert(0, str(AI_COMMON_DIR))

from final_inference_core import (  # noqa: E402
    ALL_HEADS,
    FINAL_DATASET_MANIFEST_SHA256,
    PhoBertEventAwareFinalModel,
    PhoBertIncidentUnderstandingModel,
    apply_calibrator_final,
    build_multilayer_signals_final,
    compute_risk_prob_final,
    corn_logits_to_4class_logits,
    load_phobert_tokenizer,
    route_multilayer_final,
    route_predictions_final,
    score_ood_final,
)
from label_config import DEPARTMENTS, INCIDENT_TYPES, MULTIPLICITIES, PRIORITIES  # noqa: E402


EXPECTED_DATASET_MANIFEST_SHA256 = FINAL_DATASET_MANIFEST_SHA256


def normalize_vietnamese_text(text: str) -> str:
    """Exact NFC + whitespace normalization consistent with dataset-final preprocessing."""
    cleaned = unicodedata.normalize("NFC", text or "")
    cleaned = cleaned.replace("\r\n", " ").replace("\n", " ").replace("\t", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class VnCoreNLPPersistentSegmenter:
    """Persistent JVM wrapper around VnCoreNLP-1.2.jar (SegmentStream.class) for exact parity & <1ms warm latency."""

    def __init__(self, jar_path: str) -> None:
        self.jar_path = Path(jar_path)
        self.class_dir = Path(__file__).resolve().parent
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self.available = False

    def start(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return
            if not self.jar_path.exists():
                raise FileNotFoundError(f"VnCoreNLP JAR not found at {self.jar_path}")
            if not (self.class_dir / "SegmentStream.class").exists():
                raise FileNotFoundError(f"SegmentStream.class missing in {self.class_dir}")

            # VnCoreNLP-1.2.jar uses URL.getPath() without percent-decoding, so spaces/non-ASCII
            # in the canonical path fail to locate models/wordsegmenter. Stage to a space-free ASCII cache dir when needed.
            jar_for_jvm = self.jar_path
            class_dir_for_jvm = self.class_dir
            jar_str = str(self.jar_path.resolve())
            if any(ord(ch) > 127 or ch == " " for ch in jar_str):
                if os.name == "nt":
                    pub_base = Path(os.environ.get("PUBLIC", r"C:\Users\Public"))
                    cache_root = pub_base / "smart_residence_vncorenlp"
                else:
                    cache_root = Path(tempfile.gettempdir()) / "smart_residence_vncorenlp"
                cache_ws = cache_root / "models" / "wordsegmenter"
                cache_ws.mkdir(parents=True, exist_ok=True)
                cached_jar = cache_root / self.jar_path.name
                if not cached_jar.exists() or cached_jar.stat().st_size != self.jar_path.stat().st_size:
                    shutil.copy2(self.jar_path, cached_jar)
                src_ws = self.jar_path.parent / "models" / "wordsegmenter"
                if src_ws.exists():
                    for mf in src_ws.iterdir():
                        dst_mf = cache_ws / mf.name
                        if mf.is_file() and (not dst_mf.exists() or dst_mf.stat().st_size != mf.stat().st_size):
                            shutil.copy2(mf, dst_mf)
                cached_cls = cache_root / "SegmentStream.class"
                src_cls = self.class_dir / "SegmentStream.class"
                if not cached_cls.exists() or cached_cls.stat().st_size != src_cls.stat().st_size:
                    shutil.copy2(src_cls, cached_cls)
                jar_for_jvm = cached_jar
                class_dir_for_jvm = cache_root

            cp = f"{jar_for_jvm}{os.pathsep}{class_dir_for_jvm}"
            self._proc = subprocess.Popen(
                ["java", "-Xmx512m", "-Dfile.encoding=UTF-8", "-cp", cp, "SegmentStream"],
                cwd=str(jar_for_jvm.parent),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                bufsize=1,
            )
            if self._proc.stdout is None:
                raise RuntimeError("VnCoreNLP daemon stdout pipe unavailable")
            while True:
                line = self._proc.stdout.readline()
                if not line:
                    raise RuntimeError("VnCoreNLP daemon exited before reporting __READY__")
                if line.strip() == "__READY__":
                    break
            self.available = True

    def segment(self, normalized_text: str) -> str:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self.start()
            if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
                raise RuntimeError("VnCoreNLP daemon stdio pipes unavailable")
            single_line = normalized_text.replace("\n", " ").strip()
            self._proc.stdin.write(single_line + "\n")
            self._proc.stdin.flush()
            while True:
                out = self._proc.stdout.readline()
                if not out:
                    raise RuntimeError("VnCoreNLP daemon closed unexpectedly during segmentation")
                if out.startswith("__SEG__:"):
                    return out[len("__SEG__:"):].strip()

    def stop(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                try:
                    if self._proc.stdin is not None:
                        self._proc.stdin.write("__EXIT__\n")
                        self._proc.stdin.flush()
                    self._proc.wait(timeout=3)
                except Exception:
                    self._proc.kill()
            self._proc = None
            self.available = False


class PhoBertProductionEngine:
    """Singleton inference service loaded once at FastAPI startup with GPU FP16 / CPU FP32 support."""

    def __init__(self) -> None:
        self.ready: bool = False
        self.simulated_unavailable: bool = False
        self.device: torch.device = torch.device("cpu")
        self.use_fp16: bool = False
        self.model: Optional[Any] = None
        self.is_hru_v4: bool = False
        self.prio_mode: str = "multiclass"
        self.tokenizer = None
        self.segmenter: Optional[VnCoreNLPPersistentSegmenter] = None
        self.calibrator: Dict[str, Any] = {}
        self.ood_detector: Dict[str, Any] = {}
        self.risk_estimator: Dict[str, Any] = {}
        self.policy: Dict[str, Any] = {}
        self.model_version_tag: str = "phobert-hru46-P02_v46_cons_prio_dept_llrd"
        self.policy_version_tag: str = "selective-routing-hru-v4.6"
        self.dataset_manifest_sha256: str = ""
        self.startup_ms: float = 0.0
        self.load_error: Optional[str] = None
        self._infer_lock = threading.Lock()

    def load(
        self,
        force_device: Optional[str] = None,
        model_dir_override: Optional[str] = None,
        calibrator_path_override: Optional[str] = None,
        policy_path_override: Optional[str] = None,
        version_tag_override: Optional[str] = None,
        shared_segmenter: Optional[VnCoreNLPPersistentSegmenter] = None,
        skip_manifest_check: bool = False,
        skip_v1_manifest_check: bool = False,
    ) -> None:
        t0 = time.perf_counter()
        self.load_error = None
        try:
            manifest_path = settings.resolve_path(settings.DATASET_MANIFEST_PATH)
            if not (skip_manifest_check or skip_v1_manifest_check) and manifest_path.exists():
                self.dataset_manifest_sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
                if self.dataset_manifest_sha256 != EXPECTED_DATASET_MANIFEST_SHA256:
                    raise RuntimeError(
                        f"Dataset manifest SHA-256 mismatch: {self.dataset_manifest_sha256} != {EXPECTED_DATASET_MANIFEST_SHA256}"
                    )

            model_dir = settings.resolve_path(model_dir_override or settings.AI_MODEL_DIR)
            cal_path = settings.resolve_path(calibrator_path_override or settings.AI_CALIBRATOR_PATH)
            pol_path = settings.resolve_path(policy_path_override or settings.AI_POLICY_PATH)
            if version_tag_override:
                self.model_version_tag = version_tag_override
            tok_dir = (model_dir / "tokenizer") if (model_dir / "tokenizer").exists() else model_dir
            for p in (model_dir / "best_model.pt", tok_dir / "config.json", cal_path, pol_path):
                if not p.exists():
                    raise FileNotFoundError(f"Official AI artifact missing: {p}")

            self.calibrator = json.loads(cal_path.read_text(encoding="utf-8"))
            self.policy = json.loads(pol_path.read_text(encoding="utf-8"))
            self.policy_version_tag = self.policy.get("policy_version", "selective-routing-hru-v4.6")
            ood_path = model_dir / "ood_detector_phobert_final.json"
            risk_path = model_dir / "risk_estimator_phobert_final.json"
            self.ood_detector = json.loads(ood_path.read_text(encoding="utf-8")) if ood_path.exists() else {}
            self.risk_estimator = json.loads(risk_path.read_text(encoding="utf-8")) if risk_path.exists() else {}
            self.risk_gbdt = None
            gbdt_rel = self.risk_estimator.get("gbdt_joblib") or self.risk_estimator.get("model_joblib")
            if self.risk_estimator.get("estimator_type") in ("hgbdt_d3", "logodds_hgbdt_d2", "intrinsic_logodds_hgbdt_d2", "logodds_lr", "logodds_blend_lr_hgbdt") and gbdt_rel and (model_dir / gbdt_rel).exists():
                self.risk_gbdt = joblib.load(model_dir / gbdt_rel)

            req_dev = (force_device or settings.AI_DEVICE).lower()
            if req_dev == "cuda" or (req_dev == "auto" and torch.cuda.is_available()):
                self.device = torch.device("cuda")
                self.use_fp16 = True
            else:
                self.device = torch.device("cpu")
                self.use_fp16 = False

            self.tokenizer = load_phobert_tokenizer(tok_dir)
            ckpt = torch.load(model_dir / "best_model.pt", map_location=self.device, weights_only=True)
            meta_path = model_dir / "model_meta.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
            if not version_tag_override and meta.get("model_id"):
                self.model_version_tag = str(meta["model_id"])

            self.is_hru_v4 = bool("use_evidence_bio" in meta or "use_relation_head" in meta or "PhoBertIncidentUnderstandingModel" in str(meta.get("architecture", "")))
            self.prio_mode = str(meta.get("prio_mode", "multiclass"))
            if self.is_hru_v4:
                self.model = PhoBertIncidentUnderstandingModel(
                    str(tok_dir),
                    dropout=float(meta.get("dropout", 0.15)),
                    use_evidence_bio=bool(meta.get("use_evidence_bio", True)),
                    use_relation_head=bool(meta.get("use_relation_head", True)),
                    use_balanced_fusion=bool(meta.get("use_balanced_fusion", True)),
                    from_config_only=True,
                ).to(self.device)
            else:
                self.model = PhoBertEventAwareFinalModel(
                    str(tok_dir),
                    dropout=float(meta.get("dropout", 0.15)),
                    use_aux_count=bool(meta.get("use_aux_count", True)),
                    use_cross_head_fusion=bool(meta.get("use_cross_head_fusion", True)),
                    from_config_only=True,
                ).to(self.device)
            state_dict = (
                ckpt["model_state_dict"]
                if (isinstance(ckpt, dict) and "model_state_dict" in ckpt)
                else ckpt
            )
            self.model.load_state_dict(state_dict)
            self.model.eval()

            if shared_segmenter is not None:
                self.segmenter = shared_segmenter
            else:
                self.segmenter = VnCoreNLPPersistentSegmenter(str(settings.resolve_path(settings.VNCORENLP_JAR_PATH)))
                self.segmenter.start()

            self.ready = True
            self.startup_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        except Exception as exc:
            self.ready = False
            self.load_error = str(exc)
            raise

    def shutdown(self) -> None:
        if self.segmenter is not None:
            self.segmenter.stop()
        self.ready = False

    def predict(self, raw_text: str, presegmented_text: Optional[str] = None) -> Dict[str, Any]:
        """Execute full 10-step inference pipeline with strict token-overflow safety & latency breakdown."""
        if self.simulated_unavailable or not self.ready or self.model is None or self.tokenizer is None:
            raise RuntimeError(self.load_error or "Dịch vụ AI hiện không khả dụng")

        t_total = time.perf_counter()

        # Step 1-2: Validate & normalize
        t0 = time.perf_counter()
        normalized = normalize_vietnamese_text(raw_text)
        if not normalized:
            raise ValueError("Nội dung phản ánh không được để trống.")
        norm_ms = (time.perf_counter() - t0) * 1000.0

        # Step 3: VnCoreNLP Word Segmentation (exact parity with dataset-final)
        t1 = time.perf_counter()
        if presegmented_text is not None:
            segmented = presegmented_text
        else:
            if self.segmenter is None:
                raise RuntimeError("VnCoreNLP segmenter chưa được khởi tạo")
            segmented = self.segmenter.segment(normalized)
        seg_ms = (time.perf_counter() - t1) * 1000.0

        # Step 4: PhoBERT Tokenization — measure full length BEFORE truncation
        t2 = time.perf_counter()
        full_ids = self.tokenizer.encode(segmented, add_special_tokens=True, truncation=False)
        bpe_token_count = len(full_ids)
        max_len = int(settings.AI_MAX_LENGTH)
        token_overflow = bpe_token_count > max_len

        enc = self.tokenizer(
            segmented,
            truncation=True,
            max_length=max_len,
            return_tensors="pt",
        )
        tok_ms = (time.perf_counter() - t2) * 1000.0

        # Step 5-6: PhoBERT Event-Aware Encoder + 4 Classification Heads + Aux Count Head
        t3 = time.perf_counter()
        with self._infer_lock:
            with torch.inference_mode():
                inp = enc["input_ids"].to(self.device)
                msk = enc["attention_mask"].to(self.device)
                with torch.amp.autocast("cuda", dtype=torch.float16, enabled=self.use_fp16):
                    out = self.model(inp, msk, return_aux=True)
                if self.device.type == "cuda":
                    torch.cuda.synchronize()
                raw_logits_np = {h: out[h].float().cpu().numpy() for h in ALL_HEADS}
                if self.prio_mode == "corn":
                    raw_logits_np["corn_raw_logits"] = raw_logits_np["overall_priority"].copy()
                    raw_logits_np["overall_priority"] = corn_logits_to_4class_logits(raw_logits_np["overall_priority"])
                for aux_k in ("incident_count_aux", "incident_relation", "evidence_stats"):
                    if aux_k in out:
                        raw_logits_np[aux_k] = out[aux_k].float().cpu().numpy()
                pooled_emb_np = out["pooled_embedding"].float().cpu().numpy() if "pooled_embedding" in out else None
        model_ms = (time.perf_counter() - t3) * 1000.0

        # Step 7: Post-hoc Subgroup Partial-Pooling Temperature Scaling Calibration
        t4 = time.perf_counter()
        cal_obj = self.calibrator["calibrator"] if "calibrator" in self.calibrator else self.calibrator
        cal_probs = apply_calibrator_final(raw_logits_np, cal_obj, raw_texts=[normalized])
        cal_ms = (time.perf_counter() - t4) * 1000.0

        # Step 8: Subgroup-Aware 6-Layer Reliable Selective Routing + Cross-Head Consistency Guard + Token-Overflow Guard
        t5 = time.perf_counter()
        if self.is_hru_v4 and self.ood_detector and self.risk_estimator and pooled_emb_np is not None:
            t_mult = (
                float(cal_obj["global"]["heads"]["multiplicity"]["T"])
                if "global" in cal_obj
                else float(cal_obj["heads"]["multiplicity"]["T"])
            )
            ood_sc = score_ood_final(pooled_emb_np, raw_logits_np["multiplicity"], self.ood_detector["ood_params"], temp_mult=t_mult)
            sigs = build_multilayer_signals_final(
                raw_logits_np,
                cal_probs,
                ood_sc,
                float(self.policy.get("conformal_q_alpha05", 0.05)),
                raw_texts=[normalized],
                schema_version=str(self.risk_estimator.get("schema_version", self.policy.get("schema_version", "legacy_v43"))),
            )
            r_probs = compute_risk_prob_final(sigs["feat_mat"], self.risk_estimator, gbdt_model=getattr(self, "risk_gbdt", None))
            routed = route_multilayer_final(cal_probs, sigs, r_probs, self.policy)[0]
        else:
            tau_route = float(self.policy.get("tau_route", 0.97))
            tau_emergency = float(self.policy.get("tau_emergency", 0.20))
            routed = route_predictions_final(
                cal_probs,
                tau_route=tau_route,
                tau_emergency=tau_emergency,
                require_cross_head_consistency=bool(self.policy.get("require_cross_head_consistency", True)),
            )[0]

        if token_overflow and routed["decision"] == "auto_route":
            routed["decision"] = "manual_bql"
            routed["reason"] = "input_exceeds_max_tokens_manual"
        route_ms = (time.perf_counter() - t5) * 1000.0
        total_ms = (time.perf_counter() - t_total) * 1000.0

        # Step 9-10: Structured output with labeled calibrated probabilities & latency breakdown
        labeled_probs = {
            "incident_types": {
                lbl: round(float(cal_probs["incident_types"][0, i]), 6) for i, lbl in enumerate(INCIDENT_TYPES)
            },
            "overall_priority": {
                lbl: round(float(cal_probs["overall_priority"][0, i]), 6) for i, lbl in enumerate(PRIORITIES)
            },
            "multiplicity": {
                lbl: round(float(cal_probs["multiplicity"][0, i]), 6) for i, lbl in enumerate(MULTIPLICITIES)
            },
            "departments": {
                lbl: round(float(cal_probs["departments"][0, i]), 6) for i, lbl in enumerate(DEPARTMENTS)
            },
        }
        raw_logits_json = {h: [round(float(x), 6) for x in raw_logits_np[h][0].tolist()] for h in ALL_HEADS}

        return {
            "normalized_text": normalized,
            "segmented_text": segmented,
            "input_ids": enc["input_ids"][0].tolist(),
            "attention_mask": enc["attention_mask"][0].tolist(),
            "bpe_token_count": bpe_token_count,
            "token_overflow": token_overflow,
            "raw_logits": raw_logits_json,
            "calibrated_probabilities": labeled_probs,
            "pred_incident_types": routed["pred_incident_types"],
            "pred_priority": routed["pred_priority"],
            "pred_multiplicity": routed["pred_multiplicity"],
            "pred_departments": routed["pred_departments"],
            "joint_confidence": routed["joint_confidence"],
            "predicted_risk": routed.get("predicted_risk"),
            "p_emergency": routed["p_emergency"],
            "expedited_emergency": routed["expedited_emergency"],
            "decision": routed["decision"],
            "reason": routed["reason"],
            "model_version": self.model_version_tag,
            "routing_policy_version": self.policy_version_tag,
            "device_used": f"{self.device.type}{'_fp16' if self.use_fp16 else '_fp32'}",
            "latency_breakdown_ms": {
                "normalize_ms": round(norm_ms, 3),
                "segmentation_ms": round(seg_ms, 3),
                "preprocessing_ms": round(norm_ms + seg_ms, 3),
                "tokenization_ms": round(tok_ms, 3),
                "model_inference_ms": round(model_ms, 3),
                "calibration_ms": round(cal_ms, 3),
                "routing_ms": round(route_ms, 3),
                "total_ai_ms": round(total_ms, 3),
            },
        }


ai_engine = PhoBertProductionEngine()
shadow_ai_engine = PhoBertProductionEngine()
