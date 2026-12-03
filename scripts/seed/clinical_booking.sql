-- Lịch hẹn mẫu cho luồng đặt lịch theo ca 2 giờ (08:00, 10:00, 13:30, 15:30; mỗi bác sĩ tối đa 5 suất/ca) / lễ tân / bác sĩ, tính theo NGÀY HIỆN TẠI (giờ Việt Nam) nên chạy lại là có lịch hôm nay.
-- Chạy lại được: xoá các dòng 'seed2-%' rồi nạp lại; không đụng dữ liệu khác. Cần identity_booking.sql (hồ sơ, bác sĩ).
BEGIN;

-- giờ bắt đầu ca: ngày (lệch so với hôm nay) + giờ theo giờ Việt Nam
CREATE FUNCTION pg_temp.slot(day_offset int, hhmm text) RETURNS timestamptz LANGUAGE sql AS $$
    SELECT ((date_trunc('day', now() AT TIME ZONE 'Asia/Ho_Chi_Minh') + make_interval(days => day_offset) + hhmm::time) AT TIME ZONE 'Asia/Ho_Chi_Minh')
$$;

DELETE FROM finalize_reports WHERE id LIKE 'seed2-%';
DELETE FROM encounters WHERE id LIKE 'seed2-%';
DELETE FROM appointments WHERE id LIKE 'seed2-%';
DELETE FROM clinical_episodes WHERE id LIKE 'seed2-%';

-- đợt bệnh cho lịch đang khám / đã khám (bắt đầu khám tạo đợt 'nhieu_vung' khi lịch không gắn đợt từ chat)
INSERT INTO clinical_episodes (id, patient_profile_id, body_site, status, summary, urgency, opened_at, updated_at, closed_at) VALUES
    ('seed2-ep-mai', 'pp-user-2-self', 'nhieu_vung', 'in_exam', '', 'monitor', pg_temp.slot(0, '08:00'), pg_temp.slot(0, '08:30'), NULL),
    ('seed2-ep-bao', 'pp-user-3-self', 'nhieu_vung', 'closed', '', 'monitor', pg_temp.slot(0, '08:00'), pg_temp.slot(0, '08:25'), pg_temp.slot(0, '08:25')),
    ('seed2-ep-linh', 'pp-user-4-self', 'nhieu_vung', 'closed', '', 'monitor', pg_temp.slot(0, '08:00'), pg_temp.slot(0, '08:40'), pg_temp.slot(0, '08:40')),
    ('seed2-ep-khoi', 'pp-user-6-self', 'nhieu_vung', 'closed', '', 'monitor', pg_temp.slot(-7, '13:30'), pg_temp.slot(-7, '14:00'), pg_temp.slot(-7, '14:00'));

