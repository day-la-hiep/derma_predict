# Nhánh graph của `hybrid_retrieval` — đã gỡ (2026-12-09)

- Nhánh thứ ba (`/internal/search/graph`, `get_quotes_for_names`, `find_quote_chunks`, `graph_search`) đã bị gỡ khỏi `run_hybrid`. Hybrid chỉ còn semantic + BM25, trộn RRF rồi rerank.
- **Vì sao:** truy vấn lọc nhãn Neo4j bắt đầu bằng `graph`, nhưng sau khi đổi lược đồ (PR #72) nhãn là `Disease`, `Presentation`, `Lesion`… nên nhánh luôn trả rỗng và không ai phát hiện. Muốn làm lại thì cần bỏ lọc nhãn `graph*` và kiểm trên Neo4j thật.
- Ý tưởng cũ: tên thực thể của câu hỏi → nút cùng tên/đồng nghĩa → câu trích `doan_trich` trên cạnh → BM25 lấy chunk ứng viên → giữ chunk chứa nguyên văn câu trích.
