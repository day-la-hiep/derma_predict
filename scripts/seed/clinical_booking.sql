-- Lịch hẹn mẫu cho luồng đặt lịch theo ca 2 giờ (08:00, 10:00, 13:30, 15:30; mỗi bác sĩ tối đa 5 suất/ca) / lễ tân / bác sĩ, tính theo THỜI ĐIỂM CHẠY (giờ Việt Nam):
-- lịch "hôm nay" bám theo ca hiện tại (pg_temp.shift) nên chạy lại lúc nào cũng có hàng chờ trong ca đang mở, ca trước đã khám/vắng, ca sau đã hẹn.
-- Chạy lại được: xoá các dòng 'seed2-%' rồi nạp lại; không đụng dữ liệu khác. Cần identity_booking.sql (hồ sơ, bác sĩ).
BEGIN;

-- giờ bắt đầu ca: ngày (lệch so với hôm nay) + giờ theo giờ Việt Nam
CREATE FUNCTION pg_temp.slot(day_offset int, hhmm text) RETURNS timestamptz LANGUAGE sql AS $$
    SELECT ((date_trunc('day', now() AT TIME ZONE 'Asia/Ho_Chi_Minh') + make_interval(days => day_offset) + hhmm::time) AT TIME ZONE 'Asia/Ho_Chi_Minh')
$$;

-- đầu ca thứ k tính từ ca hiện tại, chọn giống màn bác sĩ (fe currentShift): ca đang diễn ra, chưa tới giờ thì ca sắp tới, hết giờ thì ca cuối ngày
CREATE FUNCTION pg_temp.shift(k int) RETURNS timestamptz LANGUAGE plpgsql AS $$
DECLARE
    starts time[] := ARRAY['08:00', '10:00', '13:30', '15:30']::time[];
    local_now timestamp := now() AT TIME ZONE 'Asia/Ho_Chi_Minh';
    cur int := 4;
    n int;
BEGIN
    FOR i IN 1..4 LOOP
        IF local_now::time < starts[i] + interval '2 hours' THEN
            cur := i;
            EXIT;
        END IF;
    END LOOP;
    n := cur - 1 + k;
    RETURN (date_trunc('day', local_now) + make_interval(days => floor(n / 4.0)::int) + starts[(n % 4 + 4) % 4 + 1]) AT TIME ZONE 'Asia/Ho_Chi_Minh';
END $$;

DELETE FROM final_reports WHERE id LIKE 'seed2-%';
DELETE FROM encounters WHERE id LIKE 'seed2-%';
DELETE FROM appointments WHERE id LIKE 'seed2-%';

