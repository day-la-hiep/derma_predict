# [Pending] Giảm thời gian một lượt của graph v3

> **2026-12-05: luồng này đã bị gỡ khỏi `ai_service`.** Chat bệnh nhân giờ chỉ còn hỏi đáp, xem [chat-qa-flow.md](../notice/chat-qa-flow.md). Phần dưới chỉ giữ để tham khảo lịch sử; code nằm trong git.

Bối cảnh (đo 2026-11-21, run `m2b`, 10 ca, 4 song song, sau khi tối ưu embedding ở knowledge service — xem `docs/notice/embedding-query-batching.md`):
một ca ~255 s, một lượt p50 44 s / p95 217 s. Thời gian gần như toàn bộ là chờ gemma-4-26b qua OpenRouter sinh JSON dài.
Lượt đầu: `build_evidence` ~70 s, `retrieve` ~43 s; lượt cuối: `reflect` ~29 s (có lượt 60 s). Chi tiết số đo: `tmp/plan/eval-v3/04-harness.md` mục 7, 9, 10.

## Đã làm (2026-11-21) — xem `docs/notice/agent-graph-versions.md` mục cache evidence v3
1. **`build_evidence` chạy một đợt**: `app/tools/v3/annotate_guideline.py::_CONCURRENCY = Semaphore(3)` → 6 (lượt đầu 6 bệnh đang chạy 2 đợt). Dự kiến lượt đầu ~70 s → ~35 s.
2. **Chỉ đánh giá cặp mới**: `app/graph/v3/evidence.py::annotation_key` gồm toàn bộ fact + chunk của bệnh, nên thêm một fact là LLM đọc lại hết. Đổi sang nhớ theo cặp (bệnh, chunk, fact — khoá fact gồm cả assertion), chỉ gửi LLM cặp chưa có. Dự kiến lượt giữa / cuối 12–18 s (có lượt 114 s) → vài giây. Cần test: fact bị sửa assertion vẫn được đánh giá lại.

Kết quả đo sau khi làm (ca A chuẩn chạy riêng): cả ca 223 s → 186 s, token output −36%, `reflect` hết phải gọi lại; `build_evidence` lượt đầu 58 → 17 s khi chạy 10 ca song song. Dao động tốc độ OpenRouter (~4 lần) lớn hơn mức cải thiện ở từng ca.

## Đề xuất thêm: tối ưu input / output gửi LLM
- **[Đã làm 2026-11-21] Mã ngắn khi gửi LLM, đổi ngược bằng code**: `chunk_id` thật dài 45 ký tự (`742d810f-...:c00265`), `disease_id` có thể rất dài (`disease:18056_6572_16767_43923_16769_16770`), phenotype `effect/phenotype:200034`. LLM phải chép lại trong output (`annotate_guideline` mỗi mục một lần, `reason_cot` ở `per_disease` / `cites`) → tốn ~20–25 token / mã và hay chép sai (đã có `fix_disease_ids`, retry vì cite sai). Đánh `S1…`, `D1…`, `K1…` lúc render input, map về mã thật trước `validate_annotations` / `verify_claims`.
- **Chuẩn hoá chữ OCR trước khi gửi**: sách dùng `ƣ` (U+01A3) thay `ư`; hiện chỉ đổi khi so câu trích (`_OCR_FIX`), chưa đổi trong input → tốn token, model chép lệch.
- **Rút gọn output `reason_cot`**: 3 trường văn bản tự do / bệnh (`summary`, `guideline_view`, `cnn_view`) × ~6 bệnh là phần dài nhất (~1.000–1.500 token). Kiểm trường nào thật sự được dùng (báo cáo bác sĩ, ANSWER) rồi rút / bỏ.
- Giới hạn `quote` của `annotate_guideline` 160 → ~100 ký tự (vẫn đủ để kiểm câu trích).

## Đã làm thêm (2026-11-21)
- Tra sách có lọc theo bệnh: tập lọc ≤ 20 chunk thì chỉ lọc + rerank, không gọi embedding (xem notice `agent-graph-versions.md`). Log báo động giả "reranker không dùng được" khi tập lọc rỗng cũng hết vì tập rỗng không còn đi qua rerank.

## Hướng khác (chưa chốt)
- Rerank (OpenRouter) phía `ai_service` vẫn gọi riêng từng lần search: gộp như embedding.
- Cache dùng chung giữa các hội thoại: chunk theo bệnh (`search_by_disease`), hồ sơ KG; khi báo cáo T12 phải ghi rõ có bật cache.
- Tách lời gọi `annotate_guideline` lớn thành vài lời gọi nhỏ song song (chỉ khi 1 + 2 chưa đủ; tăng số request OpenRouter).
- ~~Model / nhà cung cấp OpenRouter có tốc độ sinh token cao hơn.~~ Đã làm 2026-11-22: `OPENROUTER_PROVIDERS=Google,CoreWeave` (chỉ ghim `AGENT_MODEL`); 5 ca thử 462 s → 283 s, lượt đầu A / C TB 114 s → 61 s, `build_evidence` 161 s → 39 s. Vẫn để OpenRouter tự chọn: rerank, embedding, model triage.

## Câu hỏi cần chốt
- Làm trước hay sau run chính của bộ test? Làm trước thì run chính đo hệ thống đã tối ưu; phải chạy lại `m2b` để so thời gian và kiểm kết quả dự đoán không đổi nhiều.
- Có cần giữ các trường văn bản tự do của `reason_cot` cho tab bác sĩ không.

## Phụ thuộc
- Log `LLM ◀` (thời gian, token từng lời gọi) trong run test: đã sửa `evaluation/runner/recorder.py` 2026-11-21, cần run mới để đo tỉ lệ `reflect` phải gọi lại và token output thật.
