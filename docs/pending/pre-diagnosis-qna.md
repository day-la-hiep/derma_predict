# [Pending] Hỏi đáp kiến thức trong luồng tiền chẩn đoán

> **2026-12-05: luồng này đã bị gỡ khỏi `ai_service`.** Chat bệnh nhân giờ chỉ còn hỏi đáp, xem [chat-qa-flow.md](../notice/chat-qa-flow.md). Phần dưới chỉ giữ để tham khảo lịch sử; code nằm trong git.

## Đã làm (2026-12-05, hướng gộp chung vào `pre_diagnosis`)
`extract_slots` tách `questions`, `gather` tra sách theo câu hỏi, `reflect`/`answer` trả lời câu hỏi trước. Xem `docs/notice/graph-patient-prediction.md`.

## Còn thiếu
- Câu hỏi nêu tên bệnh chưa `graph_expand` bệnh đó: cần tra tên → `disease_id`; `KnowledgeClient` của ai_service chưa có lời gọi nào làm việc này.
- Câu hỏi tiếp nối kiểu "bệnh đó có nguy hiểm không?": `extract_slots` không thấy câu trả lời trước của trợ lý nên không thay được "bệnh đó"; `gather` tra nguyên câu mơ hồ, chỉ còn `reflect` viết lại câu tra.
- Câu hỏi không được ghi vào graph theo dõi hay hồ sơ (cố ý); bác sĩ không thấy người bệnh đã hỏi gì ngoài nội dung chat.
- Bộ đánh giá chỉ có ca chẩn đoán; cần thêm vài câu hỏi kiến thức để đo.
