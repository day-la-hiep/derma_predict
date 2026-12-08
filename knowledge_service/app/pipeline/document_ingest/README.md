# pipeline/document_ingest — sách giáo khoa → đoạn nội dung theo mục lục

Pipeline số hoá sách: lấy khung **chương → bệnh → mục con** (kèm trang PDF) từ **file outline** do người soạn upload,
rồi chunk tự do trong khung đó. Mỗi chunk mang metadata của mục chứa nó.

```
PDF → ingest (chữ từng trang) → toc (outline upload, neo vào dòng tiêu đề) → chunks (mỗi mục một vùng) → index (Qdrant)
```

Graph tri thức không phải bước của pipeline: dựng từ `chunks.jsonl` bằng `standard_graph run-book` + `standard_graph rebuild` (`graph_seed/README.md`).

| Bước | Module | Ra (trong MinIO `document/<document>/`) | LLM |
|---|---|---|---|
| ingest | `stages/step1_ingest.py` | `pages.jsonl` | không |
| toc | `stages/step2_toc.py` (`read_outline`) + `mapping.py` (`build_outline_toc`) | `outline.md` (upload), `toc.auto.json`, `toc.json` (đã neo + độ lệch) | không |
| chunks | `stages/step3_chunks.py` | `chunks.jsonl`, `review/chunks.json` | không |
| index | `stages/step4_index.py` (+ `DocumentService`) | `index.json` + các point trong Qdrant | không (embedding qua OpenRouter) |
- `toc` phụ thuộc `ingest`: neo outline vào `pages.jsonl`; neo được tính lại ngay trước khi chunk. Mục lục cũ do LLM đọc (`pages_source` llm/user)
  vẫn dựng lại bằng đường độ lệch + neo cũ và override của người duyệt. Chi tiết: `docs/notice/toc-outline.md`.
- Không chắc thì báo, không đoán im lặng: `suspect` (số trang không tăng dần), `out_of_range`, `anchored=false` → chunk `boundary`.
- Outline sửa bằng cách upload lại file; đổi khung không phải OCR lại.
- Giới hạn: chỉ có những mục mà outline liệt kê; một độ lệch duy nhất cho cả sách; mỗi sách cần người soạn outline.

## Cách chạy

Không có CLI: dùng giao diện `/admin/documents` (hoặc gọi thẳng API `/api/v1/admin/documents/*`). API chỉ kiểm tra điều kiện, ghi
`running` rồi publish `document_ingest_queue`; **Ingest Worker** (`make knowledge-worker`, `app/workers/document_ingest_worker.py`) chạy bước
(mỗi lần một bước, trong thread), giao diện poll trạng thái; nút Dừng đặt cờ Redis, bước dừng ở điểm kiểm tra gần nhất.
Worker khởi động lại thì các bước còn `running` từ lần trước được đánh dấu `failed` và làm lại được (bước đọc nội dung có điểm lưu nên không
phải đọc lại các trang đã xong). Cần MinIO, Redis, RabbitMQ, Postgres, Qdrant đang chạy.

## Chỗ đặt code

`pipeline/` chỉ tập trung vào **logic xử lý/biến đổi dữ liệu** (đọc chữ, đọc mục lục, đối chiếu số trang, chia đoạn, cấu hình sách). Phần còn lại
nằm ở `app/`:

| Việc | Nơi đặt |
|---|---|
| Client + capability generic: MinIO (`MinioClient`), Qdrant (`QdrantVectorClient`), Redis + khoá phân tán (`RedisClient`), LLM trả JSON (`LLMClient`), Mistral OCR (`MistralOcrClient`), embedding (`EmbeddingClient`) | `app/infra/*_client.py` |
| Nghiệp vụ sách trên client generic: CRUD sách, cài đặt, mục lục, chunk, ảnh trang, nhật ký, profile; chunk trong Qdrant (`DocumentService`) | `app/services/document_service.py` |
| Truy cập dữ liệu sách: `DocumentRepository`, các bước + phụ thuộc, trạng thái, override, nhật ký, xoá sách | `app/repositories/document_repository.py` |
| Chạy từng bước: đọc/ghi MinIO, kiểm tra LLM/Mistral/embedding, gọi hàm thuần (bước async: OCR và embedding chạy song song) (`DocumentStageRunner`, `StageRunState`) | `app/services/document_stage_runner.py` |
| Điều khiển pipeline (`DocumentIngestPipelineService`: kiểm tra, ghi `running` + publish queue, chạy bước, dừng, duyệt, áp lại override; bảng dispatch `_runners`/`_reappliers`) | `app/services/document_ingest_pipeline_service.py` |
| Tiến trình chạy bước (consume `document_ingest_queue`) | `app/workers/document_ingest_worker.py` |
| API / DTO | `app/controller/document_controller.py`, `app/dto/api.py` |
| **Tạo/giữ/đóng mọi instance** ở trên (`get_document_service()`, `get_document_ingest_pipeline_service()`...) | `app/controller/deps.py` |
| Schema cấu hình sách (`Profile`, Pydantic) | `app/models/document_profile.py` |
| MinIO giả cho test | `tests/memory_infra.py` |

