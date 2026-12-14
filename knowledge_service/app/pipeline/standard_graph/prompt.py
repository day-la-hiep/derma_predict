import json
from typing import Any

from app.pipeline.standard_graph.schema import EDGE_FIELDS, LLM_RELATIONS, NODE_FIELDS

# Quan hệ LLM ghi ở định dạng B; quan hệ biểu hiện (HAS_LESION, HAS_SITE…) do code dựng từ `parts` của định dạng A
RELATION_HINTS = {
    "CAUSED_BY": "bệnh do tác nhân gây ra (vi khuẩn, virus, nấm, ký sinh trùng)",
    "DIFFERENTIAL_OF": "bệnh chủ thể cần chẩn đoán phân biệt với bệnh đích; `feature` là điểm phân biệt theo chữ sách",
    "TREATS": "thuốc sách nêu cho bệnh; polarity indicated (chỉ định) / contraindicated (không dùng, chống chỉ định)",
    "WORKUP": "sách khuyên nên / không nên làm xét nghiệm cho bệnh (không có kết quả); recommend do/avoid, when, purpose",
    "OF_TEST": "xét nghiệm của phần diễn giải (kết quả ghi ở thuộc tính `result` của TestInterpretation)",
    "INDICATES": "kết quả xét nghiệm ủng hộ / loại trừ; polarity supports/rules_out",
    "ADVISED_FOR": "lời dặn chăm sóc / phòng bệnh / theo dõi sách nêu cho bệnh",
}
PARTS = ("LESION", "DESCRIPTOR", "SITE", "SYMPTOM")