INSERT INTO appointments (id, patient_profile_id, doctor_id, doctor_name, scheduled_at, status, reason, cancel_reason, created_at, intake_facts) VALUES
    -- quanh ca hiện tại: ca trước đã khám / vắng, ca hiện tại có người chờ và đang khám, hai ca sau đã hẹn
    ('seed2-appt-bao-done', 'pp-user-3-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.shift(-1), 'done',
        E'Mặt nổi nhiều mụn viêm ở trán và cằm khoảng 3 tuần, hơi đau khi chạm.\nTriệu chứng: Mụn viêm / mụn ẩn.\nThời gian xuất hiện: Vài tuần.', NULL, pg_temp.slot(-3, '20:15'),
        '[{"fact_type":"lesion","template_label":"Mụn viêm","detail":"nhiều mụn viêm","site_text":"trán và cằm","onset_text":"khoảng 3 tuần"},{"fact_type":"symptom","template_label":"Đau khi chạm","detail":"hơi đau khi chạm","site_text":"trán và cằm","onset_text":""}]'),
    ('seed2-appt-linh-done', 'pp-user-4-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(0), 'done',
        E'Hai bàn tay đỏ, khô rát sau khi dùng nước rửa chén mới 1 tuần.\nThời gian xuất hiện: Khoảng 1 tuần.', NULL, pg_temp.slot(-2, '09:40'),
        '[{"fact_type":"lesion","template_label":"Da đỏ khô","detail":"đỏ, khô","site_text":"hai bàn tay","onset_text":"1 tuần"},{"fact_type":"trigger","template_label":"Nước rửa chén mới","detail":"sau khi dùng nước rửa chén mới","site_text":"","onset_text":""}]'),
    ('seed2-appt-nam-noshow', 'pp-user-5-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.shift(-1), 'no_show',
        'Da đầu nhiều gàu, ngứa, rụng tóc nhiều hơn bình thường.', NULL, pg_temp.slot(-4, '18:05'), '[]'),
    ('seed2-appt-mai-exam', 'pp-user-2-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.shift(0), 'in_progress',
        E'Vùng má và mũi đỏ, nổi mụn nhỏ, nóng rát khi ra nắng khoảng 2 tháng nay. Đang bôi kem trị mụn tự mua.\nTriệu chứng: Mụn viêm / mụn ẩn.\nTiền sử dị ứng / thuốc: Dị ứng Corticoid bôi.', NULL, pg_temp.slot(-2, '21:30'),
        '[{"fact_type":"lesion","template_label":"Da đỏ có mụn nhỏ","detail":"đỏ, nổi mụn nhỏ","site_text":"má và mũi","onset_text":"khoảng 2 tháng"},{"fact_type":"symptom","template_label":"Nóng rát khi ra nắng","detail":"nóng rát khi ra nắng","site_text":"má và mũi","onset_text":""},{"fact_type":"allergy","template_label":"Dị ứng corticoid bôi","detail":"dị ứng corticoid bôi","site_text":"","onset_text":""},{"fact_type":"medication","template_label":"Kem trị mụn tự mua","detail":"đang bôi kem trị mụn tự mua","site_text":"","onset_text":""}]'),
    ('seed2-appt-han-checkin', 'pp-user-2-child', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(0), 'checked_in',
        E'Bé nổi mẩn đỏ thành từng đám ở bụng và lưng sau khi ăn hải sản tối qua, ngứa nhiều.\nTriệu chứng: Ngứa / phát ban.\nThời gian xuất hiện: Dưới 3 ngày.', NULL, pg_temp.slot(-3, '07:50'),
        '[{"fact_type":"lesion","template_label":"Mẩn đỏ thành đám","detail":"mẩn đỏ thành từng đám","site_text":"bụng và lưng","onset_text":"tối qua"},{"fact_type":"symptom","template_label":"Ngứa nhiều","detail":"ngứa nhiều","site_text":"bụng và lưng","onset_text":""},{"fact_type":"trigger","template_label":"Ăn hải sản","detail":"sau khi ăn hải sản","site_text":"","onset_text":""}]'),
    ('seed2-appt-khoi-checkin', 'pp-user-6-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(0), 'checked_in',
        E'Tái khám mụn sau 1 tuần dùng thuốc, mụn đã giảm nhưng da khô bong.\nTriệu chứng: Khô bong tróc da.', NULL, pg_temp.slot(-1, '15:00'),
        '[{"fact_type":"lesion","template_label":"Da khô bong","detail":"da khô bong","site_text":"mặt","onset_text":""}]'),
    ('seed2-appt-tam-confirmed', 'pp-user-7-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(1), 'confirmed',
        E'Xuất hiện các mảng sạm nâu ở hai bên gò má, đậm hơn sau mùa hè.\nTriệu chứng: Nám / sạm da.\nThời gian xuất hiện: Hơn 1 tháng.', NULL, pg_temp.slot(-3, '10:10'),
        '[{"fact_type":"lesion","template_label":"Mảng sạm nâu","detail":"mảng sạm nâu","site_text":"hai bên gò má","onset_text":"hơn 1 tháng"}]'),
    ('seed2-appt-trang-confirmed', 'pp-user-8-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.shift(1), 'confirmed',
        E'Lưng và ngực nổi nhiều mụn đỏ nhỏ, ngứa khi ra mồ hôi.\nTriệu chứng: Mụn viêm / mụn ẩn, Ngứa / phát ban.', NULL, pg_temp.slot(-2, '16:45'),
        '[{"fact_type":"lesion","template_label":"Mụn đỏ nhỏ","detail":"nhiều mụn đỏ nhỏ","site_text":"lưng và ngực","onset_text":""},{"fact_type":"symptom","template_label":"Ngứa khi ra mồ hôi","detail":"ngứa khi ra mồ hôi","site_text":"lưng và ngực","onset_text":""}]'),
    ('seed2-appt-spouse-confirmed', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(2), 'confirmed',
        E'Gót chân nứt nẻ, đau khi đi lại, đã bôi kem dưỡng nhưng không đỡ.\nThời gian xuất hiện: Vài tuần.', NULL, pg_temp.slot(-1, '12:20'),
        '[{"fact_type":"lesion","template_label":"Nứt nẻ gót chân","detail":"gót chân nứt nẻ","site_text":"gót chân","onset_text":"vài tuần"},{"fact_type":"symptom","template_label":"Đau khi đi lại","detail":"đau khi đi lại","site_text":"gót chân","onset_text":""}]'),
    ('seed2-appt-nam-confirmed', 'pp-user-5-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.shift(2), 'confirmed',
        'Đặt lại lịch: da đầu nhiều gàu, ngứa, rụng tóc nhiều hơn bình thường.', NULL, now() - interval '3 hours', '[]'),
    -- các ngày tới: đã hẹn / đã huỷ
    ('seed2-appt-khoi-requested', 'pp-user-6-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(1, '08:00'), 'confirmed',
        'Nổi mề đay từng đợt mỗi khi trời lạnh, ngứa nhiều về đêm.', NULL, now() - interval '3 hours',
        '[{"fact_type":"lesion","template_label":"Mề đay","detail":"nổi mề đay từng đợt","site_text":"","onset_text":""},{"fact_type":"trigger","template_label":"Trời lạnh","detail":"mỗi khi trời lạnh","site_text":"","onset_text":""}]'),
    ('seed2-appt-tam-next', 'pp-user-7-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(1, '08:00'), 'confirmed',
        'Muốn tư vấn điều trị sẹo rỗ sau mụn ở hai má.', NULL, pg_temp.slot(-1, '19:00'), '[]'),
    ('seed2-appt-trang-requested', 'pp-user-8-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(1, '10:00'), 'confirmed',
        'Vùng cổ và nách sẫm màu, dày lên trong vài tháng gần đây.', NULL, now() - interval '3 hours', '[]'),
    ('seed2-appt-mai-followup', 'pp-user-2-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(2, '13:30'), 'confirmed',
        'Tái khám theo hẹn sau khi đổi thuốc bôi.', NULL, now() - interval '3 hours', '[]'),
    ('seed2-appt-linh-requested', 'pp-user-4-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(2, '08:00'), 'confirmed',
        'Hai bàn tay vẫn còn khô rát, muốn khám thêm về dị ứng.', NULL, now() - interval '3 hours', '[]'),
    ('seed2-appt-self-next', 'pp-user-1-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(3, '10:00'), 'confirmed',
        'Kiểm tra lại vùng da khuỷu tay sau đợt điều trị chàm.', NULL, pg_temp.slot(-1, '20:00'), '[]'),
    ('seed2-appt-bao-cancelled', 'pp-user-3-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(2, '08:00'), 'cancelled',
        'Tái khám mụn.', 'Bận việc đột xuất', pg_temp.slot(-1, '11:00'), '[]'),
    ('seed2-appt-self-cancelled', 'pp-user-1-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(-3, '15:30'), 'cancelled',
        'Da đầu ngứa, có vảy.', 'Bác sĩ bận đột xuất', pg_temp.slot(-6, '08:00'), '[]'),
    -- tuần trước: đã khám xong, có kết luận
    ('seed2-appt-khoi-done', 'pp-user-6-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(-7, '13:30'), 'done',
        'Mặt nổi nhiều mụn đầu đen và mụn viêm, da dầu.', NULL, pg_temp.slot(-9, '10:00'), '[]')
