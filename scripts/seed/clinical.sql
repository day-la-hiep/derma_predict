-- Dữ liệu mẫu database clinical (không phải migration Flyway nên sửa tự do). Nạp bởi scripts/reseed-user-data.sh sau consultation.sql.
-- Mã hồ sơ/bác sĩ khớp seed identity (V2__seed_demo.sql); mã tin nhắn nguồn khớp consultation.sql.
-- Các tình huống: ca đã khám, đang khám, đã hẹn, chưa đặt lịch, lịch bị huỷ.

-- dữ kiện (dị ứng, tiền sử, thuốc, triệu chứng, tổn thương) KHÔNG nằm trong database clinical: chúng lưu ở patient_profiles của identity
-- (long_term_facts); dữ liệu mẫu ở scripts/seed/patient_facts.json, nạp bởi scripts/migrate-patient-facts.py trong reseed-user-data.sh.

-- ---------------------------------------------------------------- lịch hẹn (confirmed | in_progress | done | cancelled | no_show)
INSERT INTO appointments (id, patient_profile_id, doctor_id, doctor_name, scheduled_at, status, reason, cancel_reason, created_at) VALUES
    ('seed-appt-self-face', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '45 days', 'done', 'Đỏ da hai bên má kéo dài', NULL, now() - interval '46 days'),
    ('seed-appt-self-tay', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '20 days', 'done', 'Ngứa mảng da ở khuỷu tay', NULL, now() - interval '21 days'),
    ('seed-appt-spouse-mat', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '10 days', 'done', 'Mụn viêm ở cằm và má', NULL, now() - interval '11 days'),
    ('seed-appt-spouse-chan', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', now() + interval '3 days', 'confirmed', 'Da cẳng chân khô nứt, ngứa', NULL, now() - interval '12 hours'),
    ('seed-appt-child-tay', 'pp-user-1-child', 'doctor-1', 'BS. Trần Thị Bình', now() + interval '1 day', 'confirmed', 'Con nổi mẩn đỏ ở cánh tay', NULL, now() - interval '2 days'),
    ('seed-appt-parent-face', 'pp-user-1-parent', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '30 minutes', 'in_progress', 'Mẹ bị đỏ rát ở mặt hơn một tháng', NULL, now() - interval '3 days'),
    ('seed-appt-child-old', 'pp-user-1-child', NULL, NULL, now() - interval '35 days', 'cancelled', 'Mụn nước ở lòng bàn tay', 'Bệnh nhân báo bận, đổi sang dịp khác', now() - interval '40 days');

-- lần khám và phiếu kết luận nằm ở database encounter: scripts/seed/encounter.sql; appointments.encounter_id gán ở cuối clinical_booking.sql
