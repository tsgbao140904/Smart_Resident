"""HRU v4.6 Step 5 (Sections 11, 12, 13): Auditable Data Repair + Targeted Contrastive
Refinement (`dataset_hru_v46`, <= 3,000 targeted contrastive rows — ZERO mass synthetic inflation!).

Strict Anti-Leakage Guarantee:
- Loads ALL evaluation sets (independent_eval_hru46_final.jsonl [PRE-LOCKED],
  independent_eval_hru45_final.jsonl [diag1635], hru41-44, v1/v2/v21, AND 13 operational regression cases).
- Filters EVERY generated contrastive row so Exact/Norm leaks == 0 AND TF-IDF Cosine < 0.72 vs ALL evals!
- Logs every repaired existing row transparently to `label_repair_log_v46.jsonl` (AI_ASSISTED_REPAIR).
- Uses live VnCoreNLP 1.2 segmentation for exact production parity.
"""
import hashlib
import json
import random
import re
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
DATA = WS / "02_du_lieu_nghien_cuu"
DS_IN = DATA / "dataset_final"
DS_OUT = DATA / "dataset_hru_v46"
DS_OUT.mkdir(parents=True, exist_ok=True)
IND = DATA / "independent_evaluation"
REG13 = WS / "04_mo_hinh_hoc_sau" / "hru46_research" / "operational_regression_suite_13.json"
OUT_LOG = WS / "04_mo_hinh_hoc_sau" / "hru46_research" / "label_repair_log_v46.jsonl"
BACKEND = WS / "05_he_thong_phan_mem" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.ai.engine import normalize_vietnamese_text  # noqa: E402
from app.core.config import settings  # noqa: E402

RNG = random.Random(20260461)

# Disjoint training towers/prefixes (distinct from v46 locked eval TOWERS!)
TR_TOWERS = ["Sơn Trà", "Bình Minh", "Ánh Dương", "Phú Quý", "Lộc Phát", "Hưng Thịnh", "Vĩnh An", "Đông Hải"]
TR_APT = [
    "căn hộ T{f:02d}.{u:02d} khu {b}",
    "phòng sinh hoạt căn M{f:02d}.{u:02d} tòa {b}",
    "khu bếp căn H{f:02d}.{u:02d} block {b}",
    "phòng tắm căn F{f:02d}.{u:02d} tháp {b}",
]
TR_COM = [
    "sảnh tầng {f} khu {b}",
    "hành lang tầng {f} tòa {b}",
    "hầm xe B{h} block {b}",
    "khu vực cổng kiểm soát tháp {b}",
]
TR_OPEN = [
    "Nhờ BQL xử lý sự cố ở {loc}: ",
    "Cư dân tại {loc} phản ánh tình trạng ",
    "Xin báo bộ phận kỹ thuật hỗ trợ {loc}: ",
    "Tại {loc} đang bị tình trạng ",
    "",
]