ON CONFLICT DO NOTHING;

-- giờ check-in: thứ tự khám trong ca theo giờ này (FIFO), không theo giờ đặt lịch
UPDATE appointments a SET checked_in_at = a.scheduled_at + make_interval(mins => v.minutes)
FROM (VALUES ('seed2-appt-bao-done', -12), ('seed2-appt-khoi-done', -10)) AS v(id, minutes)
WHERE a.id = v.id;
-- ca hiện tại: tính lùi từ lúc chạy để giờ check-in không nằm ở tương lai; Khôi đặt sau bé Hân nhưng đến trước nên STT 1
UPDATE appointments a SET checked_in_at = now() - make_interval(mins => v.minutes)
FROM (VALUES ('seed2-appt-linh-done', 60), ('seed2-appt-mai-exam', 40), ('seed2-appt-khoi-checkin', 25), ('seed2-appt-han-checkin', 12)) AS v(id, minutes)
WHERE a.id = v.id;
-- lịch trong scripts/seed/clinical.sql đặt theo now() ± n ngày nên lệch giờ ca: quy về đầu ca 08:00 của ngày đó, lịch đang khám về ca hiện tại
UPDATE appointments SET scheduled_at = CASE WHEN status = 'in_progress' THEN pg_temp.shift(0)
    ELSE (date_trunc('day', scheduled_at AT TIME ZONE 'Asia/Ho_Chi_Minh') + time '08:00') AT TIME ZONE 'Asia/Ho_Chi_Minh' END
