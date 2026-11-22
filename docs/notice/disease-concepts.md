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
| Bộ test | `evaluation/dataset/step2_map_labels.py` | `find_by_label` trước; nhãn ngoài bảng mới tra tên gần đúng qua knowledge (`via=lookup`, có cảnh báo) |
| Chấm điểm | `evaluation/scoring/match.py` | dự đoán `resolve`; đúng = trùng gold **hoặc thể / bệnh con của gold**; `family_hit5` tính thêm bệnh cha |
| Chunk sách | `knowledge_service/app/scripts/tag_chunk_diseases.py` | tên trong bảng (en + vi ≥ 3 từ) ghi đè tên tra MONDO; mọi id `resolve`; payload Qdrant chứa concept id |
| Tìm chunk theo bệnh | `tools/v3/guideline_search.get_search_ids` | bệnh + thể con; thể con + bệnh cha; nhóm → các con |
| Graph | `knowledge_graph_service.get_disease_profiles` | concept → mọi member, gộp cạnh, bỏ phenotype trùng |
| CNN | `tools/v3/image_analysis.py` + `graph/v3/hypothesis.get_cnn_signals` | lớp → `cnn_classes`; lớp nhóm chia `prob × 0.5` cho tối đa 4 con theo thứ tự trong bảng (chưa đo) |
| Gộp giả thuyết / LLM đề xuất | `tools/v3/fuse_scores.py`, `propose_more.py` | `resolve` mọi nguồn trước khi cộng điểm; tên LLM tra `find_by_name` trước knowledge |

## Điểm dễ nhầm
- **Bảng do AI kiểm theo MONDO (is_a, synonym, obsolete), ICD-11 và sách trong KB, chưa có bác sĩ duyệt.** `confidence` = `high` khi MONDO xác nhận, `medium` khi chỉ dựa vào nhóm của CNN / dataset hoặc sách. Không gộp khi chỉ giống tên (milia ≠ miliaria, morphea ≠ morpheaform BCC).
- Tên tiếng Việt bỏ dấu trùng từ thường ("chàm" → "chậm", "vảy nến" → "vậy nên"), nên khi gắn chunk chỉ dùng tên tiếng Việt ≥ 3 từ.
- Đổi bảng thì phải chạy lại theo thứ tự:
  1. `--check`;
  2. `tag_chunk_diseases` (ghi payload Qdrant và `book_mentions` Neo4j theo concept);
  3. `evaluation.dataset.build --step 2..5 --keep-selection` (giữ bộ ca, chỉ dựng lại nhãn).

  Code lọc chunk theo concept chỉ đúng khi payload đã được tag bằng bảng hiện tại.
- `book_mentions` chỉ ghi lên node đại diện; node member khác không còn số này.
- Payload trước khi chuyển sang concept được lưu ngoài repo, không có trong git. Muốn quay lại thì chạy `tag_chunk_diseases` ở commit cũ.
- `ai_service/data/v3/cnn_to_disease.json` đã gộp vào bảng (`cnn_classes`). Vitiligo, DrugEruption, Infestations_Bites trước đây để `null`.
