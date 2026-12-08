# [Pending] Tiền chẩn đoán v3: cải thiện độ chính xác sau run chính `main-v2`

> **2026-12-05: luồng này đã bị gỡ khỏi `ai_service`.** Chat bệnh nhân giờ chỉ còn hỏi đáp, xem [chat-qa-flow.md](../notice/chat-qa-flow.md). Phần dưới chỉ giữ để tham khảo lịch sử; code nằm trong git.

Kết quả gốc: `ai_service/data/evaluation/v3/runs/main-v2/report.md` (260 ca, 2026-11-22). Số dưới đây đọc từ trace của run đó.

## Vấn đề

1. **Nút thắt ở bước lấy giả thuyết (`hypothesize`)**: bệnh đúng chỉ vào danh sách ~8 giả thuyết ở 25% ca SCIN, 27% SkinCAP, 51% CRAFT-MD.
   Khi đã vào, phần sau giữ được trong top-5 60% / 94% / 82%, lên top-1 16% / 44% / 55%. Thời gian / chi phí lại dồn ở nửa sau
   (retrieve + build_evidence + reflect ~80% thời gian lượt; hypothesize ~5 s).
2. **Tên bệnh không thống nhất giữa bộ test, KG, sách, CNN**: PrimeKG có node trùng nghĩa và node gộp; CNN chỉ ~20 lớp thô (Lichen, Lupus, Tinea, Acne…)
   map sang một node chung, nên đoán đúng nhóm vẫn trượt (15/160 ca A); "Acne" CNN lọt giả thuyết 46 lần / ~200 ca.
3. **Lỗi map nhãn đúng ở bộ test** (bước 2 tra tên gần đúng mà ghi `via = exact`): milia → miliaria (sai, 3 ca); Tinea thiếu node chung `4678_18335` (5 ca);
   scleroderma → chỉ systemic sclerosis (3 ca); Acne gộp thêm acne keloid / acneiform dermatitis (5 ca, lỏng quá).
4. **11 ca ranking rỗng** (`reflection_failed`), chủ yếu SCIN.
5. **C2 = 0/12** (ca ác tính có khuyên đi khám): có thể do regex từ khoá chưa khớp cách hệ thống viết; chưa đọc tay.
6. Bộ B: 3/5 ca cấp cứu ra `urgent`, 1/6 ca thường báo cấp cứu nhầm (mẫu nhỏ).

## Hướng đã trao đổi

1. ~~Bảng đối chiếu bệnh chuẩn~~ **Đã làm 2026-11-22** (`docs/notice/disease-concepts.md`): 176 bệnh chuẩn, biến thể tách riêng có bệnh cha, áp cho cả chấm điểm, chunk sách (đã tag lại Qdrant), hồ sơ KG, CNN (lớp nhóm chia cho bệnh con), fuse, propose_more. Chấm lại `main-v2` từ trace (hệ thống chưa chạy lại): bộ A hit@5 19% → 22%, hit@3 14% → 16%, MRR 0,119 → 0,136; bộ C hit@5 42% → 45%, MRR 0,34 → 0,354; 4 ca không còn nhãn đúng (3 milia, 1 anetoderma do SLE) được loại khỏi chấm. Phần cải thiện do hệ thống (fuse gộp node trùng, CNN nhóm, lọc chunk theo họ bệnh) chỉ đo được khi chạy run mới.
2. ~~Sửa map nhãn đúng~~ **Đã làm** cùng bảng (milia, Morphea, Herpes simplex, scleroderma, Acne, Tinea, Dermatofibroma, spiradenoma…).
3. **Đổi luồng: dồn công vào pha mở rộng, bớt pha chứng minh**:
   pha 1 lấy 15–20 ứng viên (top_k 6 → ~15, LLM đề xuất 3 → 6–8, CNN theo nhóm) → lọc sơ bộ 1 lời gọi LLM còn 5–6 bệnh →
   pha 2 (tra theo ô, build_evidence, reflect) chỉ cho 5–6 bệnh. Kỳ vọng phủ rộng hơn mà chi phí ngang / thấp hơn. Đo độ phủ ở cả 2 mốc (sau mở rộng, sau lọc).
   Giữ `main-v2` làm kết quả thiết kế hiện tại; bản sửa là phiên bản cải tiến có số trước / sau.
4. ~~Map lại nhãn CNN thành nhóm~~ **Đã code** (bảng `cnn_classes` + `get_cnn_signals`): hệ số 0,5 / tối đa 4 con chọn tay, chưa đo (cần run mới).
5. **Đo trước khi sửa** (rẻ): chạy T3 `llm_only` trên A, C để biết LLM một mình phủ bệnh đúng trong top-5 bao nhiêu; đếm độ phủ từng nguồn nếu lấy top-15.
6. Xem 11 ca `reflection_failed`; đọc tay câu kết luận ca ác tính (C2). Chỉ số phụ "trúng họ" (`family_hit5`) đã có.

## Đo T3 `llm_only` (2026-11-22, run `t3-llm`, 242 ca chung với `main-v2`)

| Bộ | Run | hit@1 | hit@3 | hit@5 | MRR | tên không khớp KG |
|---|---|---|---|---|---|---|
| A | main-v2 (hệ thống) | 7% | 16% | 22% | 0,137 | 0 |
| A | t3-llm (1 lời gọi LLM) | 8% | 18% | 24% | 0,132 | 184 |
| C | main-v2 | 28% | 41% | 45% | 0,354 | 0 |
| C | t3-llm | 38% | 52% | 54% | 0,437 | 111 |

- Riêng LLM đọc lời kể đã ngang hệ thống ở bộ A và hơn ở bộ C, dù 295 tên LLM nêu không map được KG và bị tính trượt.
- Nghĩa là pha lấy giả thuyết theo KG / RAG đang kéo kết quả xuống. Đã đổi luồng theo hướng LLM dẫn: `propose_more` độc lập 6 bệnh, reflect được `revise` (`docs/notice/agent-graph-versions.md`). Chưa chạy run để đo.
- Việc tiếp:
  - xem 295 tên không map (thêm vào `test_labels` / synonym của bảng bệnh chuẩn nếu đúng bệnh có node);
  - chạy tập nhỏ `--limit A=60,C=20` để so `main-v2`.

## Đã chốt: ảnh chỉ qua CNN (2026-11-22)
- Không cho model chính (Gemma 4) đọc ảnh để đề xuất bệnh, dù đã thử và model nhận ảnh qua OpenRouter. Ảnh vẫn đi qua CNN (22 lớp, lớp nhóm chia cho bệnh con) và medgemma mô tả hình thái như cũ.
- Hệ quả: bộ A (SCIN / SkinCAP, nhãn gán từ ảnh) bị giới hạn bởi CNN thô và lời kể ít thông tin; ghi vào hạn chế khi báo cáo.

## Câu hỏi cần chốt
- Khi nào chạy run mới (`main-v3`, ~$6) để đo phần cải thiện do hệ thống của bảng bệnh chuẩn, trước hay sau khi đổi luồng 2 pha?
- 41 dòng `confidence: medium` trong bảng (chủ yếu cha theo nhóm CNN) chưa có bác sĩ duyệt.
