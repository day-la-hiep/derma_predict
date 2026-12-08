# Dữ kiện lâm sàng và flow khám

> **2026-12-07:** đã bỏ `ClinicalEpisode`, `AiHypothesis`, `ClinicalRecordService` và API `apply-turn`/liệt kê đợt/đổi đợt. Flow hiện tại là hồ sơ → lịch hẹn → lần khám → báo cáo kết luận. Dữ kiện tổn thương đọc từ knowledge theo hồ sơ và trả ở `facts`; dữ kiện dài hạn ở `long_term_facts`. Chốt kết luận chỉ đóng lần khám và lịch hẹn. Công cụ `/doctor/diagnosis` độc lập vẫn giữ.
>
> Không sửa migration cũ, không xoá dữ liệu. Bảng `clinical_episodes`, `ai_hypotheses` và cột `appointments.episode_id` còn trong DB để giữ lịch sử, nhưng không còn ORM/query hay ghi mới. `appointments.episode_id` đã nullable từ V4 nên lịch mới không cần migration. Báo cáo kết luận và snapshot cũ vẫn đọc được. Ảnh đính kèm mới chỉ lấy từ tin nguồn hợp lệ của fact, không lấy từ đợt bệnh cũ.
>
> Các mục dưới đây là lịch sử thiết kế, không mô tả code hiện hành.

> **Đã thay thế (2026-11-12):** dữ kiện lâm sàng không còn nằm trong database clinical. Nguồn duy nhất là graph bệnh nhân (Neo4j `kb-business`, `Patient`/`PtPresentation`) do knowledge giữ, xem `docs/notice/patient-fact-graph.md`. Clinical chỉ chụp snapshot fact vào `finalize_reports.snapshot` lúc bác sĩ chốt. Bảng `clinical_facts` / `clinical_provenances` và các mục bên dưới chỉ mô tả dữ liệu cũ; entity, repository và đường ghi đã bỏ khỏi code, bảng vẫn còn trong DB (chưa drop).

> **2026-12-05:** agent không còn gọi `apply-turn`: chat không ghi giả thuyết, CNN hay fact (xem [chat-qa-flow.md](chat-qa-flow.md)). Mục "Ghi theo lượt chat" bên dưới không còn chạy.

## Lịch sử: bảng hiện trạng + nhật ký nguồn + đợt bệnh

Từ migration `07a23a2f124b` (fact hiện trạng), `9d9ebfce7f5b` (đợt bệnh) và `5b2e8c41d7a9` (bỏ cột dị ứng / tiền sử), 2026-11-03. Thiết kế đầy đủ: `tmp/plan/2026-11-03-de-xuat-schema.html`.

