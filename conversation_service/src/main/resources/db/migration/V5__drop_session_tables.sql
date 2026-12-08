-- Bỏ phiên tư vấn bác sĩ, cuộc gọi video và báo cáo tiền tư vấn: code không còn dùng.
-- Cột video_call_id / consultation_session_id của messages giữ lại để không mất dữ liệu tin nhắn cũ, chỉ bỏ FK.
ALTER TABLE messages DROP CONSTRAINT fk_messages_video_call_id_video_calls;
ALTER TABLE messages DROP CONSTRAINT fk_messages_consultation_session_id_consultation_sessions;
DROP TABLE pre_consultation_reports;
DROP TABLE video_calls;
DROP TABLE consultation_sessions;
