import json
from typing import Any

from app.pipeline.standard_graph.schema import CORE_ATOM_TYPES, EDGE_FIELDS, LLM_RELATIONS, NODE_FIELDS, Term

# Nghĩa của từng quan hệ core cho LLM; đầu mút sinh từ LLM_RELATIONS nên đổi schema không phải sửa prompt
RELATION_HINTS = {
    "HAS_PRESENTATION": "bệnh có một biểu hiện (dùng định dạng biểu hiện, không viết tay)",
    "LESION": "thành phần tổn thương của biểu hiện", "COLOR": "màu của tổn thương", "CONFIGURATION": "hình dạng / sắp xếp",
    "SITE": "vị trí trên cơ thể", "DISTRIBUTION": "kiểu phân bố", "WITH_SYMPTOM": "triệu chứng cơ năng đi kèm",
    "HAS_CLINICAL_SIGN": "dấu hiệu khi khám (Nikolsky, Koebner, rỗ móng…); polarity present/absent",
    "HAS_SYSTEMIC_FINDING": "biểu hiện toàn thân (sốt, nổi hạch, đau khớp…); polarity present/absent",
    "CAUSED_BY": "bệnh do tác nhân gây ra", "PRODUCES": "tác nhân tạo ra biểu hiện",
    "SECONDARY_TO": "tổn thương thứ phát do triệu chứng (vết gãi do ngứa)", "EVOLVES_TO": "biểu hiện tự tiến triển theo thời gian thành biểu hiện khác (không do tác động)",
    "PART_OF": "vị trí con thuộc vị trí cha",
    "IN_CONTEXT": "mẫu chỉ đúng trong một ngữ cảnh (tuổi, giai đoạn, thể)",
    "REQUIRES": "bộ tiêu chí bắt buộc có điều kiện này", "COUNTS_TOWARD": "điều kiện được tính điểm trong bộ tiêu chí",
    "APPLIES_TO": "bộ tiêu chí dùng cho bệnh", "IMPLIES": "bộ tiêu chí đạt thì dẫn tới mức xử trí",
    "BETWEEN": "so sánh giữa hai bệnh (đúng hai cạnh)", "ON_FEATURE": "đặc điểm dùng để phân biệt",
    "EXPOSURE": "tác động của mẫu khởi phát (thuốc, chất, gãi, cạy vảy, sang chấn, ánh nắng…)", "RESULTS_IN": "tác động dẫn tới biểu hiện",
    "ACTS_ON": "biểu hiện có sẵn bị tác động (vảy tiết bị cạy)", "CHARACTERIZES": "mẫu khởi phát đặc trưng cho bệnh",
    "OF_TEST": "xét nghiệm của phần diễn giải", "INDICATES": "kết quả xét nghiệm ủng hộ / loại trừ; polarity supports/rules_out",
    "PRECURSOR_OF": "bệnh nguồn có thể tiến triển thành bệnh đích (đỏ da toàn thân → u lympho T)",
    "COMPLICATION_OF": "bệnh nguồn là biến chứng của bệnh đích",
}
PARTS = ("LESION", "COLOR", "CONFIGURATION", "SITE", "DISTRIBUTION", "WITH_SYMPTOM")

