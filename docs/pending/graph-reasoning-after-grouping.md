# [Pending] Luồng lập luận sau khi gom mẫu theo bệnh

**Vấn đề.** Sau khi gom (xem `docs/notice/document-graph-review.md`, mục 2026-12-04), kho E# của một lượt còn 23–39 (trước 50–130), nhưng còn mấy điểm ở phía chatbot:
- `hybrid_search` thành nguồn lớn nhất (13–15 E#/lượt: 3 chunk × mỗi nhóm tổn thương + mỗi ứng viên).
- Mẫu "đặc điểm chung" gộp 10–20 câu nên `missing` dài 8–18 tên; `render_candidate` liệt kê hết ("Mình còn thiếu thông tin về …"), mọi ứng viên đều `partial`.
- `contextual` gần như luôn đúng (mẫu có Context) nên câu "Mô tả trong tài liệu còn phụ thuộc vào hoàn cảnh áp dụng" lặp ở mọi ứng viên; nên hiện tên nhóm (`graph_presentation_name`, vd "nhũ nhi · cấp") thay vào.
- `graph_expand` vẫn đổ mọi mẫu (đã ít) của ứng viên; có thể chỉ giữ mẫu có ít nhất một thành phần trùng dữ kiện người bệnh.

**Luồng đề xuất.** Giới hạn `missing` hiển thị (vài thành phần đặc hiệu nhất theo IDF), hiện tên nhóm thay cho cờ `contextual`, giảm `BOOK_TOP` hoặc chỉ tra sách theo ứng viên, lọc `graph_expand` theo thành phần trùng.

**Câu hỏi cần chốt.** Có giữ tra sách theo từng nhóm tổn thương không (trùng phần lớn với tra theo ứng viên)? `missing` dùng để hỏi thêm người bệnh: chọn thành phần nào để hỏi?

**Phụ thuộc.** `ai_service/app/graph/v3/{gather,label,core_predict,deliberate}.py`, `knowledge_service/app/services/core_prediction_service.py`.
