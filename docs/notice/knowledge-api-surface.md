# [Lưu ý] API đang dùng của knowledge

Rà soát ngày 08/12/2026 dựa trên nơi gọi trong FE, ai, clinical, identity, worker, CLI, script và Makefile. Chỉ tính route ứng dụng, không tính `/docs`, `/redoc` và OpenAPI. Đợt đầu giảm từ 48 xuống 42 endpoint; sau đó bỏ toàn bộ API case và graph bệnh nhân; không đổi bảng, migration, dữ liệu sách, MinIO, Qdrant hoặc Neo4j.

## Endpoint đã bỏ

| Endpoint | Lý do | Phần dọn kèm |
|---|---|---|
| `GET /api/v1/reference/search` | Không có màn hình/client gọi; reconciliation tra Reference bằng hàm Python trực tiếp | Router `reference_api.py`, helper `search_terms`, route gateway `/reference/**` |
| `GET /api/v1/vocabulary/common/search` | Form dùng `/vocabulary/terms`, không dùng common search | Module reader/search `common_vocabulary.py`, DTO `CommonTerm` |
| `POST /api/v1/vocabulary/terms/{term_id}/definitions` | Không có client gọi đường ghi định nghĩa riêng | `DocumentGraphService.add_value_definition`; giữ định nghĩa đã lưu và schema `ValueDefinition` |
| `GET /internal/graph/vocabulary` | Consumer prompt v3 đã bỏ; form hiện dùng Controlled Vocabulary, dự đoán dùng graph match/resolve | `list_vocabulary`, hằng `_PROMPT_ROLES` |
| `POST /internal/search/filtered` | Agent hỏi đáp hiện dùng semantic/BM25, không gọi nhánh lọc pool cũ | `FilteredSearchInput`, `RetrievalService.filtered/fetch`, `RetrievalCorpus.id_key`, Qdrant `retrieve_payloads/scroll_payloads` không còn nơi dùng |
| `GET /api/v1/admin/documents/documents/{document_id}/outline` | UI chỉ upload outline rồi xem cây mục lục qua `/toc` | `DocumentService.get_outline`; giữ `PUT /outline` và `OutlineOutput` |

## Những phần cần giữ dù FE không gọi trực tiếp

- Semantic và BM25 search: AI hỏi đáp/tra tài liệu và sinh bản nháp báo cáo.
- Match presentations, expand diseases, resolve values: màn dự đoán và sinh báo cáo của bác sĩ.
- CRUD tài liệu, settings, stage run/cancel/approve/reapply, page/image, toc, upload outline, chunk/figure/export và 5 route graph tài liệu: frontend quản trị gọi trực tiếp hoặc qua hàm API động.
- Reference loader/search và builder vẫn được reconciliation/CLI dùng. Common catalog cũ chỉ giữ dữ liệu để đối chiếu; đã bỏ API, reader và script builder không có consumer.

`app/dto/api.py` vẫn có consumer cho toàn bộ DTO còn lại. Không sửa entity trong `dto/base`.

## Dọn sâu logic còn sót

- Bỏ `core_prediction_service.resolve_diseases`: không còn consumer, kể cả CLI/script; luồng dự đoán giữ ID bệnh từ graph.
- Bỏ `EmbeddingClient.aembed_term_queries`: không còn nơi gọi; bản sync `embed_term_queries` vẫn phục vụ reconciliation.
- Bỏ `LLMClient.complete_json`: không còn nơi gọi; pipeline giữ `json_session` và các helper/cache còn dùng.
- Bỏ script `build_common_vocabulary.py` và test chỉ kiểm catalog offline đã ngừng dùng. Giữ nguyên các file dữ liệu cũ.
- Các class `DocumentService`, `DocumentGraphService`, `RetrievalService`, logic Reference vẫn có consumer, không xoá cả class.

## Kiểm tra

Có test OpenAPI kiểm các route đã bỏ không còn công bố, `PUT /outline` vẫn tồn tại, các route tra cứu AI vẫn được giữ. Khi thêm consumer mới, không tự khôi phục API cũ chỉ vì còn được nhắc trong ghi chú lịch sử.

## Bỏ graph bệnh nhân

Đã bỏ router `internal_case_api`, `internal_patient_fact_api`, diseases-by-names, service journey/fact, chuẩn hoá fact và onset, repository unmapped cùng DTO case/fact. Clinical/identity không còn client knowledge. Xem [lưu trữ dữ kiện bệnh nhân](patient-fact-graph.md) về dữ liệu chuyển sang hồ sơ và báo cáo.

Controller HTTP nằm trong `knowledge_service/app/controller/`, module dùng hậu tố `_controller.py`; dependency và exception handler nằm cùng package. URL endpoint giữ nguyên. Phần truy xuất chia theo entity chính, mỗi file gồm cả endpoint công khai lẫn `/internal/**` và tự ghi đủ đường dẫn (include không prefix): `chunk_controller.py` (đoạn tri thức: trích dẫn, tìm vector/BM25), `disease_controller.py` (xếp hạng, mở rộng bệnh), `clinical_term_controller.py` (bộ thuật ngữ, kết quả xét nghiệm, chuẩn hoá giá trị). Pipeline sách vẫn ở `document_controller.py`, `document_graph_controller.py`.
