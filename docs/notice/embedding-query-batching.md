# Embedding câu tra: async + gộp request (knowledge service)

Code: `knowledge_service/app/infra/embedding_client.py` (`aembed_query`, `aembed_term_queries`).

## Quy tắc
- Đường tra cứu của lượt chat (`/internal/search/semantic`, `/internal/kg/link-candidates`) dùng bản **async**: `httpx.AsyncClient` dùng chung, không còn `httpx.post` đồng bộ chạy trong thread pool.
- Câu tra đến trong cùng cửa sổ **20 ms** được gộp, gửi thành các request **8 câu** song song; câu trùng nhau trong cùng đợt chỉ gửi một lần.
- Pipeline nạp sách, script dựng thuật ngữ, index ca bệnh vẫn dùng bản **đồng bộ** `embed()` (lô 32), không đổi.

## Lý do
- Một lượt `retrieve` của graph v3 bắn 30–60 hybrid search đồng thời. Bản cũ mỗi câu một request đồng bộ trong thread pool (tối đa 20 luồng), mở kết nối mới mỗi lần → xếp hàng: p50 1,5 s nhưng p95 34 s, max 97 s (đo 2026-11-21).
- Đo 40 câu đồng thời (median 4 lần): cũ 45 s; lô 8 = 8,6 s; lô 16 / 32 ≈ 17 s (một request lớn chậm thì cả đợt chờ) → chọn 8.

## Điểm cần lưu ý
- Một request lỗi thì mọi câu tra trong lô đó cùng nhận lỗi (đã chuyển lỗi tới từng câu, không nuốt).
- `AsyncClient` sống cùng tiến trình, gắn với event loop của uvicorn; gọi `aembed_*` từ event loop khác (vd script tự `asyncio.run` nhiều lần trên cùng client) phải tạo `EmbeddingClient` mới.
- Chưa có cache embedding giữa các lượt: cùng câu tra ở lượt sau vẫn gọi lại API (hướng cải tiến tiếp).
