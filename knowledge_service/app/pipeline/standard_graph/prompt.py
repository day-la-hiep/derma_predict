import json
from typing import Any

from app.pipeline.standard_graph.schema import CORE_ATOM_TYPES, EDGE_FIELDS, LLM_RELATIONS, NODE_FIELDS, Term

# Nghĩa của từng quan hệ core cho LLM; đầu mút sinh từ LLM_RELATIONS nên đổi schema không phải sửa prompt
RELATION_HINTS = {
    "HAS_PRESENTATION": "bệnh có một biểu hiện (dùng định dạng biểu hiện, không viết tay)",
    "LESION": "tổn thương là gì", "SITE": "vị trí trên cơ thể", "WITH_SYMPTOM": "người bệnh cảm thấy gì",
    "DESCRIPTOR": "mọi đặc điểm khác của tổn thương (màu, hình dạng, phân bố, bề mặt, bờ, độ sâu, mật độ, chứa gì, độ bền, nền)",
    "HAS_SITE": "vị trí hay gặp của bệnh khi câu không chỉ đích danh tổn thương nào; polarity present/absent, freq",
    "HAS_CLINICAL_SIGN": "dấu hiệu khi khám (Nikolsky, Koebner, rỗ móng…); polarity present/absent",
    "HAS_SYSTEMIC_FINDING": "biểu hiện toàn thân / nội tạng (sốt, nổi hạch, viêm khớp, viêm màng phổi, protein niệu, động kinh…); polarity present/absent, freq",
    "CAUSED_BY": "bệnh do tác nhân gây ra", "PRODUCES": "tác nhân tạo ra biểu hiện",
    "SECONDARY_TO": "tổn thương thứ phát do triệu chứng (vết gãi do ngứa)", "EVOLVES_TO": "biểu hiện tự tiến triển theo thời gian thành biểu hiện khác (không do tác động)",
    "PART_OF": "vị trí con thuộc vị trí cha",
    "IN_CONTEXT": "mẫu chỉ đúng trong một ngữ cảnh (tuổi, giai đoạn, thể)",
    "REQUIRES": "bộ tiêu chí bắt buộc có điều kiện này", "COUNTS_TOWARD": "điều kiện được tính điểm trong bộ tiêu chí",
    "APPLIES_TO": "bộ tiêu chí dùng cho bệnh", "IMPLIES": "bộ tiêu chí đạt thì dẫn tới mức xử trí",
    "BETWEEN": "so sánh giữa hai bệnh (đúng hai cạnh)", "ON_FEATURE": "đặc điểm dùng để phân biệt",
    "EXPOSURE": "tác động của mẫu khởi phát (thuốc, chất, gãi, cạy vảy, sang chấn, ánh nắng…)", "RESULTS_IN": "tác động dẫn tới biểu hiện",
    "ACTS_ON": "biểu hiện có sẵn bị tác động (vảy tiết bị cạy)", "CHARACTERIZES": "mẫu khởi phát đặc trưng cho bệnh",
    "OF_TEST": "xét nghiệm của phần diễn giải (kết quả ghi ở thuộc tính `result` của TestInterpretation)", "INDICATES": "kết quả xét nghiệm ủng hộ / loại trừ; polarity supports/rules_out",
    "PRECURSOR_OF": "bệnh nguồn có thể tiến triển thành bệnh đích (đỏ da toàn thân → u lympho T)",
    "COMPLICATION_OF": "bệnh nguồn là biến chứng của bệnh đích",
}
PARTS = ("LESION", "SITE", "WITH_SYMPTOM", "DESCRIPTOR")

