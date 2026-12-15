# Hợp đồng liên service (đặc tả cho phần Spring ⇄ Python)

Nguồn: code hiện tại của `archive/core/` (đóng băng). Hai phía Java/Python phải bám file này; đổi một phía thì sửa file này và phía kia cùng lúc.

Sinh lại file máy đọc được (chạy trong `archive/core/`):

```bash
PYTHONPATH=. .venv/bin/python ../contracts/export_contracts.py
```

| File | Nội dung |
|---|---|
| `openapi.core.json` | 68 route REST của `archive/core/`: route, JSON snake_case, envelope `ApiResponse` |
| `messages.schema.json` | JSON Schema cũ của `TurnRequest`, `TurnAttachment`, `AgentResponseMessage` (RabbitMQ của `archive/core/`), chỉ để đối chiếu |
| `README.md` | Phần còn lại: JWT, endpoint nội bộ, Redis (Stream/Pub-Sub), event SSE |

## 1. REST
- Giữ nguyên route, JSON snake_case, envelope `{"data": ...}`; lỗi `{"detail": "..."}` với mã 400/401/403/404/409/422 theo `errors.py` (`AppError` và con).
- Endpoint nội bộ `/internal/...` chỉ gọi giữa service, không qua gateway.
- Route của `archive/core/` thuộc service nào: bảng prefix trong plan, mục "Gateway + hạ tầng".

## 2. JWT
- HS256, khoá `JWT_SECRET_KEY` dùng chung; chỉ `identity` phát token, các service tự verify.
- Access (30 phút): `sub` (user id), `username`, `role` (`patient|doctor|admin`), `type="access"`, `iat`, `exp`.
- Refresh (30 ngày): `sub`, `jti`, `type="refresh"`, `iat`, `exp`; `jti` lưu Redis `auth:refresh:{user_id}:{jti}` để thu hồi/rotation (do `identity` quản lý).
- Mật khẩu bcrypt (`$2b$`), `BCryptPasswordEncoder` đọc được.
- Header: `Authorization: Bearer <access>`; dịch vụ kiểm `type == "access"`.

## 3. Lệnh nội bộ giữa service = REST `/internal/...` (đã duyệt, đề xuất A, D, F, H)
Không qua gateway; mọi lời gọi kèm header `X-Internal-Key` (cấu hình `INTERNAL_API_KEY`). Danh sách dự kiến, chốt chi tiết khi viết từng service:

| Service | Endpoint | Việc |
|---|---|---|
| ai | `POST /internal/turns` (202) | nhận `TurnRequest` (chỉ id + nội dung + file; **không** mang context), chạy nền |
| ai | `POST /internal/turns/{message_id}/cancel` | dừng lượt: `{cancelled: bool}` |
| identity | `GET /internal/patient-profiles/resolve?user_id=&profile_id=` | conversation xác định hồ sơ của tài khoản (bỏ `profile_id` = hồ sơ đầu tiên): `data: {id, user_id, full_name}`; 404 nếu không có/không phải của tài khoản |
| identity | `GET /internal/users/{id}` | tên và vai trò tài khoản: `data: {id, full_name, role}`; 404 nếu không có |
| identity | `GET /internal/patient-profiles?ids=a,b` | thông tin nhiều hồ sơ cùng lúc: `data: [{id, user_id, full_name, dob, gender, relationship, phone}]` (id không tồn tại thì bỏ qua) |
| conversation | `GET /internal/conversations/{id}` | agent lấy `{model, image_model}` của hội thoại (`model` là id ngắn như `gemma4-26b`; không có gì về người dùng / hồ sơ vì chat không cá nhân hoá); 404 khi không còn |
| conversation | `POST /internal/conversations/{id}/suggestions` | agent ghi gợi ý bệnh: `user_id`, `user_content`, `attached_files`, `ai_content`; 404 nếu không phải chủ hội thoại, 409 khi đang có lượt chạy |
| conversation | `POST /internal/turns/{message_id}/result` | agent trả kết quả cuối: `conversation_id`, `content`, `status` (`done`), `reasoning` |
| encounter | `GET /internal/patients/{id}/has-data` | identity hỏi hồ sơ đã có lần khám chưa trước khi xoá: `data: {has_data: bool}` (chat AI không gắn hồ sơ nên conversation không còn endpoint này) |
| encounter | `POST /internal/encounters` | clinical mở lần khám khi bác sĩ bắt đầu khám: body `{appointment_id, patient_profile_id, doctor_id}` → `data: {id, status}`; cùng `appointment_id` trả lần khám cũ |
| clinical | `POST /internal/appointments/{id}/complete` | encounter báo lịch hoàn thành trước khi lưu phiếu kết luận; lịch đã `done` thì giữ nguyên (gọi lại không lỗi), lịch không `in_progress` → 409 |
| knowledge | `POST /internal/graph/rank-diseases` · `expand-diseases` · `resolve-values` | graph duy nhất (Neo4j `kb-business`, `NEO4J_URL`; không có release, chứng cứ trên cạnh): so khớp nhóm tổn thương `{presentations:[{presentation_id, components:[{fact_id, role, text, text_en, present, source_ref, source, graph_id?}]}]}` → ứng viên; mở rộng `{disease_ids}` → mọi mẫu biểu hiện đã duyệt; chuẩn hoá `{items:[{role, text, text_en}]}` → `{items:[{role, text, graph_id, name}]}` (khớp nguyên văn sau chuẩn hoá tên, nhiều concept thì `null`). |
| knowledge | `POST /internal/search/semantic`, `/internal/search/bm25` | Tra cứu tài liệu sách cho agent và sinh báo cáo; đã bỏ corpus ca tham khảo |

