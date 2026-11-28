# Trích graph và duyệt thuật ngữ của tài liệu

Trong `/admin/documents/<id>?view=graph`, bấm **Trích graph** sau khi bước Chia đoạn được duyệt. Worker đọc lại `chunks.jsonl` từ MinIO. SHA-256 của file được kiểm lại trước lúc nạp và lúc áp dụng đề xuất, vì TOC hoặc chunks có thể đã được chạy lại.

- `candidate` qua kiểm tra câu trích, schema và tra ID thì được thử nạp Neo4j ngay. Việc nạp dùng MERGE và giữ bằng chứng cũ. Nếu xung đột polarity với một cạnh đã có, ứng viên hiện ở tab **Lỗi** với lý do nạp thất bại. Đúng schema và đúng ID vẫn có thể đi kèm diễn giải sai nội dung sách.
- `unresolved` vào **Duyệt thuật ngữ**. Màn hình gom theo loại và cách gọi nguyên dấu. Tên Anh gợi ý, fuzzy và embedding chỉ dùng tìm ứng viên. **Chọn value cho tài liệu** sửa ánh xạ của sách này. **Thêm đồng nghĩa vào bộ value** thay đổi từ vựng chung cho các lượt chạy sau.
- `invalid` vào **Lỗi** sau lượt sửa bằng LLM. Có thể mở câu trích và trang nguồn để kiểm tra. Lượt trích lại dùng cache phản hồi đã có theo model và prompt để tập trung gọi model cho các lượt còn thiếu.

Số trang trên hàng là trang bắt đầu của chunk. Nút **Tìm đoạn trích** tìm chữ nguyên văn trong dữ liệu OCR, bỏ qua khác biệt xuống dòng và dò tới cuối chunk nếu cần. Khi không khớp, khung văn bản hiện thông báo để người duyệt đối chiếu.

Job chạy qua `knowledge-worker` trên queue tài liệu. API lưu trạng thái và đề xuất ở `document/<id>/graph/state.json`. Bộ value cập nhật qua giao diện được lưu chung ở `graph/vocabulary.json` trong bucket tài liệu. CLI `rebuild` đọc cả các candidate đã nạp qua API và dữ liệu seed. Khi cả hai cách được sử dụng, bộ value mà GUI đã cập nhật được ưu tiên. Các cạnh đã nạp của phiên bản chunk cũ được lưu trong lịch sử để rebuild lại.

`GRAPH_LLM_CONCURRENCY` mặc định 8. `GRAPH_LLM_TIMEOUT_SECONDS` mặc định 75 giây mỗi lượt HTTP, tối đa một lần retry cho lỗi mạng hoặc đầu ra sai JSON. Nếu draft sai quy tắc, bước trích có thêm một lượt gọi để sửa. ETA trên giao diện ngoại suy từ các lô đã xong và có thể thay đổi nếu một số lô cuối chờ lâu. Worker cần cấu hình cùng Neo4j với API. Đề xuất mã chuẩn dùng catalog đã tạo và index khi có. Việc thêm value mới theo nguồn chuẩn cần các snapshot trong `graph_seed/sources/`.
