# Bảng bệnh chuẩn (disease concepts): tên bệnh thống nhất giữa bộ test, chunk sách, graph, CNN

Bảng: `shared/derma_shared/data/disease_concepts.json` (176 bệnh chuẩn, 2026-11-22). Code: `shared/derma_shared/disease_concepts.py`.
Kiểm và báo cáo: `knowledge_service/app/scripts/build_disease_concepts.py --check` → `archive/core/data_ingest/derma_ontology/output/disease_concepts.report.md`.

## Quy tắc
- **`concept_id` = id một node PrimeKG đại diện** (vd `5083`, viết `disease:5083` trong hệ thống). Định dạng `disease_id` không đổi; node ngoài bảng tự là bệnh chuẩn của chính nó.
- `members`: các node trùng nghĩa gộp vào (obsolete `replaced_by`, locus gen "psoriasis 2", node gộp cùng tên). Mỗi node thuộc tối đa 1 bệnh chuẩn.
- `kind`:
  - `disease`;
  - `variant`: thể lâm sàng, có `parent`;
  - `group`: nhóm như lớp CNN thô Lichen / Tinea / Benign_tumors hay nhãn rộng "photodermatoses". **Nhóm không bao giờ là giả thuyết hay chẩn đoán**: `fuse_scores` bỏ, chunk không gắn nhóm làm primary.
- Nhãn rộng không có node chung (vd "neutrophilic dermatoses") nằm trong `test_labels` của nhiều bệnh. `find_by_name` không dùng nhãn trỏ nhiều bệnh (tránh gán nhầm), `find_by_label` (chấm điểm) thì dùng.

## Mỗi nguồn đi qua bảng ở đâu
| Nguồn | Chỗ | Cách |
|---|---|---|
| Bộ test | `evaluation/dataset/step2_map_labels.py` | Tra `find_by_label` trong bảng rồi tra đích alias bằng `find_by_name`. Nhãn thiếu ID được ghi `not_found`. |
| Chấm điểm | `evaluation/scoring/match.py` | dự đoán `resolve`; đúng = trùng gold **hoặc thể / bệnh con của gold**; `family_hit5` tính thêm bệnh cha |
| Graph | `knowledge_service/graph_seed/graph-values.json` | graph dựng node `Disease` từ bộ value. ID bệnh giữ định dạng `disease:<concept_id>`. |
| Cây nhóm trong graph | `load_graph_vocabulary.py::get_disease_tree` | Khi nạp bộ value, nạp thêm từ bảng: tổ tiên của bệnh trong scope và nút mọi lớp CNN trỏ tới, cùng cạnh `IS_A` con → cha (`nguon = bang_benh`). |
| CNN | `tools/v3/image_analysis.py` | Tra lớp qua `cnn_classes` để lấy ID bệnh chuẩn. |

## Điểm dễ nhầm
- **Bảng do AI kiểm theo MONDO (is_a, synonym, obsolete), ICD-11 và sách trong graph, chưa có bác sĩ duyệt.** `confidence` = `high` khi MONDO xác nhận, `medium` khi chỉ dựa vào nhóm của CNN / dataset hoặc sách. Không gộp khi chỉ giống tên (milia ≠ miliaria, morphea ≠ morpheaform BCC).
- Tên tiếng Việt bỏ dấu trùng từ thường ("chàm" → "chậm", "vảy nến" → "vậy nên"), nên khi gắn chunk chỉ dùng tên tiếng Việt ≥ 3 từ.
- Đổi bảng thì phải chạy lại theo thứ tự:
  1. `--check`;
  2. `evaluation.dataset.build --step 2..5 --keep-selection` (giữ bộ ca, chỉ dựng lại nhãn).

  Search semantic và BM25 lọc theo `eq`, ví dụ `document_id`. Payload và index bệnh trên các chunk đã nạp trước đây có thể vẫn còn trong Qdrant.
- Bước map nhãn chạy offline. Khi dựng lại tập đánh giá, ca có nhãn chỉ từng map được qua Neo4j cũ có thể mất gold ID.
- `ai_service/data/v3/cnn_to_disease.json` đã gộp vào bảng (`cnn_classes`). Vitiligo, DrugEruption, Infestations_Bites trước đây để `null`.
- **10/21 lớp CNN là nhóm** (Bullous, Benign_tumors, SkinCancer, Tinea…), ứng viên graph thì là bệnh cụ thể. Đồng thuận / mâu thuẫn CNN–graph (`cnn_agreement`, `find_cnn_conflicts`) so mã CNN với `disease_id` **và `ancestor_ids`** của ứng viên (knowledge lấy theo `IS_A*1..`); `expand_diseases` với mã nhóm đi xuống bệnh con theo `IS_A*0..`. Nút nhóm / bệnh CNN ngoài scope chỉ là khung cây, không có mẫu biểu hiện riêng và không thành ứng viên (so khớp lọc `disease_kind = 'disease'`).
- Cây nhóm chỉ vào Neo4j khi `load_values` chạy (lúc nạp candidate lên graph hoặc `standard_graph rebuild`). Đổi `parent` / `cnn_classes` trong bảng thì phải nạp lại; cạnh `IS_A` cũ không tự xoá.