- Agent chỉ ghi câu trả lời về **conversation** (`/internal/turns/{id}/result`); không gọi clinical hay encounter (chat AI không gắn hồ sơ bệnh nhân).
- Hợp đồng cũ `agent_request_queue` / `agent_response_queue` / `finalize_report_finalized` **bỏ**. `AgentResponseMessage` cũ tách làm hai: phần cho conversation (nội dung, trạng thái, choice, reasoning) và phần cho clinical (facts, hypotheses, image_predictions, báo cáo). `messages.schema.json` sinh từ `archive/core/` vẫn là bản cũ, dùng để đối chiếu; schema mới định nghĩa trong từng service.
- RabbitMQ chỉ còn `document_ingest_queue`, nội bộ `knowledge` (Python ⇄ Python).
- "Hội thoại đang có lượt chạy" = tồn tại tin assistant `queued`/`streaming` trong DB (conversation trả 409 khi gửi thêm); không còn khoá Redis `active_turn`.
- Tên hiển thị (`doctor_name`, `patient_name`) lưu sẵn lúc ghi `Appointment`, `FinalReport`; không gọi identity mỗi lần liệt kê.

## 4. Redis (đã duyệt, đề xuất B)
| Loại | Tên | Ý nghĩa |
|---|---|---|
| **Stream** | `conversation:events:{conversation_id}` | mọi event của hội thoại (mục 5); `XADD` field `event` = JSON, SSE `XREAD` từ `Last-Event-ID` hoặc đầu lượt; `MAXLEN ~` + TTL |
| Pub/Sub + Key | `document:ingest:cancel`, `document:ingest:cancel:{document_id}:{stage_id}` | dừng bước pipeline (nội bộ knowledge) |
| Key | `auth:refresh:{user_id}:{jti}` | refresh token còn hiệu lực (identity) |
| Sentinel | `[DONE]` | hết 1 lượt; client bỏ qua, không đóng kết nối |

Bỏ: `conversation:room:{id}` (thay bằng Stream), `agent:turn:cancel`, `agent:active_turn:*`, `agent:pending_turn:*` (không còn hoãn publish chờ SSE mở: Stream có replay).
Tên hằng số: `shared/derma_shared/constants.py` (bản sao của `archive/core/`, còn các tên cũ; dọn khi viết knowledge/agent).

## 5. Event trên room / call (JSON, `type` là khoá phân biệt)
Agent `XADD` vào Stream (kèm `conversation_id`, `message_id`):

| `type` | Trường thêm |
|---|---|
| `message.started` | `corr_id` |
| `message.delta` | `delta` |
| `message.thinking` | `content` |
| `message.tool_start` | `step_id`, `tool`, `input` |
| `message.tool_result` | `step_id`, `tool`, `input`, `content` |
| `message.done` | `content` |

Conversation (`XADD` Stream cho `message.*`; Pub/Sub cho loại call):

| `type` | Kênh | Trường |
|---|---|---|
| `message.created` | stream | `message` (`MessageOutput`) |
| `message.done` | stream | `message_id`, `content=""` (tin bị chặn/đóng) |

FE phụ thuộc đúng các tên/khoá này: giữ nguyên.

## 6. Còn mở
- Event trong Stream: giữ nguyên tên và khoá ở mục 5; chỉ đổi kênh vận chuyển.

## 7. Khám và chốt kết luận

