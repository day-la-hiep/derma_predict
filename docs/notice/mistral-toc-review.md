# Kiểm tra mục lục sau Mistral OCR

Qua pilot Fitzpatrick bản 7 (PDF 9–18, ngày 2026-12-06), cần lưu ý:

- Mistral có thể phân loại thanh tiêu đề PART nằm trong thân trang thành header/footer. `build_page_rows` chỉ lấy BODY_LABELS làm text, không lấy footer; header được lưu riêng. Vì vậy chỉ dùng `PageRow.text` hoặc Markdown thân trang sẽ mất một phần hierarchy, dù vẫn đủ số chương. Giữ phản hồi OCR gốc để đối chiếu khi dựng outline.
- `noise_score` coi mẫu chữ thường nối chữ hoa là token lạ. Học vị và tên riêng như PhD, DrPH, McGrath, McLean có thể đẩy điểm nhiễu trên ngưỡng 5%; cần xem token thực tế trước khi kết luận OCR kém.
- Trang mục lục có footer La Mã không được chuyển thành số trang in bởi logic chỉ nhận chữ số. `page_printed` khi đó là fallback; không dùng nó để suy ra offset nội dung sách.
- Số trang trong mục lục là số trang in. `outline.md` hiện yêu cầu `pN` theo trang PDF; phải xác minh mapping trước khi chuyển, kể cả sách ghép hai tập.

Đây là quan sát của pilot, chưa thay đổi hành vi pipeline.
