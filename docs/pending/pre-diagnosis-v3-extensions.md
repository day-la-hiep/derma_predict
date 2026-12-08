# [Pending] Mở rộng tiền chẩn đoán v3

> **2026-12-05: luồng này đã bị gỡ khỏi `ai_service`.** Chat bệnh nhân giờ chỉ còn hỏi đáp, xem [chat-qa-flow.md](../notice/chat-qa-flow.md). Phần dưới chỉ giữ để tham khảo lịch sử; code nằm trong git.

## Cập nhật trạng thái 2026-11-15

Flow hiện đã có reflect trước ask/finalize, retrieve_more tối đa một vòng, finalize riêng và safety urgent sớm. Vì vậy các đề xuất cũ về “đưa reasoning vào điều kiện dừng” đã được triển khai ở mức code; còn thiếu validation chất lượng, đánh giá claim theo entailment và smoke test qua HTTP/SSE/FE sau đổi flow. Xem bảng trạng thái ở `tmp/plan/tien-chan-doan-v3/05-han-che-va-giai-phap-tam.md`.

Các hướng vẫn pending: validation có nhãn để tune ranking; PPR/PCST; mở rộng ứng viên ở lượt retrieve_more; chặn câu hỏi trùng ý; khắc phục extraction chủ thể (ví dụ “cả nhà tôi ngứa”); semantic entailment cho từng claim; bác sĩ duyệt red flag/phenotype; lưu fact v3 và provenance. Safety urgent hiện không dựng ranking cho clinical; rule phản vệ chưa có. Timeout 90 giây chỉ áp dụng reflect, chưa bao phủ toàn turn.

Những phần của doc thiết kế ("Thiết kế pipeline tiền chẩn đoán da liễu") cố ý chưa làm ở bản v3 hiện tại, hoặc phát sinh khi chạy thật. Hạn chế chi tiết từng giai đoạn: `tmp/plan/tien-chan-doan-v3/05-han-che-va-giai-phap-tam.md` (bản nháp, không theo dõi git).

## Vấn đề
Bản v3 chạy thông khối 0–6 nhưng chất lượng xếp hạng phụ thuộc KG (PrimeKG + cạnh trích từ sách) đang thưa và lệch về bệnh hiếm; nhiều bước dùng ngưỡng / trọng số chọn tay.

## Hướng đề xuất
1. **Đánh giá & ablation** (doc mục "Đánh giá"): `RunConfig` trong `AgentContext` (model, bật/tắt VLM, `vlm_verify`, trọng số fuse, DAG vs agent), runner offline đọc dataset (SkinCaRe + mô tả Gemini), chấm top-1/top-3 trên 22 lớp, grounding (tỉ lệ ý có mã hợp lệ — đã có `claims.status`), số câu hỏi tới khi dừng, recall red flag, chi phí. StepRecorder (`AGENT_STEP_LOG_DIR`) đã ghi từng node. So sánh baseline DeepSeek Flash; độ chính xác theo màu da.
2. **Đánh giá ranking và tune trọng số** `fuse_scores` trên tập validation thay vì chọn tay. DELTA đã bỏ khỏi stopping; lượt hỏi là giới hạn tương tác, không tune như ngưỡng đủ bằng chứng.
3. **Entity linking**: FAISS SapBERT đa ngôn ngữ; link lên node cha `IS_A` khi dưới ngưỡng.
4. **KG**: PPR có personalization theo IC trên đồ thị con lọc metapath (khối 1); PCST kiểu G-Retriever cho đồ thị con (khối 2); bổ sung cạnh phenotype lâm sàng cho bệnh da thường gặp.
5. **Guideline**: chunk lại theo mục bệnh hoặc gắn disease id bằng LLM theo nội dung (primary hiện 2.2%); gắn id vào stage `index` của pipeline; xử lý sách tiếng Việt.
6. **Chuẩn hoá ID sang MONDO** (`tools/v3/ids.to_mondo` đã có cho node nguồn MONDO).
7. **Danh sách phenotype "hỏi được" và "nhìn thấy được"** do bác sĩ chọn, thay bộ lọc từ khoá `is_askable` và việc gọi `vlm_verify` cho mọi câu hỏi.
8. **Report**: ghi `consultation_report` + `clinical_fact_provenance` (node id, path, nguồn cạnh, nguồn fact + ngày).
9. **Agent / subagent** dùng chung bộ tool `tools/v3/` (doc mục "DAG và agent dùng chung tool").
10. **Bệnh nguy hiểm liên quan red flag vào report**: nhánh urgent hiện trả lời sớm, không dựng hypotheses cho bác sĩ. Cần thiết kế cách giữ cảnh báo an toàn đồng thời tạo report phù hợp; rule cần bác sĩ duyệt. Đo ở graph cũ 2026-11-15: allopurinol + sốt + loét miệng + bọng nước bật urgent nhưng lupus đứng đầu, SJS hạng 7.

## Câu hỏi cần chốt
- Transport đã chạy thông nhưng callback consultation lỗi vẫn có thể để DB queued trong khi SSE đã kết thúc. Cân nhắc retry có giới hạn/reconciliation cho kết quả turn; chưa triển khai. Ca urgent smoke test 147,2 s vì vẫn đi qua retrieval/evidence; cân nhắc cảnh báo sớm sau intake, đồng thời giữ phần xếp hạng cho bác sĩ, trước khi đổi graph.
- Cùng batch sau rerank, vảy nến vẫn bị PRP vượt và dừng ở lượt 2: 4 dấu hiệu khớp, evidence đồng ý, khoảng cách sau evidence 0.18. Điều kiện dừng mới chưa đủ; cần rà annotation/evidence từng bệnh trước khi thay ngưỡng hoặc weights tiếp. Log `/tmp/codex-v3-reranked-cases.log`.
- Smoke test 2026-11-15: lọc `:Derma` + IDF chưa đủ để giảm bệnh được nhắc nhiều; thêm rerank chunk giúp scabies lên đầu điểm gộp, nhưng acne vẫn dẫn điểm riêng nguồn RAG. Ca tinea vẫn có annular erythema đứng đầu. Cần đánh giá cách gắn bệnh chính/nhắc qua trong chunk và cách cộng điểm theo bệnh trên bộ ca có nhãn; không coi việc tăng trọng số RAG là đã sửa xong ranking.
- Trọng số và điều kiện dừng; ai duyệt red flag và bảng map CNN.
- Có ghi fact v3 vào graph theo dõi bệnh nhân như v2 không.
- Có cho người bệnh thấy tên bệnh (dạng "các khả năng cần bác sĩ phân biệt") không.

## Phụ thuộc
Dataset đánh giá có nhãn; bác sĩ duyệt red flag / danh sách phenotype; endpoint provenance ở clinical (có thể đụng `dto/base`).
