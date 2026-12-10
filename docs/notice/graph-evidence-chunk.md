# Căn cứ trên cạnh đồ thị và chunk id

- Mỗi cạnh tri thức sách có bốn mảng song song: `sach`, `trang_goc`, `doan_trich`, `chunk_id`.
- `chunk_id` thêm ngày 10/12/2026. Cạnh cũ được điền bằng `python -m app.scripts.backfill_chunk_ids --apply` (lấy từ assertion đã nạp; đã điền đủ 8256 câu trích trên máy dev). Máy khác có graph cũ phải chạy lại lệnh này, nếu không bản nháp báo cáo không có nguồn từ đồ thị.
- `chunk_id` chỉ là của câu trích chính; câu trích thêm sau " … " có thể nằm ở chunk khác.
- Cắt lại chunk một sách làm mã cũ không còn trong Qdrant (log cảnh báo ở `disease_source_service.py`) cho tới khi trích và nạp lại đồ thị.
- Bằng chứng đồ thị ở màn gợi ý bệnh chỉ hiện chữ (câu trích, tên sách, trang), chưa có nút mở PDF; `to_book_evidence` chưa dùng `chunk_id`.