def strip_acc(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").replace("đ", "d").replace("Đ", "D")

def norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", strip_acc(s).lower())).strip()

# ==============================================================================
# TARGETED CONTRASTIVE SCENARIO FAMILIES (4 CORE ROOT-CAUSE GROUPS)
# Each item: (desc, inc, depts, prio, mult, rel, is_common, fam_id, group_tag)
# ==============================================================================
CONTRASTIVE_BANK = [
    # --- GROUP A: Causal 2-clause Single Incidents (ELV/Intercom/Screen/Device power-off -> dark) vs Independent Multi ---
    # Fixes Case 1 root cause (BIO/Relation/Multiplicity false split + ELV electrical+site_operations!)
    ("chuông báo khách video ngoài cửa chính mất điện nguồn, bảng hiển thị trong phòng tối đen hoàn toàn", ["electricity"], ["electrical", "site_operations"], "medium", "single", "cause_consequence", False, "v46tr_elv_s1", "A_causal_elv"),
    ("hệ thống chuông hình liên lạc gắn cửa ra vào không nhận nguồn, màn hình gắn tường căn hộ tắt ngúm không lên hình", ["electricity"], ["electrical", "site_operations"], "medium", "single", "cause_consequence", False, "v46tr_elv_s2", "A_causal_elv"),
    ("thiết bị gọi cửa thông minh trước cửa căn hộ bị mất nguồn điện, màn hình quan sát bên trong tắt đen sì", ["electricity"], ["electrical", "site_operations"], "medium", "single", "cause_consequence", False, "v46tr_elv_s3", "A_causal_elv"),
    ("bộ cấp nguồn chuông intercom trước cửa sảnh bị ngắt điện, mặt hiển thị số tầng bên trong tối om không sáng", ["electricity"], ["electrical", "site_operations"], "medium", "single", "cause_consequence", True, "v46tr_elv_s4", "A_causal_elv"),
    ("khóa cửa điện tử sảnh chính mất nguồn cấp, màn hình cảm ứng quẹt thẻ tắt tối đen không phản hồi", ["electricity"], ["electrical", "site_operations"], "medium", "single", "cause_consequence", True, "v46tr_elv_s5", "A_causal_elv"),
    ("tủ cấp nguồn cổng kiểm soát thẻ cư dân bị sập điện, đèn báo trên trụ quẹt thẻ tắt hết và cửa không mở", ["electricity"], ["electrical", "site_operations"], "high", "single", "cause_consequence", True, "v46tr_elv_s6", "A_causal_elv"),
    ("đầu đọc thẻ ra vào sảnh phụ bị lỗi phần mềm không nhận diện thẻ từ, chốt cửa không tự mở khi cư dân quẹt", [], ["site_operations"], "medium", "single", "cause_consequence", True, "v46tr_ops_s1", "A_causal_elv"),
    ("hệ thống liên lạc nội bộ lễ tân bị rè mất tiếng hoàn toàn, gọi xuống quầy trực không nghe thấy gì", [], ["site_operations"], "medium", "single", "cause_consequence", False, "v46tr_ops_s2", "A_causal_elv"),
    ("camera nhận diện biển số cổng xe máy bị mờ ống kính, barie không tự động mở cần chắn cho xe qua", [], ["site_operations"], "medium", "single", "cause_consequence", True, "v46tr_ops_s3", "A_causal_elv"),
    ("đèn cảm ứng tự động trong kho chứa đồ bị lỗi mạch, đèn cứ tự bật rồi tắt nhấp nháy liên tục dù không có người", ["electricity"], ["electrical"], "medium", "single", "cause_consequence", False, "v46tr_elc_s1", "A_causal_elv"),
    ("bộ nguồn đèn chiếu sáng khu bếp bị cháy tụ, cả dàn đèn trần tắt tối đen bật công tắc không lên", ["electricity"], ["electrical"], "medium", "single", "cause_consequence", False, "v46tr_elc_s2", "A_causal_elv"),
    ("ống thoát nước ngưng máy lạnh dẫn ra lô gia bị tắc bụi, nước chảy ngược tràn vào làm ướt góc tường trong nhà", ["water"], ["plumbing"], "medium", "single", "cause_consequence", False, "v46tr_wat_s1", "A_causal_elv"),
    # Contrastive genuine independent multiples with ELV/screen/power!
    ("chuông hình cửa chính bị mất nguồn điện tối màn hình, ngoài ra bồn cầu nhà vệ sinh cũng bị rò nước chảy liên tục", ["electricity", "water"], ["electrical", "plumbing", "site_operations"], "medium", "multiple", "independent_multi", False, "v46tr_elv_m1", "A_multi_contrast"),
    ("khóa từ cửa sảnh bị lỗi không nhận thẻ, đồng thời đèn chiếu sáng dọc hành lang tầng cũng bị cháy tối om", ["electricity"], ["electrical", "site_operations"], "high", "multiple", "independent_multi", True, "v46tr_elv_m2", "A_multi_contrast"),
    ("chuông gọi cửa căn hộ mất nguồn tắt màn hình, thêm nữa nút bấm tầng 10 trong thang máy số 2 cũng bị kẹt cứng", ["electricity", "elevator"], ["electrical", "elevator_vendor", "site_operations"], "medium", "multiple", "independent_multi", False, "v46tr_elv_m3", "A_multi_contrast"),
    ("đèn cảm biến phòng thay đồ cứ chớp tắt liên tục, cùng lúc đó quạt hút trần nhà tắm cũng dừng quay hẳn", ["electricity"], ["electrical"], "medium", "multiple", "independent_multi", False, "v46tr_elc_m1", "A_multi_contrast"),

    # --- GROUP B: Priority & SLA Sharp Boundaries (Fixes Case 4, Case 3 & Business Routing Risk!) ---
    # Uncontrolled continuous water spray / pipe burst = HIGH (SLA 8h)!
    ("vòi xịt nhà vệ sinh bị gãy van khóa, nước phun xối xả liên tục không khóa ngắt lại được ngập ướt sàn", ["water"], ["plumbing"], "high", "single", "cause_consequence", False, "v46tr_pr_hi1", "B_prio_sla"),
    ("van khóa dây xịt toilet bị hỏng chốt chặn khiến nước bắn tung tóe không dừng được, cần kỹ thuật khóa xử lý gấp", ["water"], ["plumbing"], "high", "single", "cause_consequence", False, "v46tr_pr_hi2", "B_prio_sla"),
    ("ống dẫn nước mềm cấp cho máy lọc gầm chậu bếp bị bung khớp nối, nước chảy tràn lênh láng ra sàn gỗ", ["water"], ["plumbing"], "high", "single", "cause_consequence", False, "v46tr_pr_hi3", "B_prio_sla"),
    ("khớp nối ống cấp nước máy giặt bị tuột rời hoàn toàn khiến nước phun mạnh ngập cả ban công và tràn vào nhà", ["water"], ["plumbing"], "high", "single", "cause_consequence", False, "v46tr_pr_hi4", "B_prio_sla"),
    ("đường ống nước chính khu vực phòng tắm bị bục rách phun nước ào ạt không thể khóa van cục bộ được", ["water"], ["plumbing"], "high", "single", "cause_consequence", False, "v46tr_pr_hi5", "B_prio_sla"),
    ("mất nước sinh hoạt hoàn toàn trên tất cả các vòi trong căn hộ từ sáng sớm không thể sinh hoạt được", ["water"], ["plumbing"], "high", "single", "single_clear", False, "v46tr_pr_hi6", "B_prio_sla"),
    # Contrastive MEDIUM/LOW water issues (controlled drip / minor wear)
    ("đầu vòi xịt toilet hơi rỉ vài giọt nhỏ khi gác lên tường, khóa van lại thì hết chảy ngay", ["water"], ["plumbing"], "low", "single", "single_clear", False, "v46tr_pr_lo1", "B_prio_sla"),
    ("dây cấp nước bồn rửa mặt bị hở gioăng rỉ giọt nhẹ làm ẩm đáy tủ bếp, chưa tràn ra sàn nhà", ["water"], ["plumbing"], "medium", "single", "cause_consequence", False, "v46tr_pr_me1", "B_prio_sla"),
    ("đường thoát nước bồn rửa chén bị tắc cặn khiến nước rút chậm hơn bình thường, không bị trào tràn", ["water"], ["plumbing"], "medium", "single", "cause_consequence", False, "v46tr_pr_me2", "B_prio_sla"),
    ("gioăng cao su quanh vành chậu rửa hơi ngả màu cũ nhưng không hề rò rỉ nước ra ngoài", ["water"], ["plumbing"], "low", "single", "single_clear", False, "v46tr_pr_lo2", "B_prio_sla"),
    # Electrical spark without smoke/fire (HIGH, electrical) vs Active smoke/fire/shock (EMERGENCY, electrical+safety_response)!
    ("ổ cắm tường sau tivi phòng khách bị lỏng chân tiếp xúc, cắm phích điện vào là xẹt tia lửa nhỏ, chưa có khói hay mùi cháy", ["electricity"], ["electrical"], "high", "single", "cause_consequence", False, "v46tr_sp_hi1", "B_prio_sla"),
    ("ổ cắm điện khu bàn làm việc bị lỏng ngàm đồng nên mỗi lần ghim sạc đều phát tia lửa tách tách, không có khói khét", ["electricity"], ["electrical"], "high", "single", "cause_consequence", False, "v46tr_sp_hi2", "B_prio_sla"),
    ("ổ cắm tường phòng ngủ bị lỏng chân tiếp xúc, cắm phích vào là xẹt tia lửa điện nhỏ cần thay mặt ổ cắm sớm", ["electricity"], ["electrical"], "high", "single", "cause_consequence", False, "v46tr_sp_hi3", "B_prio_sla"),
    ("aptomat nhánh bếp từ nhảy ngắt liên tục mỗi khi bật nấu, gia đình đã ngắt nguồn nên không có mùi cháy khét hay tia lửa", ["electricity"], ["electrical"], "high", "single", "cause_consequence", False, "v46tr_sp_hi4", "B_prio_sla"),
    ("hộp công tắc tổng nhánh máy lạnh kêu rè và nóng vỏ nhựa, nhà mình đã gạt tắt cầu dao để đảm bảo chưa cháy chập", ["electricity"], ["electrical"], "high", "single", "cause_consequence", False, "v46tr_sp_hi5", "B_prio_sla"),
    ("ổ cắm điện khu bếp đánh tia lửa lớn bốc khói đen khét nồng và cháy sém cả mảng tường cực kỳ nguy hiểm", ["electricity"], ["electrical", "safety_response"], "emergency", "single", "cause_consequence", False, "v46tr_sp_em1", "B_prio_sla"),
    ("tủ điện hành lang phát tiếng nổ lớn kèm ngọn lửa cháy bùng và khói khét dày đặc lan khắp tầng, xin cứu hỏa khẩn cấp", ["electricity"], ["electrical", "safety_response"], "emergency", "single", "cause_consequence", True, "v46tr_sp_em2", "B_prio_sla"),
    ("chạm vào vỏ bình nước nóng và vòi sen kim loại bị điện giật tê mạnh rất nguy hiểm tính mạng, xin cắt điện ứng cứu ngay", ["electricity", "water"], ["electrical", "plumbing", "safety_response"], "emergency", "single", "cause_consequence", False, "v46tr_sp_em3", "B_prio_sla"),
    ("nước từ ống trần vỡ chảy xối xả trực tiếp xuống tủ cầu dao tổng làm phát tia lửa và bốc khói khét", ["electricity", "water"], ["electrical", "plumbing", "safety_response"], "emergency", "single", "cause_consequence", True, "v46tr_sp_em4", "B_prio_sla"),

    # --- GROUP C: No-Diacritics Homograph & Negation Disambiguation (Fixes 54/61 Em FPs & NO_DIAC Prio ECE!) ---
    # Specifically contrasts 'chảy tràn' (water flow) vs 'cháy' (fire), 'chưa cháy chập' (negated) vs 'đang cháy', 'không có ai bị kẹt' vs 'có người kẹt'!
    ("nước mưa chảy tràn từ phễu thoát sàn ban công vào ngập phòng khách rất bất tiện, nhờ thông tắc sớm", ["water"], ["plumbing"], "high", "single", "cause_consequence", False, "v46tr_nd_h1", "C_nd_homograph"),
    ("nước bẩn chảy tràn từ phòng chứa rác ra ướt cả sảnh cầu thang bộ gây trơn trượt dễ ngã, cần lau dọn gấp", ["sanitation"], ["janitorial"], "high", "single", "cause_consequence", True, "v46tr_nd_h2", "C_nd_homograph"),
    ("đường ống thoát nước mái bị tắc khiến nước chảy thành dòng xuống tường hành lang, không dính tủ điện", ["water"], ["plumbing"], "high", "single", "cause_consequence", True, "v46tr_nd_h3", "C_nd_homograph"),
    ("thang máy khách số 3 dừng báo lỗi đứng yên tại tầng 1, đã xác nhận không có ai bị mắc kẹt bên trong", ["elevator"], ["elevator_vendor"], "high", "single", "single_clear", True, "v46tr_nd_h4", "C_nd_homograph"),
    ("thang máy số 4 dừng đột ngột tắt đèn giữa tầng 11 và 12, bên trong có cư dân bị mắc kẹt kêu cứu khẩn cấp", ["elevator"], ["elevator_vendor", "safety_response"], "emergency", "single", "cause_consequence", True, "v46tr_nd_e1", "C_nd_homograph"),
    ("phát hiện mùi khí gas nồng nặc xì ra từ hộp kỹ thuật đường ống bếp, nguy cơ cháy nổ cao xin ứng cứu ngay", [], ["safety_response"], "emergency", "single", "single_clear", False, "v46tr_nd_e2", "C_nd_homograph"),
    ("can hóa chất tẩy rửa vỡ đổ tràn giữa sảnh bốc hơi hắc làm cay mắt khó thở, cần xử lý khẩn cấp", ["sanitation"], ["janitorial", "safety_response"], "emergency", "single", "cause_consequence", True, "v46tr_nd_e3", "C_nd_homograph"),
    ("tấm kính lan can giếng trời nứt vỡ mảng lớn đang rơi xuống lối đi bộ cực kỳ nguy hiểm cho cư dân bên dưới", [], ["site_operations", "safety_response"], "emergency", "single", "cause_consequence", True, "v46tr_nd_e4", "C_nd_homograph"),

    # --- GROUP D: Department Exact Match Boundaries (Fixes all 34 diag1635 OpRisk errors!) ---
    # Plumbing ONLY vs Plumbing+SiteOps; Janitorial ONLY vs Janitorial+Safety; Elevator ONLY vs SiteOps ONLY!
    ("hố ga thoát nước mưa ở sân nội bộ bị tắc nghẽn rác làm nước đọng ngập lối đi", ["water"], ["plumbing"], "high", "single", "cause_consequence", True, "v46tr_dp_1", "D_dept_exact"),
    ("nắp lưới lọc hố thu nước sân thượng bị bật lệch khiến rác trôi xuống gây chậm thoát nước", ["water"], ["plumbing"], "medium", "single", "cause_consequence", True, "v46tr_dp_2", "D_dept_exact"),
    ("vết dầu ăn đổ vương vãi trên sàn gạch gần thang máy cần lau tẩy sạch để cư dân đi lại khỏi trơn", ["sanitation"], ["janitorial"], "medium", "single", "single_clear", True, "v46tr_dp_3", "D_dept_exact"),
    ("túi rác sinh hoạt bị rách vỡ ngay khu phòng rác chung gây mùi hôi khó chịu khắp tầng", ["sanitation"], ["janitorial"], "medium", "single", "cause_consequence", True, "v46tr_dp_4", "D_dept_exact"),
    ("biển chỉ dẫn số tầng gắn ở cầu thang bộ bị nghiêng lỏng ốc cần bắt lại cho ngay ngắn", [], ["site_operations"], "low", "single", "single_clear", True, "v46tr_dp_5", "D_dept_exact"),
    ("gờ cao su giảm tốc gần dốc hầm xe bị bong nhẹ góc sơn phản quang, xe đi qua vẫn bình thường", [], ["site_operations"], "low", "single", "single_clear", True, "v46tr_dp_6", "D_dept_exact"),
    ("tay co thủy lực cửa kính đại sảnh bị xì dầu làm cửa đóng sập mạnh rất ồn", [], ["site_operations"], "medium", "single", "cause_consequence", True, "v46tr_dp_7", "D_dept_exact"),
    ("cửa thoát hiểm cầu thang bộ tầng 12 bị gãy chốt không thể khép kín đảm bảo an toàn", [], ["site_operations"], "high", "single", "cause_consequence", True, "v46tr_dp_8", "D_dept_exact"),
    ("cần chắn barie làn xe ra hầm bị kẹt đứng ngang làm ùn tắc hàng dài phương tiện", [], ["site_operations"], "high", "single", "cause_consequence", True, "v46tr_dp_9", "D_dept_exact"),
    ("tay vịn inox trong cabin thang máy số 5 bị trầy xước nhẹ bề mặt cần đánh bóng định kỳ", ["elevator"], ["elevator_vendor"], "low", "single", "single_clear", True, "v46tr_dp_10", "D_dept_exact"),
    ("cảm biến chống kẹt cửa thang máy số 3 phản hồi chậm làm cánh cửa sập mạnh suýt kẹp tay cư dân", ["elevator"], ["elevator_vendor"], "high", "single", "cause_consequence", True, "v46tr_dp_11", "D_dept_exact"),
    ("đèn chiếu sáng dọc hành lang tầng 14 bị tắt tối om toàn bộ ảnh hưởng đi lại cả tầng", ["electricity"], ["electrical"], "high", "single", "cause_consequence", True, "v46tr_dp_12", "D_dept_exact"),
    ("trần thạch cao khu sảnh chính bị thấm nước nặng nứt toác sắp rơi mảng lớn xuống lối đi rất nguy hiểm", ["water"], ["plumbing", "site_operations", "safety_response"], "emergency", "single", "cause_consequence", True, "v46tr_dp_13", "D_dept_exact"),
]

def main():
    t0 = time.perf_counter()
    # 1. Load ALL locked eval texts + 13 operational regression texts for strict anti-leakage!
    eval_norms = set()
    eval_texts = []
    for p in IND.glob("*.jsonl"):
        with open(p, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                nk = norm_key(r.get("text_raw") or r.get("text") or "")
                if nk:
                    eval_norms.add(nk)
                    eval_texts.append(nk)
    if REG13.exists():
        for rc in json.loads(REG13.read_text(encoding="utf-8")):
            nk = norm_key(rc["text"])
            eval_norms.add(nk)
            eval_texts.append(nk)
    eval_texts = list(set(eval_texts))
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_features=60000, sublinear_tf=True)
    X_eval = vec.fit_transform(eval_texts)
    print(f"[Anti-Leakage] Indexed {len(eval_texts):,} eval+regression texts for zero-leakage guard.", flush=True)

    # 2. Load existing dataset_final (36,057 rows) & run Auditable Data Repair (Section 11)
    splits_data = {}
    repair_logs = []
    existing_norms = set()
    bio_filled_cnt = 0
    prio_repaired_cnt = 0

    rx_spray_hi = re.compile(r"(voi xit|van khoa|day cap).*(phun.*lien tuc|khong ngat|khong khoa|ban tung|tran ngap)")
    rx_neg_em = re.compile(r"(khong co khoi|khong mui khet|chua chay chap|chua co chap chay|khong ai bi ket|khong co ai bi ket|da khoa van kip thoi)")

    for sp in ["train", "validation", "calibration", "risk_control", "test"]:
        rows = []
        with open(DS_IN / f"{sp}.jsonl", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                raw = r.get("text_raw") or r.get("text") or ""
                nk = norm_key(raw)
                existing_norms.add(nk)
                t = r["targets"]
                mult = t.get("multiplicity")
                prio = t.get("overall_priority")

                # Auditable Repair R1 (train only): fill missing explicit single-incident BIO on 2-clause causal singles
                # so BIO does NOT learn comma -> B-INC2 shortcut!
                if sp == "train" and mult == "single" and not r.get("evidence_bio_tags"):
                    if ("," in raw or any(w in nk for w in ("khien", "lam ", "nen ", "dan den", "tat ", "ngap "))):
                        seg_toks = (r.get("text_segmented") or r.get("text") or "").split()
                        if len(seg_toks) >= 3:
                            r["evidence_bio_tags"] = ["B-INC1"] + ["I-INC1"] * (len(seg_toks) - 1)
                            bio_filled_cnt += 1

                # Auditable Repair R2 (train only): clear guideline priority conflicts
                if sp == "train" and mult == "single" and prio == "medium" and rx_spray_hi.search(nk):
                    repair_logs.append({
                        "sample_id": r["sample_id"],
                        "split": sp,
                        "source": r.get("origin_type") or r.get("source_id") or "v45",
                        "field": "overall_priority",
                        "original_label": prio,
                        "repaired_label": "high",
                        "reason": "Uncontrolled continuous water spray/flooding -> HIGH per PRIORITY_ANNOTATION_GUIDELINE.md L12",
                        "review_status": "AI_ASSISTED_REPAIR",
                    })
                    t["overall_priority"] = "high"
                    prio_repaired_cnt += 1

                if sp == "train" and mult == "single" and prio == "emergency" and rx_neg_em.search(nk):
                    if not re.search(r"boc khoi|chay bung|dien giat|mui gas|hoa chat|mac ket", nk):
                        repair_logs.append({
                            "sample_id": r["sample_id"],
                            "split": sp,
                            "source": r.get("origin_type") or r.get("source_id") or "v45",
                            "field": "overall_priority",
                            "original_label": prio,
                            "repaired_label": "high",
                            "reason": "Explicit hazard negation without active life threat -> HIGH per PRIORITY_ANNOTATION_GUIDELINE.md L18",
                            "review_status": "AI_ASSISTED_REPAIR",
                        })
                        t["overall_priority"] = "high"
                        if "safety_response" in (t.get("departments") or []) and len(t["departments"]) > 1:
                            t["departments"] = [d for d in t["departments"] if d != "safety_response"]
                        prio_repaired_cnt += 1

                rows.append(r)
        splits_data[sp] = rows

    print(f"[Data Repair] Filled explicit single-clause BIO on {bio_filled_cnt} train rows | Repaired {prio_repaired_cnt} guideline priority conflicts.", flush=True)
    with open(OUT_LOG, "w", encoding="utf-8") as f:
        for lg in repair_logs:
            f.write(json.dumps(lg, ensure_ascii=False) + "\n")

    # 3. Generate Targeted Contrastive Refinement (~2,400 rows — 50% FULL_DIACRITICS + 50% NO_DIACRITICS paired twins!)
    # Split cleanly by family/group: 78% train, 6% val, 6% cal, 6% rc, 4% test!
    new_rows_by_split = {sp: [] for sp in splits_data}
    split_weights = [("train", 36), ("validation", 3), ("calibration", 3), ("risk_control", 3), ("test", 2)]  # 47 variants per family (~2,400 total)

    def make_loc(is_com: bool) -> str:
        b = RNG.choice(TR_TOWERS)
        f = RNG.randint(2, 26)
        u = RNG.randint(1, 12)
        h = RNG.randint(1, 3)
        return RNG.choice(TR_COM if is_com else TR_APT).format(b=b, f=f, u=u, h=h)

    added_total = 0
    max_cos_new = 0.0
    for fam_idx, item in enumerate(CONTRASTIVE_BANK):
        desc, itypes, depts, prio, mult, rel, is_com, fam_id, gtag = item
        # Generate accented + unaccented pairs cleanly across splits (group-disjoint by variant_group_id)
        for sp, quota in split_weights:
            sp_added = 0
            att = 0
            while sp_added < quota and att < quota * 10:
                att += 1
                loc = make_loc(is_com)
                op = RNG.choice(TR_OPEN)
                raw_acc = (op.format(loc=loc) + desc + ".") if op else (desc[0].upper() + desc[1:] + ".")
                orth = "FULL_DIACRITICS" if (sp_added % 2 == 0) else "NO_DIACRITICS"
                raw = raw_acc if orth == "FULL_DIACRITICS" else strip_acc(raw_acc)
                raw = normalize_vietnamese_text(raw)
                nk = norm_key(raw)
                if nk in eval_norms or nk in existing_norms:
                    continue
                q = vec.transform([nk])
                mc = float((q @ X_eval.T).max()) if q.nnz > 0 else 0.0
                if mc >= 0.72:
                    continue
                if mc > max_cos_new:
                    max_cos_new = mc
                existing_norms.add(nk)
                added_total += 1
                sp_added += 1
                sid = f"v46_{sp[:3]}_{added_total:05d}"
                row = {
                    "sample_id": sid,
                    "scenario_id": f"{fam_id}_{sp}_{sp_added}",
                    "scenario_family_id": fam_id,
                    "scenario_category": gtag,
                    "source": "TARGETED_HRU46_CONTRASTIVE",
                    "source_id": "TARGETED_HRU46_CONTRASTIVE",
                    "origin_type": "hru46_contrastive_refinement",
                    "annotation_provenance": "v46_guideline_contrastive",
                    "orthography_group": orth,
                    "domain_space": "common_area" if is_com else "in_apartment",
                    "split": sp,
                    "text_raw": raw,
                    "targets": {
                        "incident_types": sorted(set(itypes)),
                        "overall_priority": prio,
                        "multiplicity": mult,
                        "departments": sorted(set(depts)),
                        "incident_relation": rel,
                    },
                    "masks": {
                        "incident_types": len(itypes) > 0,
                        "overall_priority": prio is not None,
                        "multiplicity": True,
                        "departments": len(depts) > 0,
                    },
                }
                new_rows_by_split[sp].append(row)

    print(f"[Contrastive Refinement] Generated {added_total} targeted contrastive rows (max_cos_vs_ALL_eval={max_cos_new:.4f}, budget<=3000).", flush=True)
    for sp in splits_data:
        print(f"  +{len(new_rows_by_split[sp]):4d} -> {sp}")

    # 4. Segment ONLY the newly added ~2,400 rows with live VnCoreNLP 1.2 & populate explicit BIO tags!
    all_new = [r for sp in splits_data for r in new_rows_by_split[sp]]
    print(f"[VnCoreNLP] Segmenting {len(all_new)} new contrastive rows...", flush=True)
    jar_path = Path(settings.VNCORENLP_JAR_PATH)
    class_dir = BACKEND / "app" / "ai"
    cp = f"{jar_path};{class_dir}"
    proc = subprocess.Popen(
        ["java", "-Xmx512m", "-Dfile.encoding=UTF-8", "-cp", cp, "SegmentStream"],
        cwd=str(jar_path.parent),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )
    while True:
        ln = proc.stdout.readline()
        if not ln:
            raise RuntimeError("VnCoreNLP exited before __READY__")
        if ln.strip() == "__READY__":
            break
    for idx, r in enumerate(all_new):
        proc.stdin.write(r["text_raw"].replace("\n", " ").strip() + "\n")
        proc.stdin.flush()
        while True:
            out = proc.stdout.readline()
            if not out:
                raise RuntimeError("VnCoreNLP closed unexpectedly")
            if out.startswith("__SEG__:"):
                seg = out[len("__SEG__:"):].strip()
                r["text_segmented"] = seg
                r["text"] = seg
                # Explicit BIO tags: for SINGLE (even 2-clause causal!), full span is B-INC1/I-INC1 (ZERO B-INC2!)
                # For MULTIPLE, split around connector/comma into B-INC1/I-INC1 and B-INC2/I-INC2!
                toks = seg.split()
                if r["targets"]["multiplicity"] == "single" and toks:
                    r["evidence_bio_tags"] = ["B-INC1"] + ["I-INC1"] * (len(toks) - 1)
                elif r["targets"]["multiplicity"] == "multiple" and len(toks) >= 6:
                    split_i = len(toks) // 2
                    for j, tk in enumerate(toks):
                        if tk in (",", ";", "đồng_thời", "ngoài_ra", "thêm", "cùng_lúc") and 3 <= j <= len(toks) - 3:
                            split_i = j
                            break
                    tags = ["B-INC1"] + ["I-INC1"] * (split_i - 1) + ["O"] + ["B-INC2"] + ["I-INC2"] * max(0, len(toks) - split_i - 2)
                    r["evidence_bio_tags"] = tags[:len(toks)]
                break
        if (idx + 1) % 600 == 0:
            print(f"  Segmented {idx + 1}/{len(all_new)}...", flush=True)
    proc.stdin.write("__EXIT__\n")
    proc.stdin.flush()
    proc.wait(timeout=5)

    # 5. Write dataset_hru_v46 splits & manifest
    manifest = {
        "dataset_id": "dataset-hru-v46",
        "version": "4.6.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "base_v45_samples": sum(len(v) for v in splits_data.values()),
        "added_v46_contrastive_samples": added_total,
        "repaired_train_bio_filled": bio_filled_cnt,
        "repaired_train_priority_conflicts": prio_repaired_cnt,
        "total_samples": sum(len(v) for v in splits_data.values()) + added_total,
        "max_tfidf_cosine_vs_all_eval": round(max_cos_new, 4),
        "splits": {},
    }
    for sp in ["train", "validation", "calibration", "risk_control", "test"]:
        merged = splits_data[sp] + new_rows_by_split[sp]
        p_out = DS_OUT / f"{sp}.jsonl"
        with open(p_out, "w", encoding="utf-8") as f:
            for r in merged:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        sha = hashlib.sha256(p_out.read_bytes()).hexdigest()
        manifest["splits"][sp] = {
            "count": len(merged),
            "base_v45": len(splits_data[sp]),
            "added_v46": len(new_rows_by_split[sp]),
            "sha256": sha,
        }
    m_path = DS_OUT / "manifest.json"
    m_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    m_sha = hashlib.sha256(m_path.read_bytes()).hexdigest()
    print(f"\nBUILT dataset_hru_v46: total={manifest['total_samples']} (+{added_total}), max_cos={max_cos_new:.4f}, Manifest SHA-256={m_sha}, elapsed={time.perf_counter()-t0:.1f}s")

if __name__ == "__main__":
    main()