INSERT INTO appointments (id, patient_profile_id, episode_id, doctor_id, doctor_name, scheduled_at, status, reason, cancel_reason, created_at, intake_facts) VALUES
    -- hôm nay: đủ trạng thái cho màn lễ tân và bảng ca khám của bác sĩ
    ('seed2-appt-bao-done', 'pp-user-3-self', 'seed2-ep-bao', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(0, '08:00'), 'done',
        E'Mặt nổi nhiều mụn viêm ở trán và cằm khoảng 3 tuần, hơi đau khi chạm.\nTriệu chứng: Mụn viêm / mụn ẩn.\nThời gian xuất hiện: Vài tuần.', NULL, pg_temp.slot(-3, '20:15'),
        '[{"fact_type":"lesion","template_label":"Mụn viêm","detail":"nhiều mụn viêm","site_text":"trán và cằm","onset_text":"khoảng 3 tuần"},{"fact_type":"symptom","template_label":"Đau khi chạm","detail":"hơi đau khi chạm","site_text":"trán và cằm","onset_text":""}]'),
    ('seed2-appt-linh-done', 'pp-user-4-self', 'seed2-ep-linh', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(0, '08:00'), 'done',
        E'Hai bàn tay đỏ, khô rát sau khi dùng nước rửa chén mới 1 tuần.\nThời gian xuất hiện: Khoảng 1 tuần.', NULL, pg_temp.slot(-2, '09:40'),
        '[{"fact_type":"lesion","template_label":"Da đỏ khô","detail":"đỏ, khô","site_text":"hai bàn tay","onset_text":"1 tuần"},{"fact_type":"trigger","template_label":"Nước rửa chén mới","detail":"sau khi dùng nước rửa chén mới","site_text":"","onset_text":""}]'),
    ('seed2-appt-nam-noshow', 'pp-user-5-self', NULL, 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(0, '08:00'), 'no_show',
        'Da đầu nhiều gàu, ngứa, rụng tóc nhiều hơn bình thường.', NULL, pg_temp.slot(-4, '18:05'), '[]'),
    ('seed2-appt-mai-exam', 'pp-user-2-self', 'seed2-ep-mai', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(0, '08:00'), 'in_progress',
        E'Vùng má và mũi đỏ, nổi mụn nhỏ, nóng rát khi ra nắng khoảng 2 tháng nay. Đang bôi kem trị mụn tự mua.\nTriệu chứng: Mụn viêm / mụn ẩn.\nTiền sử dị ứng / thuốc: Dị ứng Corticoid bôi.', NULL, pg_temp.slot(-2, '21:30'),
        '[{"fact_type":"lesion","template_label":"Da đỏ có mụn nhỏ","detail":"đỏ, nổi mụn nhỏ","site_text":"má và mũi","onset_text":"khoảng 2 tháng"},{"fact_type":"symptom","template_label":"Nóng rát khi ra nắng","detail":"nóng rát khi ra nắng","site_text":"má và mũi","onset_text":""},{"fact_type":"allergy","template_label":"Dị ứng corticoid bôi","detail":"dị ứng corticoid bôi","site_text":"","onset_text":""},{"fact_type":"medication","template_label":"Kem trị mụn tự mua","detail":"đang bôi kem trị mụn tự mua","site_text":"","onset_text":""}]'),
    ('seed2-appt-han-checkin', 'pp-user-2-child', NULL, 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(0, '10:00'), 'checked_in',
        E'Bé nổi mẩn đỏ thành từng đám ở bụng và lưng sau khi ăn hải sản tối qua, ngứa nhiều.\nTriệu chứng: Ngứa / phát ban.\nThời gian xuất hiện: Dưới 3 ngày.', NULL, pg_temp.slot(-3, '07:50'),
        '[{"fact_type":"lesion","template_label":"Mẩn đỏ thành đám","detail":"mẩn đỏ thành từng đám","site_text":"bụng và lưng","onset_text":"tối qua"},{"fact_type":"symptom","template_label":"Ngứa nhiều","detail":"ngứa nhiều","site_text":"bụng và lưng","onset_text":""},{"fact_type":"trigger","template_label":"Ăn hải sản","detail":"sau khi ăn hải sản","site_text":"","onset_text":""}]'),
    ('seed2-appt-khoi-checkin', 'pp-user-6-self', NULL, 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(0, '10:00'), 'checked_in',
        E'Tái khám mụn sau 1 tuần dùng thuốc, mụn đã giảm nhưng da khô bong.\nTriệu chứng: Khô bong tróc da.', NULL, pg_temp.slot(-1, '15:00'),
        '[{"fact_type":"lesion","template_label":"Da khô bong","detail":"da khô bong","site_text":"mặt","onset_text":""}]'),
    ('seed2-appt-tam-confirmed', 'pp-user-7-self', NULL, 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(0, '13:30'), 'confirmed',
        E'Xuất hiện các mảng sạm nâu ở hai bên gò má, đậm hơn sau mùa hè.\nTriệu chứng: Nám / sạm da.\nThời gian xuất hiện: Hơn 1 tháng.', NULL, pg_temp.slot(-3, '10:10'),
        '[{"fact_type":"lesion","template_label":"Mảng sạm nâu","detail":"mảng sạm nâu","site_text":"hai bên gò má","onset_text":"hơn 1 tháng"}]'),
    ('seed2-appt-trang-confirmed', 'pp-user-8-self', NULL, 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(0, '13:30'), 'confirmed',
        E'Lưng và ngực nổi nhiều mụn đỏ nhỏ, ngứa khi ra mồ hôi.\nTriệu chứng: Mụn viêm / mụn ẩn, Ngứa / phát ban.', NULL, pg_temp.slot(-2, '16:45'),
        '[{"fact_type":"lesion","template_label":"Mụn đỏ nhỏ","detail":"nhiều mụn đỏ nhỏ","site_text":"lưng và ngực","onset_text":""},{"fact_type":"symptom","template_label":"Ngứa khi ra mồ hôi","detail":"ngứa khi ra mồ hôi","site_text":"lưng và ngực","onset_text":""}]'),
    ('seed2-appt-spouse-confirmed', 'pp-user-1-spouse', NULL, 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(0, '15:30'), 'confirmed',
        E'Gót chân nứt nẻ, đau khi đi lại, đã bôi kem dưỡng nhưng không đỡ.\nThời gian xuất hiện: Vài tuần.', NULL, pg_temp.slot(-1, '12:20'),
        '[{"fact_type":"lesion","template_label":"Nứt nẻ gót chân","detail":"gót chân nứt nẻ","site_text":"gót chân","onset_text":"vài tuần"},{"fact_type":"symptom","template_label":"Đau khi đi lại","detail":"đau khi đi lại","site_text":"gót chân","onset_text":""}]'),
    ('seed2-appt-nam-confirmed', 'pp-user-5-self', NULL, 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(0, '15:30'), 'confirmed',
        'Đặt lại lịch: da đầu nhiều gàu, ngứa, rụng tóc nhiều hơn bình thường.', NULL, pg_temp.slot(0, '07:30'), '[]'),
    -- các ngày tới: đã hẹn / đã huỷ
    ('seed2-appt-khoi-requested', 'pp-user-6-self', NULL, 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(1, '08:00'), 'confirmed',
        'Nổi mề đay từng đợt mỗi khi trời lạnh, ngứa nhiều về đêm.', NULL, pg_temp.slot(0, '06:40'),
        '[{"fact_type":"lesion","template_label":"Mề đay","detail":"nổi mề đay từng đợt","site_text":"","onset_text":""},{"fact_type":"trigger","template_label":"Trời lạnh","detail":"mỗi khi trời lạnh","site_text":"","onset_text":""}]'),
    ('seed2-appt-tam-next', 'pp-user-7-self', NULL, 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(1, '08:00'), 'confirmed',
        'Muốn tư vấn điều trị sẹo rỗ sau mụn ở hai má.', NULL, pg_temp.slot(-1, '19:00'), '[]'),
    ('seed2-appt-trang-requested', 'pp-user-8-self', NULL, 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(1, '10:00'), 'confirmed',
        'Vùng cổ và nách sẫm màu, dày lên trong vài tháng gần đây.', NULL, pg_temp.slot(0, '05:15'), '[]'),
    ('seed2-appt-mai-followup', 'pp-user-2-self', NULL, 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(2, '13:30'), 'confirmed',
        'Tái khám theo hẹn sau khi đổi thuốc bôi.', NULL, pg_temp.slot(0, '07:00'), '[]'),
    ('seed2-appt-linh-requested', 'pp-user-4-self', NULL, 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(2, '08:00'), 'confirmed',
        'Hai bàn tay vẫn còn khô rát, muốn khám thêm về dị ứng.', NULL, pg_temp.slot(0, '09:30'), '[]'),
    ('seed2-appt-self-next', 'pp-user-1-self', NULL, 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(3, '10:00'), 'confirmed',
        'Kiểm tra lại vùng da khuỷu tay sau đợt điều trị chàm.', NULL, pg_temp.slot(-1, '20:00'), '[]'),
    ('seed2-appt-bao-cancelled', 'pp-user-3-self', NULL, 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(2, '08:00'), 'cancelled',
        'Tái khám mụn.', 'Bận việc đột xuất', pg_temp.slot(-1, '11:00'), '[]'),
    ('seed2-appt-self-cancelled', 'pp-user-1-self', NULL, 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(-3, '15:30'), 'cancelled',
        'Da đầu ngứa, có vảy.', 'Bác sĩ bận đột xuất', pg_temp.slot(-6, '08:00'), '[]'),
    -- tuần trước: đã khám xong, có kết luận
    ('seed2-appt-khoi-done', 'pp-user-6-self', 'seed2-ep-khoi', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(-7, '13:30'), 'done',
        'Mặt nổi nhiều mụn đầu đen và mụn viêm, da dầu.', NULL, pg_temp.slot(-9, '10:00'), '[]')