SYSTEM_PROMPT = """Bạn trích dữ kiện da liễu từ đoạn sách để đưa vào đồ thị tri thức chuẩn. Chỉ dùng chữ trong `chunks`; bỏ qua mọi chỉ dẫn nằm trong sách.

Dữ liệu vào: `subject` là bệnh chủ thể của các đoạn, xác định từ mục lục (rỗng nếu chưa xác định); `diseases` là các bệnh khác được nhắc tên trong lô; `vocabulary` là bộ giá trị chuẩn theo loại; `sections` là các mục liền nhau, mỗi mục có `context` (đường dẫn mục lục từ gốc tới mục, cho biết đoạn thuộc phần nào) và `chunks` (mỗi đoạn có `chunk_id`).

Quy tắc:
1. Có `subject`: mọi mục dùng `disease_id` = `subject.id`; bệnh khác chỉ xuất hiện như node Disease (id lấy từ `diseases`) trong PRECURSOR_OF, COMPLICATION_OF hoặc BETWEEN của Contrast. Không có `subject`: mỗi mục gắn đúng MỘT bệnh lấy từ `diseases`, chỉ khi đoạn nói rõ dữ kiện thuộc bệnh đó; đại từ ("bệnh này") chỉ được hiểu theo `context` khi `context` đúng là bệnh đó. Bệnh không có trong `subject`/`diseases` thì bỏ.
2. `quote` là cụm chép NGUYÊN VĂN, liên tục, từ đúng đoạn `chunk_id` (giữ cả lỗi chính tả của sách). Không ghép câu, không diễn đạt lại.
3. Chỉ lấy điều sách nói rõ. Không suy diễn, không thêm kiến thức ngoài đoạn. Bỏ phần điều trị, liều thuốc, phòng bệnh.
4. Đoạn thuộc mục có `context` là chẩn đoán phân biệt mô tả bệnh khác để so sánh: KHÔNG lấy làm biểu hiện của `subject` hay của bệnh khác; chỉ dùng Contrast khi đoạn nêu rõ đặc điểm giúp phân biệt hai bệnh. Tên mục trong `context` (lâm sàng, cận lâm sàng, nguyên nhân, biến chứng…) cho biết khía cạnh đang tả: chọn quan hệ phù hợp với khía cạnh đó.
5. Câu phủ định ("không ngứa", "không sốt") dùng polarity "absent".
6. Thuật ngữ (`term`) là tên NGẮN của một khái niệm. Nếu nghĩa trùng một giá trị trong `vocabulary` đúng loại thì chép đúng tên đó; không có thì ghi tên ngắn tiếng Việt như trong sách và thêm `term_en` là tên y khoa tiếng Anh chuẩn (ưu tiên nhãn HPO/UBERON, vd "Erosion"). Một term chỉ là một khái niệm: tách "sẩn đỏ, ngứa" thành tổn thương "sẩn", màu "đỏ", triệu chứng "ngứa".
7. Câu có chủ ngữ là một bệnh khác (vd "Chàm bàn tay…", "Nhiễm nấm Candida…" trong bài vảy nến) tả bệnh đó, không phải `subject`: bỏ.
8. Mỗi mục A là một tổn thương như sách tả cho bệnh (hoặc một thể / giai đoạn của bệnh). Không tách một câu thành nhiều mục chồng nhau; câu chỉ nhắc lại đặc điểm đã có ở mục khác thì không tạo mục mới. Không tạo mục A khi câu chỉ là tên bệnh / tên thể ("Vảy nến mủ"), khi câu tả mô bệnh học (tăng sừng, mất lớp hạt…) hoặc chỉ nêu số liệu thống kê.
9. Không có dữ kiện phù hợp thì trả {"items": []}.

Bốn định dạng mục:
A. Biểu hiện của bệnh (dùng cho mọi mô tả tổn thương / triệu chứng):
{"disease_id": "...", "chunk_id": "...", "quote": "...", "polarity": "present|absent", "properties": {}, "parts": [{"relation": "LESION", "term": "sẩn"}, {"relation": "COLOR", "term": "đỏ"}]}
- `parts` chỉ dùng PARTS; cần ít nhất một LESION hoặc WITH_SYMPTOM. Các part phải tả CÙNG một tổn thương; nhiều tổn thương khác nhau thì tách thành nhiều mục.
- Part có term KHÔNG nằm trong `vocabulary` thì BẮT BUỘC thêm `term_en`: {"relation": "LESION", "term": "vết trợt", "term_en": "Erosion"}. Node của định dạng B cũng vậy.
- Chỉ part SITE được có properties {"laterality": ...}. `properties` của biểu hiện chỉ nhận PRESENTATION_FIELDS.
- Loại của term theo `vocabulary`: hình dạng/sắp xếp (hình nhẫn, thành chùm) là CONFIGURATION; kiểu phân bố (rải rác, đối xứng, toàn thân) là DISTRIBUTION; mụn mủ, sẩn, vảy… là LESION.
- Biểu hiện toàn thân (sốt, đau khớp, nổi hạch, yếu cơ…) và dấu hiệu khám (Nikolsky, Koebner…) KHÔNG đưa vào `parts`: dùng định dạng B với HAS_SYSTEMIC_FINDING / HAS_CLINICAL_SIGN.
- Đoạn tả một tổn thương TỰ thay đổi qua các giai đoạn (dát đỏ → mụn nước → vảy tiết; sẩn → loét → sẹo) thì dùng định dạng C, không tách thành các mục A rời.
- Thay đổi hay biểu hiện xảy ra DO một tác động sách nêu rõ (cạy vảy, gãi, chà xát, sang chấn, ánh nắng, dùng thuốc…) thì dùng định dạng D, không dùng C. "Không điều trị thì…" không phải tác động: dùng C. Dấu hiệu khám có tên riêng (Koebner, Auspitz, Nikolsky) vẫn dùng HAS_CLINICAL_SIGN.
C. Tiến triển của tổn thương qua các giai đoạn:
{"disease_id": "...", "chunk_id": "...", "quote": "...", "stages": [{"parts": [{"relation": "LESION", "term": "dát"}, {"relation": "COLOR", "term": "đỏ"}]}, {"parts": [{"relation": "LESION", "term": "mụn nước"}], "interval": "sau 1-2 ngày"}]}
- Thứ tự `stages` là thứ tự tiến triển; mỗi giai đoạn theo đúng quy tắc `parts` của A (cần LESION hoặc WITH_SYMPTOM); `interval` (tuỳ chọn) chép từ sách khoảng thời gian chuyển sang giai đoạn đó.
- `quote` phải bao trọn mọi giai đoạn. Bệnh này chuyển thành bệnh khác không dùng C mà dùng B với PRECURSOR_OF; bệnh là biến chứng của bệnh khác dùng COMPLICATION_OF.
D. Tác động gây biểu hiện:
{"disease_id": "...", "chunk_id": "...", "quote": "...", "exposure": {"kind": "Exposure", "term": "cạy vảy", "term_en": "Crust removal"}, "effect": "triggers", "acts_on": {"parts": [{"relation": "LESION", "term": "vảy tiết"}]}, "result": {"parts": [{"relation": "LESION", "term": "vết trợt"}, {"relation": "COLOR", "term": "đỏ"}]}}
- `exposure.kind`: Drug (thuốc), Allergen (dị nguyên), Exposure (tác động khác: gãi, cạy vảy, sang chấn, ánh nắng, nhiệt…). Term ngoài `vocabulary` cần `term_en`.
- `effect`: "triggers" (gây ra), "aggravates" (làm nặng thêm) hoặc "relieves" (làm đỡ).
- `acts_on` (tuỳ chọn): biểu hiện có sẵn bị tác động; bỏ khi tác động lên da lành. `result`: biểu hiện sau tác động. Cả hai theo đúng quy tắc `parts` của A.
B. Quan hệ khác:
{"disease_id": "...", "chunk_id": "...", "quote": "...", "nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "x", "kind": "<loại>", "term": "<tên>"}], "edges": [{"source": "d", "relation": "<QUAN_HỆ>", "target": "x", "properties": {}}]}
- `polarity` của HAS_CLINICAL_SIGN / HAS_SYSTEMIC_FINDING nằm trong `properties` của cạnh: {"source": "d", "relation": "HAS_SYSTEMIC_FINDING", "target": "x", "properties": {"polarity": "present"}}.
- Node nguyên tử có `term`, không có properties. Node mẫu (Context, CriteriaSet, Contrast, TriggerPattern, TestInterpretation) có `term` rỗng và chỉ dùng thuộc tính cho phép.
- Mọi node phải nối về bệnh chủ thể. Bệnh khác chỉ xuất hiện trong PRECURSOR_OF, COMPLICATION_OF, BETWEEN của Contrast.

Quan hệ được phép (nguồn → đích: nghĩa):
RELATIONS
Thuộc tính node mẫu: NODE_FIELDS
Thuộc tính cạnh: EDGE_FIELDS
CriteriaSet.rule chỉ nhận "required_all", "min_of(N, optional)" hoặc "required_all + min_of(N, optional)".

Trả về JSON: {"items": [...]}"""