WHERE id LIKE 'seed-appt-%';
UPDATE appointments SET checked_in_at = CASE WHEN status = 'in_progress' THEN now() - interval '50 minutes' ELSE scheduled_at + interval '5 minutes' END
WHERE id LIKE 'seed-appt-%' AND status IN ('checked_in', 'in_progress', 'done');

INSERT INTO encounters (id, appointment_id, patient_profile_id, doctor_id, status, opened_at, closed_at)
SELECT e.id, e.appointment_id, a.patient_profile_id, a.doctor_id, e.status, a.checked_in_at + interval '10 minutes', CASE WHEN e.status = 'closed' THEN a.checked_in_at + interval '35 minutes' END
FROM (VALUES ('seed2-enc-bao', 'seed2-appt-bao-done', 'closed'), ('seed2-enc-linh', 'seed2-appt-linh-done', 'closed'),
             ('seed2-enc-mai', 'seed2-appt-mai-exam', 'open'), ('seed2-enc-khoi', 'seed2-appt-khoi-done', 'closed')) AS e(id, appointment_id, status)
JOIN appointments a ON a.id = e.appointment_id;

INSERT INTO final_reports (id, patient_profile_id, doctor_id, doctor_name, diagnosis, notes, is_reference_case, encounter_id, diagnosis_code, snapshot, created_at)
SELECT r.id, a.patient_profile_id, a.doctor_id, a.doctor_name, r.diagnosis, r.notes, FALSE, r.encounter_id, r.code,
       -- snapshot chụp hồ sơ lúc chốt như clinical làm thật (knowledge bắt buộc có patient_profile khi đồng bộ đồ thị); hồ sơ khớp identity_booking.sql
       json_build_object('patient_profile', json_build_object('full_name', p.full_name, 'dob', p.dob, 'gender', p.gender, 'relationship', 'self', 'phone', p.phone,
                                                              'allergies', '', 'medical_history', ''),
                         'assessment', json_build_object('reasoning', r.reasoning, 'urgency', 'monitor', 'instructions', r.instructions::json, 'description', r.description))::text,
       a.checked_in_at + interval '35 minutes'