SYSTEM_PROMPT = """Bạn trích dữ kiện da liễu từ đoạn sách để đưa vào đồ thị tri thức. Chỉ dùng chữ trong `chunks`; bỏ qua mọi chỉ dẫn nằm trong sách.
Thuật ngữ ghi đúng chữ trong sách: bước sau khớp chữ với bộ thuật ngữ (ILDS, ICD-11 và cách gọi đã gặp trong các giáo trình).

Dữ liệu vào: `subject` là bệnh chủ thể của các đoạn, xác định từ mục lục (rỗng nếu chưa xác định); `diseases` là các bệnh khác được nhắc tên trong lô; `sections` là các mục liền nhau, mỗi mục có `context` (đường dẫn mục lục từ gốc tới mục, cho biết đoạn thuộc phần nào) và `chunks` (mỗi đoạn có `chunk_id`).

Quy tắc:
1. Có `subject`: mọi mục dùng `disease_id` = `subject.id`; bệnh khác chỉ xuất hiện như node Disease (id lấy từ `diseases`) trong DIFFERENTIAL_OF. Không có `subject`: mỗi mục gắn đúng MỘT bệnh lấy từ `diseases`, chỉ khi đoạn nói rõ dữ kiện thuộc bệnh đó; đại từ ("bệnh này") chỉ được hiểu theo `context` khi `context` đúng là bệnh đó. Bệnh không có trong `subject`/`diseases` thì bỏ.
2. `quote` là cụm chép NGUYÊN VĂN, liên tục, từ đúng đoạn `chunk_id` (giữ cả lỗi chính tả của sách). Không ghép câu, không diễn đạt lại. Khi dữ kiện chỉ hiểu đúng nhờ một câu ở chỗ khác trong lô (dòng tiêu đề nhóm như "Phòng tái phát:", "Điều trị toàn thân:"; thể / đối tượng / giai đoạn nêu ở câu trước) thì thêm `more_quotes`: [{"chunk_id": "...", "quote": "..."}], mỗi đoạn cũng chép nguyên văn, liên tục; `quote` vẫn là câu chứa dữ kiện chính. Mọi thuật ngữ của mục phải có trong `quote` hoặc `more_quotes`: tên thuốc / xét nghiệm nằm ở dòng tiêu đề phía trên (kể cả ở chunk trước) thì đưa dòng đó vào `more_quotes`. Ví dụ dòng "8.3.2. *Isotretinoin đường uống" ở chunk c1, câu "• Chỉ định: trứng cá nặng, trứng cá kháng trị." ở chunk c2 → `chunk_id`: "c2", `quote`: "Chỉ định: trứng cá nặng, trứng cá kháng trị.", `more_quotes`: [{"chunk_id": "c1", "quote": "8.3.2. *Isotretinoin đường uống"}]. Không dùng `more_quotes` để gộp nhiều dữ kiện khác nhau vào một mục.
3. Chỉ lấy điều sách nói rõ. Không suy diễn, không thêm kiến thức ngoài đoạn. Trích ĐỦ mọi dữ kiện của đoạn, kể cả phần toàn thân / nội tạng, cận lâm sàng (xét nghiệm), điều trị, chăm sóc và tiêu chuẩn chẩn đoán; không dừng sau phần da.
4. Đoạn chẩn đoán phân biệt (mục có `context` là chẩn đoán phân biệt, hoặc câu "cần phân biệt với…"): KHÔNG lấy làm biểu hiện của `subject` hay của bệnh khác. Mỗi bệnh được nêu để phân biệt là một mục DIFFERENTIAL_OF (định dạng B) từ `subject` tới bệnh đó; điểm khác giữa hai bệnh ghi ngắn vào `feature` trên cạnh (vd "tổn thương hình bia bắn, tồn tại > 24 giờ"). Tên mục trong `context` (lâm sàng, cận lâm sàng, nguyên nhân, biến chứng…) cho biết khía cạnh đang tả.
5. Câu phủ định ("không ngứa", "không sốt") dùng polarity "absent".
6. Thuật ngữ (`term`) là tên NGẮN của một khái niệm, chép đúng chữ trong sách (không dịch, không viết lại, không đổi sang từ gần nghĩa). Một term chỉ là một khái niệm: tách "sẩn đỏ, ngứa" thành tổn thương "sẩn", màu "đỏ", triệu chứng "ngứa". Khái niệm có tên riêng thì giữ nguyên một term, không tách ("dày sừng quanh nang lông", "rụng tóc sẹo").
7. Câu có chủ ngữ là một bệnh khác (vd "Chàm bàn tay…", "Nhiễm nấm Candida…" trong bài vảy nến) tả bệnh đó, không phải `subject`: bỏ.
8. Mỗi mục A là một câu. Không tách một câu thành nhiều mục chồng nhau; câu chỉ nhắc lại đặc điểm đã có ở mục khác thì không tạo mục mới. Không tạo mục khi câu chỉ là tên bệnh / tên thể ("Vảy nến mủ"), khi câu tả mô bệnh học (tăng sừng, mất lớp hạt…) hoặc chỉ nêu số liệu thống kê.
9. Biến chứng, bệnh kèm (viêm phổi, nhiễm khuẩn huyết, viêm cầu thận…) không phải biểu hiện: bỏ. Kết quả xét nghiệm (giảm tiểu cầu, protein niệu) dùng TestInterpretation, không dùng SYMPTOM.
10. Không có dữ kiện phù hợp thì trả {"items": []}.

Ba định dạng mục:
A. Biểu hiện của bệnh (tổn thương, đặc điểm, vị trí, triệu chứng):
{"disease_id": "...", "chunk_id": "...", "quote": "...", "polarity": "present|absent", "muc_do": "", "parts": [{"relation": "LESION", "term": "sẩn"}, {"relation": "DESCRIPTOR", "term": "đỏ"}, {"relation": "SITE", "term": "mặt"}]}
- `parts` chỉ dùng PARTS. Một mục A = MỘT câu (một `quote`): ghi ĐỦ mọi part trong câu. Câu chỉ nêu vị trí ("Vị trí hay gặp: nếp gấp khuỷu, khoeo"), chỉ nêu triệu chứng ("sốt, mệt mỏi") hay chỉ nêu cách phân bố ("phân bố đối xứng") vẫn là mục A, không cần LESION.
- Bốn loại part, mỗi loại trả lời một câu hỏi:
  + LESION — tổn thương nhìn thấy là gì: dát, sẩn, mảng, bọng nước, mụn nước, mụn mủ, vết trợt, loét, vảy, vảy tiết, sẹo, rụng tóc… Term LESION không kèm màu / tính chất ("dát đỏ" → LESION "dát" + DESCRIPTOR "đỏ").
  + DESCRIPTOR — đặc điểm của tổn thương: màu (đỏ, tăng sắc tố), hình dạng / sắp xếp (hình nhẫn, thành chùm, hình cánh bướm), phân bố (rải rác, đối xứng, lan toả, vùng hở), bề mặt (khô, ẩm ướt), bờ (giới hạn rõ), độ sâu / dày (nông, dày), mật độ (căng, chắc), chứa gì (dịch trong, có mủ), độ bền (dễ vỡ), nền (trên nền da lành). Tổn thương có tên (vảy, vảy tiết, sẹo, mụn mủ) là LESION, tính chất của nó ("vảy dày", "có mủ") là DESCRIPTOR; "trên nền dát đỏ" là LESION "dát", "trên nền da lành" là DESCRIPTOR.
  + SITE — ở đâu trên cơ thể (nhiều SITE = ở một trong các vị trí).
  + SYMPTOM — mọi biểu hiện KHÔNG nhìn thấy trên da: cảm giác người bệnh kể (ngứa, đau, rát, châm chích, tê), biểu hiện toàn thân / ở cơ quan khác (sốt, mệt mỏi, đau khớp, nổi hạch, yếu cơ), dấu hiệu khám có tên riêng (Nikolsky, Koebner, Auspitz). Term là tên ngắn của chính biểu hiện, không dùng tên cơ quan ("tổn thương thận", "tim mạch" là tiêu đề nhóm).
- Câu có nhiều LESION: mỗi DESCRIPTOR ghi `lesion` là term của LESION nó mô tả: "mảng đỏ phủ vảy trắng dày" → LESION "mảng", LESION "vảy", DESCRIPTOR "đỏ" (lesion "mảng"), DESCRIPTOR "trắng" (lesion "vảy"), DESCRIPTOR "dày" (lesion "vảy"). Câu một LESION thì bỏ `lesion`.
- Câu tả tổn thương thay đổi theo thời gian ("dát đỏ, sau đó thành mụn nước, vỡ đóng vảy tiết") vẫn là một mục ghi đủ các LESION, không ghi thứ tự.
- Part phủ định: đặc điểm sách nói KHÔNG có thì ghi part với "polarity": "absent", term là khái niệm khẳng định: "loét không đau" → {"relation": "SYMPTOM", "term": "đau", "polarity": "absent"}. Không tạo term "không đau". `polarity` của cả mục chỉ dùng khi sách nói bệnh không có cả biểu hiện đó ("không thấy tổn thương ở vùng tã lót" → polarity "absent", SITE "vùng tã lót").
- `muc_do` (tuỳ chọn) theo chữ sách: "đặc trưng" (điển hình, đặc trưng, đặc hiệu, hay gặp nhất), "thường gặp" (thường, hay gặp, đa số, phần lớn, trên 50%), "có thể gặp" (có thể, một số, ít gặp, hiếm gặp, đôi khi). Sách không nêu thì để "".
D. Tác động khởi phát / làm nặng / làm đỡ bệnh:
{"disease_id": "...", "chunk_id": "...", "quote": "...", "exposure": {"kind": "Exposure", "term": "ánh nắng"}, "effect": "nặng thêm", "result": {"parts": [{"relation": "LESION", "term": "vết trợt"}]}}
- `exposure.kind`: Drug (thuốc) hoặc Exposure (mọi tác động khác: dị nguyên, gãi, cạy vảy, sang chấn, ánh nắng, nhiệt, stress…).
- `effect`: "khởi phát", "nặng thêm" hoặc "làm đỡ".
- `result` (tuỳ chọn): biểu hiện sau tác động, theo đúng quy tắc `parts` của A. "Không điều trị thì…" không phải tác động: dùng mục A.
B. Quan hệ khác:
{"disease_id": "...", "chunk_id": "...", "quote": "...", "nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "x", "kind": "<loại>", "term": "<tên>"}], "edges": [{"source": "d", "relation": "<QUAN_HỆ>", "target": "x", "properties": {}}]}
- Node nguyên tử có `term`, không có properties. Node mẫu (TestInterpretation, CareAdvice) có `term` rỗng và chỉ dùng thuộc tính cho phép.
- Mọi node phải nối về bệnh chủ thể. Bệnh khác chỉ xuất hiện trong DIFFERENTIAL_OF: {"nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "o", "kind": "Disease", "term": "<id bệnh khác trong diseases>"}], "edges": [{"source": "d", "relation": "DIFFERENTIAL_OF", "target": "o", "properties": {"feature": "Nikolsky âm tính"}}]}.
- Xét nghiệm (cận lâm sàng): mỗi kết quả một mục TestInterpretation: {"nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "ti", "kind": "TestInterpretation", "properties": {"result": "dương tính"}}, {"ref": "t", "kind": "Test", "term": "kháng thể kháng nhân"}], "edges": [{"source": "ti", "relation": "OF_TEST", "target": "t"}, {"source": "ti", "relation": "INDICATES", "target": "d", "properties": {"polarity": "supports"}}]}. `result` chép đúng chữ / ngưỡng của sách ("giảm", "dương tính", "< 4.000/dl", "> 0,5 g/ngày"); `when` (tuỳ chọn) là điều kiện ("giai đoạn hoạt tính"). Term Test là tên xét nghiệm / chỉ số ("bổ thể C3", "bạch cầu", "protein niệu"), không ghi kết quả vào term. Chỉ dùng TestInterpretation khi câu nêu KẾT QUẢ; `result` chỉ chép phần kết quả, không chép cả câu.
- Chỉ định xét nghiệm (câu nói nên làm / cần làm / không khuyến cáo / chỉ làm khi… hoặc làm để làm gì, không nêu kết quả): mỗi xét nghiệm một mục WORKUP: {"nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "t", "kind": "Test", "term": "sinh thiết da"}], "edges": [{"source": "d", "relation": "WORKUP", "target": "t", "properties": {"recommend": "avoid", "when": "kháng trị, nghi viêm mạch mày đay"}}]}. `recommend` "do" (nên làm) hoặc "avoid" (không khuyến cáo / không cần làm); `when` (tuỳ chọn) là hoàn cảnh làm; `purpose` (tuỳ chọn) là mục đích ("xác định chủng gây bệnh"); chép theo chữ sách. Câu vừa chỉ định vừa nêu kết quả thì tách: WORKUP cho phần chỉ định, TestInterpretation cho phần kết quả.
- Điều trị bằng thuốc: mỗi thuốc một cạnh TREATS từ thuốc tới bệnh: {"nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "m", "kind": "Drug", "term": "betamethason"}], "edges": [{"source": "m", "relation": "TREATS", "target": "d", "properties": {"polarity": "indicated"}}]}. Phối hợp nhiều thuốc thì nhiều node Drug, mỗi node một cạnh. Term Drug là tên hoạt chất hoặc nhóm thuốc sách nêu ("corticoid bôi", "kháng histamin H1"), không ghi liều, đường dùng, thời gian vào term hay cạnh. Sách nói không dùng / chống chỉ định thuốc cho bệnh → polarity "contraindicated". Phương pháp không dùng thuốc (chiếu đèn, phẫu thuật, đốt điện) không trích.
- Chăm sóc / phòng bệnh / theo dõi: mỗi lời dặn một mục CareAdvice: {"nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "ca", "kind": "CareAdvice", "properties": {"text": "tránh gãi, chà xát", "action": "avoid", "topic": "sinh hoạt"}}], "edges": [{"source": "ca", "relation": "ADVISED_FOR", "target": "d"}]}. `text` là lời dặn ngắn theo chữ sách; `action` "do" (nên làm) hoặc "avoid" (tránh); `topic` một trong: vệ sinh, dinh dưỡng, tránh nắng, sinh hoạt, dưỡng ẩm, theo dõi, tái khám, phòng lây. Câu dặn chung cho mọi bệnh, không gắn với bệnh chủ thể thì bỏ.
- Tác nhân gây bệnh: {"nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "p", "kind": "Pathogen", "term": "Staphylococcus aureus"}], "edges": [{"source": "d", "relation": "CAUSED_BY", "target": "p"}]}.
- Tiêu chuẩn chẩn đoán có danh sách tiêu chí ("ít nhất 4 trong 11 biểu hiện", "ARA 1971"): trích mỗi tiêu chí như một mục bình thường (A cho biểu hiện, B cho xét nghiệm); không ghi tên bộ tiêu chuẩn hay ngưỡng điểm.

Quan hệ của định dạng B (nguồn → đích: nghĩa):
RELATIONS
Thuộc tính node mẫu: NODE_FIELDS
Thuộc tính cạnh: EDGE_FIELDS

Trả về JSON: {"items": [...]}"""


