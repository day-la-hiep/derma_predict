# Bộ thuật ngữ chung — bản dựng 1

`terms.json`: danh mục đóng, dựng từ snapshot vocabulary hiện có; Lesion/Descriptor chỉ lấy ILDS. `review.json`: số lượng, sửa phân loại, ID bị loại khỏi bản dựng và mục cần rà soát. Không xoá dữ liệu MinIO hoặc sửa ID trên graph đang chạy.

Mỗi mục có ID, kind, tên Việt/Anh, synonyms, search_terms, định nghĩa, references, parent_id, aspect, status, review_notes và legacy_ids. `search_terms` hiện được khởi tạo từ tên và synonym; chưa có mở rộng bằng LLM. Tên Việt đang là tiếng Anh trong nguồn cũ vẫn giữ nguyên, không giả làm bản dịch đã duyệt.

- `active`: có định nghĩa dạng text và qua các kiểm tra phân loại đã cài; không đồng nghĩa bác sĩ đã duyệt toàn bộ.
- `needs_review`: thiếu định nghĩa hoặc có nghi vấn phân loại. Không trả cho LLM chọn tự động. ILDS có locator nhưng thiếu định nghĩa dạng text vẫn chờ bổ sung; không tự bịa định nghĩa.
- Các sửa loại dùng ID mới và giữ `legacy_ids`; không đổi âm thầm ID của node cũ.
- HPO/SNOMED là nguồn tham chiếu, không quyết định mục phải là Symptom.

Từ 08/12/2026, đây là snapshot nghiên cứu lưu để đối chiếu, không được app đọc. Đã bỏ API `/vocabulary/common/search`, module reader/search và script `build_common_vocabulary` vì form/pipeline dùng Controlled Vocabulary hiện hành. Không xoá `terms.json` hoặc `review.json`, không chuyển snapshot này thành nguồn dữ liệu đang dùng.

Bản này chưa thay vocabulary active của form và pipeline. Luồng đề xuất cũ vẫn tồn tại cho đến khi chuyển pipeline sang catalog đóng. Chưa triển khai LLM tạo search_terms, đọc ứng viên và trả exact/broader/unmapped; chưa thêm detail_text trên assertion. Cần bổ sung định nghĩa và rà soát review.json trước khi thay thế toàn bộ. Không dùng lệnh init-values merge bản này vì chưa chuyển các tham chiếu graph cũ.