FROM (VALUES
    ('seed2-fr-bao', 'seed2-enc-bao', 'Acne', 'Mụn trứng cá thể viêm mức độ vừa', $n$1. Hành chính
Trần Quốc Bảo · Ngày sinh: 30/01/2001 · Nam · 0987 654 321

2. Lý do đến khám
Mặt nổi nhiều mụn viêm ở trán và cằm khoảng 3 tuần, hơi đau khi chạm.

3. Quá trình bệnh lý
Mụn viêm ở trán và cằm khoảng 3 tuần, hơi đau khi chạm; chưa dùng thuốc.

4. Tiền sử
Chưa ghi nhận

5. Thăm khám hiện tại
Sẩn viêm rải rác vùng trán và cằm, vài mụn mủ nhỏ; không có nang lớn.

6. Cận lâm sàng
Chưa ghi nhận
Đề nghị:
- Chưa cần xét nghiệm

7. Tóm tắt – biện luận – chẩn đoán
- Bệnh cảnh: Nam 25 tuổi, mụn viêm vùng trán cằm 3 tuần.
- Căn cứ: Nhiều sẩn viêm và mụn mủ ở trán, cằm; không có nang lớn.
Mụn trứng cá thể viêm mức độ vừa
Phân biệt:
- Viêm nang lông – mụn mủ quanh nang lông, không có nhân mụn

8. Điều trị
Tại chỗ: - Bôi thuốc theo đơn vào buổi tối.
- Rửa mặt dịu nhẹ hai lần mỗi ngày.
Theo dõi: - Tái khám sau 4 tuần.

9. Tiên lượng
- Tiên lượng tốt nếu tuân thủ điều trị.

10. Phòng bệnh
- Không nặn mụn.
- Hạn chế mỹ phẩm gây bít tắc.

Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.$n$,
        'Nhiều sẩn viêm và mụn mủ ở trán, cằm; không có nang lớn.', '["Rửa mặt dịu nhẹ hai lần mỗi ngày.","Không nặn mụn.","Bôi thuốc theo đơn vào buổi tối."]', 'Sẩn viêm rải rác vùng trán và cằm, vài mụn mủ nhỏ.'),
    ('seed2-fr-linh', 'seed2-enc-linh', 'Eczema', 'Viêm da tiếp xúc kích ứng ở hai bàn tay', $n$1. Hành chính
Hoàng Ngọc Linh · Ngày sinh: 05/11/1997 · Nữ · 0903 112 233

2. Lý do đến khám
Hai bàn tay đỏ, khô rát sau khi dùng nước rửa chén mới 1 tuần.

3. Quá trình bệnh lý
Đỏ, khô rát hai bàn tay khoảng 1 tuần, khởi phát sau khi đổi nước rửa chén.

4. Tiền sử
Chưa ghi nhận

5. Thăm khám hiện tại
Ban đỏ, khô, nứt nhẹ ở mu và lòng bàn tay hai bên; không có mụn nước hay rỉ dịch.

6. Cận lâm sàng
Chưa ghi nhận
Đề nghị:
- Test áp nếu tái phát dù đã tránh chất nghi ngờ

7. Tóm tắt – biện luận – chẩn đoán
- Bệnh cảnh: Nữ 29 tuổi, đỏ khô rát hai bàn tay 1 tuần sau khi đổi chất tẩy rửa.
- Căn cứ: Tổn thương khu trú vùng tiếp xúc, khởi phát sau dùng chất tẩy rửa mới.
Viêm da tiếp xúc kích ứng ở hai bàn tay
Phân biệt:
- Viêm da tiếp xúc dị ứng – ngứa nhiều, mụn nước, lan ra ngoài vùng tiếp xúc
- Chàm tổ đỉa – mụn nước sâu ở lòng bàn tay, ngón tay

8. Điều trị
Tại chỗ: - Dưỡng ẩm nhiều lần trong ngày.
- Corticoid bôi ngắn ngày theo đơn.
Theo dõi: - Tái khám nếu không cải thiện sau 2 tuần.

9. Tiên lượng
- Tiên lượng tốt khi tránh được chất kích ứng.

10. Phòng bệnh
- Ngừng dùng nước rửa chén mới.
- Đeo găng tay khi làm việc nhà.

Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.$n$,
        'Ban đỏ, khô, nứt nhẹ ở mu và lòng bàn tay, khởi phát sau khi đổi chất tẩy rửa.', '["Đeo găng tay khi tiếp xúc chất tẩy rửa.","Dưỡng ẩm nhiều lần trong ngày."]', 'Da hai bàn tay đỏ, khô, có vết nứt nhỏ.'),
    ('seed2-fr-khoi', 'seed2-enc-khoi', 'Acne', 'Mụn trứng cá hỗn hợp (đầu đen và viêm) trên nền da dầu', $n$1. Hành chính
Đặng Minh Khôi · Ngày sinh: 19/07/2004 · Nam · 0868 246 810

2. Lý do đến khám
Mặt nổi nhiều mụn đầu đen và mụn viêm, da dầu.

3. Quá trình bệnh lý
Mụn đầu đen và mụn viêm vùng mũi, má vài tháng; da tiết nhiều dầu.

4. Tiền sử
Chưa ghi nhận

5. Thăm khám hiện tại
Nhiều nhân mụn đầu đen vùng mũi, sẩn viêm hai má; da tiết nhiều dầu.

6. Cận lâm sàng
Chưa ghi nhận
Đề nghị:
- Chưa cần xét nghiệm

7. Tóm tắt – biện luận – chẩn đoán
- Bệnh cảnh: Nam 22 tuổi, da dầu, mụn đầu đen và sẩn viêm vùng mũi má.
- Căn cứ: Nhân mụn đầu đen kèm sẩn viêm trên nền da dầu.
Mụn trứng cá hỗn hợp (đầu đen và viêm) trên nền da dầu
Phân biệt:
- Viêm nang lông – mụn mủ quanh nang, không có nhân mụn

8. Điều trị
Tại chỗ: - Bôi thuốc mỏng vào buổi tối, tăng dần.
- Sữa rửa mặt cho da dầu.
Theo dõi: - Tái khám sau 1 tuần để đánh giá đáp ứng thuốc.

9. Tiên lượng
- Tiên lượng tốt nếu tuân thủ điều trị.

10. Phòng bệnh
- Không nặn mụn.
- Làm sạch da sau khi ra mồ hôi.

Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.$n$,
        'Nhiều nhân mụn đầu đen vùng mũi, sẩn viêm hai má, da tiết nhiều dầu.', '["Dùng sữa rửa mặt cho da dầu.","Bôi thuốc mỏng vào buổi tối, tăng dần."]', 'Nhân mụn đầu đen và sẩn viêm vùng mũi, má.')
) AS r(id, encounter_id, code, diagnosis, notes, reasoning, instructions, description)
JOIN encounters e ON e.id = r.encounter_id
JOIN appointments a ON a.id = e.appointment_id
JOIN (VALUES ('pp-user-3-self', 'Trần Quốc Bảo', '2001-01-30', 'male', '0987 654 321'),
             ('pp-user-4-self', 'Hoàng Ngọc Linh', '1997-11-05', 'female', '0903 112 233'),
             ('pp-user-6-self', 'Đặng Minh Khôi', '2004-07-19', 'male', '0868 246 810')) AS p(id, full_name, dob, gender, phone) ON p.id = a.patient_profile_id;

COMMIT;
