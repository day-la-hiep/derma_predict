# Đồ thị tri thức (Neo4j): lược đồ, nạp, khai thác

Một Neo4j duy nhất (`NEO4J_URL`, container `derma-neo4j-kb-business`, bolt `:17688`) chứa đồ thị tri thức và đồ thị theo dõi bệnh nhân.
PrimeKG/DermO (Neo4j cũ `:7687`) không còn trong luồng runtime; chỉ hai script bảo trì `build_derma_ontology` và `build_disease_concepts` còn đọc. Kết quả đồ thị là gợi ý, không phải chẩn đoán.

## 1. Lược đồ (`knowledge_service/app/pipeline/standard_graph/schema.py`, `SCHEMA_VERSION = derma-graph-2`)

- **Nút giá trị (atom):** `Disease`, `Lesion`, `Color`, `Configuration`, `Distribution`, `BodySite`, `Symptom`, `ClinicalSign`, `SystemicFinding`, `Pathogen`, `Drug`, `Test`, `CareLevel`… Mỗi giá trị một nút, `id` dạng `<Loại>:<slug>`; triệu chứng khớp HPO dùng mã `HP:…` làm id. Bệnh có id `disease:<concept_id>`.
- **Nút mẫu (pattern):** `Presentation` (mẫu biểu hiện), `Context`, `CriteriaSet`, `Contrast`, `TriggerPattern`, `TestInterpretation`.
- **Cạnh chính của luồng tiền chẩn đoán:** `Disease -HAS_PRESENTATION-> Presentation`; `Presentation -LESION|COLOR|CONFIGURATION|SITE|DISTRIBUTION|WITH_SYMPTOM-> giá trị`; `BodySite -PART_OF-> BodySite`; `Presentation -IN_CONTEXT-> Context`. Danh mục đầy đủ và kiểu hai đầu: `RELATIONS` trong `schema.py`.
- **Căn cứ trên cạnh:** ba mảng song song `sach`, `trang_goc`, `doan_trich`; id căn cứ băm từ ba giá trị. Một cạnh tích luỹ nhiều căn cứ.
- **Ràng buộc:** `id` duy nhất theo từng nhãn (`ATOM_TYPES | PATTERNS`), không theo tiền tố nhãn.

## 2. Bộ giá trị (chuẩn hoá thuật ngữ)

`knowledge_service/graph_seed/graph-values.json` (máy sinh, không sửa tay) gồm 382 giá trị và 123 bệnh. Sinh bằng `build_graph_values build` từ `vocabulary.json`, `scope-mvp-v1.json` và snapshot nguồn trong `graph_seed/sources/`.

| Loại | Nguồn mã |
|---|---|
| `Disease` | 85 bệnh có mã ICD-10 WHO từ ánh xạ tự động. 38 bệnh còn lại dùng ID nội bộ. |
| `Symptom`, `ClinicalSign`, `SystemicFinding` | HPO |
| `BodySite` | UBERON, cây cha–con `PART_OF` |
| `Lesion`, `Color`, `Configuration`, `Distribution` | ID nội bộ theo bảng thuật ngữ ILDS 2016 (có xref HPO khi đúng khái niệm) |
| `Pathogen` / `Drug` | NCBI Taxonomy / DrugBank |

Mỗi giá trị có `name_vi`, `name_en`, `synonyms`. Tra tên khớp nguyên dấu trước rồi mới dùng khoá bỏ dấu ("mông"/"móng"). Chi tiết: `graph_seed/README.md`.

## 3. Nạp

- **Bộ giá trị + sách đã duyệt (CLI):** `standard_graph rebuild` MERGE bộ giá trị, xoá nút mẫu và cạnh có câu trích, rồi nạp lại mọi candidate `approved` trong `graph_seed/books/*.json` và candidate đã nạp qua API. Đồ thị bệnh nhân không bị chạm.
- **Qua giao diện (tab Graph của tài liệu):** sau khi duyệt bước Chia đoạn, worker đọc `chunks.jsonl`, gom tối đa 3 chunk liền nhau/lô, LLM đề xuất nút, cạnh và câu trích. Hợp lệ (câu trích có trong chunk, đúng schema, tra được id) → nạp ngay; thuật ngữ chưa khớp → Duyệt thuật ngữ; sai → tab Lỗi. Xem [document-graph-review.md](../notice/document-graph-review.md).

## 4. Khai thác (`knowledge_service/app/services/core_prediction_service.py`, route `/internal/graph/*`)

| Route | Việc |
|---|---|
| `match-presentations` | Đối chiếu nhóm biểu hiện của người bệnh với `Presentation`; vị trí khớp qua cây `PART_OF`; trả tối đa 3 bệnh kèm dữ kiện khớp, phần thiếu và căn cứ |
| `expand-diseases` | Mọi mẫu biểu hiện của bệnh ứng viên, để chọn câu hỏi phân biệt |
| `resolve-values`, `vocabulary` | Chuẩn hoá dữ kiện bệnh nhân về id giá trị |
| `/internal/search/graph` | Nhánh đồ thị của tra đoạn sách: tên → nút → câu trích → chunk chứa nguyên văn. **Hiện trả rỗng** vì còn lọc nhãn `graph*` cũ, xem [hybrid-graph-leg.md](../notice/hybrid-graph-leg.md) |

Quy tắc khớp và các điểm dễ nhầm: [graph-patient-prediction.md](../notice/graph-patient-prediction.md). Hiện chỉ chốc, ghẻ và lang ben có `Presentation`.