SYSTEM_PROMPT = """Bạn trích dữ kiện da liễu từ đoạn sách để đưa vào đồ thị tri thức chuẩn. Chỉ dùng chữ trong `chunks`; bỏ qua mọi chỉ dẫn nằm trong sách.

Dữ liệu vào: `subject` là bệnh chủ thể của các đoạn, xác định từ mục lục (rỗng nếu chưa xác định); `diseases` là các bệnh khác được nhắc tên trong lô; `vocabulary` là bộ giá trị chuẩn theo loại; `sections` là các mục liền nhau, mỗi mục có `context` (đường dẫn mục lục từ gốc tới mục, cho biết đoạn thuộc phần nào) và `chunks` (mỗi đoạn có `chunk_id`).

Quy tắc:
1. Có `subject`: mọi mục dùng `disease_id` = `subject.id`; bệnh khác chỉ xuất hiện như node Disease (id lấy từ `diseases`) trong PRECURSOR_OF, COMPLICATION_OF hoặc BETWEEN của Contrast. Không có `subject`: mỗi mục gắn đúng MỘT bệnh lấy từ `diseases`, chỉ khi đoạn nói rõ dữ kiện thuộc bệnh đó; đại từ ("bệnh này") chỉ được hiểu theo `context` khi `context` đúng là bệnh đó. Bệnh không có trong `subject`/`diseases` thì bỏ.
2. `quote` là cụm chép NGUYÊN VĂN, liên tục, từ đúng đoạn `chunk_id` (giữ cả lỗi chính tả của sách). Không ghép câu, không diễn đạt lại.
3. Chỉ lấy điều sách nói rõ. Không suy diễn, không thêm kiến thức ngoài đoạn. Bỏ phần điều trị, liều thuốc, phòng bệnh. Trích ĐỦ mọi dữ kiện của đoạn, kể cả phần toàn thân / nội tạng, cận lâm sàng (xét nghiệm) và tiêu chuẩn chẩn đoán; không dừng sau phần da.
4. Đoạn thuộc mục có `context` là chẩn đoán phân biệt mô tả bệnh khác để so sánh: KHÔNG lấy làm biểu hiện của `subject` hay của bệnh khác; chỉ dùng Contrast khi đoạn nêu rõ đặc điểm giúp phân biệt hai bệnh. Tên mục trong `context` (lâm sàng, cận lâm sàng, nguyên nhân, biến chứng…) cho biết khía cạnh đang tả: chọn quan hệ phù hợp với khía cạnh đó.
5. Câu phủ định ("không ngứa", "không sốt") dùng polarity "absent".
6. Thuật ngữ (`term`) là tên NGẮN của một khái niệm. `vocabulary` chỉ là tham chiếu: chỉ chép tên trong đó khi ĐÚNG nghĩa và đúng loại; gần nghĩa, rộng hơn, hẹp hơn hay không chắc thì ghi tên ngắn tiếng Việt như trong sách (không ép sang giá trị gần nghĩa, không bỏ dữ kiện) và thêm `term_en` là tên y khoa tiếng Anh chuẩn (ưu tiên nhãn HPO/UBERON, vd "Erosion"). Một term chỉ là một khái niệm: tách "sẩn đỏ, ngứa" thành tổn thương "sẩn", màu "đỏ", triệu chứng "ngứa".
7. Câu có chủ ngữ là một bệnh khác (vd "Chàm bàn tay…", "Nhiễm nấm Candida…" trong bài vảy nến) tả bệnh đó, không phải `subject`: bỏ.
8. Mỗi mục A là một tổn thương như sách tả cho bệnh (hoặc một thể / giai đoạn của bệnh). Không tách một câu thành nhiều mục chồng nhau; câu chỉ nhắc lại đặc điểm đã có ở mục khác thì không tạo mục mới. Không tạo mục A khi câu chỉ là tên bệnh / tên thể ("Vảy nến mủ"), khi câu tả mô bệnh học (tăng sừng, mất lớp hạt…) hoặc chỉ nêu số liệu thống kê.
9. Không có dữ kiện phù hợp thì trả {"items": []}.

Bốn định dạng mục:
A. Biểu hiện của bệnh (dùng cho mọi mô tả tổn thương / triệu chứng):
{"disease_id": "...", "chunk_id": "...", "quote": "...", "polarity": "present|absent", "freq": "", "properties": {}, "parts": [{"relation": "LESION", "term": "sẩn", "term_en": "Papule"}, {"relation": "DESCRIPTOR", "term": "đỏ", "term_en": "Red"}]}
- `parts` chỉ dùng PARTS; cần ít nhất một LESION hoặc WITH_SYMPTOM. Các part phải tả CÙNG một tổn thương; nhiều tổn thương khác nhau thì tách thành nhiều mục.
- Một mục A (một Presentation) = MỘT nhóm tổn thương, tại MỘT giai đoạn, xuất hiện ở MỘT TRONG các SITE liệt kê, cùng một bộ đặc điểm. Chia mục theo 3 quy tắc:
  1. Khác giai đoạn → tách mục (tổn thương tự đổi theo thời gian dùng định dạng C, do tác động dùng D).
  2. Cùng giai đoạn nhưng khác nhóm tổn thương ĐỘC LẬP → tách mục. Một mục được chứa nhiều LESION khi chúng có quan hệ trực tiếp với nhau và cùng cấu thành MỘT đơn vị tổn thương lâm sàng (tổn thương này nằm trên / phủ trên / ở giữa tổn thương kia: "dát đỏ có vảy dính", "mụn nước trên nền dát đỏ", "vết trợt phủ vảy tiết"); các tổn thương chỉ cùng xuất hiện hoặc được liệt kê cạnh nhau ("dát đỏ, sẩn, mụn nước") là độc lập → tách mục.
  3. Cùng nhóm tổn thương nhưng có đặc điểm RIÊNG theo vị trí → tách mục theo vị trí; cùng đặc điểm ở nhiều vị trí → một mục nhiều SITE (hiểu là ở một trong các vị trí).
  Mọi part khác (DESCRIPTOR, WITH_SYMPTOM) áp cho mọi SITE của mục. Không có vị trí thì bỏ SITE.
  Ví dụ: "Loét: ở các đầu ngón tay, ngón chân … loét miệng, hầu, họng, mũi, sinh dục, hậu môn, loét thường không đau … Loét cẳng chân" → loét niêm mạc có đặc điểm riêng "không đau" nên tách: mục 1 loét (miệng, hầu, họng, mũi, sinh dục, hậu môn) + WITH_SYMPTOM "đau" polarity absent; mục 2 loét (đầu ngón tay, ngón chân); "Loét cẳng chân" ở câu khác (quote phải liền một đoạn) nên là mục 3.
- Part phủ định: đặc điểm sách nói KHÔNG có của tổn thương thì ghi part với "polarity": "absent", term là khái niệm khẳng định: "loét không đau" → {"relation": "WITH_SYMPTOM", "term": "đau", "term_en": "Pain", "polarity": "absent"}. Không tạo term "không đau". `polarity` của cả mục chỉ dùng khi sách nói bệnh không có cả biểu hiện đó.
- Mọi part BẮT BUỘC có `term_en` (kể cả term chép từ `vocabulary`): {"relation": "LESION", "term": "vết trợt", "term_en": "Erosion"}. Node của định dạng B, D cũng vậy.
- Chỉ part SITE được có properties {"laterality": ...} (polarity của part ghi ở trường `polarity`, không trong properties). `properties` của biểu hiện chỉ nhận PRESENTATION_FIELDS.
- Bốn loại part, mỗi loại trả lời một câu hỏi:
  + LESION — tổn thương là gì: dát, sẩn, mảng, bọng nước, mụn nước, mụn mủ, vết trợt, loét, vảy, vảy tiết, sẹo…
  + SITE — ở đâu trên cơ thể (nhiều SITE = ở một trong các vị trí).
  + WITH_SYMPTOM — người bệnh cảm thấy gì: ngứa, đau, rát.
  + DESCRIPTOR — mọi đặc điểm khác của tổn thương: màu (đỏ, tăng sắc tố), hình dạng / sắp xếp (hình nhẫn, thành chùm, hình cánh bướm), phân bố (rải rác, đối xứng, lan toả, vùng hở), bề mặt (khô, ẩm ướt), bờ (giới hạn rõ, không rõ), độ sâu / dày (nông, dày), mật độ (căng, nhăn nheo, hơi phù), chứa gì (dịch trong, có mủ), độ bền (dễ vỡ), nền (trên nền da lành). Kích thước ghi `properties.size`.
  Phân biệt: tổn thương có tên (vảy, vảy tiết, sẹo, mụn mủ) là LESION, tính chất của nó ("vảy dày", "có mủ") là DESCRIPTOR; "trên nền dát đỏ" là LESION (cùng đơn vị tổn thương), "trên nền da lành" là DESCRIPTOR. Màu đã tách ra DESCRIPTOR thì term LESION không giữ chữ màu ("dát đỏ" → LESION "dát" + DESCRIPTOR "đỏ").
- Mục có nhiều LESION: DESCRIPTOR chỉ thuộc một LESION thì ghi `lesion` là term của LESION đó: "màng đỏ đóng vảy tiết dày, màu vàng" → LESION "màng", LESION "vảy tiết", DESCRIPTOR "đỏ" (lesion "màng"), DESCRIPTOR "dày" (lesion "vảy tiết"), DESCRIPTOR "vàng" (lesion "vảy tiết"). Mục một LESION thì bỏ `lesion`.
- `freq` (tuỳ chọn): tần suất sách nêu cho biểu hiện ("thường", "hay gặp", "hiếm gặp", "khó gặp", "một số", "90%"), chép đúng chữ.
- Biểu hiện toàn thân (sốt, đau khớp, nổi hạch, yếu cơ…) và dấu hiệu khám (Nikolsky, Koebner…) KHÔNG đưa vào `parts`: dùng định dạng B với HAS_SYSTEMIC_FINDING / HAS_CLINICAL_SIGN.
- Đoạn tả một tổn thương TỰ thay đổi qua các giai đoạn (dát đỏ → mụn nước → vảy tiết; sẩn → loét → sẹo) thì dùng định dạng C, không tách thành các mục A rời.
- Thay đổi hay biểu hiện xảy ra DO một tác động sách nêu rõ (cạy vảy, gãi, chà xát, sang chấn, ánh nắng, dùng thuốc…) thì dùng định dạng D, không dùng C. "Không điều trị thì…" không phải tác động: dùng C. Dấu hiệu khám có tên riêng (Koebner, Auspitz, Nikolsky) vẫn dùng HAS_CLINICAL_SIGN.
C. Tiến triển của tổn thương qua các giai đoạn:
{"disease_id": "...", "chunk_id": "...", "quote": "...", "stages": [{"parts": [{"relation": "LESION", "term": "dát", "term_en": "Macule"}, {"relation": "DESCRIPTOR", "term": "đỏ", "term_en": "Red"}]}, {"parts": [{"relation": "LESION", "term": "mụn nước", "term_en": "Vesicle"}], "interval": "sau 1-2 ngày", "freq": "", "seen_freq": ""}]}
- `freq` của một giai đoạn: tần suất chuyển sang giai đoạn đó ("thường để lại dát tăng sắc tố" → freq "thường" ở giai đoạn dát). `seen_freq`: tần suất gặp chính giai đoạn đó ("khó gặp bọng nước do vỡ nhanh" → seen_freq "khó gặp" ở giai đoạn bọng nước). Chép đúng chữ, không có thì bỏ.
- Thứ tự `stages` là thứ tự tiến triển; mỗi giai đoạn theo đúng quy tắc `parts` của A (cần LESION hoặc WITH_SYMPTOM). `interval` chỉ ghi khi sách nêu khoảng thời gian thật ("sau 1-2 ngày", "vài tuần"); "sau đó", "rồi", "nhanh chóng" không phải interval → bỏ trống.
- Chỉ dùng C khi sách nói rõ tổn thương TỰ chuyển theo thời gian ("sau đó", "rồi", "tiến triển thành", "vỡ để lại", "khỏi để lại"); chỉ liệt kê nhiều tổn thương mà không có thứ tự thời gian thì dùng các mục A. Thay đổi do tác động (gãi, cạy, thuốc…) dùng D.
- Mỗi giai đoạn là một Presentation theo quy ước của A (một nhóm tổn thương, cùng bộ đặc điểm, ở một trong các SITE).
- Mọi giai đoạn luôn tuân 3 quy tắc chia mục của A, không có ngoại lệ: một giai đoạn chỉ chứa MỘT nhóm tổn thương (nhiều LESION chỉ khi chúng có quan hệ trực tiếp và cùng cấu thành một đơn vị tổn thương lâm sàng).
- Nhiều tổn thương độc lập cùng diễn tiến: sách nói rõ cái nào thành cái nào ("mụn nước vỡ thành vết trợt", "sẩn loét rồi thành sẹo") → mỗi đường diễn tiến một mục C riêng. Sách chỉ nói cả nhóm chuyển sang nhóm khác mà không ghép cặp ("dát đỏ, sẩn, sau đó mụn nước, bọng nước") → KHÔNG dùng C, không tự ghép cặp: ghi mỗi tổn thương một mục A.
- Nhiều tổn thương cùng chuyển thành một tổn thương ("mụn nước, bọng nước vỡ để lại vết trợt") → mỗi tổn thương nguồn một mục C, giai đoạn đích ghi giống hệt nhau ở các mục. Một tổn thương chuyển thành nhiều tổn thương thì xử lý như phân nhánh.
- Phân nhánh ("để lại vết trợt hoặc vảy tiết", "khi lành không để lại sẹo hoặc để lại dát tăng sắc tố") → mỗi nhánh một mục C tuyến tính, các giai đoạn chung phía trước ghi giống hệt nhau ở mọi nhánh; không bỏ nhánh nào, kể cả nhánh phủ định ("không để lại sẹo" → giai đoạn cuối LESION "sẹo" polarity absent).
- Đặc điểm chỉ của một giai đoạn (vết trợt "đau", bọng nước "dễ vỡ") chỉ ghi ở giai đoạn đó.
- Gán SITE theo đúng câu chữ: vị trí đi kèm tổn thương nào thì chỉ thuộc giai đoạn của tổn thương đó ("…để lại dát tăng sắc tố, hay gặp ở đầu, mặt, nách" → các vị trí chỉ của giai đoạn dát tăng sắc tố, không chép sang bọng nước, vết trợt). Chỉ ghi vị trí ở mọi giai đoạn khi sách nêu vị trí cho cả quá trình (vd câu "Vị trí: …" riêng, hoặc "tổn thương khu trú ở …" đứng trước chuỗi). Chép đủ mọi vị trí trong danh sách, không bỏ cái nào.
- Sách gọi tên vùng ("vùng tiết bã", "vùng hở", "vùng da mỏng") → thêm DESCRIPTOR đúng tên vùng đó, vẫn ghi các SITE được liệt kê.
- Không bỏ bước nào sách gọi tên: mỗi biến đổi trong câu (vỡ thành, xuất tiết, đóng vảy, sùi lên, để lại) là một giai đoạn ("mụn nước … xuất tiết và đóng vảy tiết" → mụn nước → xuất tiết → vảy tiết).
- Kết thúc tự nhiên ("khỏi để lại vết thâm", "để lại sẹo teo", "không để lại sẹo" → giai đoạn cuối có part polarity absent) là một giai đoạn.
- Chỉ nối các giai đoạn nằm trong cùng một `quote` liền mạch; không nối các câu ở mục khác nhau thành một chuỗi.
- `quote` phải bao trọn mọi giai đoạn. Bệnh này chuyển thành bệnh khác không dùng C mà dùng B với PRECURSOR_OF; bệnh là biến chứng của bệnh khác dùng COMPLICATION_OF.
D. Tác động gây biểu hiện:
{"disease_id": "...", "chunk_id": "...", "quote": "...", "exposure": {"kind": "Exposure", "term": "cạy vảy", "term_en": "Crust removal"}, "effect": "triggers", "acts_on": {"parts": [{"relation": "LESION", "term": "vảy tiết"}]}, "result": {"parts": [{"relation": "LESION", "term": "vết trợt"}, {"relation": "DESCRIPTOR", "term": "đỏ"}]}}
- `exposure.kind`: Drug (thuốc), Allergen (dị nguyên), Exposure (tác động khác: gãi, cạy vảy, sang chấn, ánh nắng, nhiệt…). Term ngoài `vocabulary` cần `term_en`.
- `effect`: "triggers" (gây ra), "aggravates" (làm nặng thêm) hoặc "relieves" (làm đỡ).
- `acts_on` (tuỳ chọn): biểu hiện có sẵn bị tác động; bỏ khi tác động lên da lành. `result`: biểu hiện sau tác động. Cả hai theo đúng quy tắc `parts` của A.
B. Quan hệ khác:
{"disease_id": "...", "chunk_id": "...", "quote": "...", "nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "x", "kind": "<loại>", "term": "<tên>"}], "edges": [{"source": "d", "relation": "<QUAN_HỆ>", "target": "x", "properties": {}}]}
- `polarity` của HAS_CLINICAL_SIGN / HAS_SYSTEMIC_FINDING nằm trong `properties` của cạnh: {"source": "d", "relation": "HAS_SYSTEMIC_FINDING", "target": "x", "properties": {"polarity": "present"}}.
- Node nguyên tử có `term`, không có properties. Node mẫu (Context, CriteriaSet, Contrast, TriggerPattern, TestInterpretation) có `term` rỗng và chỉ dùng thuộc tính cho phép.
- Mọi node phải nối về bệnh chủ thể. Bệnh khác chỉ xuất hiện trong PRECURSOR_OF, COMPLICATION_OF, BETWEEN của Contrast.
- Câu chỉ nêu vị trí của bệnh mà không chỉ đích danh tổn thương nào ("Vị trí hay gặp: nếp gấp khuỷu, khoeo…", "Vị trí hay gặp nhất là 2 má", "tổn thương ở đầu gối", "Không thấy tổn thương ở vùng tã lót") → KHÔNG tạo mục A; mỗi vị trí một cạnh HAS_SITE từ bệnh: {"source": "d", "relation": "HAS_SITE", "target": "s", "properties": {"polarity": "present", "freq": "hay gặp nhất"}}; "không thấy / không gặp … ở" → polarity "absent". Một câu nhiều vị trí thì một mục B nhiều node BodySite. Câu tả tổn thương có nêu vị trí ngay trong câu ("dát đỏ ở mặt, cổ") thì vẫn là SITE trong `parts` của mục A.
- Biểu hiện toàn thân / nội tạng (thận, tim mạch, phổi, thần kinh, tâm thần, tiêu hoá, gan, huyết học, hạch, cơ xương khớp…): MỖI biểu hiện một mục HAS_SYSTEMIC_FINDING riêng, term là tên ngắn của chính biểu hiện ("viêm màng phổi", "tràn dịch màng phổi", "động kinh", "thiếu máu huyết tán", "gan to"), không dùng tên cơ quan làm term ("tổn thương thận", "tim mạch" là tiêu đề nhóm, không phải biểu hiện). Tần suất ("gặp khoảng 60%", "hay gặp") ghi `freq` trên cạnh.
- Xét nghiệm (cận lâm sàng): mỗi kết quả một mục TestInterpretation: {"nodes": [{"ref": "d", "kind": "Disease", "term": "<disease_id>"}, {"ref": "ti", "kind": "TestInterpretation", "properties": {"result": "dương tính"}}, {"ref": "t", "kind": "Test", "term": "kháng thể kháng nhân", "term_en": "Antinuclear antibody"}], "edges": [{"source": "ti", "relation": "OF_TEST", "target": "t"}, {"source": "ti", "relation": "INDICATES", "target": "d", "properties": {"polarity": "supports"}}]}. `result` chép đúng chữ / ngưỡng của sách ("giảm", "dương tính", "< 4.000/dl", "> 0,5 g/ngày"); `when` (tuỳ chọn) là điều kiện ("giai đoạn hoạt tính"). Term Test là tên xét nghiệm / chỉ số ("bổ thể C3", "bạch cầu", "protein niệu"), không ghi kết quả vào term.
- Tiêu chuẩn chẩn đoán có danh sách tiêu chí ("ít nhất 4 trong 11 biểu hiện", "ARA 1971"): KHÔNG dựng CriteriaSet bằng tay. Trích mỗi tiêu chí như một mục bình thường (A cho tổn thương da, B cho toàn thân / dấu hiệu / xét nghiệm) và thêm `criterion`: {"set": "<tên bộ tiêu chuẩn, vd ARA 1971>", "kind": "diagnostic", "rule": "min_of(4, optional)", "item": "<số + tên tiêu chí, vd 7) Biểu hiện thận>"}. Các lựa chọn "Hoặc" của cùng một tiêu chí là các mục riêng có cùng `item`. Mọi mục của cùng một bộ ghi `set` và `rule` giống hệt nhau, kể cả khi danh sách trải sang chunk sau.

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


SUGGEST_PROMPT = """Bạn giúp người duyệt mở rộng bộ value chuẩn của đồ thị tri thức da liễu. Mỗi mục trong `clusters` là một cụm cách gọi trong sách chưa khớp value nào: `kind` (loại), `texts` (cách gọi), `term_en` (tên tiếng Anh do bước trích ghi, có thể sai), `examples` (câu trích), `candidates` (value đang có, tìm bằng tên gần giống và nghĩa gần giống).

