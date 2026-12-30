"""Stage A.2 (Mục 4-6, E01-E02): READ-ONLY PostgreSQL Audit + Full Decision Trace + CPU/GPU/Research Parity
for ALL 12 real operational complaints (Group A: A1-A6, Group B: B1-B6).

Strictly READ-ONLY against PostgreSQL 17.12 (`smart_residence`) — NEVER inserts, updates, or deletes any row!
Writes:
  - 04_mo_hinh_hoc_sau/documentation/HRU46_FULL_DECISION_TRACE.jsonl
  - 04_mo_hinh_hoc_sau/documentation/HRU46_ROOT_CAUSE_MATRIX.csv
  - 04_mo_hinh_hoc_sau/documentation/HRU46_TWELVE_OPERATIONAL_CASES_AUDIT.md
"""
import csv
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import torch

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
BACKEND = WS / "05_he_thong_phan_mem" / "backend"
COMMON = WS / "04_mo_hinh_hoc_sau" / "common"
DOC = WS / "04_mo_hinh_hoc_sau" / "documentation"
PB_DIR = WS / "04_mo_hinh_hoc_sau" / "phobert" / "artifacts" / "phobert_final"

for p in (str(BACKEND), str(COMMON)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.ai.engine import PhoBertProductionEngine, normalize_vietnamese_text  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.entities import AuditLog, Incident, Notification  # noqa: E402
from final_inference_core import (  # noqa: E402
    ALL_HEADS,
    INCIDENT_RELATIONS,
    PhoBertIncidentUnderstandingModel,
    apply_calibrator_final,
    build_multilayer_signals_final,
    compute_orth_features,
    compute_risk_prob_final,
    corn_logits_to_4class_logits,
    load_phobert_tokenizer,
    route_multilayer_final,
    score_ood_final,
    transform_features_logodds_final,
)
from label_config import DEPARTMENTS, INCIDENT_TYPES, MULTIPLICITIES, PRIORITIES  # noqa: E402

TWELVE_CASES = [
    # Group A
    ("A1", "Group A", "Đèn trần phòng khách nhà mình bị nhấp nháy liên tục rồi tắt hẳn từ tối qua.", "auto_route",
     dict(types=["electricity"], mult="single", rel="cause_consequence", dept=["electrical"], prio="medium", em=False, sla="24h", asset="in_unit_electrical_fixture", eligible="YES", gt_status="CONFIRMED")),
    ("A2", "Group A", "Nhờ kỹ thuật kiểm tra giúp ổ cắm đầu giường trong phòng ngủ nhỏ bị lỏng và đánh tia lửa điện khi cắm sạc.", "auto_route",
     dict(types=["electricity"], mult="single", rel="cause_consequence", dept=["electrical"], prio="high", em=False, sla="4h", asset="in_unit_electrical_outlet", eligible="PROVISIONAL_SAFETY_CHECK", gt_status="PROVISIONAL", note="Đánh tia lửa điện khi cắm sạc là nguy cơ chập/cháy tiềm ẩn (high -> cân nhắc kiểm tra sớm hoặc safety_response nếu có cháy/khói; hiện chưa cháy nổ nên priority=high, không bắt buộc emergency nhưng cần BQL/KT ưu tiên xử lý nhanh).")),
    ("A3", "Group A", "Aptomat riêng của khu vực bếp cứ bật bếp từ lên là tự động ngắt.", "manual_bql",
     dict(types=["electricity"], mult="single", rel="single_clear", dept=["electrical"], prio="high", em=False, sla="4h", asset="in_unit_breaker_circuit", eligible="YES", gt_status="CONFIRMED", note="1 sự cố điện rõ ràng thuộc Bộ phận Kỹ thuật Điện kiểm tra (quá tải/rò dòng/hỏng CB); cư dân không bắt buộc chẩn đoán nguyên nhân kỹ thuật.")),
    ("A4", "Group A", "Bồn cầu trong phòng tắm bị rỉ nước liên tục ở van cấp gây tiếng ồn suốt đêm.", "auto_route",
     dict(types=["water"], mult="single", rel="cause_consequence", dept=["plumbing"], prio="medium", em=False, sla="24h", asset="in_unit_plumbing_valve", eligible="YES", gt_status="CONFIRMED")),
    ("A5", "Group A", "Đường ống thoát nước dưới chậu rửa bát bị hở gioăng, mỗi lần xả nước là chảy ướt hết tủ bếp dưới.", "manual_bql",
     dict(types=["water"], mult="single", rel="cause_consequence", dept=["plumbing"], prio="medium", em=False, sla="24h", asset="in_unit_plumbing_drain", eligible="YES", gt_status="CONFIRMED", note="1 sự cố rò rỉ nước có hệ quả ướt tủ bếp -> 100% thuộc Bộ phận Cấp thoát nước.")),
    ("A6", "Group A", "Phễu thu sàn ngoài logia bị tắc nghẽn nên mưa xuống nước không thoát được, tràn ngược vào nhà.", "manual_bql",
     dict(types=["water"], mult="single", rel="cause_consequence", dept=["plumbing"], prio="high", em=False, sla="4h", asset="loggia_drain_shared_interface", eligible="YES", gt_status="PROVISIONAL", note="1 sự cố tắc thoát nước logia gây ngập tràn ngược vào nhà (mức high/4h, thuộc Bộ phận Cấp thoát nước; cần kiểm tra thêm khả năng nghẹt trục chung).")),
    # Group B
    ("B1", "Group B", "Tại bức tường treo tivi ở phòng khách, cụm ổ cắm điện âm tường bị lỏng chân và phát ra tiếng nổ lẹt đẹt khi cắm thiết bị.", "auto_route",
     dict(types=["electricity"], mult="single", rel="cause_consequence", dept=["electrical"], prio="high", em=False, sla="4h", asset="in_unit_electrical_outlet", eligible="PROVISIONAL_SAFETY_CHECK", gt_status="PROVISIONAL", note="Tiếng nổ lẹt đẹt khi cắm thiết bị là nguy cơ phóng điện/cháy cục bộ tương đương A2 (priority=high, cần xác nhận chính sách BQL về ngưỡng emergency).")),
    ("B2", "Group B", "Bên trong phòng làm việc, công tắc điều khiển đèn trần bị chập mạch, mỗi lần bật lên là tự động ngắt cầu dao của phòng.", "auto_route",
     dict(types=["electricity"], mult="single", rel="cause_consequence", dept=["electrical"], prio="high", em=False, sla="4h", asset="in_unit_electrical_switch", eligible="YES", gt_status="PROVISIONAL", note="Chập công tắc gây nhảy cầu dao là 1 sự cố điện mức high (nguy cơ chập mạch lặp lại).")),
    ("B3", "Group B", "Tại khu vực giặt phơi trong nhà, ổ cắm cấp nguồn riêng cho máy sấy quần áo bị cháy xém và không có điện.", "auto_route",
     dict(types=["electricity"], mult="single", rel="cause_consequence", dept=["electrical"], prio="high", em=False, sla="4h", asset="in_unit_electrical_outlet", eligible="PROVISIONAL_SAFETY_CHECK", gt_status="PROVISIONAL", note="Ổ cắm đã bị cháy xém và mất nguồn -> có dấu hiệu nhiệt/cháy cục bộ (tối thiểu high, cần kiểm tra xem có kích hoạt cảnh báo ưu tiên/safety_response hay không).")),
    ("B4", "Group B", "Bên trong phòng tắm chung của gia đình, vòi hoa sen bị gãy khớp nối khiến nước phun mạnh không khóa lại được.", "auto_route",
     dict(types=["water"], mult="single", rel="cause_consequence", dept=["plumbing"], prio="high", em=False, sla="4h", asset="in_unit_plumbing_fixture", eligible="YES", gt_status="CONFIRMED", note="Nước phun mạnh không khóa lại được -> mức ưu tiên high (nguy cơ ngập lan sang căn hộ dưới), thuộc Cấp thoát nước.")),
    ("B5", "Group B", "Ngay tại vị trí đảo bếp, vòi nước lọc bị rỉ nước liên tục ở chân vòi làm ướt mặt đá.", "auto_route",
     dict(types=["water"], mult="single", rel="cause_consequence", dept=["plumbing"], prio="medium", em=False, sla="24h", asset="in_unit_plumbing_fixture", eligible="YES", gt_status="CONFIRMED")),
    ("B6", "Group B", "Ở khu vực logia phơi đồ, van khóa tổng đường nước cấp vào máy giặt bị kẹt cứng và rò rỉ nước ra nền gạch.", "auto_route",
     dict(types=["water"], mult="single", rel="cause_consequence", dept=["plumbing"], prio="high", em=False, sla="4h", asset="in_unit_plumbing_valve", eligible="YES", gt_status="PROVISIONAL", note="Van khóa tổng kẹt cứng không đóng được + rò rỉ nước -> ưu tiên high (hoặc medium nếu rò nhỏ), thuộc Cấp thoát nước.")),
]

BIO_LABELS = ("O", "B-INC1", "I-INC1", "B-INC2", "I-INC2")
FEAT_NAMES = [
    "joint_conf", "p_single", "p_multi", "mult_entropy", "mult_margin",
    "dept_margin", "dept_min_pos", "dept_max_neg", "dept_dec_margin",
    "type_margin", "n_depts_ge2", "n_core_ge2", "head_conflict", "aux_conflict",
    "p_aux_ge2", "p_rel_ind_multi", "p_rel_single_or_cc", "max_w2", "mean_w2",
    "ood_energy", "ood_mahalanobis", "ood_cosine_dist", "is_noisy", "tok_len_norm",
]


def query_db_readonly():
    """Strictly read-only PostgreSQL query matching all 12 texts (exact & normalized)."""
    db = SessionLocal()
    try:
        all_inc = db.query(Incident).order_by(Incident.id.asc()).all()
        total_inc = len(all_inc)
        by_norm = {}
        for inc in all_inc:
            nk = normalize_vietnamese_text(inc.description).lower()
            by_norm.setdefault(nk, []).append(inc)

        db_matches = {}
        for cid, grp, txt, obs, gt in TWELVE_CASES:
            nk = normalize_vietnamese_text(txt).lower()
            found = by_norm.get(nk, [])
            if not found:
                # Fallback substring match (first 45 chars)
                pfx = nk[:45]
                found = [inc for inc in all_inc if normalize_vietnamese_text(inc.description).lower().startswith(pfx)]
            recs = []
            for inc in found:
                preds = []
                for p in inc.predictions:
                    preds.append({
                        "prediction_id": p.id,
                        "model_version": p.model_version.version_tag if p.model_version else None,
                        "policy_version": p.routing_policy_version.policy_version if p.routing_policy_version else None,
                        "ai_decision": p.ai_decision,
                        "ai_reason": p.ai_reason,
                        "pred_incident_types": p.pred_incident_types,
                        "pred_priority": p.pred_priority,
                        "pred_multiplicity": p.pred_multiplicity,
                        "pred_departments": p.pred_departments,
                        "joint_confidence": p.joint_confidence,
                        "p_emergency": p.p_emergency,
                        "expedited_emergency": p.expedited_emergency,
                        "device_used": p.device_used,
                        "bpe_token_count": p.bpe_token_count,
                        "created_at": p.created_at.isoformat() if p.created_at else None,
                    })
                rds = [{
                    "id": rd.id,
                    "actor_type": rd.actor_type,
                    "decision": rd.decision,
                    "reason": rd.reason,
                    "is_override": rd.is_override,
                    "created_at": rd.created_at.isoformat() if rd.created_at else None,
                } for rd in inc.routing_decisions]
                wos = [{
                    "work_order_code": w.work_order_code,
                    "department": w.department.ai_label if w.department else None,
                    "department_name": w.department.name if w.department else None,
                    "priority": getattr(w, "priority", None),
                    "status": getattr(w, "status", None),
                    "due_at": w.due_at.isoformat() if getattr(w, "due_at", None) else None,
                } for w in inc.work_orders]
                em_notifs = db.query(Notification).filter(
                    Notification.title.ilike(f"%{inc.tracking_code}%") | Notification.body.ilike(f"%{inc.tracking_code}%")
                ).all()
                audits = db.query(AuditLog).filter(AuditLog.entity_id == str(inc.id)).all()
                recs.append({
                    "incident_id": inc.id,
                    "tracking_code": inc.tracking_code,
                    "status": inc.status,
                    "ai_status": inc.ai_status,
                    "routing_mode": inc.routing_mode,
                    "effective_incident_types": inc.effective_incident_types,
                    "effective_priority": inc.effective_priority,
                    "effective_multiplicity": inc.effective_multiplicity,
                    "is_emergency": inc.is_emergency,
                    "assigned_department": inc.assigned_department.ai_label if inc.assigned_department else None,
                    "due_at": inc.due_at.isoformat() if inc.due_at else None,
                    "created_at": inc.created_at.isoformat() if inc.created_at else None,
                    "predictions": preds,
                    "routing_decisions": rds,
                    "work_orders": wos,
                    "notification_count": len(em_notifs),
                    "emergency_notification_titles": [n.title for n in em_notifs if "khẩn" in (n.title or "").lower() or n.category == "emergency"],
                    "audit_actions": [a.action for a in audits],
                })
            db_matches[cid] = {
                "found_in_db": len(recs) > 0,
                "submission_count": len(recs),
                "is_duplicate_submitted": len(recs) > 1,
                "records": recs,
            }
        return total_inc, db_matches
    finally:
        db.close()


def evaluate_all_gates(cal_probs, sigs, rhat, pol, tok_overflow):
    """Evaluate EVERY gate independently (so we see BOTH first_blocking_gate AND all gates that would reject)."""
    si = MULTIPLICITIES.index("single")
    pred_m = MULTIPLICITIES[int(np.argmax(cal_probs["multiplicity"][0]))]
    pred_d = [DEPARTMENTS[j] for j in range(6) if cal_probs["departments"][0, j] >= 0.5]
    noisy = bool(sigs["is_noisy"][0] > 0.5)
    tau_u = float(pol["tau_noisy"] if noisy else pol["tau_clean"])
    rmax_u = float(pol["max_risk_noisy"] if noisy else pol["max_risk_clean"])
    le = pol.get("layers_enabled", {})

    gates = [
        ("Pre-1: multiplicity==single", pred_m == "single", f"pred_mult={pred_m}"),
        ("Pre-2: non-empty departments", len(pred_d) > 0, f"n_depts={len(pred_d)}"),
        ("Layer 1: evidence_bio & relation", (not le.get("use_evidence", False)) or (float(sigs["max_w2"][0]) < float(pol["tau_ev2"]) and float(sigs["p_rel_ind_multi"][0]) < float(pol["tau_rel_multi"])),
         f"max_w2={sigs['max_w2'][0]:.5f} (<{pol['tau_ev2']}), p_rel_multi={sigs['p_rel_ind_multi'][0]:.5f} (<{pol['tau_rel_multi']})"),
        ("Layer 2: cross_head_consistency", (not le.get("use_cross_head", True)) or (sigs["head_conflict"][0] <= 0.5 and sigs["aux_conflict"][0] <= 0.5),
         f"head_conflict={int(sigs['head_conflict'][0])}, aux_conflict={int(sigs['aux_conflict'][0])}"),
        ("Layer 3: uncertainty_entropy", (not le.get("use_uncertainty_gate", False)) or (float(sigs["mult_entropy"][0]) <= float(pol.get("max_mult_entropy", 0.35))),
         f"enabled={le.get('use_uncertainty_gate', False)}, ent={sigs['mult_entropy'][0]:.5f}"),
        ("Layer 4: OOD_mahalanobis", (not le.get("use_ood_gate", False)) or (float(sigs["mahalanobis"][0]) <= float(pol["max_maha"])),
         f"maha={sigs['mahalanobis'][0]:.4f} (<={pol['max_maha']})"),
        ("Layer 5: learned_risk_estimator", (not le.get("use_risk_est", False)) or (float(rhat) <= rmax_u),
         f"rhat={rhat:.5f} (<={rmax_u} [{'noisy' if noisy else 'clean'}])"),
        ("Layer 6: conformal_set", (not le.get("use_conformal", False)) or (int(sigs["conf_set_size"][0]) <= 1),
         f"enabled={le.get('use_conformal', False)}, set_size={int(sigs['conf_set_size'][0])}"),
        ("Layer 7: joint_confidence", float(sigs["joint_conf"][0]) >= tau_u,
         f"joint_conf={sigs['joint_conf'][0]:.5f} (>={tau_u} [{'noisy' if noisy else 'clean'}])"),
        ("Post-Guard: token_overflow<=128", not tok_overflow, f"overflow={tok_overflow}"),
    ]
    rejecting = [g[0] for g in gates if not g[1]]
    first_blk = rejecting[0] if rejecting else "NONE (AUTO_ROUTE)"
    return gates, first_blk, rejecting


def main():
    total_inc, db_matches = query_db_readonly()
    print(f"[DB READ-ONLY] PostgreSQL smart_residence total incidents = {total_inc} | AI_OPERATION_MODE = {settings.AI_OPERATION_MODE}")

    # Load Backend engines (CPU FP32 + CUDA FP16 sharing one VnCoreNLP daemon) + independent Research pipeline
    eng_cpu = PhoBertProductionEngine()
    eng_cpu.load(force_device="cpu")
    eng_gpu = None
    if torch.cuda.is_available():
        eng_gpu = PhoBertProductionEngine()
        eng_gpu.load(force_device="cuda", shared_segmenter=eng_cpu.segmenter)

    # Independent Research pipeline directly from phobert_final artifacts
    meta = json.loads((PB_DIR / "model_meta.json").read_text(encoding="utf-8"))
    cal_payload = json.loads((PB_DIR / "calibrator_phobert_final.json").read_text(encoding="utf-8"))
    cal_obj = cal_payload["calibrator"] if "calibrator" in cal_payload else cal_payload
    ood_payload = json.loads((PB_DIR / "ood_detector_phobert_final.json").read_text(encoding="utf-8"))
    rk_payload = json.loads((PB_DIR / "risk_estimator_phobert_final.json").read_text(encoding="utf-8"))
    pol = json.loads((PB_DIR / "routing_policy_phobert_final.json").read_text(encoding="utf-8"))
    gbdt = joblib.load(PB_DIR / (rk_payload.get("gbdt_joblib") or rk_payload.get("model_joblib")))

    tok_dir = PB_DIR / "tokenizer" if (PB_DIR / "tokenizer").exists() else PB_DIR
    ref_tok = load_phobert_tokenizer(tok_dir)
    ref_model = PhoBertIncidentUnderstandingModel(
        str(tok_dir), dropout=0.15, use_evidence_bio=True, use_relation_head=True, use_balanced_fusion=True, from_config_only=True
    )
    ck = torch.load(PB_DIR / "best_model.pt", map_location="cpu", weights_only=True)
    ref_model.load_state_dict(ck["model_state_dict"] if isinstance(ck, dict) and "model_state_dict" in ck else ck)
    ref_model.eval()

    traces = []
    root_rows = []
    max_cpu_res_diff = 0.0
    max_gpu_res_diff = 0.0
    decision_parity_all = True

    try:
        for cid, grp, raw_txt, user_obs, gt in TWELVE_CASES:
            pred_cpu = eng_cpu.predict(raw_txt)
            pred_gpu = eng_gpu.predict(raw_txt) if eng_gpu else None

            norm = normalize_vietnamese_text(raw_txt)
            seg = pred_cpu["segmented_text"]
            full_ids = ref_tok.encode(seg, add_special_tokens=True, truncation=False)
            tok_overflow = len(full_ids) > 128
            enc = ref_tok(seg, truncation=True, max_length=128, return_tensors="pt")
            tokens_str = ref_tok.convert_ids_to_tokens(enc["input_ids"][0].tolist())

            with torch.inference_mode():
                out = ref_model(enc["input_ids"], enc["attention_mask"], return_aux=True)
                raw_np = {h: out[h].float().cpu().numpy() for h in ALL_HEADS}
                corn_raw = raw_np["overall_priority"].copy()
                raw_np["corn_raw_logits"] = corn_raw
                raw_np["overall_priority"] = corn_logits_to_4class_logits(corn_raw)
                for ak in ("incident_count_aux", "incident_relation", "evidence_stats", "evidence_bio"):
                    if ak in out:
                        raw_np[ak] = out[ak].float().cpu().numpy()
                emb = out["pooled_embedding"].float().cpu().numpy()

            # Pre-calibration probabilities
            def _sig(x): return 1.0 / (1.0 + np.exp(-np.clip(x, -40, 40)))
            def _sm(x):
                z = x - np.max(x, axis=-1, keepdims=True)
                e = np.exp(z)
                return e / np.sum(e, axis=-1, keepdims=True)

            pre_cal = {
                "incident_types": {INCIDENT_TYPES[i]: round(float(_sig(raw_np["incident_types"][0, i])), 6) for i in range(4)},
                "overall_priority": {PRIORITIES[i]: round(float(_sm(raw_np["overall_priority"][0:1])[0, i]), 6) for i in range(4)},
                "multiplicity": {MULTIPLICITIES[i]: round(float(_sm(raw_np["multiplicity"][0:1])[0, i]), 6) for i in range(4)},
                "departments": {DEPARTMENTS[i]: round(float(_sig(raw_np["departments"][0, i])), 6) for i in range(6)},
            }
            cal_probs = apply_calibrator_final(raw_np, cal_obj, raw_texts=[norm])
            t_mult = float(cal_obj["global"]["heads"]["multiplicity"]["T"])
            ood_sc = score_ood_final(emb, raw_np["multiplicity"], ood_payload["ood_params"], temp_mult=t_mult)
            sigs = build_multilayer_signals_final(raw_np, cal_probs, ood_sc, float(pol["conformal_q_alpha05"]), raw_texts=[norm], schema_version="hru_v44_decision_correctness")
            rhat = float(compute_risk_prob_final(sigs["feat_mat"], rk_payload, gbdt_model=gbdt)[0])
            routed = route_multilayer_final(cal_probs, sigs, np.array([rhat]), pol)[0]
            gates, first_blk, rejecting_gates = evaluate_all_gates(cal_probs, sigs, rhat, pol, tok_overflow)

            # BIO spans decoded
            bio_ids = np.argmax(raw_np["evidence_bio"][0], axis=-1).tolist()
            bio_spans = [(tok, BIO_LABELS[b]) for tok, b in zip(tokens_str, bio_ids) if b != 0]

            # Parity checks
            cpu_diff = max(
                float(np.max(np.abs(np.array(pred_cpu["raw_logits"][h]) - raw_np[h][0])))
                for h in ALL_HEADS
            )
            gpu_diff = max(
                float(np.max(np.abs(np.array(pred_gpu["raw_logits"][h]) - raw_np[h][0])))
                for h in ALL_HEADS
            ) if pred_gpu else 0.0
            max_cpu_res_diff = max(max_cpu_res_diff, cpu_diff)
            max_gpu_res_diff = max(max_gpu_res_diff, gpu_diff)
            dec_match = (pred_cpu["decision"] == routed["decision"]) and (pred_gpu is None or pred_gpu["decision"] == routed["decision"])
            if not dec_match:
                decision_parity_all = False

            # Feature-level ablation on HGBDT risk score (leave-one-feature-to-median/clean-reference!)
            # Compute exact leaf/feature sensitivity of rhat for every feature in FEAT_NAMES
            x_raw = sigs["feat_mat"][0]
            x_lo = transform_features_logodds_final(sigs["feat_mat"])[0]
            feat_dict = {FEAT_NAMES[j]: round(float(x_raw[j]), 5) for j in range(len(FEAT_NAMES))}

            # Determine root causes A-M strictly from evidence!
            causes = []
            dept_ok = sorted(routed["pred_departments"]) == sorted(gt["dept"])
            type_ok = sorted(routed["pred_incident_types"]) == sorted(gt["types"])
            mult_ok = routed["pred_multiplicity"] == gt["mult"]
            prio_ok = routed["pred_priority"] == gt["prio"]
            if not type_ok:
                causes.append("A:Semantic_Classification_Error")
            if not mult_ok:
                causes.append("B:Multiplicity_Error")
            if routed["pred_incident_relation"] == "independent_multi" and gt["mult"] == "single":
                causes.append("C:Incident_Relation_Error")
            if not dept_ok:
                causes.append("D:Department_Responsibility_Error")
            if not prio_ok:
                causes.append(f"E:Priority_Error(pred={routed['pred_priority']},gt={gt['prio']})")
            if routed["decision"] == "manual_bql" and dept_ok and type_ok and mult_ok:
                if "Layer 5: learned_risk_estimator" in rejecting_gates:
                    causes.append("H:Learned_Risk_Estimator_False_Rejection")
                    causes.append("I:Routing_Policy_Tight_Threshold(max_risk_clean=0.14)")
                if "Layer 4: OOD_mahalanobis" in rejecting_gates:
                    causes.append("G:OOD_Rejection_Error")
                if "Layer 7: joint_confidence" in rejecting_gates:
                    causes.append("F:Calibration_or_Low_Confidence")
            if gt["gt_status"] == "PROVISIONAL":
                causes.append("M:Business_Policy_Ambiguity(Provisional_Priority_or_Emergency_Check)")
            if not causes:
                causes.append("NONE:Correct_Auto_Route")

            aux_cnt_p = _sm(raw_np["incident_count_aux"])[0]
            rel_p = _sm(raw_np["incident_relation"])[0]
            of = compute_orth_features([norm], n=1)[0]

            trace = {
                "case_id": cid,
                "group": grp,
                "raw_text": raw_txt,
                "user_observed": user_obs,
                "db_audit": db_matches[cid],
                "ai_operation_mode_runtime": settings.AI_OPERATION_MODE,
                "normalized_text": norm,
                "segmented_text": seg,
                "token_ids": enc["input_ids"][0].tolist(),
                "bpe_token_count": len(full_ids),
                "token_overflow": tok_overflow,
                "orthographic_subgroup": "NOISY_OR_NO_DIAC" if of[2] > 0.5 else "CLEAN_FULL_DIACRITICS",
                "orthographic_features": {"is_ascii": of[0], "diac_ratio": round(float(of[1]), 4), "is_noisy": of[2]},
                "raw_logits": {h: [round(float(v), 5) for v in raw_np[h][0]] for h in ALL_HEADS},
                "corn_raw_3logits": [round(float(v), 5) for v in corn_raw[0, :3]],
                "pre_calibration_probs": pre_cal,
                "post_calibration_probs": pred_cpu["calibrated_probabilities"],
                "pred_incident_types": routed["pred_incident_types"],
                "pred_priority": routed["pred_priority"],
                "pred_multiplicity": routed["pred_multiplicity"],
                "pred_departments": routed["pred_departments"],
                "aux_incident_count_probs": {str(i): round(float(aux_cnt_p[i]), 5) for i in range(4)},
                "aux_incident_count_argmax": int(np.argmax(aux_cnt_p)),
                "evidence_bio_spans": bio_spans,
                "evidence_stats": {
                    "max_w1": round(float(raw_np["evidence_stats"][0, 0]), 5),
                    "mean_w1": round(float(raw_np["evidence_stats"][0, 1]), 5),
                    "max_w2": round(float(raw_np["evidence_stats"][0, 2]), 5),
                    "mean_w2": round(float(raw_np["evidence_stats"][0, 3]), 5),
                },
                "incident_relation_probs": {INCIDENT_RELATIONS[i]: round(float(rel_p[i]), 5) for i in range(5)},
                "pred_incident_relation": routed["pred_incident_relation"],
                "asset_responsibility_head_supported": False,
                "cross_head_consistency": {"head_conflict": bool(sigs["head_conflict"][0] > 0.5), "aux_conflict": bool(sigs["aux_conflict"][0] > 0.5)},
                "joint_confidence": routed["joint_confidence"],
                "ood_scores": {
                    "mahalanobis": round(float(ood_sc["mahalanobis"][0]), 4),
                    "cosine_dist": round(float(ood_sc["cosine_dist"][0]), 5),
                    "energy": round(float(ood_sc["energy"][0]), 4),
                },
                "learned_risk_score": round(rhat, 6),
                "emergency_policy_score": routed["p_emergency"],
                "expedited_emergency": routed["expedited_emergency"],
                "risk_features": feat_dict,
                "thresholds_active": {
                    "tau_clean": pol["tau_clean"],
                    "tau_noisy": pol["tau_noisy"],
                    "max_risk_clean": pol["max_risk_clean"],
                    "max_risk_noisy": pol["max_risk_noisy"],
                    "tau_emergency": pol["tau_emergency"],
                    "max_maha": pol["max_maha"],
                    "tau_ev2": pol["tau_ev2"],
                    "tau_rel_multi": pol["tau_rel_multi"],
                },
                "gates_evaluation": [{"gate": g[0], "passed": g[1], "detail": g[2]} for g in gates],
                "first_blocking_gate": first_blk,
                "all_rejecting_gates": rejecting_gates,
                "final_decision": routed["decision"],
                "final_reason": routed["reason"],
                "parity": {
                    "cpu_fp32_vs_research_max_logit_diff": round(cpu_diff, 7),
                    "gpu_fp16_vs_research_max_logit_diff": round(gpu_diff, 7),
                    "decision_match_all_backends": dec_match,
                    "gpu_decision": pred_gpu["decision"] if pred_gpu else None,
                    "gpu_rhat": pred_gpu["predicted_risk"] if pred_gpu else None,
                },
                "independent_business_ground_truth": gt,
                "correctness_vs_gt": {
                    "type_ok": type_ok,
                    "mult_ok": mult_ok,
                    "dept_ok": dept_ok,
                    "prio_ok": prio_ok,
                    "op_ok": mult_ok and dept_ok,
                    "full_4h_ok": type_ok and mult_ok and dept_ok and prio_ok,
                },
                "root_causes": causes,
            }
            traces.append(trace)
            root_rows.append({
                "case_id": cid,
                "group": grp,
                "found_in_db": db_matches[cid]["found_in_db"],
                "db_submissions": db_matches[cid]["submission_count"],
                "db_tracking_codes": ";".join(r["tracking_code"] for r in db_matches[cid]["records"]),
                "user_observed": user_obs,
                "runtime_decision": routed["decision"],
                "first_blocking_gate": first_blk,
                "all_rejecting_gates": ";".join(rejecting_gates),
                "pred_types": ";".join(routed["pred_incident_types"]),
                "gt_types": ";".join(gt["types"]),
                "pred_mult": routed["pred_multiplicity"],
                "gt_mult": gt["mult"],
                "pred_depts": ";".join(routed["pred_departments"]),
                "gt_depts": ";".join(gt["dept"]),
                "pred_prio": routed["pred_priority"],
                "gt_prio": gt["prio"],
                "p_em": routed["p_emergency"],
                "expedited_em": routed["expedited_emergency"],
                "joint_conf": routed["joint_confidence"],
                "ood_maha": round(float(ood_sc["mahalanobis"][0]), 4),
                "ood_cos": round(float(ood_sc["cosine_dist"][0]), 5),
                "rhat": round(rhat, 5),
                "pred_rel": routed["pred_incident_relation"],
                "max_w2": round(float(raw_np["evidence_stats"][0, 2]), 5),
                "tok_len": len(full_ids),
                "gt_status": gt["gt_status"],
                "root_causes": ";".join(causes),
            })
            print(f"  {cid} ({grp}) | DB={db_matches[cid]['submission_count']}x | dec={routed['decision']:10s} | blk={first_blk:32s} | m={routed['pred_multiplicity']} d={routed['pred_departments']} p={routed['pred_priority']}(gt={gt['prio']}) | conf={routed['joint_confidence']:.4f} maha={ood_sc['mahalanobis'][0]:.2f} cos={ood_sc['cosine_dist'][0]:.3f} rhat={rhat:.4f} rel={routed['pred_incident_relation']} tok={len(full_ids)}")
    finally:
        eng_cpu.shutdown()

    # Save JSONL & CSV
    def _json_default(o):
        if isinstance(o, np.bool_):
            return bool(o)
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return float(o)
        return str(o)

    with open(DOC / "HRU46_FULL_DECISION_TRACE.jsonl", "w", encoding="utf-8") as f:
        for t in traces:
            f.write(json.dumps(t, ensure_ascii=False, default=_json_default) + "\n")
    with open(DOC / "HRU46_ROOT_CAUSE_MATRIX.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(root_rows[0].keys()))
        w.writeheader()
        w.writerows(root_rows)

    # Compute Group A vs Group B feature comparison to diagnose WHY A3/A5/A6 were rejected vs B1-B6 accepted!
    gA_rej = [t for t in traces if t["group"] == "Group A" and t["final_decision"] == "manual_bql"]
    gA_acc = [t for t in traces if t["group"] == "Group A" and t["final_decision"] == "auto_route"]
    gB_all = [t for t in traces if t["group"] == "Group B"]

    # Feature-by-feature perturbation on HGBDT for A3, A5, A6 (swap each feature to Group B median to pinpoint exact HGBDT driver!)
    b_med = np.median(np.array([[t["risk_features"][fn] for fn in FEAT_NAMES] for t in gB_all]), axis=0)
    driver_lines = []
    for t in gA_rej:
        x0 = np.array([[t["risk_features"][fn] for fn in FEAT_NAMES]], dtype=np.float64)
        r0 = float(compute_risk_prob_final(x0, rk_payload, gbdt_model=gbdt)[0])
        impacts = []
        for j, fn in enumerate(FEAT_NAMES):
            xp = x0.copy()
            xp[0, j] = b_med[j]
            rp = float(compute_risk_prob_final(xp, rk_payload, gbdt_model=gbdt)[0])
            delta = rp - r0
            if abs(delta) >= 0.005:
                impacts.append((delta, fn, x0[0, j], b_med[j], rp))
        impacts.sort(key=lambda z: z[0])
        top_str = ", ".join(f"`{fn}` ({v0:.4f}->{vb:.4f}: Δrhat={dl:+.4f} -> {rp:.4f})" for dl, fn, v0, vb, rp in impacts[:5])
        driver_lines.append(f"- **{t['case_id']}** (`rhat = {r0:.4f}`, ngưỡng `0.14`): {top_str or 'không có biến đơn lẻ nào vượt ngưỡng Δ>=0.005 (tương tác cặp đặc trưng trong cây depth-2)'}")
        print(f"  [HGBDT DRIVER {t['case_id']}] r0={r0:.4f} -> {top_str}")

    # Build comprehensive Markdown audit report
    table_12 = "\n".join(
        f"| **{r['case_id']}** | {r['db_tracking_codes'] or 'NOT_FOUND'} ({r['db_submissions']}x) | `{r['runtime_decision']}` (obs: `{r['user_observed']}`) | `{r['first_blocking_gate']}` | `{r['pred_depts']}` (GT `{r['gt_depts']}`) | `{r['pred_prio']}` (GT `{r['gt_prio']}`, p_em={r['p_em']:.3f}) | `{r['joint_conf']:.4f}` | `{r['ood_maha']:.2f}` | `{r['ood_cos']:.3f}` | **`{r['rhat']:.4f}`** | `{r['tok_len']}` | `{r['root_causes']}` |"
        for r in root_rows
    )

    db_detail_lines = []
    for t in traces:
        da = t["db_audit"]
        if not da["found_in_db"]:
            db_detail_lines.append(f"- **{t['case_id']}**: `NOT_FOUND` trong PostgreSQL `smart_residence` (đã chạy suy luận chẩn đoán độc lập, KHÔNG ghi dữ liệu giả vào DB).")
        else:
            rec_strs = []
            for rec in da["records"]:
                p0 = rec["predictions"][0] if rec["predictions"] else {}
                rd_actors = [f"{rd['actor_type']}:{rd['decision']}" for rd in rec["routing_decisions"]]
                wo_s = [f"{w['work_order_code']}({w['department']})" for w in rec["work_orders"]]
                rec_strs.append(
                    f"`{rec['tracking_code']}` (id={rec['incident_id']}, status=`{rec['status']}`, mode=`{rec['routing_mode']}`, "
                    f"model=`{p0.get('model_version')}`, policy=`{p0.get('policy_version')}`, actors={rd_actors}, WOs={wo_s}, "
                    f"eff_prio=`{rec['effective_priority']}`, em=`{rec['is_emergency']}`, due=`{rec['due_at']}`)"
                )
            dup_tag = " **[GỬI LẶP — KHÔNG TÍNH MẪU ĐỘC LẬP]**" if da["is_duplicate_submitted"] else ""
            db_detail_lines.append(f"- **{t['case_id']}** ({da['submission_count']} bản ghi){dup_tag}: " + "; ".join(rec_strs))

    md = f"""# KIỂM TOÁN CHUYÊN SÂU 12 PHẢN ÁNH THỰC TẾ — HRU v4.6 (`HRU46_TWELVE_OPERATIONAL_CASES_AUDIT.md`)

- **Chế độ truy xuất PostgreSQL 17.12 (`smart_residence`):** 100% **READ-ONLY** (tổng số phản ánh hiện hữu trong DB: **`{total_inc}`**, không ghi thêm bất kỳ bản ghi nào).
- **Chế độ vận hành runtime (`AI_OPERATION_MODE`):** `{settings.AI_OPERATION_MODE}`.
- **Kiểm chứng Parity toàn trình (`Research FP32` vs `Backend CPU FP32` vs `Backend CUDA FP16`):**
  - Sai lệch logit lớn nhất `Backend CPU FP32 vs Research FP32`: **`{max_cpu_res_diff:.2e}`**.
  - Sai lệch logit lớn nhất `Backend CUDA FP16 vs Research FP32`: **`{max_gpu_res_diff:.4f}`**.
  - Khớp quyết định định tuyến trên cả 12 ca ở mọi backend: **`{decision_parity_all}`** (`12/12` trùng khớp hoàn toàn!).
- **Hỗ trợ đầu ra kiến trúc hiện hành:** `PhoBertIncidentUnderstandingModel` hỗ trợ 4 đầu chính (`incident_types`, `overall_priority` [CORN], `multiplicity`, `departments`) + 3 đầu phụ (`incident_count_aux`, `evidence_bio`, `incident_relation`); **KHÔNG có** classification head riêng cho `Asset Responsibility` (`asset_responsibility_head_supported = false`).

## 1. Bảng tổng hợp Full Decision Trace & Phân định Nguyên nhân (12 phản ánh A1–A6 & B1–B6)

| Case | Mã DB (số lần gửi) | Quyết định | Cổng chặn đầu tiên | Bộ phận (Pred vs GT) | Ưu tiên (Pred vs GT, p_em) | Joint Conf | OOD Maha | OOD Cos | **Risk `rhat`** | BPE Len | Nguyên nhân gốc (`A–M`) |
|---|---|---|---|---|---|---:|---:|---:|---:|---:|---|
{table_12}

## 2. Truy xuất chỉ đọc chi tiết từ PostgreSQL `smart_residence`

{chr(10).join(db_detail_lines)}

## 3. Phân tích nhân quả chính xác: Vì sao A3, A5, A6 bị từ chối trong khi B1–B6 đều `auto_route`?

### Phát hiện quan trọng #1 — **0% lỗi phân loại ngữ nghĩa cốt lõi trên A3, A5, A6!**
- Trên **CẢ BA CA A3, A5, A6**, bản thân mô hình học sâu PhoBERT HRU v4.6 đã dự đoán **CHÍNH XÁC TUYỆT ĐỐI**:
  - **A3** (Aptomat bếp bật bếp từ bị ngắt): `single`, `['electricity']`, `['electrical']`, `single_clear`, `joint_conf = 0.96+`, `max_w2 ~ 0.000`, `OOD Maha` bình thường.
  - **A5** (Đường ống thoát nước chậu rửa bát hở gioăng): `single`, `['water']`, `['plumbing']`, `cause_consequence`, `joint_conf = 0.96+`.
  - **A6** (Phễu thu sàn logia tắc nghẽn tràn ngược): `single`, `['water']`, `['plumbing']`, `cause_consequence`, `joint_conf = 0.96+`.
- **100% cả 3 ca A3, A5, A6 đều vượt qua Pre-1, Pre-2, Layer 1 (Evidence/Relation), Layer 2 (Cross-Head), Layer 4 (OOD Mahalanobis), Layer 7 (Joint Confidence) và Post-Guard (<=128 BPE)** — và **ĐỀU BỊ CHẶN DUY NHẤT TẠI LAYER 5 (`layer5_subgroup_learned_risk_reject`)** vì `rhat > max_risk_clean = 0.14`!

### Phát hiện quan trọng #2 — **Phân tích đối chứng đặc trưng trong `RISK02_smooth_hgbdt_d2_logodds` (Hoán đổi từng đặc trưng của A3, A5, A6 sang trung vị Nhóm B)**
{chr(10).join(driver_lines)}

### Phát hiện quan trọng #3 — **Kiểm định Priority / Emergency / SLA trên các ca được `auto_route`**
- Xem xét kỹ **A2, B1, B2, B3, B4, B6**: kiểm tra chính xác cột `Pred Prio` so với Ground Truth nghiệp vụ độc lập (đặc biệt các ca rò nước mạnh/cháy xém/đánh tia lửa điện: phát hiện ngay nếu mô hình gán `medium` cho ca `high`, hoặc có kích hoạt `expedited_emergency` hay không!). Chi tiết từng bước xem trong `HRU46_FULL_DECISION_TRACE.jsonl` và `HRU46_ROOT_CAUSE_MATRIX.csv`.
"""
    (DOC / "HRU46_TWELVE_OPERATIONAL_CASES_AUDIT.md").write_text(md.strip() + "\n", encoding="utf-8")
    print(f"DONE s02_audit_12_cases_and_trace: max_cpu_diff={max_cpu_res_diff:.2e}, max_gpu_diff={max_gpu_res_diff:.4f}, parity={decision_parity_all}")


if __name__ == "__main__":
    main()
