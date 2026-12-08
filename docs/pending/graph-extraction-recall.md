# [Pending] Giữ recall và nối giai đoạn khi trích graph

**Vấn đề.** Sau khi lượt sửa chỉ thấy chunk có mục lỗi (chặn bản trùng, thuật ngữ bịa), sách BYT còn 215 candidate thay vì 294: lượt sửa cũ gửi cả lô vô tình là một lượt trích lần hai, bắt thêm dữ kiện đúng (36 mục chỉ lần 1 có). LLM cũng không nối các giai đoạn của cùng tổn thương bằng `EVOLVES_TO` (vd lupus dạng đĩa: "dát đỏ có vảy…" → "teo ở giữa").

**Luồng đề xuất.**
1. Lượt trích lần hai có chủ đích cho mỗi lô (cùng payload, nhiệt độ khác hoặc nhắc "tìm dữ kiện còn thiếu", kèm danh sách câu đã trích), rồi gộp trùng bằng `drop_duplicate_candidates`.
2. Lượt đối chiếu theo bệnh: gom candidate của một bệnh (không gửi lại chữ), code gộp phần chắc chắn (cùng câu, tập con), LLM đề xuất `EVOLVES_TO` / phát hiện ghép sai; căn cứ của quan hệ mới là các câu trích gốc.

**Câu hỏi cần chốt.** Chi phí thêm (khoảng gấp đôi lượt gọi cho bước 1, khoảng 65 lượt cho bước 2 với BYT); đo bằng bộ đánh giá trong tab "Kết quả chạy BYT" trước khi làm.

**Phụ thuộc.** `extract.py::extract_unit_async`, `book_graph_extraction.py::extract_book`, model (gemma hiện tỷ lệ invalid cao).

## Bỏ sót cả chunk, lệch giữa các lần chạy (08/12/2026, coi là hạn chế)

Ba lượt trích sạch giáo trình Huế (gốc / lượt 1 / lượt 2 có prompt `more_quotes` + lượt sửa kèm chunk liền trước): chỉ 78 / 68 / 67 trên 171 chunk có mục; nhiều chunk có mục ở lượt này nhưng trống ở lượt khác (c00093: 24 / 0 / 0; c00036–37 phần Isotretinoin: 17 / 15 / 0). Lượt 2 có 21 lần gọi LLM lỗi phải tách lô. Chưa điều tra nguyên nhân (lỗi LLM rồi tách lô, hay đầu ra bị cắt khi lô dài). Hướng xử lý nằm ở luồng đề xuất bên trên (lượt trích lần hai cho mỗi lô), cộng kiểm "chunk có chữ mà không có mục nào" để trích lại riêng chunk đó.

LLM đôi khi đảo vai trò `quote` / `more_quotes`: `quote` là dòng tiêu đề ("6.2.1.1. Imiquimod"), câu chứa dữ kiện nằm trong `more_quotes`. Code chưa kiểm; chứng cứ vẫn đủ chữ nhưng `trang_goc` là trang của dòng tiêu đề.