def describe_relations() -> str:
    """Tạo danh mục quan hệ định dạng B cho prompt, mỗi dòng có tên, loại node hai đầu và mô tả."""
    lines = []
    for rel in sorted(RELATION_HINTS):
        src, dst = LLM_RELATIONS[rel]
        lines.append(f"- {rel} ({'|'.join(sorted(src))} → {'|'.join(sorted(dst))}): {RELATION_HINTS[rel]}")
    return "\n".join(lines)


def build_system_prompt() -> str:
    """Điền schema và thuộc tính cho phép vào mẫu prompt trích graph."""
    def dump(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    patterns = {kind: sorted(fields) for kind, fields in NODE_FIELDS.items() if fields}
    edges = {rel: sorted(fields) for rel, fields in EDGE_FIELDS.items() if rel in RELATION_HINTS}
    return (SYSTEM_PROMPT.replace("PARTS", ", ".join(PARTS))
            .replace("RELATIONS", describe_relations())
            .replace("NODE_FIELDS", dump(patterns))
            .replace("EDGE_FIELDS", dump(edges)))


def build_payload(subject: dict | None, sections: list[dict], diseases: list[dict]) -> dict:
    """Đóng gói dữ liệu một lô thành phần nội dung gửi LLM."""
    def describe(disease: dict) -> dict:
        names = {k: disease[k] for k in ("id", "name_vi", "name_en") if disease.get(k)}
        return names | ({"synonyms": disease["synonyms"]} if disease.get("synonyms") else {})
    return {
        "subject": describe(subject) if subject else None,
        "diseases": [describe(disease) for disease in diseases],
        "sections": sections,
    }


SUGGEST_PROMPT = """Bạn giúp người duyệt gắn cách gọi trong sách vào bộ thuật ngữ của đồ thị tri thức da liễu. Bộ khởi tạo lấy từ ILDS 2016 (tổn thương, đặc điểm) và ICD-11 (vùng cơ thể), mở rộng dần bằng cách gọi trong ba giáo trình tiếng Việt. Ưu tiên ĐÚNG NGHĨA: thêm thuật ngữ mới (kèm thuật ngữ cha) tốt hơn ép cách gọi vào thuật ngữ gần nghĩa. Mỗi mục trong `clusters` là một cụm cách gọi chưa khớp thuật ngữ nào: `kind` (loại), `texts` (cách gọi), `examples` (câu trích), `candidates` (thuật ngữ đang có cùng loại, tìm bằng tên gần giống và nghĩa gần giống).

Ranh giới loại: Lesion / Descriptor là thứ nhìn thấy trên da (tổn thương và đặc điểm của nó); Symptom là mọi biểu hiện khác của người bệnh (cảm giác như ngứa, đau, rát; toàn thân như sốt, mệt mỏi, đau khớp; dấu hiệu khám có tên như Nikolsky). Biến chứng / bệnh kèm (viêm phổi, nhiễm khuẩn huyết) và kết quả xét nghiệm (giảm tiểu cầu) không phải Symptom: "reject" với `reason` ghi sai loại.

Với mỗi cụm chọn đúng MỘT `action`:
- "synonym": CÙNG NGHĨA HOÀN TOÀN với một ứng viên, chỉ khác cách viết (chính tả, lỗi gõ / OCR rõ ràng như "sàn" → sẩn, từ đồng nghĩa thật như "rỉ dịch" → xuất tiết) → `target` là id ứng viên. KHÔNG dùng synonym khi cụm:
  - hẹp hơn hoặc cụ thể hơn ứng viên (âm đạo ≠ niêm mạc sinh dục; mặt trước cổ tay ≠ cổ tay; mụn cám ≠ nhân mụn);
  - có mức độ / tính chất mà ứng viên không có (sốt cao ≠ sốt; hơi thâm nhiễm ≠ thâm nhiễm cứng; ngứa nhiều ≠ ngứa);
  - nói "A hoặc B", hoặc là một khái niệm khác chỉ giống chữ (hai bên ≠ đối xứng; tăng sắc tố ≠ giảm sắc tố).
- "new": các trường hợp trên, hoặc không ứng viên nào cùng nghĩa, mà cụm là MỘT khái niệm da liễu rõ ràng đúng loại `kind` → `name_vi` là đúng một cách gọi trong `texts` (chữ sách, không viết lại). Nếu cụm là trường hợp cụ thể hơn của một ứng viên thì `parent` là id ứng viên đó (mặt trước cổ tay → parent cổ tay; sốt cao → parent sốt; dày sừng quanh nang lông → parent tăng sừng); không có thì để trống. `parent` chỉ dùng cho BodySite, Lesion, Descriptor, Symptom và phải cùng loại. Descriptor cần thêm `aspect` là một trong: màu, hình dạng, phân bố, bề mặt, bờ, mật độ, độ sâu, chứa, khác.
- "reject": nhiễu, quá chung, sai loại, ngoài da liễu, chữ hỏng do OCR không đọc được ("cng", "t á"), hoặc cụm gộp nhiều khái niệm độc lập ("dát đỏ", "đỏ tím", "bàn tay chân") mà bước trích lẽ ra phải tách — không đoán nghĩa chữ hỏng.
- "insufficient": câu ví dụ chưa đủ để biết đúng nghĩa / đúng loại → để chờ.

Đọc definitions của ứng viên cùng với câu trích trước khi chọn; tên gần giống không đủ chứng minh cùng nghĩa. Phân vân giữa synonym và new thì chọn new. `reason` một câu tiếng Việt.

Trả về JSON: {"items": [{"key": "...", "action": "...", "target": "", "name_vi": "", "parent": "", "aspect": "", "reason": "..."}]}"""


TERM_EN_PROMPT = """Mỗi mục trong `terms` là một cách gọi tiếng Việt trong sách da liễu kèm `kind` (loại) và `example` (câu trích). Ghi `term_en` là tên y khoa tiếng Anh chuẩn ngắn nhất (ưu tiên nhãn ILDS cho hình thái/mô tả tổn thương, HPO cho triệu chứng/dấu hiệu/toàn thân, UBERON cho vị trí, INN cho thuốc, tên khoa học NCBI Taxonomy cho tác nhân), vd "vết trợt" → "Erosion", "lòng bàn tay" → "Palm".
Chữ hỏng do OCR, không rõ nghĩa hoặc không phải thuật ngữ y khoa thì để `term_en` rỗng, không đoán.
Trả về JSON: {"items": [{"kind": "...", "text": "...", "term_en": "..."}]}"""

