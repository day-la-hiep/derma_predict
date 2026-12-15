# Chat bệnh nhân: chỉ còn hỏi đáp (từ 2026-12-05)

Code: `ai_service/app/flows/chat.py` (node `qa`), prompt `ai_service/app/prompt/chat_prompt.py`.

## Quy tắc
- **Chat graph là `START → qa → END`.** Mỗi lượt: viết lại câu hỏi theo hội thoại → `run_hybrid` (semantic + BM25 + graph trên sách, rerank; xem `hybrid-graph-leg.md`) → LLM trả lời có `[E#]`. Code tự thêm khối "Nguồn tham khảo" và `DISCLAIMER` sau câu trả lời. Không còn triage, tiền chẩn đoán v3, hỏi lại để thu thập triệu chứng.
- **Trò chuyện thông thường không tra sách.** Bước viết lại câu hỏi (giờ chạy cả ở lượt đầu, thêm một lần gọi LLM) trả `KHONG_TRA_CUU` cho lời chào, cảm ơn, câu ngoài da liễu; khi đó trả lời bằng `SMALL_TALK_SYSTEM`, không nguồn, không `DISCLAIMER`. Model viết lại lỗi thì coi như câu hỏi thường. Tin có ảnh luôn đi luồng tra cứu.
- **Không lưu gì về bệnh nhân từ chat.** ai không gọi `knowledge /internal/patient-facts/apply` và không gọi `clinical /internal/episodes/apply-turn` nữa. Chat không tạo dữ kiện, giả thuyết, dự đoán CNN hay đợt bệnh.
- **Ảnh chỉ là ngữ cảnh của lượt đó.** CNN top-3 đưa vào prompt, không lưu. Chỉ gửi ảnh mà không viết gì thì tra sách theo nhãn top-1 của CNN.
- **Không cá nhân hoá, phạm vi là một hội thoại.** AI chỉ đọc tin của chính hội thoại đó (checkpoint theo `conversation_id`), không đọc hồ sơ, tiền sử hay hội thoại khác. `AgentContext` không có `user_id` / `patient_profile_id`. Hội thoại chat AI cũng không gắn hồ sơ: consultation migration `V4` cho `patient_profile_id` được null, tạo chat không nhận hồ sơ, `/internal/conversations/{id}` chỉ trả `model`, `image_model`. FE bỏ chọn hồ sơ (`/chats/new`) và không lọc sidebar theo hồ sơ.
- Lịch sử hội thoại vẫn nằm trong checkpoint LangGraph (`ChatState` chỉ còn `messages`). Model thấy tối đa `HISTORY_MESSAGES = 8` tin gần nhất.

## Điểm cần lưu ý
- **conversation V6 (10/12/2026) bỏ hẳn cột kênh cũ:** `kind`, `patient_profile_id`, `doctor_id`, `encounter_id`, `followup_until` của hội thoại và `video_call_id`, `consultation_session_id` của tin nhắn; `messages.sender` đổi thành `role` (`patient` | `ai`). Endpoint `/internal/patients/{id}/has-data` và `/internal/messages` của conversation đã xoá; identity chỉ hỏi encounter trước khi xoá hồ sơ.
- Checkpoint cũ còn các khoá `diag` / `route`. Graph mới bỏ qua các khoá này và vẫn đọc được `messages` (đã thử với `InMemorySaver`).
- Token stream ra FE là văn bản thô của model. Bản cuối trong `message.done` khác bản stream: mã `[E#]` không có trong danh sách đã bị bỏ, và có thêm nguồn cùng câu miễn trừ.
- **Phía bác sĩ chỉ còn dữ kiện dài hạn của hồ sơ.** `POST /internal/extract-facts-from-description` đã xoá (10/12/2026). Graph bệnh nhân đã bỏ từ 08/12/2026; dữ kiện nằm ở `patient_profiles` của identity.
- Từ 2026-12-07 đã bỏ `ClinicalEpisode`, `AiHypothesis` và endpoint `clinical /internal/episodes/apply-turn` khỏi code/UI. Bảng và cột lịch sử giữ nguyên để không mất dữ liệu cũ; xem `clinical-facts.md`.
- Đã xoá `ai_service/evaluation/` và `ai_service/data/evaluation/` (phần git theo dõi), vì cả hai chỉ chấm ca chẩn đoán. Dữ liệu testset chưa theo dõi git (`ai_service/data/evaluation/v3/testset/`, ~61 MB) vẫn nằm trên máy. `.gitignore` của thư mục đó được giữ lại để dữ liệu (giấy phép không cho đưa lên repo) không bị commit nhầm.
