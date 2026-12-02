# Module Pipeline số hoá sách giáo khoa (`document_ingest`)

Admin upload PDF ở `/admin/documents`. Knowledge service đọc chữ bằng Mistral OCR, dựng cây mục từ file outline do người soạn upload, cắt chunk theo từng mục, rồi nạp vào Qdrant.
Đồ thị tri thức **không còn là bước của pipeline**: trích từ `chunks.jsonl` qua tab Graph của trang tài liệu (xem [knowledge-graph.md](knowledge-graph.md)).

Chi tiết code, lưu trữ và test: `knowledge_service/app/pipeline/document_ingest/README.md`.

## Các bước

| Bước | Làm gì | LLM | Đầu ra (MinIO `document/<id>/`) |
|---|---|---|---|
| `ingest` Đọc nội dung | Mistral OCR theo lô `chunk_pages` = 20 trang, có checkpoint | không | `pages.jsonl` |
| `toc` Mục lục | Đọc outline upload (`## Tiêu đề  pN`: số `#` = cấp, pN = trang PDF) → cây mục; neo từng tiêu đề vào dòng bắt đầu bằng tiêu đề đó (trang p hoặc p+1, theo thứ tự đọc); độ lệch trang in lấy từ `page_printed`. Mục chưa neo được liệt kê để sửa outline | không | `outline.md`, `toc.auto.json`, `toc.json` |
| `chunks` Chia đoạn | Mỗi dòng thuộc mục gần nhất phía trên; mỗi mục là một vùng (chunk không vượt qua tiêu đề nào); mục dài cắt theo `max_tokens` = 400 (ước lượng); chữ riêng của mục cha thành chunk riêng; không gộp mục ngắn, chỉ gắn cờ soát | không | `chunks.jsonl`, `review/chunks.json` |
| `index` Lưu vào kho | Embedding `qwen/qwen3-embedding-8b` (4096 chiều) + sparse `bm25`; thay toàn bộ point cũ của tài liệu | không | `index.json`, point trong `derma_document_chunks_v4` |

- Phụ thuộc: `toc` ← `ingest`; `chunks` ← `ingest`, `toc`; `index` ← `chunks` (`app/models/document_stage.py::STAGES`).
- Trạng thái: `not_started → running → pending_review → approved`; `failed`/`cancelled`; `stale` khi bước phía trước chạy lại.
- API ghi `running` rồi publish `document_ingest_queue`; `knowledge-worker` chạy bước. FE poll `GET /api/v1/admin/documents/documents/{id}`.

## Lưu ý
- Outline: soạn một lần cho mỗi sách, upload ở hộp thoại chạy bước Mục lục (`PUT /documents/{id}/outline`). Xem [toc-outline.md](../notice/toc-outline.md).
- Mistral OCR là API ngoài, tính tiền theo trang; PDF rời khỏi hệ thống ở bước này. Xem [mistral-ocr.md](../notice/mistral-ocr.md).
- BM25 (`app/infra/bm25/`): luôn chế độ `mixed`: tách từ ghép tiếng Việt (underthesea, giữ cả từ ghép lẫn âm tiết), bỏ stopword nhưng giữ phủ định và đơn vị liều, stem từ ASCII (Snowball), thêm token bỏ dấu (trọng số 0,3 phía câu hỏi). TF tính lúc nạp với k1 = 1,2, b = 0,75, độ dài trung bình cố định 256; IDF do Qdrant tính. Đổi tokenizer thì phải chạy lại `index`.
- Đổi model embedding hoặc số chiều thì phải đổi tên collection. Xem [qdrant-reindex.md](../notice/qdrant-reindex.md).
