# [Lưu ý] Đã bỏ kênh theo dõi sau khám

Từ 2026-12-07, hệ thống không còn chat bác sĩ ↔ bệnh nhân sau khám hoặc gọi video. Chat AI vẫn hoạt động độc lập. Lịch hẹn, check-in, lần khám và báo cáo kết luận vẫn giữ nguyên.

## Phạm vi

- Đã bỏ frontend `features/followup`, `features/video-call`, nút mở kênh, tab Trao đổi và cột Trao đổi trong bảng ca khám.
- Đã bỏ API `/followup-channels/*`, `/doctor/followup-channels`, `/video-calls/*`, `/conversations/{id}/video-calls` và API nội bộ tạo/đặt hạn kênh.
- Bắt đầu khám và chốt kết luận không gọi consultation để tạo kênh hoặc đặt hạn nữa.
- API đọc tin, SSE, gửi tin, đổi model và dừng lượt chỉ chấp nhận hội thoại `ai_chat` của chủ tài khoản. ID kênh cũ trả 404, không được biến thành lượt chat AI.

## Dữ liệu lịch sử

Không chạy migration xoá dữ liệu. Các hội thoại `doctor_followup`, tin nhắn, bảng `video_calls` và cột kênh cũ vẫn được giữ trong DB nhưng không xuất hiện trên UI. `consultation_sessions`, `pre_consultation_reports` cũng là dữ liệu cũ, không được khôi phục thành flow mới.

Cập nhật 10/12/2026: conversation V6 đã bỏ các cột kênh cũ (`kind`, `doctor_id`, `encounter_id`, `followup_until`, `patient_profile_id`, `video_call_id`, `consultation_session_id`) và endpoint `has-data`. Bảng `video_calls`, `consultation_sessions` vẫn còn nhưng không còn cột nào trỏ tới.

## Flow khám sau khi bỏ đợt bệnh

`ClinicalEpisode` cũng đã được bỏ theo yêu cầu cùng ngày. Lịch hẹn → lần khám → báo cáo kết luận; xem `clinical-facts.md`. Dữ liệu lịch sử vẫn giữ nguyên.