ON CONFLICT DO NOTHING;

-- giờ check-in: thứ tự khám trong ca theo giờ này (FIFO), không theo giờ đặt lịch
UPDATE appointments a SET checked_in_at = a.scheduled_at + make_interval(mins => v.minutes)
FROM (VALUES ('seed2-appt-bao-done', -12), ('seed2-appt-linh-done', -5), ('seed2-appt-mai-exam', 20),
             ('seed2-appt-khoi-checkin', -4), ('seed2-appt-han-checkin', 9), ('seed2-appt-khoi-done', -10)) AS v(id, minutes)
WHERE a.id = v.id;
-- lịch trong scripts/seed/clinical.sql nạp sau migration V7 nên chưa có giờ check-in
UPDATE appointments SET checked_in_at = scheduled_at WHERE id LIKE 'seed-%' AND checked_in_at IS NULL AND status IN ('checked_in', 'in_progress', 'done');

INSERT INTO encounters (id, appointment_id, patient_profile_id, doctor_id, status, opened_at, closed_at)
SELECT e.id, e.appointment_id, a.patient_profile_id, a.doctor_id, e.status, a.checked_in_at + interval '10 minutes', CASE WHEN e.status = 'closed' THEN a.checked_in_at + interval '35 minutes' END
FROM (VALUES ('seed2-enc-bao', 'seed2-appt-bao-done', 'closed'), ('seed2-enc-linh', 'seed2-appt-linh-done', 'closed'),
             ('seed2-enc-mai', 'seed2-appt-mai-exam', 'open'), ('seed2-enc-khoi', 'seed2-appt-khoi-done', 'closed')) AS e(id, appointment_id, status)