`DocumentStageRunner` nhận client qua constructor; mỗi hàm `run_*` đọc đầu vào từ MinIO, gọi **hàm thuần** trong `stages/` rồi ghi đầu ra. Hàm thuần nhận dữ liệu thường
(hoặc model trong `types.py`), trả dữ liệu, báo tiến độ/nhật ký qua hai callback `on_progress(done, total, message)` và `on_log(message)`; dừng = callback ném `StageCancelled`.
Test gọi thẳng hàm thuần (`tests/test_pure_stages.py`, không cần dịch vụ nào) và chạy cả luồng qua service bằng `MemoryMinio` + SQLite file tạm (thay Postgres) + `QdrantClient(":memory:")` + embedding giả.

Trong `pipeline/document_ingest/`: `stages/` (step1_ingest `extract_pages`, step2_toc `read_outline`, step3_chunks `cut_chunks`, step4_index `embed_chunks`),
`mapping.py` (độ lệch + neo, `build_toc`, `build_tree`), `types.py` (model dữ liệu giữa các hàm: `PageRow`, `TocEntry`, `TocAuto`, `TocDoc`, `TocNode`... mọi field có `description`), `textutil.py`, `profile.py` (cấu hình sách mặc định).

## Lưu trữ (không còn workspace trên đĩa)

Mọi thứ nằm trong **MinIO**, bucket `MINIO_DOCUMENTS_BUCKET` (mặc định `derma-documents`), dưới `document/<document_id>/`: `source.pdf`, `page_img/p<N>.png`,
`pages.jsonl`, `outline.md`, `toc.auto.json`, `toc.json`, `chunks.jsonl`, `index.json`, `review/`, `logs/`, `docling_parts/` (checkpoint OCR Mistral, giữ tên cũ)
(điểm lưu để OCR tiếp tục được). Cache LLM ở `_cache/llm/`. Chunk được embed (`EMBEDDING_MODEL`, mặc định `qwen/qwen3-embedding-8b` qua OpenRouter, 4096 chiều) và nạp vào **Qdrant** collection
`QDRANT_DOCUMENT_COLLECTION` (mặc định `derma_document_chunks_v4`; vector dense + sparse `bm25`, IDF do Qdrant tính — Qdrant không thêm sparse vector vào collection đã tạo nên bản cũ `derma_document_chunks` cần index lại sang collection mới), payload có `document_id`, `toc_path`, trang, `source_pdf`.

Tiền xử lý cho tìm từ khoá (`app/infra/bm25/`): làm sạch chữ OCR (`text_clean`), tách từ ghép tiếng Việt bằng underthesea, bỏ stopword (giữ phủ định và đơn vị liều), stem tiếng Anh bằng Snowball (nltk). Đoạn sách, ca bệnh và câu hỏi đều mã hoá ở chế độ `mixed` (stopword Việt + Anh, tách từ ghép rồi stem từ ASCII), thêm token bỏ dấu `~...` để câu gõ không dấu vẫn khớp. Đổi tokenizer thì phải làm lại bước Lưu vào kho.

- Chỉ knowledge service chạm MinIO/Qdrant; FE chỉ gọi API qua gateway (ảnh trang được service đọc từ MinIO rồi trả về).
- Trạng thái bước nằm ở bảng `document_stages` (Postgres) và override ở `document_overrides`; MinIO không còn `status.json` / `overrides/`. Thư mục tạm chỉ chứa bản sao PDF cho
  pypdf/Mistral OCR (`/tmp/document_ingest_tmp/<document_id>/`, xoá cùng sách; không có job dọn bản sao của sách không bị xoá).
- Xoá sách xoá cả đối tượng MinIO lẫn point Qdrant của sách. Chạy lại bước `index` thay thế toàn bộ point cũ của sách.

Test dùng `MemoryMinio` + SQLite + Qdrant in-memory + embedding giả (không cần dịch vụ nào chạy).

Giao diện: `/admin/documents` (API `/api/v1/admin/documents/*`).
Test: `python -m unittest tests.pipeline.document_ingest.test_document_pipeline tests.pipeline.document_ingest.test_controller tests.pipeline.document_ingest.test_storage_index tests.pipeline.document_ingest.test_text_preprocess tests.pipeline.document_ingest.test_pure_stages` và `tests/test_reindex_qdrant.py`.
