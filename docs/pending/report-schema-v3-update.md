# [Pending] Cập nhật báo cáo chương 4–6 theo schema đồ thị v3

Ghi ngày 14/12/2026. Người dùng để làm sau.

## Chỗ báo cáo đang lệch với code

- **Đã làm 14/12:** mục lược đồ Neo4j (4.2.1) theo v3, sơ đồ TikZ và ảnh Neo4j Browser mới. Còn lại: bước trích và nạp, listing Cypher, hình mẫu biểu hiện, mục truy xuất đồ thị, chương 5.

- **Chương 4, phần đồ thị (lược đồ Neo4j, bước 3 trích và nạp):** vẫn tả node `Presentation` và bộ 1.011 thuật ngữ đóng lập từ ba sách. Code (chưa commit) đã sang schema v3: 12 node, 15 quan hệ (`Disease → DiseaseLesion → Lesion/Descriptor`, xem `disease-lesion-schema.md`); bộ khởi tạo ILDS 2016 (142 mục) + 40 vùng ICD-11 + 69 bệnh; LLM đề xuất `synonym` / `new` kèm cha / `reject`, tự áp, ghi `graph/vocabulary-changes.json`; bỏ `compose`.
- **Chương 5, cách chấm:** chấm đi theo cây hai chiều (`get_credited_id`), vị trí chỉ tính một lần ở node sát nhất (`docs/notice/diagnosis-site-scoring.md`, `controlled-vocabulary.md`).
- **Chương 5, mục đánh giá:** đang dùng số v0 trên 70 ca có ảnh (đồ thị 36/46, ghép 40/56 top-1/top-3). Lượt mới nhất trên đồ thị v3 (bộ 74 ca, chọn theo kết quả CNN, 13/12): đồ thị 26/38, CNN 32/49, ghép max 38/46 (`experiments/evaluation/diagnosis/pmc_75/ket_qua_cnn_graph_test_bo_v3.json`). Bộ 74 ca chọn theo CNN nên số CNN thiên lệch, phải ghi rõ nếu dùng.
- **Chương 6:** rà lại theo chương 4–5 sau khi chốt.

## Câu hỏi cần chốt

- Báo cáo tả schema v3 hay giữ bản cũ và đưa v3 vào hướng phát triển.
- Số đánh giá dùng lượt nào, hay đợi chạy lại trên đồ thị cuối (bước 7 của `disease-lesion-schema.md`).
