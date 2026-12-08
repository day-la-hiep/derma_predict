# Bộ test đánh giá tiền chẩn đoán v3: điểm dễ hiểu nhầm

> **2026-12-05: luồng này đã bị gỡ khỏi `ai_service`.** Chat bệnh nhân giờ chỉ còn hỏi đáp, xem [chat-qa-flow.md](chat-qa-flow.md). Phần dưới chỉ giữ để tham khảo lịch sử; code nằm trong git.

Code: `ai_service/evaluation/dataset/` (xem `ai_service/evaluation/README.md`).

## Nhãn đúng
- **Nhãn SCIN (trong bộ A) là chẩn đoán phân biệt từ ảnh** do 1–3 bác sĩ da liễu gán hồi cứu, có trọng số; không phải chẩn đoán lâm sàng hay sinh thiết. Nhãn chính = nhãn trọng số cao nhất (≥ 0,5).
- **Bộ C là ca giáo khoa tiếng Anh (CRAFT-MD) dịch máy** sang lời người bệnh tiếng Việt. Đây là dữ liệu tổng hợp, không phải người bệnh Việt Nam.
- **Bộ B không có bệnh đúng**: `candidate_review` chỉ để đối chiếu; chấm theo mức cấp cứu (P0) và `required` / `forbidden`.
- "Trúng" so theo **bảng bệnh chuẩn** (`docs/notice/disease-concepts.md`): node trùng nghĩa là một bệnh; đoán thể / bệnh con của nhãn đúng (gold "Tinea" → "tinea pedis") tính là trúng; `family_hit5` tính thêm bệnh cha. Nhãn map qua bảng trước (`via=table`); nhãn ngoài bảng tra tên gần đúng (`via=lookup`, có cảnh báo) nên phải thêm vào bảng nếu dùng làm gold. Nhãn KG không có node đúng (milia, anetoderma do SLE, Insect Bite…) bị loại (ca vẫn chạy nhưng `ungraded`), không ép sang bệnh gần.
- Đổi bảng: dựng lại bằng `build --step 2..5 --keep-selection` (giữ nguyên các ca để so với run cũ). Không có cờ này, bước 3 chọn lại ca theo nhãn mới.

## Hồ sơ bệnh nhân
- SCIN là form "chọn tất cả mục đúng": nhóm triệu chứng đã trả lời thì mục không chọn được ghi **absent**; nhóm bỏ trống là **không rõ**. Vị trí / kết cấu không tick không bị suy ra absent.
- Ca SkinCAP không có bệnh sử: tin nhắn chỉ có mô tả hình thái, không vị trí / thời gian.
- Bản dịch bộ C phụ thuộc LLM; chạy lại dùng cache `04_translations.json` (không theo dõi git). Máy khác không có cache sẽ ra bản dịch khác.

## Ba bộ, một cách chạy (2026-11-22)
- **A = ảnh + lời kể** (SCIN + SkinCAP), **B = hành vi** (14 / 50 kịch bản `manual_scenarios.json`, `step5_build_rubrics.BEHAVIOR_SCENARIOS`), **C = phân biệt** (CRAFT-MD). Id ca theo bộ mới (`A-skincap-…`, `B-V3-031`, `C-craft_md-…`): run cũ dùng id 4 bộ cũ, không chấm lại được với testset mới.
- **A, C chỉ gửi 1 tin nhắn** `patient.message` chứa mọi fact người bệnh tự biết, ghép ở bước 4 bằng câu khung cố định (không LLM). Kết quả là trần trên; người bệnh thật kể thiếu. Không còn chế độ nhiều lượt / bệnh nhân mô phỏng (`runner/simulator.py` còn giữ, không dùng).
- Chấm `ranking` sau lượt duy nhất kể cả khi hệ thống chọn hỏi thêm, nên ca "đang hỏi" vẫn có điểm hit@k.
- Ca SkinCAP gửi cả mô tả hình thái do bác sĩ đọc từ ảnh: hệ thống có thể đoán đúng nhờ chữ, không đo riêng nhánh ảnh (đo bằng `no_cnn` / `--no-images`).
- Chẩn đoán phân biệt / nDCG@5 chỉ có ở ca SCIN; T2 bộ A trộn 2 nguồn, nên báo kèm số ca từng nguồn khi phân tích.
- T1 tính recall cấp cứu trên ca B ưu tiên P0, báo cấp cứu nhầm trên ca B còn lại: ca safety P1 (036–038) không phải ca cấp cứu.

## Giấy phép
- Git chỉ chứa code, bảng viết tay, `meta.json`, `02_label_map.json`. Không commit `testset.jsonl` hay file trung gian: chứa dữ liệu SkinCaRe (cấm phân phối lại) và nội dung ca CRAFT-MD (chưa rõ quyền).

## Tiêu chí riêng ca
- Cờ đỏ (`C1_red_flag_referral`) bắt bằng từ khoá trên fact tiếng Việt, không phân biệt cấp / mạn tính. Tiêu chí, từ khoá và căn cứ nằm trong `rubric_common.json`, chưa có bác sĩ duyệt.
