# [Pending] Đồ thị bệnh → tổn thương → descriptor, và quy ước lại bộ thuật ngữ

Chốt hướng ngày 11/12/2026; chốt schema (12 node, 15 quan hệ) ngày 13/12/2026. Đã cài phần trích, nạp Neo4j và đường đi chấm điểm ngày 13/12/2026 và chạy lại ba sách từ bộ khởi tạo ILDS + ICD-11; cách chấm mới (bước 5) chưa làm.

## Vấn đề

- Một câu sách thành một node `Presentation`: tổ hợp nhiều, khó rà, khó biết bệnh đang thiếu hay thừa gì.
- Điểm cộng theo mọi node khớp: một vị trí được tính nhiều lần qua `PART_OF`, bệnh viết nhiều có lợi.
- Tên ghép (`Dát đỏ`) không khớp lời tả tách rời (`Dát` + `Đỏ`).
- Câu trích bị loại vì OCR sai dấu (sách BYT: 274 câu lỗi, trong đó 33 câu do sai dấu), gồm câu tả điển hình của lichen phẳng và nhiều câu của hạt cơm.

## Schema

```
Chấm điểm
(Disease)-[:HAS_LESION]->(DiseaseLesion)-[:OF_TYPE]->(Lesion)
(DiseaseLesion)-[:HAS_DESCRIPTOR]->(Descriptor)          màu, bề mặt, bờ, hình dạng, mật độ, độ sâu, độ bền, chứa, nền, khác
(Disease)-[:HAS_DESCRIPTOR]->(Descriptor)                aspect "phân bố", hoặc câu không nhắc tổn thương nào
(Disease)-[:HAS_SITE]->(BodySite)
(Disease)-[:HAS_SYMPTOM]->(Symptom)
(Disease)-[:TRIGGERED_BY {effect}]->(Exposure | Drug)    effect: khởi phát / nặng thêm / làm đỡ

Tra cứu, không cộng điểm
(Disease)-[:DIFFERENTIAL_OF {feature}]->(Disease)
(Drug)-[:TREATS {polarity: indicated | contraindicated}]->(Disease)
(Disease)-[:WORKUP {recommend, when, purpose}]->(Test)
(TestInterpretation {result, when})-[:OF_TEST]->(Test)
(TestInterpretation)-[:INDICATES]->(Disease)
(CareAdvice {text, action, topic})-[:ADVISED_FOR]->(Disease)
(Disease)-[:CAUSED_BY]->(Pathogen)

Phân cấp
IS_A: Disease, Lesion, Descriptor, Symptom (cùng loại)
PART_OF: BodySite
```

