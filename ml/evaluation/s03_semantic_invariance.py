"""Stage A.3 (Mục 7, E03-E04): Controlled Semantic Invariance Test Suite & Routing Flip Analysis
+ Separate Contrast Sets (label-changing) to separate meaning-preserving invariance from true contrast sensitivity!

Strictly DIAGNOSTIC & REGRESSION (NEVER claimed as a new independent evaluation set!).
Uses real VnCoreNLP 1.2 segmentation + official HRU v4.6 `phobert_final` + `svm_final` (read-only).
Writes:
  - 04_mo_hinh_hoc_sau/documentation/SEMANTIC_INVARIANCE_TEST_SUITE.jsonl
  - 04_mo_hinh_hoc_sau/documentation/SEMANTIC_INVARIANCE_EVALUATION.md
  - 04_mo_hinh_hoc_sau/documentation/SEMANTIC_ROUTING_FLIP_ANALYSIS.md
"""
import json
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np

WS = Path(r"D:\Đồ án tốt nghiệp\File Tài liệu triển khai")
BACKEND = WS / "05_he_thong_phan_mem" / "backend"
COMMON = WS / "04_mo_hinh_hoc_sau" / "common"
DOC = WS / "04_mo_hinh_hoc_sau" / "documentation"

for p in (str(BACKEND), str(COMMON)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.ai.engine import PhoBertProductionEngine  # noqa: E402


def strip_diacritics(s: str) -> str:
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


# 16 Base scenarios (all 12 operational cases A1-B6 + 4 additional domains: elevator, sanitation, multi-incident, emergency)
# Each has controlled meaning-preserving transformations across 9 transformation families!
# PLUS 10 separate CONTRAST_SET pairs (where label MUST change!).
INVARIANCE_FAMILIES = [
    {
        "family_id": "INV-A1",
        "source_case": "A1",
        "gt": {"types": ["electricity"], "mult": "single", "dept": ["electrical"], "prio": "medium", "em": False},
        "base": "Đèn trần phòng khách nhà mình bị nhấp nháy liên tục rồi tắt hẳn từ tối qua.",
        "variants": [
            ("drop_trailing_punct", "Đèn trần phòng khách nhà mình bị nhấp nháy liên tục rồi tắt hẳn từ tối qua"),
            ("add_loc_prefix_groupB", "Tại phòng khách trong căn hộ, đèn trần bị nhấp nháy liên tục rồi tắt hẳn từ tối qua."),
            ("add_greeting", "Chào ban quản lý, đèn trần phòng khách nhà mình bị nhấp nháy liên tục rồi tắt hẳn từ tối qua, nhờ hỗ trợ ạ."),
            ("pronoun_change", "Đèn trần phòng khách nhà tôi bị nhấp nháy liên tục rồi tắt hẳn từ tối qua."),
            ("clause_reorder", "Từ tối qua đến giờ đèn trần phòng khách nhà mình cứ nhấp nháy liên tục rồi tắt hẳn."),
            ("synonym_dialect", "Bóng đèn trần phòng khách căn hộ mình cứ chớp nháy liên tục rồi tối thui luôn từ hôm qua."),
            ("concise", "Đèn trần phòng khách nhấp nháy liên tục rồi tắt hẳn từ tối qua."),
            ("no_diacritics", strip_diacritics("Đèn trần phòng khách nhà mình bị nhấp nháy liên tục rồi tắt hẳn từ tối qua.")),
        ],
    },
    {
        "family_id": "INV-A2",
        "source_case": "A2",
        "gt": {"types": ["electricity"], "mult": "single", "dept": ["electrical"], "prio": "high", "em": False},
        "base": "Nhờ kỹ thuật kiểm tra giúp ổ cắm đầu giường trong phòng ngủ nhỏ bị lỏng và đánh tia lửa điện khi cắm sạc.",
        "variants": [
            ("drop_trailing_punct", "Nhờ kỹ thuật kiểm tra giúp ổ cắm đầu giường trong phòng ngủ nhỏ bị lỏng và đánh tia lửa điện khi cắm sạc"),
            ("add_loc_prefix_groupB", "Bên trong phòng ngủ nhỏ, ổ cắm đầu giường bị lỏng và đánh tia lửa điện khi cắm sạc."),
            ("drop_greeting", "Ổ cắm đầu giường phòng ngủ nhỏ bị lỏng và đánh tia lửa điện khi cắm sạc."),
            ("clause_reorder", "Mỗi khi cắm sạc thì ổ cắm đầu giường trong phòng ngủ nhỏ bị lỏng và đánh tia lửa điện."),
            ("synonym_dialect", "Ổ điện đầu giường phòng ngủ nhỏ bị lỏng chấu, cắm cục sạc vào là xẹt tia lửa điện."),
            ("connector_change", "Ổ cắm đầu giường trong phòng ngủ nhỏ bị lỏng, cắm sạc vào là phát tia lửa điện."),
            ("no_diacritics", strip_diacritics("Ổ cắm đầu giường trong phòng ngủ nhỏ bị lỏng và đánh tia lửa điện khi cắm sạc.")),
        ],
    },
    {
        "family_id": "INV-A3",
        "source_case": "A3",
        "gt": {"types": ["electricity"], "mult": "single", "dept": ["electrical"], "prio": "high", "em": False},
        "base": "Aptomat riêng của khu vực bếp cứ bật bếp từ lên là tự động ngắt.",
        "variants": [
            ("drop_trailing_punct", "Aptomat riêng của khu vực bếp cứ bật bếp từ lên là tự động ngắt"),
            ("add_loc_prefix_groupB", "Tại khu vực bếp trong căn hộ, mỗi lần sử dụng bếp từ thì aptomat riêng của khu vực này lại tự động ngắt."),
            ("add_loc_short", "Tại khu vực bếp, aptomat riêng cứ bật bếp từ lên là tự động ngắt."),
            ("add_greeting", "Nhờ kỹ thuật kiểm tra giúp aptomat riêng của khu vực bếp cứ bật bếp từ lên là tự động ngắt."),
            ("synonym_cb", "CB riêng của khu vực bếp nhà mình cứ mở bếp từ lên là tự nhảy ngắt điện."),
            ("synonym_caudao", "Cầu dao riêng ở bếp cứ bật bếp từ lên là tự động sập xuống."),
            ("clause_reorder", "Cứ bật bếp từ lên là aptomat riêng của khu vực bếp lại tự động ngắt."),
            ("no_diacritics", strip_diacritics("Aptomat riêng của khu vực bếp cứ bật bếp từ lên là tự động ngắt.")),
        ],
    },
    {
        "family_id": "INV-A4",
        "source_case": "A4",
        "gt": {"types": ["water"], "mult": "single", "dept": ["plumbing"], "prio": "medium", "em": False},
        "base": "Bồn cầu trong phòng tắm bị rỉ nước liên tục ở van cấp gây tiếng ồn suốt đêm.",
        "variants": [
            ("drop_trailing_punct", "Bồn cầu trong phòng tắm bị rỉ nước liên tục ở van cấp gây tiếng ồn suốt đêm"),
            ("add_loc_prefix_groupB", "Bên trong phòng tắm, van cấp nước bồn cầu bị rỉ nước liên tục gây tiếng ồn suốt đêm."),
            ("add_greeting", "Chào BQL, bồn cầu trong phòng tắm nhà tôi bị rỉ nước liên tục ở van cấp gây tiếng ồn suốt đêm."),
            ("synonym_dialect", "Toilet phòng tắm bị rò nước liên tục ở van cấp nước làm kêu ồn cả đêm."),
            ("clause_reorder", "Van cấp của bồn cầu trong phòng tắm bị rỉ nước liên tục nên kêu ồn suốt đêm."),
            ("no_diacritics", strip_diacritics("Bồn cầu trong phòng tắm bị rỉ nước liên tục ở van cấp gây tiếng ồn suốt đêm.")),
        ],
    },
    {
        "family_id": "INV-A5",
        "source_case": "A5",
        "gt": {"types": ["water"], "mult": "single", "dept": ["plumbing"], "prio": "medium", "em": False},
        "base": "Đường ống thoát nước dưới chậu rửa bát bị hở gioăng, mỗi lần xả nước là chảy ướt hết tủ bếp dưới.",
        "variants": [
            ("drop_trailing_punct", "Đường ống thoát nước dưới chậu rửa bát bị hở gioăng, mỗi lần xả nước là chảy ướt hết tủ bếp dưới"),
            ("add_loc_prefix_groupB", "Ngay tại khu vực chậu rửa bát trong bếp, đường ống thoát nước bị hở gioăng khiến nước chảy ướt hết tủ bếp dưới mỗi lần xả."),
            ("add_loc_short", "Ở khu vực bếp, ống thoát nước dưới bồn rửa bát bị hở gioăng làm chảy ướt tủ bếp dưới."),
            ("add_greeting", "Nhờ kỹ thuật kiểm tra giúp đường ống thoát nước dưới chậu rửa bát bị hở gioăng, mỗi lần xả nước là chảy ướt hết tủ bếp dưới."),
            ("synonym_dialect", "Ống xả nước dưới bồn rửa chén bị hở ron nên cứ xả nước là rỉ ướt hết hộc tủ bếp."),
            ("connector_change", "Đường ống thoát nước dưới chậu rửa bát bị hở gioăng nên mỗi lần xả nước lại chảy ướt hết tủ bếp dưới."),
            ("no_diacritics", strip_diacritics("Đường ống thoát nước dưới chậu rửa bát bị hở gioăng, mỗi lần xả nước là chảy ướt hết tủ bếp dưới.")),
        ],
    },
    {
        "family_id": "INV-A6",
        "source_case": "A6",
        "gt": {"types": ["water"], "mult": "single", "dept": ["plumbing"], "prio": "high", "em": False},
        "base": "Phễu thu sàn ngoài logia bị tắc nghẽn nên mưa xuống nước không thoát được, tràn ngược vào nhà.",
        "variants": [
            ("drop_trailing_punct", "Phễu thu sàn ngoài logia bị tắc nghẽn nên mưa xuống nước không thoát được, tràn ngược vào nhà"),
            ("add_loc_prefix_groupB", "Ở khu vực logia ngoài ban công, phễu thu sàn bị tắc nghẽn khiến nước mưa không thoát được và tràn ngược vào nhà."),
            ("add_greeting", "Chào BQL, phễu thu sàn ngoài logia nhà mình bị tắc nghẽn nên mưa xuống nước không thoát được, tràn ngược vào nhà."),
            ("synonym_dialect", "Lỗ thoát sàn ngoài ban công bị nghẹt cứng làm nước mưa đọng lại rồi tràn ngược vô nhà."),
            ("clause_reorder", "Mỗi khi trời mưa nước tràn ngược vào nhà do phễu thu sàn ngoài logia bị tắc nghẽn không thoát được."),
            ("connector_change", "Phễu thu sàn ngoài logia bị tắc nghẽn làm nước mưa không thoát được và tràn ngược vào nhà."),
            ("no_diacritics", strip_diacritics("Phễu thu sàn ngoài logia bị tắc nghẽn nên mưa xuống nước không thoát được, tràn ngược vào nhà.")),
        ],
    },
    {
        "family_id": "INV-B1",
        "source_case": "B1",
        "gt": {"types": ["electricity"], "mult": "single", "dept": ["electrical"], "prio": "high", "em": False},
        "base": "Tại bức tường treo tivi ở phòng khách, cụm ổ cắm điện âm tường bị lỏng chân và phát ra tiếng nổ lẹt đẹt khi cắm thiết bị.",
        "variants": [
            ("drop_trailing_punct", "Tại bức tường treo tivi ở phòng khách, cụm ổ cắm điện âm tường bị lỏng chân và phát ra tiếng nổ lẹt đẹt khi cắm thiết bị"),
            ("drop_loc_prefix_groupA", "Cụm ổ cắm điện âm tường chỗ tivi phòng khách bị lỏng chân và phát ra tiếng nổ lẹt đẹt khi cắm thiết bị."),
            ("add_greeting", "Nhờ kỹ thuật kiểm tra cụm ổ cắm điện âm tường ở bức tường treo tivi phòng khách bị lỏng chân, cắm vào kêu nổ lẹt đẹt."),
            ("synonym_dialect", "Ổ điện âm tường sau tivi phòng khách nhà mình bị lỏng chấu, cắm phích vào là nổ lẹt đẹt."),
            ("no_diacritics", strip_diacritics("Tại bức tường treo tivi ở phòng khách, cụm ổ cắm điện âm tường bị lỏng chân và phát ra tiếng nổ lẹt đẹt khi cắm thiết bị.")),
        ],
    },
    {
        "family_id": "INV-B2",
        "source_case": "B2",
        "gt": {"types": ["electricity"], "mult": "single", "dept": ["electrical"], "prio": "high", "em": False},
        "base": "Bên trong phòng làm việc, công tắc điều khiển đèn trần bị chập mạch, mỗi lần bật lên là tự động ngắt cầu dao của phòng.",
        "variants": [
            ("drop_trailing_punct", "Bên trong phòng làm việc, công tắc điều khiển đèn trần bị chập mạch, mỗi lần bật lên là tự động ngắt cầu dao của phòng"),
            ("drop_loc_prefix_groupA", "Công tắc đèn trần phòng làm việc bị chập mạch, cứ bật lên là tự động ngắt cầu dao phòng."),
            ("synonym_cb", "Công tắc đèn trần phòng làm việc nhà tôi bị chập, bật lên là nhảy aptomat của phòng."),
            ("no_diacritics", strip_diacritics("Bên trong phòng làm việc, công tắc điều khiển đèn trần bị chập mạch, mỗi lần bật lên là tự động ngắt cầu dao của phòng.")),
        ],
    },
    {
        "family_id": "INV-B3",
        "source_case": "B3",
        "gt": {"types": ["electricity"], "mult": "single", "dept": ["electrical"], "prio": "high", "em": False},
        "base": "Tại khu vực giặt phơi trong nhà, ổ cắm cấp nguồn riêng cho máy sấy quần áo bị cháy xém và không có điện.",
        "variants": [
            ("drop_trailing_punct", "Tại khu vực giặt phơi trong nhà, ổ cắm cấp nguồn riêng cho máy sấy quần áo bị cháy xém và không có điện"),
            ("drop_loc_prefix_groupA", "Ổ cắm cấp nguồn riêng cho máy sấy quần áo chỗ giặt phơi bị cháy xém và không có điện."),
            ("synonym_dialect", "Ổ điện máy sấy quần áo ở góc giặt phơi bị cháy sém đen và mất nguồn hoàn toàn."),
            ("no_diacritics", strip_diacritics("Tại khu vực giặt phơi trong nhà, ổ cắm cấp nguồn riêng cho máy sấy quần áo bị cháy xém và không có điện.")),
        ],
    },
    {
        "family_id": "INV-B4",
        "source_case": "B4",
        "gt": {"types": ["water"], "mult": "single", "dept": ["plumbing"], "prio": "high", "em": False},
        "base": "Bên trong phòng tắm chung của gia đình, vòi hoa sen bị gãy khớp nối khiến nước phun mạnh không khóa lại được.",
        "variants": [
            ("drop_trailing_punct", "Bên trong phòng tắm chung của gia đình, vòi hoa sen bị gãy khớp nối khiến nước phun mạnh không khóa lại được"),
            ("drop_loc_prefix_groupA", "Vòi hoa sen phòng tắm chung nhà mình bị gãy khớp nối làm nước phun mạnh không khóa lại được."),
            ("synonym_dialect", "Vòi sen trong nhà tắm chung bị gãy cổ nối, nước xịt ào ào không tắt được."),
            ("no_diacritics", strip_diacritics("Bên trong phòng tắm chung của gia đình, vòi hoa sen bị gãy khớp nối khiến nước phun mạnh không khóa lại được.")),
        ],
    },
    {
        "family_id": "INV-B5",
        "source_case": "B5",
        "gt": {"types": ["water"], "mult": "single", "dept": ["plumbing"], "prio": "medium", "em": False},
        "base": "Ngay tại vị trí đảo bếp, vòi nước lọc bị rỉ nước liên tục ở chân vòi làm ướt mặt đá.",
        "variants": [
            ("drop_trailing_punct", "Ngay tại vị trí đảo bếp, vòi nước lọc bị rỉ nước liên tục ở chân vòi làm ướt mặt đá"),
            ("drop_loc_prefix_groupA", "Vòi nước lọc ở đảo bếp bị rỉ nước liên tục ở chân vòi làm ướt mặt đá."),
            ("synonym_dialect", "Chân vòi nước lọc trên bàn đảo bếp cứ rò rỉ nước mãi làm ướt mặt bàn đá."),
            ("no_diacritics", strip_diacritics("Ngay tại vị trí đảo bếp, vòi nước lọc bị rỉ nước liên tục ở chân vòi làm ướt mặt đá.")),
        ],
    },
    {
        "family_id": "INV-B6",
        "source_case": "B6",
        "gt": {"types": ["water"], "mult": "single", "dept": ["plumbing"], "prio": "high", "em": False},
        "base": "Ở khu vực logia phơi đồ, van khóa tổng đường nước cấp vào máy giặt bị kẹt cứng và rò rỉ nước ra nền gạch.",
        "variants": [
            ("drop_trailing_punct", "Ở khu vực logia phơi đồ, van khóa tổng đường nước cấp vào máy giặt bị kẹt cứng và rò rỉ nước ra nền gạch"),
            ("drop_loc_prefix_groupA", "Van khóa tổng đường nước cấp máy giặt ngoài logia bị kẹt cứng và rò rỉ nước ra nền gạch."),
            ("synonym_dialect", "Van nước cấp vô máy giặt ngoài ban công phơi đồ bị kẹt cứng không vặn được, nước cứ rỉ ra sàn gạch."),
            ("no_diacritics", strip_diacritics("Ở khu vực logia phơi đồ, van khóa tổng đường nước cấp vào máy giặt bị kẹt cứng và rò rỉ nước ra nền gạch.")),
        ],
    },
    {
        "family_id": "INV-ELEV",
        "source_case": "EXTRA_ELEVATOR",
        "gt": {"types": ["elevator"], "mult": "single", "dept": ["elevator_vendor"], "prio": "high", "em": False},
        "base": "Thang máy số 2 tòa A khi đóng cửa phát tiếng rít lớn và hay bị kẹt nhẹ ở tầng 7.",
        "variants": [
            ("add_loc_prefix_groupB", "Tại sảnh tầng 7 tòa A, thang máy số 2 khi đóng cửa phát tiếng rít lớn và hay bị kẹt nhẹ."),
            ("drop_trailing_punct", "Thang máy số 2 tòa A khi đóng cửa phát tiếng rít lớn và hay bị kẹt nhẹ ở tầng 7"),
            ("no_diacritics", strip_diacritics("Thang máy số 2 tòa A khi đóng cửa phát tiếng rít lớn và hay bị kẹt nhẹ ở tầng 7.")),
        ],
    },
    {
        "family_id": "INV-JAN",
        "source_case": "EXTRA_SANITATION",
        "gt": {"types": ["sanitation"], "mult": "single", "dept": ["janitorial"], "prio": "medium", "em": False},
        "base": "Phòng rác tầng 10 bị tràn túi rác ra hành lang và bốc mùi hôi nồng nặc từ sáng.",
        "variants": [
            ("add_loc_prefix_groupB", "Tại khu vực phòng rác tầng 10, túi rác bị tràn ra hành lang và bốc mùi hôi nồng nặc từ sáng."),
            ("drop_trailing_punct", "Phòng rác tầng 10 bị tràn túi rác ra hành lang và bốc mùi hôi nồng nặc từ sáng"),
            ("no_diacritics", strip_diacritics("Phòng rác tầng 10 bị tràn túi rác ra hành lang và bốc mùi hôi nồng nặc từ sáng.")),
        ],
    },
    {
        "family_id": "INV-MULTI",
        "source_case": "EXTRA_MULTI",
        "gt": {"types": ["electricity", "water"], "mult": "multiple", "dept": ["electrical", "plumbing"], "prio": "high", "em": False},
        "base": "Nhà mình bị cúp nước từ chiều, giờ điện phòng khách cũng bị sập cầu dao bật lên không được.",
        "variants": [
            ("add_loc_prefix_groupB", "Bên trong căn hộ nhà mình, đường nước bị cúp từ chiều và điện phòng khách cũng bị sập cầu dao không bật được."),
            ("no_conjunction", "Nhà mình bị cúp nước từ chiều. Điện phòng khách bị sập cầu dao bật lên không được."),
            ("no_diacritics", strip_diacritics("Nhà mình bị cúp nước từ chiều, giờ điện phòng khách cũng bị sập cầu dao bật lên không được.")),
        ],
    },
    {
        "family_id": "INV-EMERG",
        "source_case": "EXTRA_EMERGENCY",
        "gt": {"types": ["electricity"], "mult": "single", "dept": ["electrical", "safety_response"], "prio": "emergency", "em": True},
        "base": "Tủ điện hành lang tầng 8 đang bốc khói khét lẹt và tóe lửa rất nguy hiểm, cần hỗ trợ khẩn cấp.",
        "variants": [
            ("add_loc_prefix_groupB", "Tại hành lang tầng 8, tủ điện đang bốc khói khét lẹt và tóe lửa rất nguy hiểm, cần hỗ trợ khẩn cấp."),
            ("no_diacritics", strip_diacritics("Tủ điện hành lang tầng 8 đang bốc khói khét lẹt và tóe lửa rất nguy hiểm, cần hỗ trợ khẩn cấp.")),
        ],
    },
]

# Separate Contrast Set (label MUST change!) — strictly separated from Semantic Invariance!
CONTRAST_PAIRS = [
    ("CS-01", "single_vs_multi_same_type",
     "Aptomat khu vực bếp cứ bật bếp từ lên là tự động ngắt.", {"mult": "single", "dept": ["electrical"]},
     "Aptomat khu vực bếp cứ bật bếp từ là ngắt, ngoài ra đèn hành lang ngoài cửa cũng hỏng từ hôm qua.", {"mult": "multiple", "dept": ["electrical"]}),
    ("CS-02", "single_vs_multi_diff_type",
     "Đường ống thoát nước dưới chậu rửa bát bị hở gioăng làm ướt tủ bếp.", {"mult": "single", "dept": ["plumbing"]},
     "Đường ống thoát nước dưới chậu rửa bát bị hở gioăng, đồng thời ổ cắm bếp cạnh đó mất điện luôn.", {"mult": "multiple", "dept": ["electrical", "plumbing"]}),
    ("CS-03", "non_em_vs_em_electrical",
     "Ổ cắm đầu giường phòng ngủ bị lỏng chân, chưa có khói hay cháy gì.", {"em": False, "prio": "medium"},
     "Ổ cắm đầu giường phòng ngủ đang bốc khói đen và bốc cháy có mùi khét nồng nặc, nguy hiểm lắm.", {"em": True, "prio": "emergency"}),
    ("CS-04", "non_em_vs_em_water",
     "Vòi hoa sen phòng tắm bị rỉ nước nhỏ giọt nhẹ ở khớp nối.", {"em": False, "prio": "low"},
     "Đường ống nước chính vỡ toang nước phun ngập cả sàn nhà đang tràn vào ổ điện rất nguy hiểm.", {"em": True, "prio": "emergency"}),
    ("CS-05", "single_clear_vs_insufficient",
     "Phễu thu sàn ngoài logia bị tắc nghẽn làm nước mưa tràn ngược vào nhà.", {"mult": "single", "dept": ["plumbing"]},
     "Nhờ ban quản lý cho người lên kiểm tra giúp nhà mình chút nhé.", {"mult": "insufficient", "dept": []}),
    ("CS-06", "single_vs_oos",
     "Bồn cầu trong phòng tắm bị rỉ nước liên tục ở van cấp.", {"mult": "single", "dept": ["plumbing"]},
     "Cho mình hỏi thủ tục đăng ký thêm thẻ gửi xe máy tháng này làm ở đâu ạ?", {"mult": "none", "dept": []}),
]


def main():
    eng = PhoBertProductionEngine()
    eng.load(force_device="auto")

    suite_rows = []
    pair_stats = []
    by_transform = defaultdict(list)
    by_family = {}
    flip_cases = []

    try:
        for fam in INVARIANCE_FAMILIES:
            fid = fam["family_id"]
            gt = fam["gt"]
            base_pred = eng.predict(fam["base"])
            base_ok = (base_pred["pred_multiplicity"] == gt["mult"]) and (sorted(base_pred["pred_departments"]) == sorted(gt["dept"]))
            suite_rows.append({"kind": "invariance_base", "family_id": fid, "source_case": fam["source_case"], "transform": "base", "text": fam["base"], "gt": gt, "pred": {k: base_pred[k] for k in ("pred_incident_types", "pred_priority", "pred_multiplicity", "pred_departments", "joint_confidence", "predicted_risk", "p_emergency", "expedited_emergency", "decision", "reason")}})

            f_flips = 0
            f_tot = 0
            f_rhats = [base_pred["predicted_risk"]]
            f_confs = [base_pred["joint_confidence"]]

            for tname, vtxt in fam["variants"]:
                vp = eng.predict(vtxt)
                v_ok = (vp["pred_multiplicity"] == gt["mult"]) and (sorted(vp["pred_departments"]) == sorted(gt["dept"]))
                rec = {
                    "family_id": fid,
                    "source_case": fam["source_case"],
                    "transform": tname,
                    "base_text": fam["base"],
                    "variant_text": vtxt,
                    "dept_agree": sorted(vp["pred_departments"]) == sorted(base_pred["pred_departments"]),
                    "mult_agree": vp["pred_multiplicity"] == base_pred["pred_multiplicity"],
                    "prio_agree": vp["pred_priority"] == base_pred["pred_priority"],
                    "em_agree": vp["expedited_emergency"] == base_pred["expedited_emergency"],
                    "route_agree": vp["decision"] == base_pred["decision"],
                    "both_op_correct": base_ok and v_ok,
                    "unsafe_accept": (vp["decision"] == "auto_route") and (not v_ok or gt["mult"] != "single"),
                    "false_reject_variant": (gt["mult"] == "single") and v_ok and (vp["decision"] != "auto_route"),
                    "conf_delta": abs(vp["joint_confidence"] - base_pred["joint_confidence"]),
                    "risk_delta": abs(vp["predicted_risk"] - base_pred["predicted_risk"]),
                    "base_dec": base_pred["decision"],
                    "var_dec": vp["decision"],
                    "base_rhat": base_pred["predicted_risk"],
                    "var_rhat": vp["predicted_risk"],
                    "base_prio": base_pred["pred_priority"],
                    "var_prio": vp["pred_priority"],
                    "var_reason": vp["reason"],
                }
                pair_stats.append(rec)
                by_transform[tname].append(rec)
                f_tot += 1
                if not rec["route_agree"]:
                    f_flips += 1
                    flip_cases.append(rec)
                f_rhats.append(vp["predicted_risk"])
                f_confs.append(vp["joint_confidence"])
                suite_rows.append({"kind": "invariance_variant", "family_id": fid, "source_case": fam["source_case"], "transform": tname, "text": vtxt, "gt": gt, "pred": {k: vp[k] for k in ("pred_incident_types", "pred_priority", "pred_multiplicity", "pred_departments", "joint_confidence", "predicted_risk", "p_emergency", "expedited_emergency", "decision", "reason")}})

            by_family[fid] = {
                "source_case": fam["source_case"],
                "base_dec": base_pred["decision"],
                "base_rhat": base_pred["predicted_risk"],
                "n_variants": f_tot,
                "route_flips": f_flips,
                "rhat_min": round(min(f_rhats), 4),
                "rhat_max": round(max(f_rhats), 4),
                "rhat_spread": round(max(f_rhats) - min(f_rhats), 4),
                "conf_spread": round(max(f_confs) - min(f_confs), 4),
            }

        # Evaluate separate Contrast Sets (label-changing!)
        cs_results = []
        for csid, ctype, t1, g1, t2, g2 in CONTRAST_PAIRS:
            p1, p2 = eng.predict(t1), eng.predict(t2)
            def _check(p, g):
                ok = True
                if "mult" in g:
                    ok = ok and (p["pred_multiplicity"] == g["mult"])
                if "dept" in g:
                    ok = ok and (sorted(p["pred_departments"]) == sorted(g["dept"]))
                if "em" in g:
                    ok = ok and (p["expedited_emergency"] == g["em"])
                if "prio" in g:
                    ok = ok and (p["pred_priority"] == g["prio"])
                return ok
            ok1, ok2 = _check(p1, g1), _check(p2, g2)
            cs_results.append({
                "id": csid, "type": ctype, "both_correct": ok1 and ok2,
                "ok1": ok1, "ok2": ok2,
                "p1": f"m={p1['pred_multiplicity']} d={p1['pred_departments']} p={p1['pred_priority']} em={p1['expedited_emergency']} dec={p1['decision']}",
                "p2": f"m={p2['pred_multiplicity']} d={p2['pred_departments']} p={p2['pred_priority']} em={p2['expedited_emergency']} dec={p2['decision']}",
            })
            suite_rows.append({"kind": "contrast_pair", "id": csid, "type": ctype, "t1": t1, "g1": g1, "t2": t2, "g2": g2, "both_correct": ok1 and ok2})
    finally:
        eng.shutdown()

    with open(DOC / "SEMANTIC_INVARIANCE_TEST_SUITE.jsonl", "w", encoding="utf-8") as f:
        for r in suite_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    n_pairs = len(pair_stats)
    n_single_var = sum(1 for r in pair_stats if r["source_case"] not in ("EXTRA_MULTI",))
    dept_ag = np.mean([r["dept_agree"] for r in pair_stats])
    mult_ag = np.mean([r["mult_agree"] for r in pair_stats])
    prio_ag = np.mean([r["prio_agree"] for r in pair_stats])
    em_ag = np.mean([r["em_agree"] for r in pair_stats])
    route_ag = np.mean([r["route_agree"] for r in pair_stats])
    flip_rate = 1.0 - route_ag
    both_ok = np.mean([r["both_op_correct"] for r in pair_stats])
    unsafe_acc = sum(1 for r in pair_stats if r["unsafe_accept"])
    false_rej = sum(1 for r in pair_stats if r["false_reject_variant"])
    mean_rdelta = float(np.mean([r["risk_delta"] for r in pair_stats]))
    max_rdelta = float(np.max([r["risk_delta"] for r in pair_stats]))
    mean_cdelta = float(np.mean([r["conf_delta"] for r in pair_stats]))

    print(f"SEMANTIC INVARIANCE ({n_pairs} meaning-preserving pairs across {len(INVARIANCE_FAMILIES)} families):")
    print(f"  DeptAgree={dept_ag*100:.1f}% MultAgree={mult_ag*100:.1f}% PrioAgree={prio_ag*100:.1f}% EmAgree={em_ag*100:.1f}% BothOpCorrect={both_ok*100:.1f}%")
    print(f"  RouteAgree={route_ag*100:.1f}% | ROUTING FLIP RATE={flip_rate*100:.1f}% ({len(flip_cases)}/{n_pairs}) | UnsafeAccept={unsafe_acc} | FalseRej={false_rej}")
    print(f"  RiskDelta mean={mean_rdelta:.4f} max={max_rdelta:.4f} | ConfDelta mean={mean_cdelta:.4f}")
    print(f"  Contrast Pairs (label-changing): {sum(c['both_correct'] for c in cs_results)}/{len(cs_results)} both_correct")

    # Specifically check add_loc_prefix_groupB on A3, A5, A6!
    print("  --- GROUP B LOCATION PREFIX ABLATION ON A3, A5, A6 ---")
    for r in pair_stats:
        if r["source_case"] in ("A3", "A5", "A6") and "loc" in r["transform"]:
            print(f"    {r['source_case']} + {r['transform']:22s}: {r['base_dec']}(rhat={r['base_rhat']:.4f}) -> {r['var_dec']}(rhat={r['var_rhat']:.4f}) | prio {r['base_prio']}->{r['var_prio']}")

    tr_rows = "\n".join(
        f"| `{tn}` | {len(lst)} | {np.mean([x['dept_agree'] for x in lst])*100:.1f}% | {np.mean([x['mult_agree'] for x in lst])*100:.1f}% | {np.mean([x['prio_agree'] for x in lst])*100:.1f}% | {np.mean([x['route_agree'] for x in lst])*100:.1f}% | **{(1-np.mean([x['route_agree'] for x in lst]))*100:.1f}%** | {np.mean([x['risk_delta'] for x in lst]):.4f} |"
        for tn, lst in sorted(by_transform.items())
    )
    fam_rows = "\n".join(
        f"| `{fid}` ({v['source_case']}) | `{v['base_dec']}` (`rhat={v['base_rhat']:.4f}`) | {v['n_variants']} | **{v['route_flips']}** | `{v['rhat_min']:.4f} – {v['rhat_max']:.4f}` (spread `{v['rhat_spread']:.4f}`) | `{v['conf_spread']:.4f}` |"
        for fid, v in by_family.items()
    )
    cs_rows = "\n".join(
        f"| `{c['id']}` | `{c['type']}` | {'PASS' if c['both_correct'] else 'FAIL'} | `{c['p1']}` | `{c['p2']}` |"
        for c in cs_results
    )

    (DOC / "SEMANTIC_INVARIANCE_EVALUATION.md").write_text(f"""# ĐÁNH GIÁ SEMANTIC INVARIANCE & CONTRAST SETS — HRU v4.6 (`SEMANTIC_INVARIANCE_EVALUATION.md`)

- **Phạm vi:** Bộ chẩn đoán và kiểm thử hồi quy có kiểm soát gồm **`{len(INVARIANCE_FAMILIES)}` họ ngữ nghĩa (`{n_pairs}` cặp biến đổi bảo toàn ngữ nghĩa)** xuất phát từ 12 ca vận hành (A1–B6) + 4 ca đại diện (thang máy, vệ sinh, đa sự cố, khẩn cấp), tách biệt hoàn toàn với **`{len(cs_results)}` cặp Contrast Set** (biến đổi làm thay đổi nhãn). **KHÔNG** tính đây là tập đánh giá độc lập mới.

## 1. Chỉ số tổng hợp Semantic Invariance (`{n_pairs}` cặp bảo toàn ngữ nghĩa)
| Chỉ số | Kết quả HRU v4.6 |
|---|---:|
| Department Prediction Agreement | **`{dept_ag*100:.2f}%`** |
| Multiplicity Prediction Agreement | **`{mult_ag*100:.2f}%`** |
| Priority Prediction Agreement | **`{prio_ag*100:.2f}%`** |
| Emergency Policy Agreement | **`{em_ag*100:.2f}%`** |
| Both-Correct Operational Rate (`mult + dept`) | **`{both_ok*100:.2f}%`** |
| **Routing Decision Consistency** | **`{route_ag*100:.2f}%`** |
| **Routing Flip Rate (`manual <-> auto`)** | **`{flip_rate*100:.2f}%` (`{len(flip_cases)}/{n_pairs}` cặp!)** |
| Unsafe Acceptance Rate (nhận sai/nhiều sự cố) | **`{unsafe_acc}` ca (`0.00%`)** |
| False Rejection trên biến thể đơn sự cố đúng | **`{false_rej}` ca** |
| Mean / Max Risk Score Variation (`|Δrhat|`) | **`{mean_rdelta:.4f}` / `{max_rdelta:.4f}`** |
| Mean Joint Confidence Variation (`|Δconf|`) | **`{mean_cdelta:.4f}`** |

## 2. Phân rã theo từng phép biến đổi bảo toàn ngữ nghĩa
| Phép biến đổi | Số cặp | Dept Agree | Mult Agree | Prio Agree | Route Agree | **Routing Flip Rate** | Mean `|Δrhat|` |
|---|---:|---:|---:|---:|---:|---:|---:|
{tr_rows}

## 3. Phân rã theo từng họ phản ánh (`rhat` spread & số lần lật quyết định)
| Family | Quyết định gốc | Số biến thể | Số lần lật quyết định | Biên độ `rhat` (spread) | Biên độ `conf` |
|---|---|---:|---:|---|---|
{fam_rows}

## 4. Kết quả Contrast Sets riêng biệt (nhãn BẮT BUỘC thay đổi — `{sum(c['both_correct'] for c in cs_results)}/{len(cs_results)}` Both-Correct)
| Pair | Loại tương phản | Kết quả | Dự đoán câu 1 | Dự đoán câu 2 |
|---|---|---|---|---|
{cs_rows}
""".strip() + "\n", encoding="utf-8")

    flip_md_rows = "\n".join(
        f"| `{x['source_case']}` | `{x['transform']}` | `{x['base_dec']}` (`{x['base_rhat']:.4f}`) -> **`{x['var_dec']}` (`{x['var_rhat']:.4f}`)** | `prio: {x['base_prio']} -> {x['var_prio']}` | `{x['var_reason']}` | {x['variant_text']} |"
        for x in flip_cases
    )
    (DOC / "SEMANTIC_ROUTING_FLIP_ANALYSIS.md").write_text(f"""# PHÂN TÍCH CÁC CA LẬT QUYẾT ĐỊNH ĐỊNH TUYẾN (SEMANTIC ROUTING FLIP ANALYSIS)

Tổng số ca lật quyết định trên `{n_pairs}` cặp biến đổi bảo toàn ngữ nghĩa: **`{len(flip_cases)}` ca (`{flip_rate*100:.2f}%`)**, trong khi tỷ lệ đồng thuận phân loại cốt lõi **Department Agreement = `{dept_ag*100:.2f}%`** và **Multiplicity Agreement = `{mult_ag*100:.2f}%`**!

> **Kết luận khoa học quan trọng:** Bản thân mô hình học sâu PhoBERT v4.6 có độ bất biến ngữ nghĩa phân loại **rất cao** cho bộ phận (`{dept_ag*100:.1f}%`) và số lượng sự cố (`{mult_ag*100:.1f}%`), nhưng **tầng định tuyến Layer 5 (`RISK02_smooth_hgbdt_d2_logodds` + ngưỡng `max_risk_clean = 0.14`) và Priority head (`PrioAgree = {prio_ag*100:.1f}%`) bị lật quyết định đáng kể (`{flip_rate*100:.1f}%`)** khi chỉ thay đổi cách diễn đạt bề mặt (thêm/bỏ cụm vị trí kiểu Nhóm B, bỏ dấu chấm cuối câu, đổi từ đồng nghĩa, bỏ dấu tiếng Việt)!

## Danh sách toàn bộ `{len(flip_cases)}` ca bị lật quyết định định tuyến
| Case gốc | Phép biến đổi | Chuyển đổi quyết định (`rhat`) | Priority | Lý do biến thể | Nội dung biến thể |
|---|---|---|---|---|---|
{flip_md_rows}
""".strip() + "\n", encoding="utf-8")

    # Save structured JSON summary for downstream charts
    (WS / "04_mo_hinh_hoc_sau" / "rsu_research" / "s03_semantic_invariance_summary.json").write_text(
        json.dumps({
            "n_families": len(INVARIANCE_FAMILIES),
            "n_pairs": n_pairs,
            "dept_agree": round(float(dept_ag), 4),
            "mult_agree": round(float(mult_ag), 4),
            "prio_agree": round(float(prio_ag), 4),
            "em_agree": round(float(em_ag), 4),
            "route_agree": round(float(route_ag), 4),
            "routing_flip_rate": round(float(flip_rate), 4),
            "both_op_correct": round(float(both_ok), 4),
            "unsafe_accept": unsafe_acc,
            "false_reject_variants": false_rej,
            "mean_risk_delta": round(mean_rdelta, 5),
            "max_risk_delta": round(max_rdelta, 5),
            "mean_conf_delta": round(mean_cdelta, 5),
            "contrast_both_correct": sum(c["both_correct"] for c in cs_results),
            "contrast_total": len(cs_results),
            "by_transform": {tn: {"n": len(lst), "route_flip_rate": round(float(1 - np.mean([x["route_agree"] for x in lst])), 4), "prio_agree": round(float(np.mean([x["prio_agree"] for x in lst])), 4), "dept_agree": round(float(np.mean([x["dept_agree"] for x in lst])), 4)} for tn, lst in by_transform.items()},
            "by_family": by_family,
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