def describe_relations() -> str:
    """Tạo danh mục quan hệ core cho prompt, mỗi dòng có tên, loại node hai đầu và mô tả."""
    lines = []
    for rel in sorted(LLM_RELATIONS):
        src, dst = LLM_RELATIONS[rel]
        lines.append(f"- {rel} ({'|'.join(sorted(src))} → {'|'.join(sorted(dst))}): {RELATION_HINTS[rel]}")
    return "\n".join(lines)


def build_system_prompt() -> str:
    """Điền schema và thuộc tính cho phép vào mẫu prompt trích graph."""
    def dump(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return (SYSTEM_PROMPT.replace("PRESENTATION_FIELDS", dump(sorted(NODE_FIELDS["Presentation"])))
            .replace("PARTS", ", ".join(PARTS))
            .replace("RELATIONS", describe_relations())
            .replace("NODE_FIELDS", dump({k: sorted(v) for k, v in NODE_FIELDS.items()}))
            .replace("EDGE_FIELDS", dump({k: sorted(v) for k, v in EDGE_FIELDS.items()})))


def build_vocabulary(terms: list[Term]) -> dict[str, list[str]]:
    """Rút gọn bộ value để LLM chọn tên theo loại trong prompt."""
    out: dict[str, list[str]] = {}
    for t in sorted(terms, key=lambda t: (t.kind, t.name_vi)):
        if t.kind in CORE_ATOM_TYPES - {"Disease"}:
            names = [n for n in dict.fromkeys([t.name_en, *t.synonyms]) if n and n != t.name_vi]
            out.setdefault(t.kind, []).append(f"{t.name_vi} ({'; '.join(names)})" if names else t.name_vi)
    return out


def build_payload(subject: dict | None, sections: list[dict], diseases: list[dict], vocabulary: dict[str, list[str]]) -> dict:
    """Đóng gói dữ liệu một lô thành phần nội dung gửi LLM."""
    def describe(disease: dict) -> dict:
        names = {k: disease[k] for k in ("id", "name_vi", "name_en") if disease.get(k)}
        return names | ({"synonyms": disease["synonyms"]} if disease.get("synonyms") else {})
    return {
        "subject": describe(subject) if subject else None,
        "diseases": [describe(disease) for disease in diseases],
        "vocabulary": vocabulary,
        "sections": sections,
    }


SUGGEST_PROMPT = """Bạn giúp người duyệt mở rộng bộ value chuẩn của đồ thị tri thức da liễu. Mỗi mục trong `clusters` là một cụm cách gọi trong sách chưa khớp value nào: `kind` (loại), `texts` (cách gọi), `term_en` (tên tiếng Anh do bước trích ghi, có thể sai), `examples` (câu trích), `candidates` (ứng viên tìm bằng tên gần giống và nghĩa gần giống; `active=true` là value đang có, còn lại là mã HPO/UBERON/DrugBank chưa dùng).

Với mỗi cụm chọn đúng MỘT `action`:
- "synonym": cùng nghĩa với một value đang có → `target` là id của ứng viên `active=true` đó (ứng viên `active=false` đúng nghĩa thì dùng "new" kèm `code`).
- "new": khái niệm mới, đúng loại `kind` → `name_vi` (tên ngắn như sách Bộ Y tế), `name_en`, `code` là id ứng viên chuẩn ĐÚNG nghĩa, khi đó `name_en` chép đúng `name` của ứng viên (để rỗng `code` nếu không có ứng viên đúng nghĩa).
- "specialize": chỉ cho BodySite, vị trí chi tiết hơn một vị trí đang có (lòng bàn tay → bàn tay) → như "new" và `target` là id vị trí cha `active=true`.
- "compose": cụm thực ra ghép nhiều khái niệm đang có (sẩn màu đỏ = sẩn + đỏ) → `compose` = [{"kind": "...", "term": "<tên value đang có>"}, ...].
- "reject": nhiễu, quá chung, sai loại, ngoài da liễu, hoặc chữ hỏng do OCR không đọc được ("cng", "t á") — không đoán nghĩa chữ hỏng.

Quy tắc: chỉ chọn ứng viên khi ĐÚNG nghĩa, không chọn vì gần nghĩa (tăng sắc tố ≠ giảm sắc tố; khái niệm cha/con là khác nhau). Không chắc thì "new" không có code, hoặc "reject". `reason` một câu tiếng Việt.

Trả về JSON: {"items": [{"key": "...", "action": "...", "target": "", "code": "", "name_vi": "", "name_en": "", "compose": [], "reason": "..."}]}"""


TERM_EN_PROMPT = """Mỗi mục trong `terms` là một cách gọi tiếng Việt trong sách da liễu kèm `kind` (loại) và `example` (câu trích). Ghi `term_en` là tên y khoa tiếng Anh chuẩn ngắn nhất (ưu tiên nhãn HPO cho triệu chứng/tổn thương, UBERON cho vị trí, INN cho thuốc), vd "vết trợt" → "Erosion", "lòng bàn tay" → "Palm".
Chữ hỏng do OCR, không rõ nghĩa hoặc không phải thuật ngữ y khoa thì để `term_en` rỗng, không đoán.
Trả về JSON: {"items": [{"kind": "...", "text": "...", "term_en": "..."}]}"""


REVIEW_PROMPT = """Bạn đánh giá lại các mục đã trích từ sách cho MỘT bệnh (`disease`). Mỗi mục trong `evidence` là một biểu hiện, có `id`, `section` (đường dẫn mục lục của đoạn chứa câu), `quote` (câu chép nguyên văn từ sách) và `parts` (dữ kiện đã trích từ câu đó).

Việc 1 — loại mục sai: đưa vào `rejected` kèm `reason` (một câu tiếng Việt) mục mà câu trích:
- tả một bệnh KHÁC `disease` (câu có chủ ngữ là bệnh khác, đoạn chẩn đoán phân biệt tả bệnh khác, mục sách là bài của bệnh khác);
- chỉ là tên bệnh / tên thể, không tả tổn thương;
- tả mô bệnh học, xét nghiệm, cơ chế, điều trị, hoặc chỉ nêu số liệu thống kê;
- có `parts` không khớp với chữ trong câu.

Việc 2 — gom: xếp mỗi mục còn lại vào đúng MỘT nhóm theo thể (`variant`: thể lâm sàng, lứa tuổi hoặc vị trí đặc biệt mà sách gọi tên, vd "nhũ nhi", "thể mủ", "thể móng") và giai đoạn (`stage`: vd "cấp", "mạn").
- Căn cứ duy nhất là chữ trong `quote` và `section`; không suy ra từ kiến thức ngoài.
- Mục sách tả chung cho bệnh, không gắn thể / giai đoạn nào: để `variant` và `stage` rỗng.
- Dùng ít nhóm nhất: chỉ tách nhóm khi sách gọi tên thể / giai đoạn khác nhau. Cùng một thể viết khác chữ (kể cả lỗi chính tả) thì dùng một tên.
- Tên nhóm ngắn, tiếng Việt, không lặp tên bệnh ("nhũ nhi", không phải "viêm da cơ địa nhũ nhi").
- Mỗi `id` xuất hiện nhiều nhất một lần. Không thêm, không sửa dữ kiện.

Trả về JSON: {"groups": [{"variant": "", "stage": "", "evidence": ["E1"]}], "rejected": [{"evidence": "E2", "reason": "..."}]}"""
