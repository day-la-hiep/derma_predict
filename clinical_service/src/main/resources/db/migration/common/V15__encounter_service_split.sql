-- Lần khám, phiếu kết luận, ảnh chuyển sang encounter service (database `encounter`, chép bằng scripts/split-encounter-data.sh).
-- Lịch hẹn giữ id mềm của lần khám. Bảng cũ (encounters, final_reports, patient_images) để nguyên, chưa xoá.
ALTER TABLE appointments ADD COLUMN encounter_id VARCHAR(64);
UPDATE appointments SET encounter_id = (SELECT e.id FROM encounters e WHERE e.appointment_id = appointments.id);

-- ca khám trước đây viết cứng trong code: 4 ca, mỗi ca 120 phút, 5 suất mỗi bác sĩ
CREATE TABLE clinic_shifts (
    id               VARCHAR(64) PRIMARY KEY,
    start_time       TIME        NOT NULL,
    duration_minutes INTEGER     NOT NULL,
    capacity         INTEGER     NOT NULL,
    active           BOOLEAN     NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_clinic_shifts_start_time UNIQUE (start_time),
    CONSTRAINT ck_clinic_shifts_positive CHECK (duration_minutes > 0 AND capacity > 0)
);
INSERT INTO clinic_shifts (id, start_time, duration_minutes, capacity, active) VALUES
    ('shift-0800', '08:00:00', 120, 5, TRUE),
    ('shift-1000', '10:00:00', 120, 5, TRUE),
    ('shift-1330', '13:30:00', 120, 5, TRUE),
    ('shift-1530', '15:30:00', 120, 5, TRUE);
