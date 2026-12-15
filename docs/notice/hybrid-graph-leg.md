# Nhánh graph của `hybrid_retrieval`

- `run_hybrid` có ba nhánh: semantic, BM25, graph. Nhánh graph đi từ tên thực thể của câu hỏi → nút trùng tên/đồng nghĩa → `chunk_id` lưu trên cạnh → payload Qdrant (`POST /internal/graph/search-chunks`).
- `run_hybrid` không chỉ phục vụ chatbot: bước đối chiếu gợi ý bệnh và soạn báo cáo của bác sĩ cũng nhận thêm đoạn từ graph.
- Không trích được thực thể thì không có nhánh graph; nhánh lỗi chỉ ghi log, hai nhánh còn lại vẫn chạy.
- Chưa đo tác dụng. Thử tay 2 câu: graph thêm 10–13 đoạn mà hai nhánh kia không có, nhưng 8 đoạn đầu sau rerank không có đoạn nào chỉ đến từ graph.
- Bản cũ (gỡ 2026-12-09) dò nguyên văn câu trích và lọc nhãn `graph*` nên luôn rỗng mà không ai biết. Đổi lược đồ đồ thị thì phải thử lại trên Neo4j thật.
