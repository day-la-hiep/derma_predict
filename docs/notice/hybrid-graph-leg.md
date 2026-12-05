# Nhánh graph của `hybrid_retrieval`

- **Nhãn graph trên `develop` sau PR #72:** bộ nạp từ vựng và bộ nạp quan hệ dùng nhãn `Disease`, `Presentation`, `Lesion`… Trong `get_quotes_for_names`, cả hai đầu của truy vấn vẫn lọc nhãn bắt đầu bằng `graph`. Với Neo4j dựng chỉ từ lược đồ hiện tại, nhánh tìm đoạn sách trả rỗng và luồng gộp còn semantic và BM25. Luồng so khớp biểu hiện dùng trực tiếp `Disease` và `Presentation`.
- **Là gì (từ 2026-11-25, theo graph business):** nhánh thứ ba cạnh semantic và BM25. Tên thực thể của query (Việt/Anh) → node graph
  cùng tên/đồng nghĩa (`normalize_name`, mọi nhãn `graph*`) → đoạn trích `doan_trich` trên các cạnh tri thức chạm node đó →
  BM25 theo chính câu trích lấy 5 chunk ứng viên → giữ chunk **chứa nguyên văn** câu trích (bỏ dấu câu, khoảng trắng, lỗi OCR "ƣ")
  → trộn RRF với hai nhánh kia. Code: `core_prediction_service.get_quotes_for_names` + `find_quote_chunks`, route
  `POST /internal/search/graph`. Chunk do nhánh này gợi ý mang `via_graph: true` (AI giữ cờ này trong `BOOK_FIELDS`).
- **Ý nghĩa:** chunk "do đồ thị gợi ý" chứa câu trích của một cạnh đã nạp. Ứng viên đáp ứng điều kiện kỹ thuật có thể được nạp tự động qua tác vụ trích.
- **Giới hạn:** chỉ có kết quả với thực thể có trong graph (graph nhỏ, vd "eczema" → rỗng). Câu trích vắt qua hai chunk, hoặc sách chưa
  index trong collection hiện tại, thì không khớp (log `[graph] ... không khớp nguyên văn`).
- Neo4j `:7687` vẫn lưu cạnh `source='DOC'` cũ. Route `graph/document-query` đã gỡ khi chuyển hybrid search sang graph.
- Đo trace `text` 25/11: 7/8 lần tra sách có ≥ 1 chunk `via_graph`, đúng mục của ứng viên (chốc tr.8, ghẻ tr.40–41, lang ben tr.43).
