# [Pending] Người duyệt chọn bệnh chủ thể cho mục chưa tra được

**Vấn đề.** Trích graph tra bệnh chủ thể theo tiêu đề mục (mục gần nhất khớp đúng một bệnh trong `vocabulary.diseases`). Sách BYT: 390/738 chunk có bệnh chủ thể; 31 bệnh chưa tra được vì chưa có trong bộ 121 bệnh (Nhọt, Lao da, Giang mai…), khác cách gọi ("… của Duhring-Brocq", "sùi mào gà sinh dục") hoặc là nhóm bệnh. Các chunk đó quay về cách dò tên trong chữ; nhiều lô bị bỏ qua.

**Luồng đề xuất.** `extract_book` đã trả `unmatched_sections` (mục cấp 2 kèm số chunk). Thêm vào `graph/state.json` ánh xạ `toc node id → disease_id | "none"`; tab Graph hiện danh sách để người duyệt chọn bệnh hoặc đánh dấu "ngoài bộ bệnh" một lần; `find_subject` ưu tiên ánh xạ này trước khi tra tên.

**Câu hỏi cần chốt.** Khoá theo `toc node id` (đổi khi outline đổi) hay theo path tiêu đề; có cho thêm bệnh mới vào bộ bệnh ngay từ màn này không.

**Phụ thuộc.** `book_graph_extraction.py`, `document_graph_service.py`, FE tab Graph.