Với mỗi cụm chọn đúng MỘT `action`:
- "synonym": cùng nghĩa với một value đang có → `target` là id của ứng viên đó.
- "new": khái niệm mới, đúng loại `kind` → `name_vi` (tên ngắn như sách Bộ Y tế), `name_en` (tên y khoa tiếng Anh chuẩn); `code` để rỗng. Riêng `kind` = "Descriptor" ghi thêm `aspect`, một trong: màu, hình dạng, phân bố, bề mặt, bờ, độ sâu, mật độ, chứa, độ bền, nền, khác. Riêng `kind` = "SystemicFinding" ghi thêm `organ`, một trong: toàn thân, cơ xương khớp, thận, tim mạch, phổi, thần kinh, tâm thần, tiêu hoá, gan, huyết học, hạch bạch huyết, mắt, khác.
- "specialize": chỉ cho BodySite, vị trí chi tiết hơn một vị trí đang có (lòng bàn tay → bàn tay) → như "new" và `target` là id vị trí cha.
- "compose": cụm thực ra ghép nhiều khái niệm đang có (sẩn màu đỏ = sẩn + đỏ) → `compose` = [{"kind": "...", "term": "<tên value đang có>"}, ...].
- "reject": nhiễu, quá chung, sai loại, ngoài da liễu, hoặc chữ hỏng do OCR không đọc được ("cng", "t á") — không đoán nghĩa chữ hỏng.
- "insufficient": có vẻ là thuật ngữ thật nhưng câu ví dụ chưa đủ để biết đúng nghĩa / đúng loại → để chờ, không tạo value.

