# Nhánh graph của `hybrid_retrieval`

- **Là gì (từ 2026-11-25, theo graph business):** nhánh thứ ba cạnh semantic và BM25. Tên thực thể của query (Việt/Anh) → node graph
  cùng tên/đồng nghĩa (`normalize_name`, mọi nhãn `graph*`) → đoạn trích `doan_trich` trên các cạnh tri thức chạm node đó →
  BM25 theo chính câu trích lấy 5 chunk ứng viên → giữ chunk **chứa nguyên văn** câu trích (bỏ dấu câu, khoảng trắng, lỗi OCR "ƣ")
  → trộn RRF với hai nhánh kia. Code: `core_prediction_service.get_quotes_for_names` + `find_quote_chunks`, route
  `POST /internal/search/graph`. Chunk do nhánh này gợi ý mang `via_graph: true` (AI giữ cờ này trong `BOOK_FIELDS`).
- **Ý nghĩa:** chunk "do đồ thị gợi ý" luôn là đoạn sách đã có người duyệt làm căn cứ cho tri thức graph; một graph duy nhất cho cả
  xếp hạng và tìm kiếm.
- **Giới hạn:** chỉ có kết quả với thực thể có trong graph (graph nhỏ, vd "eczema" → rỗng). Câu trích vắt qua hai chunk, hoặc sách chưa
  index trong collection hiện tại, thì không khớp (log `[graph] ... không khớp nguyên văn`).
- Neo4j `:7687` vẫn lưu cạnh `source='DOC'` cũ. Route `graph/document-query` đã gỡ khi chuyển hybrid search sang graph.
- Đo trace `text` 25/11: 7/8 lần tra sách có ≥ 1 chunk `via_graph`, đúng mục của ứng viên (chốc tr.8, ghẻ tr.40–41, lang ben tr.43).
