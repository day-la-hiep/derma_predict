-- Đặt lịch không qua chat AI: lịch có thể chưa gắn đợt bệnh (bác sĩ gắn sau hoặc tạo lúc bắt đầu khám).
-- Lễ tân check-in khi bệnh nhân đến: thêm trạng thái checked_in giữa confirmed và in_progress.
-- intake_facts: dữ kiện AI trích từ mô tả lúc đặt lịch, chỉ hiển thị cho bác sĩ (JSON list).
ALTER TABLE appointments ALTER COLUMN episode_id DROP NOT NULL;
ALTER TABLE appointments ADD COLUMN intake_facts TEXT NOT NULL DEFAULT '[]';
ALTER TABLE appointments DROP CONSTRAINT ck_appointments_status_valid;
ALTER TABLE appointments ADD CONSTRAINT ck_appointments_status_valid
    CHECK (status IN ('requested', 'confirmed', 'checked_in', 'in_progress', 'done', 'cancelled', 'no_show'));