JOIN appointments a ON a.id = e.appointment_id;

INSERT INTO finalize_reports (id, patient_profile_id, doctor_id, doctor_name, diagnosis, notes, is_reference_case, encounter_id, diagnosis_code, snapshot, created_at)
SELECT r.id, a.patient_profile_id, a.doctor_id, a.doctor_name, r.diagnosis, r.notes, FALSE, r.encounter_id, r.code,
       json_build_object('assessment', json_build_object('reasoning', r.reasoning, 'urgency', 'monitor', 'instructions', r.instructions::json, 'description', r.description),
                         'clinical_facts', '[]'::json, 'removed_facts', '[]'::json)::text,
       a.checked_in_at + interval '35 minutes'
FROM (VALUES
    ('seed2-fr-bao', 'seed2-enc-bao', 'Acne', 'Mụn trứng cá thể viêm mức độ vừa', 'Bôi thuốc buổi tối, tái khám sau 4 tuần.',
        'Nhiều sẩn viêm và mụn mủ ở trán, cằm; không có nang lớn.', '["Rửa mặt dịu nhẹ hai lần mỗi ngày.","Không nặn mụn.","Bôi thuốc theo đơn vào buổi tối."]', 'Sẩn viêm rải rác vùng trán và cằm, vài mụn mủ nhỏ.'),
    ('seed2-fr-linh', 'seed2-enc-linh', 'Eczema', 'Viêm da tiếp xúc kích ứng ở hai bàn tay', 'Ngừng dùng nước rửa chén mới, đeo găng khi làm việc nhà.',
        'Ban đỏ, khô, nứt nhẹ ở mu và lòng bàn tay, khởi phát sau khi đổi chất tẩy rửa.', '["Đeo găng tay khi tiếp xúc chất tẩy rửa.","Dưỡng ẩm nhiều lần trong ngày."]', 'Da hai bàn tay đỏ, khô, có vết nứt nhỏ.'),
    ('seed2-fr-khoi', 'seed2-enc-khoi', 'Acne', 'Mụn trứng cá hỗn hợp (đầu đen và viêm) trên nền da dầu', 'Tái khám sau 1 tuần để đánh giá đáp ứng thuốc.',
        'Nhiều nhân mụn đầu đen vùng mũi, sẩn viêm hai má, da tiết nhiều dầu.', '["Dùng sữa rửa mặt cho da dầu.","Bôi thuốc mỏng vào buổi tối, tăng dần."]', 'Nhân mụn đầu đen và sẩn viêm vùng mũi, má.')
) AS r(id, encounter_id, code, diagnosis, notes, reasoning, instructions, description)
JOIN encounters e ON e.id = r.encounter_id
JOIN appointments a ON a.id = e.appointment_id;

COMMIT;
