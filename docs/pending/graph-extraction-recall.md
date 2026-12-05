# [Pending] Giữ recall và nối giai đoạn khi trích graph

**Vấn đề.** Sau khi lượt sửa chỉ thấy chunk có mục lỗi (chặn bản trùng, thuật ngữ bịa), sách BYT còn 215 candidate thay vì 294: lượt sửa cũ gửi cả lô vô tình là một lượt trích lần hai, bắt thêm dữ kiện đúng (36 mục chỉ lần 1 có). LLM cũng không nối các giai đoạn của cùng tổn thương bằng `EVOLVES_TO` (vd lupus dạng đĩa: "dát đỏ có vảy…" → "teo ở giữa").

**Luồng đề xuất.**
1. Lượt trích lần hai có chủ đích cho mỗi lô (cùng payload, nhiệt độ khác hoặc nhắc "tìm dữ kiện còn thiếu", kèm danh sách câu đã trích), rồi gộp trùng bằng `drop_duplicate_candidates`.
2. Lượt đối chiếu theo bệnh: gom candidate của một bệnh (không gửi lại chữ), code gộp phần chắc chắn (cùng câu, tập con), LLM đề xuất `EVOLVES_TO` / phát hiện ghép sai; căn cứ của quan hệ mới là các câu trích gốc.

**Câu hỏi cần chốt.** Chi phí thêm (khoảng gấp đôi lượt gọi cho bước 1, khoảng 65 lượt cho bước 2 với BYT); đo bằng bộ đánh giá trong tab "Kết quả chạy BYT" trước khi làm.

**Phụ thuộc.** `extract.py::extract_unit_async`, `book_graph_extraction.py::extract_book`, model (gemma hiện tỷ lệ invalid cao).
