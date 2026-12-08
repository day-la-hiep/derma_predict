-- Chat AI không cá nhân hoá: hội thoại mới không gắn hồ sơ bệnh nhân. Chỉ kênh theo dõi (doctor_followup) còn ghi cột này.
-- Giữ nguyên giá trị của hội thoại cũ (không xoá dữ liệu); code không đọc cột này cho ai_chat nữa.
ALTER TABLE conversations ALTER COLUMN patient_profile_id DROP NOT NULL;