Đã bỏ kênh theo dõi sau khám và video call (2026-12-07), gồm cả API nội bộ mở/đặt hạn kênh. Các route hội thoại chỉ phục vụ chat AI. Đã bỏ `ClinicalEpisode`: không còn `/patient-profiles/{id}/episodes`, `/doctor/appointments/{id}/change-episode`, `/internal/episodes/apply-turn`; request/response lịch hẹn không có `episode_id`, `body_site`, `episode`, `other_episodes`, `top_hypothesis`. Chi tiết lịch hẹn chỉ trả `long_term_facts` (dị ứng, tiền sử, thuốc từ hồ sơ); đã bỏ `facts`, `intake_facts`, `intake_disclaimer` và bước AI trích dữ kiện lúc đặt lịch (10/12/2026). Draft chốt không có `episode`, `images`. Dữ liệu cũ giữ nguyên; xem `docs/notice/followup-channel.md`.

Chốt kết luận lần khám `POST /api/v1/doctor/encounters/{id}/finalize` (encounter; body thêm `report_sections` lưu thành cột của `final_reports`): body bắt buộc `diagnosis` (nhận định), `reasoning` (cơ sở nhận định), `description` (mô tả của bác sĩ), `diagnosis_code`, `urgency`; `facts` là dữ kiện bác sĩ giữ lại (dữ kiện có sẵn thì kèm `source_fact_id` của hồ sơ ở identity); encounter chỉ kiểm tra (không trùng loại + nhãn, `source_fact_id` còn tồn tại trong `long_term_facts`, dữ kiện có nguồn phải thuộc nhóm dị ứng / tiền sử / thuốc) rồi ghép dị ứng / tiền sử vào `snapshot.patient_profile`. Chốt **không** gọi ai và **không** ghi ngược dữ kiện sang identity. `description` lưu nguyên văn trong `snapshot.assessment.description` (báo cáo cũ: null). Thứ tự: kiểm tra → clinical `/internal/appointments/{id}/complete` → transaction tạo phiếu và đóng lần khám; clinical lỗi → 502, không chốt gì. Body không còn `images` (ảnh chỉ lấy được từ tin chat nguồn của dữ kiện lâm sàng, phần này đã bỏ).

Ghi nhận thăm khám (nháp): `GET|PUT /api/v1/doctor/encounters/{id}/clinical-notes` (trước là `/exam-draft`), body/response `{clinical_notes, report_output, updated_at}`. Trong `clinical_notes`, mỗi xét nghiệm có `parameters: [{name, value, unit, referenceRange, flag}]` với `flag` là `""` | `low` | `high` | `abnormal` (giá trị khác thành rỗng); `value`/`unit` ở cấp xét nghiệm đã bỏ.

Ảnh (10/12/2026; MinIO dùng chung bucket `derma-attachments`, mỗi service giữ ảnh nghiệp vụ của mình, không có file service riêng). Multipart field `file`, mỗi lần một ảnh, JPEG/PNG/WebP ≤ 10 MB, tối đa 3 ảnh:
- `POST /api/v1/appointments/{id}/images` (clinical, bệnh nhân sở hữu hồ sơ; lịch `confirmed`/`checked_in`, đã bắt đầu khám → 409) → `data: {id, file_name, content_type, url, created_at}`. Không có API xoá: ảnh đã gửi giữ nguyên. Chi tiết lịch của bác sĩ trả thêm `images` cùng dạng; API lễ tân không trả.
- `POST /api/v1/doctor/encounters/{id}/images`, `DELETE .../images/{image_id}` (encounter, bác sĩ phụ trách; lần khám đã chốt → 409) → `data: {id, file: {file_name, storage_key, content_type, url}, body_site, description, confirmed_label, captured_at}`. `clinical-notes` và phiếu kết luận trả `images` của lần khám.
- `url` là link tạm (presigned) do service tạo sau khi kiểm quyền; FE không giữ khoá MinIO.

Tin nhắn chat: trường `sender` đổi thành `role` (`patient` | `ai`); hội thoại không còn `kind`, `patient_profile_id`. Đã bỏ `GET /internal/messages` của conversation (chỉ phục vụ nguồn dữ kiện lâm sàng).

Đã bỏ: `request-consultation`, `/doctor/consultations/*`, `/doctor/consultations/{id}/finalize*`, `consultation_report`. `openapi.core.json` và `messages.schema.json` sinh từ `archive/core/` (đóng băng) nên vẫn còn các đường dẫn cũ; không sửa tay.

## 8. Trích dẫn gợi ý AI truy vết được (public, qua gateway → knowledge)
Đã bỏ giả thuyết theo đợt bệnh khỏi chi tiết lịch khám. Các API trích dẫn vẫn phục vụ công cụ gợi ý bệnh của bác sĩ và dữ liệu có tham chiếu nguồn. Hai endpoint dưới đây yêu cầu JWT vai trò `doctor` hoặc `admin`.