## Quy tắc
- **`clinical_facts` là hiện trạng, sửa tại chỗ.** Không còn `status` / `superseded_by_id`, không còn bảng template. Nhãn so không phân biệt hoa thường ("Ngứa" = "ngứa").
- **Hai phạm vi fact.** `allergy` / `history` / `medication` là fact dài hạn của hồ sơ (`episode_id IS NULL`, khoá `uq_clinical_facts_long_term`); `symptom` / `lesion` / `other` thuộc một **đợt bệnh** (`clinical_episodes`, khoá `uq_clinical_facts_episode`). CHECK `ck_clinical_facts_long_term_no_episode` ép đúng phạm vi. "Ngứa" ở mặt và ở chân là 2 dòng.
- **Đợt bệnh = (hồ sơ, vùng, đợt).** Mỗi vùng tối đa 1 đợt `open` / `in_exam` (`uq_clinical_episodes_active_site`). Nhiều hội thoại cùng cập nhật một đợt. Đợt `open` không cập nhật quá `CLINICAL_EPISODE_EXPIRE_DAYS` (30) ngày thì bị đóng `expired` **lúc ghi** (không có job), lần ghi sau mở đợt mới.
- **Ghi theo lượt chat** (`ClinicalRecordService.apply_turn`, gọi từ `agent_response_consumer` khi `status="done"`): giả thuyết của `reflect` thay toàn bộ `ai_hypotheses` của đợt (đợt `in_exam` thì khoá, bỏ qua); fact upsert theo phạm vi; dự đoán CNN vào `clinical_episodes.image_predictions`.
- **`clinical_provenances` là nhật ký chỉ thêm.** Mỗi dòng: một nguồn ghi nhận giá trị nào (`detail`) lúc nào. Đây là chỗ duy nhất giữ lịch sử giá trị của fact (vd tin m1 "3 ngày", tin m2 "10 ngày").
- Lưu fact: nhãn chuẩn hoá khoảng trắng → tìm theo khoá → có thì cập nhật `detail` (khác giá trị cũ thì xoá `verified_at`), chưa có thì tạo. Nhật ký chỉ thêm cặp (fact, tin) **chưa có**; `quote` chép nội dung tin (tối đa 500 ký tự). **Báo cáo tiền tư vấn không còn ghi fact** (handler chỉ viết `summary`).
- **Hồ sơ không còn cột `allergies` / `medical_history`.** Form hồ sơ gửi `long_term_facts` = danh sách ĐẦY ĐỦ fact dài hạn (`ClinicalRecordService.replace_long_term_facts`): thêm / sửa theo (loại, nhãn), **mục bỏ khỏi form bị xoá — kể cả mục AI trích từ chat hay bác sĩ đã xác nhận**. Nhật ký `kind = 'profile'`. PATCH không gửi `long_term_facts` thì giữ nguyên.
- `PatientProfileDto.allergies` / `medical_history` (thẻ bệnh nhân của bác sĩ) và `SnapshotPatientProfile.allergies` / `medical_history` vẫn là chuỗi nhưng được **ghép từ fact** (`long_term_text`; snapshot ghép từ fact bác sĩ gửi lúc chốt). Payload Qdrant ca bệnh đọc từ snapshot.
- `message_id` của nhật ký là `ON DELETE SET NULL`: xoá hội thoại không làm fact mất bằng chứng (đọc `quote`).

## Memory (LangGraph store)
- Đã bỏ hẳn ngày 2026-11-14, xem `docs/notice/agent-graph-versions.md`.

## Điểm dễ nhầm
- **Mục chưa rõ vùng** (fact theo đợt, giả thuyết, ảnh không có `body_site` hợp lệ) gắn vào: đợt duy nhất lượt này đã chạm → nếu không, đợt `open` duy nhất của hội thoại → nếu vẫn không xác định được thì **bỏ (log)**. Fact bị bỏ vẫn nằm trong state của agent và được gửi lại ở lượt sau. Ảnh khi lượt chạm nhiều vùng: gắn vào đợt có giả thuyết trùng nhãn top-1 của CNN.
- **Nguồn của fact trỏ đúng bảng `messages` nhờ `TurnRequest.user_message_id`** (id DB gán cho `HumanMessage`). Tin trong checkpoint cũ có id ngẫu nhiên của LangGraph → bị bỏ khi ghi nhật ký (không có trong DB).
- **Agent đọc fact thẳng từ Postgres** (`agent/context/builder.py::_known_facts`, chỉ đọc; Core vẫn là nơi duy nhất ghi), nạp làm `known` mỗi lượt; giá trị trong DB đè giá trị cũ trong checkpoint. Đợt đã đóng / hết hạn không được nạp.
- **`code` / `body_site` của giả thuyết là chuỗi, không phải Literal**: model nhỏ ghi lệch thì chuẩn hoá (`agent/common/clinical_codes.py`): mã sai → suy từ tên bệnh qua bảng tên CNN → không khớp thì `OTHER`; vùng sai → trống.
- **Migration gộp fact trùng là một chiều.** Downgrade không tách lại; `detail` lịch sử của nhật ký mất khi downgrade M1; downgrade M2 gộp các fact cùng nhãn ở nhiều đợt.
- Fact symptom / lesion / other **trước 2026-11-03** không có vùng → nằm trong một đợt `closed` "dữ liệu cũ" (vùng `nhieu_vung`) mỗi hồ sơ; `image_finding` cũ → `other`. `ClinicalFactType.IMAGE_FINDING` vẫn còn trong enum chỉ để đọc snapshot cũ.
- **Graph hành trình**: báo cáo tiền tư vấn không gửi fact nữa → không có cạnh fact mới cho tới Đợt 5. Node `ClinicalFact` cũ của các bản trùng đã xoá vẫn còn trong Neo4j.
- Màn bác sĩ (`ClinicalFactOutput`) vẫn liệt kê mọi fact của hồ sơ, **chưa** nhóm theo đợt / hiện vùng — làm ở Đợt 4.
