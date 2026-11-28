# Bước "Đọc nội dung" chỉ dùng Mistral OCR

## Quy tắc
- Pipeline sách chỉ còn một engine: Mistral OCR (API ngoài, tính tiền theo trang: ~$4/1.000 trang gọi thường, ~$2 khi batch). Docling và pdftotext đã bị xoá (code, thư viện, trường `engine` của profile/API/FE).
- Cần `MISTRAL_API_KEY` trong `knowledge_service/.env` và tài khoản đã bật **API pay-as-you-go** (không bật thì mọi API trả 402 `billing_no_api_budget_configured` dù đã nạp credit).
- Bước Mục lục giờ phụ thuộc bước Đọc nội dung (`STAGES`): chữ trang mục lục chỉ lấy từ `pages.jsonl`, không còn đọc lớp chữ ẩn của PDF.
- Sách lớn nên OCR bằng batch (`app/scripts/mistral_batch_ocr.py submit|collect <id>...`): script ghi sẵn các part vào `docling_parts/` + `key.txt`; sau đó bấm Chạy bước Đọc nội dung thì stage chỉ đọc checkpoint.

## Async
- Worker `await` thẳng `DocumentIngestPipelineService.execute`. Phần chờ mạng chạy song song có giới hạn: OCR `OCR_CONCURRENCY = 4` đợt trang (`step1_ingest.py`), embedding `CONCURRENCY = 4` lô (`step4_index.py`). Phần CPU/thư viện đồng bộ (cắt PDF, giải ảnh, LLM mục lục, chia đoạn, MinIO, Qdrant) chạy bằng `asyncio.to_thread`.
- `run_stage` (test, script) vẫn là hàm đồng bộ, bọc `asyncio.run`. `EmbeddingClient` tạo lại `AsyncClient` khi event loop đổi vì lý do này.
- `asyncio.TaskGroup` gói lỗi vào `ExceptionGroup`; stage bóc lỗi đầu tiên ném lại để service bắt được `StageCancelled`/`StageError`.
- Worker vẫn chạy **từng tài liệu một** (`_one_at_a_time`); async chỉ giúp song song bên trong một bước.

## Điểm cần lưu ý
- Thư mục checkpoint vẫn tên `docling_parts/` (tên cũ) để dùng lại kết quả đã có; key `engine=mistral;model=<MISTRAL_OCR_MODEL>` đổi thì checkpoint bị xoá.
- Chạy stage sau batch **không được đặt option `pages`** và không đổi `chunk_pages`: khoảng trang khác thì tên part không khớp, runner sẽ gọi API thường (giá đầy đủ) cho các khoảng đó.
- Mistral nhận tối đa 1.000 trang/file: script batch tự tách sách dài; gọi thường thì mỗi request chỉ 20 trang nên không bị.
- Profile cũ còn key `engine`, `docling_*`, `layout`... được bỏ qua (`ExtractionConfig` để `extra="ignore"`), không cần migrate.
- `collect` của script batch xoá `docling_parts/` và `figures/` cũ; `pages.jsonl`/`figures.json` cũ chép sang `archive/pre_mistral_<ngày>/document/<id>/` trong bucket.
- Ảnh hình minh hoạ là ảnh Mistral cắt từ ảnh trang nó render (độ phân giải thấp, ~90 dpi với sách scan), không phải ảnh gốc trong PDF.
- Running header đôi khi bị nhận là `title` → thành heading trong `pages.jsonl`.
- Nội dung sách được gửi ra dịch vụ ngoài (Mistral): ghi vào mục Hạn chế của báo cáo.
