# [Lưu ý] Reference Vocabulary (tra cứu thuật ngữ chuẩn)

Chi tiết: `knowledge_service/graph_seed/reference/README.md`.

- **`catalog.jsonl` đã gỡ (2026-12-06).** Lệnh `build_graph_values catalog`, `read_catalog` và tham số `catalog` của `get_term_rows` / `index_terms` / `suggest_terms` / `apply_suggestions` không còn. Luồng v2 vốn luôn truyền catalog rỗng nên hành vi không đổi; Qdrant `derma_graph_terms` vẫn chỉ chứa value đang dùng.
- **Reference đã nối vào đề xuất thuật ngữ (chỉ so chữ).** `suggest_terms` thêm tối đa 5 mục Reference (`active=false`) vào ứng viên mỗi cụm; value mới chọn mã thì `standard_ids` = mã đó, `source` = tên nguồn (vd `SNOMED_VN`). Mã `ambiguous` bị `check_suggestion` chặn. Tên tiếng Anh của value phải trùng tên mục đã chọn.
- **`terms.jsonl` không có trong image/commit.** Máy chạy knowledge-worker và knowledge phải chạy `build_reference build` (cần file nguồn trong `graph_seed/sources/`); thiếu thì bước đề xuất bỏ qua Reference kèm cảnh báo. API tra Reference riêng đã bỏ ngày 08/12/2026 vì không có consumer.
- **Nạp một lần mỗi tiến trình** (~5 giây, vài trăm MB RAM): lần đề xuất thuật ngữ đầu chậm; build lại `terms.jsonl` phải khởi động lại service/worker mới thấy.
- **Reference không phải bộ value.** Không dùng dòng Reference làm node graph hay giá trị ô nhập khi chưa qua Canonical (evidence + bác sĩ duyệt).
- **Chỉ nguồn chuẩn.** Evidence tên / định nghĩa / tương đương Anh–Việt lấy từ SNOMED VN, ILDS, HPO, UBERON…; không lấy từ sách đã nạp. Thiếu tên Việt chuẩn thì bác sĩ duyệt.
- **SNOMED VN giữ nguyên văn bản Bộ Y tế**, kể cả lỗi chữ và bản dịch chưa hợp da liễu (Papule → "Mụn cóc nhỏ", Vesicle/Blister cùng "Bóng nước"). Tra "sẩn", "mụn nước" bằng tiếng Việt không ra các mã này.
- File SNOMED VN và ILDS PDF có hai bản: `experiments/knowledge_base/` (kho nghiên cứu) và `knowledge_service/graph_seed/sources/` (bản build đọc). Cập nhật nguồn thì sửa ở `graph_seed/sources/` rồi build lại.

- **Nguồn tác nhân:** `build_reference build` đọc `sources/ncbi-taxonomy.json`, thêm các truy vấn có đúng một TaxID thành mục `NCBI Taxonomy` loại `Pathogen`. Nhãn lấy từ tên khoa học trong truy vấn; snapshot không đủ căn cứ để khôi phục toàn bộ phân cấp.