- 12 node: Disease, DiseaseLesion, Lesion, Descriptor, BodySite, Symptom, Exposure, Drug, Test, TestInterpretation, CareAdvice, Pathogen. Bản trình bày kèm sơ đồ và số liệu: artifact "Schema đồ thị da liễu v3" (https://claude.ai/artifact/X5hcDBxekVTdbhK9gbgBKT).
- `Symptom` gộp `Symptom`, `ClinicalSign`, `SystemicFinding` cũ: mọi biểu hiện không phải tổn thương nhìn thấy trên da (cảm giác người bệnh kể, biểu hiện toàn thân, dấu hiệu khám có tên riêng). Ba loại cũ chỉ khác ở bước gán loại, chấm điểm như nhau. Biến chứng / bệnh kèm (viêm phổi, nhiễm khuẩn huyết) và kết quả xét nghiệm (giảm tiểu cầu) không vào `Symptom`.
- `TriggerPattern` làm phẳng thành `TRIGGERED_BY`; `Allergen` gộp vào `Exposure`.
- Bỏ: `Presentation` (chuyển sang `DiseaseLesion`), `Context` + `IN_CONTEXT` (chỉ gắn `Treatment`), `Treatment` + `USES` (thuốc còn qua `TREATS`; liều, đường dùng, bối cảnh sang RAG), `PRECURSOR_OF` (11 cạnh, khoảng nửa sai chiều hoặc sai nghĩa), `RESULTS_IN`, `TestFinding`, `HAS_DISTRIBUTION`. Tổng 368 cạnh (8%).
- Bỏ thuộc tính cạnh `freq`, `characteristic`, `group`, `severity`, `size`, `number`, `laterality`. Vị trí treo ở bệnh, không gắn từng tổn thương.
- Một cặp (bệnh, tổn thương) là một `DiseaseLesion`. Ước khoảng 547 so với 761 `Presentation` (trước khi tách tên ghép).
- Mọi cạnh tri thức mang `polarity`, `muc_do` (đặc trưng / thường gặp / có thể gặp, được để trống), `sach`, `trang_goc`, `doan_trich`, `status`.
- Mọi `Lesion` (kể cả móng, tóc, niêm mạc) đi qua `HAS_LESION`, không xử lý riêng.

## Nhiều nguồn cùng một dòng

- Gộp thành một cạnh, giữ riêng bằng chứng của từng sách.
- Một đặc điểm tính điểm một lần, không cộng theo số sách.
- Mức độ khác nhau: lấy theo Hướng dẫn Bộ Y tế, người duyệt sửa được.
- Có / không trái nhau: đánh dấu mâu thuẫn, không tính điểm tới khi duyệt (đề xuất, chưa xác nhận).
- Gỡ một sách chỉ gỡ bằng chứng của sách đó. Quyết định duyệt lưu riêng để lần nạp sau không ghi đè.

## Quy tắc chấm (đề xuất)

- Mỗi dữ kiện người bệnh tính một lần, lấy cách khớp tốt nhất.
- Trọng số IDF tính trên bảng bệnh × đặc điểm.
- Descriptor đúng tổn thương: `IDF(descriptor | lesion) = ln((số bệnh có lesion + 1) / (số bệnh có cặp + 1))`, không thấp hơn mức lệch tổn thương. Lệch tổn thương: nửa IDF thường. Giả lập: top-1 46, top-3 53.
- Vị trí: nửa điểm.
- Rộng / hẹp hơn: lấy IDF của khái niệm cha (đếm cả bệnh có khái niệm con). Anh em không tính.
- Đặc điểm người bệnh mà bệnh không có: lúc đầu không trừ (giả lập trừ 0,25 × IDF gần như không đổi, trừ mạnh hơn thì tệ đi).
- Chia cho (số đặc điểm của bệnh)^0.25.
- Sách có mà người bệnh không nhắc: không trừ. Người bệnh nói không có: trừ khi đặc điểm là đặc trưng / thường gặp (chưa đo).

Giả lập trong bộ nhớ trên 75 ca PMC: top-1 34 → 43, top-3 49 → 54. **Các hệ số được chọn trên chính 75 ca này**, chưa tính dữ kiện "không có", chưa tách tên ghép, descriptor của câu nhiều tổn thương gán cho tất cả. Chỉ để định hướng.

## Quy ước bộ thuật ngữ

1. `Lesion` là một loại tổn thương đơn: không kèm màu, tính chất, vị trí, nguyên nhân.
2. `Descriptor` là một tính chất, thuộc đúng một `aspect`.
3. Cụm ghép không là thuật ngữ: ánh xạ bằng `compose` sang các thuật ngữ đơn.
4. Một cách gọi chỉ thuộc một thuật ngữ trong `Lesion` và `Descriptor`.
5. Đồng nghĩa phải cùng nghĩa. Lỗi OCR không phải đồng nghĩa, sửa ở bảng sửa lỗi OCR.
6. Thuật ngữ phải gặp trong ba giáo trình. Bộ vẫn đóng, đổi theo từng đợt có người duyệt.
7. Sửa cho cả bộ, không sửa riêng theo bệnh trong bộ test.

### Cấp thuật ngữ

1. Chỉ `Lesion`, `Descriptor`, `BodySite`, `Symptom` có cha.
2. `Lesion`, `Descriptor`, `Symptom` tối đa hai tầng, quan hệ "là một loại". `BodySite` tối đa ba tầng, quan hệ "là một phần".
3. Gắn cha chỉ khi mọi trường hợp của con đều đúng là cha. "Quầng đỏ" không phải con của "Đỏ" (đỏ ở quanh, không phải tổn thương đỏ).
4. Cha phải là thuật ngữ có trong bộ, không đặt nhóm giả.
5. Màu pha có thể có hai cha ("Đỏ nâu").
6. Không chắc thì không gắn.
7. Cha lưu trong bộ thuật ngữ (hiện cạnh `PART_OF` của vị trí chỉ còn sót trong Neo4j, dựng lại đồ thị là mất).

### Cụm ghép cần tách

| Hiện tại | Thành |
|---|---|
| Dát đỏ | Dát + Đỏ |
| Dát tăng sắc tố, Dát tăng sắc tố sau viêm | Dát + Tăng sắc tố |
| Dát giảm sắc tố | Dát + Giảm sắc tố (thêm Descriptor) |
| Đám tăng sắc tố, Đám da mất sắc tố | Đám + Tăng sắc tố / Mất sắc tố |
| Sẩn viêm | Sẩn + Viêm |
| Sẩn nang lông | Sẩn + Tại và quanh nang lông |
| Dày sừng nang lông | Dày sừng + Tại và quanh nang lông |
| Sẹo lõm | Sẹo + Lõm |
| Đường hầm ghẻ | Đường hầm |
| Thương tổn hình bia bắn / đa cung | Descriptor Hình bia bắn / Đa cung |

### Trùng nghĩa cần gộp

- `Bong vảy`, `Bong vảy da` → `Vảy da`.
- `Lông mi thưa`, `Thưa lông mi`; `Thưa lông mày`, `Rụng lông mày`.

### Một cách gọi thuộc hai thuật ngữ (8 chỗ)

`teo da`, `phù nề`, `phù`, `xuất huyết`, `tăng sừng`, `dày da`, `hoại tử`, `bong vảy`. Mỗi chỗ chọn một loại.

### Thiếu và sai

- Thiếu Descriptor `Đa giác` (sách BYT có, OCR thành "da giác").
- `Đường hầm` có đồng nghĩa "xoang mủ": khác nghĩa, bỏ.

### Symptom (gộp Symptom, ClinicalSign, SystemicFinding)

- Ranh giới duy nhất: nhìn thấy trên da là `Lesion` / `Descriptor`; mọi biểu hiện khác của người bệnh là `Symptom`; biến chứng và kết quả xét nghiệm không vào đồ thị chẩn đoán.
- Bỏ khỏi `Symptom`: biến chứng / bệnh kèm (`Co giật`, `Tràn dịch màng tim`, `Viêm màng ngoài tim`, viêm phổi, nhiễm khuẩn huyết, viêm cầu thận…), kết quả xét nghiệm (`Giảm hồng cầu`, `Thiếu máu do tan máu`, giảm tiểu cầu, giảm bạch cầu).
- Gộp cách viết dấu hiệu có tên: "Nikolsky" / "Dấu hiệu Nikolsky", ba cách viết Koebner. Không cần trọng số riêng: IDF đã cho Nikolsky (≤ 8 bệnh) khoảng 2,4, mệt mỏi (18 bệnh) khoảng 1,7.
- `Rụng tóc` (đang ClinicalSign ở 6 bệnh) chuyển sang `Lesion`; `Rụng tóc không sẹo`, `Khía ngang móng`: xét chuyển sang `Lesion`.
- `Đau rát` và `Cảm giác bỏng rát` (đồng nghĩa có "đau rát da"): gộp.
- Cha chỉ gom thuật ngữ cùng vùng. Đề xuất: `Đau khi giao hợp`, `Đau sau zona` ⊂ `Đau`; `Châm chích`, `Tê` ⊂ `Dị cảm`. Không gắn `Đau khớp` ⊂ `Đau` (người bệnh kể "đau ở tổn thương" sẽ khớp rộng sang đau khớp).
- `Ngứa về đêm` ⊂ `Ngứa`: thêm nếu ba sách có cách gọi này.
- `Da khô` (Symptom) và `Khô` (Descriptor): chọn một.
- Dọn node không có cạnh khi dựng lại: 401/704 SystemicFinding, 44/58 ClinicalSign, 81/87 Exposure, 40/40 Allergen, 101/114 Pathogen (đếm Neo4j 13/12/2026).

### Cần bác sĩ quyết

- `Đám` có phải `Mảng`.
- `Dày da` có gộp vào `Lichen hoá`.
- `Dày sừng`, `Sùi`, `Chàm hóa`, `Hoại tử`, `Xốp bào`, `Á sừng` có là loại tổn thương.
- `Cục` đang gộp "mụn bọc", "u phong"; `Sẹo lõm` gộp "sẹo teo".
- `Phát ban`, `Thương tổn nhiễm sắc`, `Bội nhiễm`: đề xuất bỏ khỏi `Lesion`.

## Kế hoạch

| Bước | Việc | Xong khi |
|---|---|---|
| 0 | Sao lưu Neo4j và trạng thái trích trên MinIO | Khôi phục thử được. **Xong 13/12**: `deploy/internal_data/backups/20261213-schema-v3/` (README có lệnh khôi phục; load thử khớp 5.235 node, 4.469 cạnh) |
| 1 | Xuất bảng ánh xạ cũ → mới của `Lesion`, `Descriptor`, nhóm triệu chứng, `Exposure` kèm số câu bị ảnh hưởng | Người dùng / bác sĩ duyệt bảng. **Bản nháp 13/12**: `knowledge_service/graph_seed/schema-v3-mapping.json` (708 mục, 351 thay đổi, 45 cần duyệt; 391/2.543 câu bị ảnh hưởng, 200 câu bị loại vì chỉ còn bệnh, phần lớn là biến chứng / xét nghiệm). Trang duyệt: artifact "Ánh xạ thuật ngữ schema v3"; script sinh ở `tmp/schema_v3/` |
| 2 | Áp ánh xạ vào bộ thuật ngữ và các câu đã trích (không gọi lại LLM) | **Thay 13/12**: không áp ánh xạ mà trích lại từ đầu với bộ khởi tạo `graph_seed/initial-vocabulary.json` (ILDS 142 + 40 vùng ICD-11); bảng ánh xạ chỉ còn để tham khảo |
| 3 | Sửa lỗi OCR đã biết, kiểm lại câu bị loại | Câu lichen phẳng, hạt cơm vào hàng chờ duyệt |
| 4 | Dựng đồ thị mới song song, giữ `Presentation` | Mỗi bệnh xem được một bảng |
| 5 | Cài cách chấm mới, chạy 75 ca, so với cũ | Có bảng so sánh |
| 6 | Chuyển `ai_service`, FE, `expand_diseases` sang cấu trúc mới, bỏ `Presentation`; `core_prediction_service.py`: `trigger` đổi sang `TRIGGERED_BY`, bỏ `related_disease` (`PRECURSOR_OF`), bỏ vai trò `CONTEXT`, `TEST_FINDING` của intake | **Phần lớn xong 13/12**: `DiseaseLesion` thay `Presentation` trong `load_presentation_rows` / `expand_diseases` (hợp đồng `PresentationMatch` giữ nguyên), đường đi `site`, `symptom`, `descriptor`, `pathogen`, `trigger`; FE form và trang duyệt graph đổi loại. Còn: `ai_service` vẫn gửi vai trò `TEST_FINDING` (không còn nhãn nào để khớp) |
| 7 | Đóng băng, chạy một lần trên bộ ca mới chưa ai xem | Số liệu cho báo cáo |
| 8 | Cập nhật báo cáo và `docs/notice/` | |

## Câu hỏi còn mở

- Ai duyệt phần y khoa ở bước 1, và có kịp không. Nếu không có bác sĩ: giữ nguyên các mục "cần bác sĩ quyết", ghi vào hạn chế.
- Có làm bước 7 kịp không. Nếu không, ghi rõ trong báo cáo rằng quy tắc được chỉnh trên bộ 75 ca.

## Liên quan

Thay quy ước "một câu một node `Presentation`" (08/12/2026). Gộp theo (bệnh, tổn thương) từng bị bỏ ngày đó, nay làm lại theo cấu trúc trên.