| Endpoint | Việc |
|---|---|
| `GET /api/v1/citations/documents/{document_id}/source-url?page=N` | `{data: {url, title, page}}`: URL ký sẵn (30 phút) của `source.pdf` trong MinIO; FE mở kèm `#page=N`. 404 nếu tài liệu/file gốc không còn |
| `GET /api/v1/citations/documents/{document_id}/passages?page_start=N&page_end=M&chunk_id=X` | `{data: {title, passages: [{chunk_id, section, pages, page_start, page_end, text, is_cited}]}}`: toàn văn các đoạn giao khoảng trang PDF (đọc từ `chunks.jsonl`), tối đa 10, đoạn `chunk_id` luôn có mặt và `is_cited=true` |

### Pipeline gợi ý bệnh bác sĩ

`POST /api/v1/doctor/diagnosis/predict` → gateway → ai_service (JWT doctor/admin). Đã bỏ `/suggest` (trước trả kèm `record`): bệnh án luôn sinh riêng qua `/report` theo bệnh bác sĩ chọn.
Body theo `fe/features/diagnosis/types.ts::DiagnosisInput`, schema backend tại `ai_service/app/dto/diagnosis.py`;
JSON giữ camelCase của form. Response `{ data: { candidates, steps, warning, disclaimer } }`.
Mỗi candidate có name, score (IDF, không phải xác suất), confidence, matched, missing, contradicted,
explanation, additionalInformation và evidence (title, original_page, quote, document_id…). Không lưu phiên.

`POST /api/v1/doctor/diagnosis/classify-images` → ai_service qua gateway, multipart field `images` (1–3 ảnh, tối đa 10 MB/ảnh, JPEG/PNG/WebP), JWT doctor/admin. Response `{data: [{name, top: [{rank, disease, confidence}], warning}]}`. Chỉ inference CNN, không gọi LLM/graph và không lưu ảnh. Endpoint JSON `predict` cho dữ kiện nhập tay giữ nguyên.

Form dự đoán bác sĩ bổ sung các trường tuỳ chọn (mặc định rỗng cho input cũ): `lesions[].count`, `palpation: string[]`, `depth`; `history.chiefComplaint`, `courseDescription`, `surgery`, `habits`. Palpation lưu ID Descriptor; các trường text giữ lời nhập và chuẩn hoá qua luồng phần bổ sung. Số đo vẫn là length/width/diameter theo từng tổn thương, đơn vị cm. Các trường nerves/motorSensory cũ giữ trong wire nhưng không còn ô nhập riêng trên form mới.

## Thăm khám và sinh bản nháp theo bệnh bác sĩ chọn

- `POST /api/v1/doctor/diagnosis/predict`: trả ứng viên có `disease_id`, không tạo `record`. Màn Chẩn đoán độc lập và màn Thăm khám dùng chung luồng predict → chọn bệnh → report.
- `POST /api/v1/doctor/diagnosis/report`: `{form: DiagnosisInput, disease_id: string}` → `{data: {disease_id, diagnosis, record, sources, disclaimer}}`. Bệnh không có trong graph → 422; dịch vụ/model lỗi → 502.
- Cả hai yêu cầu JWT doctor/admin, gateway đã chuyển tiếp prefix `/doctor/diagnosis/**` tới ai. Chỉ sinh bản nháp, không ghi vào service nào. Chốt vẫn dùng `/doctor/encounters/{id}/finalize` và kiểm quyền bác sĩ phụ trách tại encounter.

## Dọn API knowledge không còn consumer (08/12/2026)

Đã bỏ 6 endpoint: `GET /reference/search`, `GET /vocabulary/common/search`, `POST /vocabulary/terms/{term_id}/definitions`, `GET /internal/graph/vocabulary`, `POST /internal/search/filtered`, `GET /admin/documents/documents/{document_id}/outline`. Các route public có prefix `/api/v1`; internal không qua gateway. Giữ `PUT /outline`, vocabulary terms, retrieval semantic/BM25/graph, API dự đoán, fact bệnh nhân, case/reindex. Chi tiết nơi gọi và phần code dọn kèm: `docs/notice/knowledge-api-surface.md`.

Từ 08/12/2026 đã bỏ toàn bộ hợp đồng case/graph bệnh nhân. Identity trả thêm `long_term_facts` trong chi tiết hồ sơ nội bộ (`clinical_facts` đã bỏ ở identity V7, 10/12/2026); clinical đọc để hiện ở chi tiết lịch, encounter đọc để điền form chốt và lưu snapshot phiếu. Xem `docs/notice/patient-fact-graph.md`.
