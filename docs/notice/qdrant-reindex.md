# Nạp lại Qdrant (`scripts/reindex_qdrant.py`)

- **Nguồn nạp lại là MinIO/Postgres, không phải Qdrant.** Chunk sách lấy từ `document/<id>/chunks.jsonl`, ca bệnh từ bảng `finalize_reports`; embedding và sparse vector sinh lại từ đó. Payload trong Qdrant không đủ để dựng lại (thiếu ngôn ngữ BM25, ảnh...).
- **Không đổi trạng thái stage.** Với sách, script gọi trực tiếp `stages/step4_index.run` thay vì `begin/execute`, nên stage `index` vẫn `approved`, các bước sau không bị `stale`; tiến độ/nhật ký của bước không ghi vào DB.
- **Embedding chạy xong mới xoá điểm cũ của tài liệu** (logic sẵn có của bước `index`): lỗi mạng/quota không làm mất dữ liệu. Giữa lúc xoá và upsert xong, tài liệu đó tạm thiếu trong kết quả tìm.
- **Đổi model/số chiều hoặc collection thiếu sparse vector → phải đổi tên collection** (`QDRANT_DOCUMENT_COLLECTION`, ví dụ `..._v5`) rồi chạy lại; Qdrant không thêm sparse vector vào collection đã tạo. Script không tự xoá collection cũ, không sửa `.env`.
- **Một mục lỗi không chặn mục khác**; kết thúc in tổng ok/bỏ qua/lỗi, exit code 1 nếu có lỗi. Tài liệu có stage `index` chưa chạy bị bỏ qua.
- **Chưa làm:** không xoá điểm mồ côi (ca đã xoá khỏi DB nhưng còn trong Qdrant).
- Dùng: `make reindex-qdrant [only=documents|finalize-reports] [document=<id>] [dry=1]`; nên chạy `dry=1` trước.

## Andrews và Fitzpatrick đã chuyển khỏi collection tìm kiếm (2026-12-07)

Người dùng chốt không dùng *Andrews Disease Of The Skin* (`1e28b586-…`) và *Fitzpatrick's Color Atlas 8th* (`ec4a7296-…`) làm nguồn. 5.019 chunk của hai sách được **chuyển** từ `derma_document_chunks_v4` sang `derma_document_chunks_v4_excluded` (giữ nguyên vector dense + `bm25` và payload); collection chính còn 1.220 chunk của 3 sách tiếng Việt. Không có bộ lọc trong code: search sạch là do dữ liệu.

- Backup trước khi chuyển: snapshot `derma_document_chunks_v4-6971277937069570-2026-12-07-15-11-24.snapshot` (trong Qdrant và bản tải về `tmp/qdrant-backup/`, sha256 `00dc9d96…5648955`).
- **Bấm "Chạy" bước `index` của hai sách ở `/admin/documents` sẽ nạp lại chunk vào collection chính.** Record `documents`, file MinIO và trạng thái stage vẫn còn nguyên.
- Khôi phục: copy điểm từ `derma_document_chunks_v4_excluded` về lại (cùng point id), hoặc khôi phục snapshot (ghi đè toàn bộ collection).