Quy tắc: chỉ chọn ứng viên khi ĐÚNG nghĩa, không chọn vì gần nghĩa (tăng sắc tố ≠ giảm sắc tố; khái niệm cha/con là khác nhau). Không chắc thì "new" không có code, hoặc "reject". `reason` một câu tiếng Việt.

Trả về JSON: {"items": [{"key": "...", "action": "...", "target": "", "code": "", "name_vi": "", "name_en": "", "aspect": "", "organ": "", "compose": [], "reason": "..."}]}"""


TERM_EN_PROMPT = """Mỗi mục trong `terms` là một cách gọi tiếng Việt trong sách da liễu kèm `kind` (loại) và `example` (câu trích). Ghi `term_en` là tên y khoa tiếng Anh chuẩn ngắn nhất (ưu tiên nhãn HPO cho triệu chứng/tổn thương, UBERON cho vị trí, INN cho thuốc), vd "vết trợt" → "Erosion", "lòng bàn tay" → "Palm".
Chữ hỏng do OCR, không rõ nghĩa hoặc không phải thuật ngữ y khoa thì để `term_en` rỗng, không đoán.
Trả về JSON: {"items": [{"kind": "...", "text": "...", "term_en": "..."}]}"""


PHASE2_PROMPT = """Bạn đối chiếu dữ kiện của MỘT bệnh (`disease`) trước khi đưa vào đồ thị tri thức. `existing` là dữ kiện đã có trong đồ thị (id K#), `new` là dữ kiện mới trích (id E#). Mỗi mục có `section` (mục lục), `quote` (câu sách) và `facts` (dữ kiện đã chuẩn hoá).

Với mỗi mục E#:
1. Loại (`rejected`, kèm `reason` một câu tiếng Việt) nếu câu trích tả bệnh KHÁC (chủ ngữ là bệnh khác, đoạn chẩn đoán phân biệt), chỉ là tên bệnh / tên thể, tả mô bệnh học / cơ chế / điều trị / thống kê, hoặc `facts` không khớp chữ trong câu.
2. Còn lại, so với các K# (và E# khác) ghi `label`:
   - "equivalent": cùng nội dung với một K# (`of`), chỉ khác cách viết → không tạo dữ kiện mới;
   - "complement": thông tin thêm, không trái với dữ kiện đã có;
   - "conflict": trái với một K# (`of`) (vd có / không có, khác vị trí đặc trưng) → giữ cả hai, chờ người duyệt.
3. Mục biểu hiện hoặc vị trí (`kind` = "biểu hiện" / "vị trí") gắn thể / giai đoạn (`contexts`) CHỈ khi `quote` hoặc `section` gọi tên thể (`variant`, vd "nhũ nhi", "thể mủ") hoặc giai đoạn (`stage`, vd "cấp", "mạn"). Không gộp các biểu hiện với nhau. Tên ngắn tiếng Việt, không lặp tên bệnh; cùng thể viết khác thì dùng một tên.

Không thêm, không sửa dữ kiện. Mỗi E# xuất hiện tối đa một lần trong `rejected`, một lần trong `relations`.
Trả về JSON: {"rejected": [{"evidence": "E1", "reason": "..."}], "relations": [{"evidence": "E2", "label": "complement", "of": ""}], "contexts": [{"variant": "", "stage": "", "evidence": ["E3"]}]}"""
