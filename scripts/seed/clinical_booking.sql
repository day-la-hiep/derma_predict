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

DELETE FROM appointments WHERE id LIKE 'seed2-%';

INSERT INTO appointments (id, patient_profile_id, doctor_id, doctor_name, scheduled_at, status, reason, cancel_reason, created_at) VALUES
    -- quanh ca hiện tại: ca trước đã khám / vắng, ca hiện tại có người chờ và đang khám, hai ca sau đã hẹn
    ('seed2-appt-bao-done', 'pp-user-3-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.shift(-1), 'done',
        E'Mặt nổi nhiều mụn viêm ở trán và cằm khoảng 3 tuần, hơi đau khi chạm.\nTriệu chứng: Mụn viêm / mụn ẩn.\nThời gian xuất hiện: Vài tuần.', NULL, pg_temp.slot(-3, '20:15')),
    ('seed2-appt-linh-done', 'pp-user-4-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(0), 'done',
        E'Hai bàn tay đỏ, khô rát sau khi dùng nước rửa chén mới 1 tuần.\nThời gian xuất hiện: Khoảng 1 tuần.', NULL, pg_temp.slot(-2, '09:40')),
    ('seed2-appt-nam-noshow', 'pp-user-5-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.shift(-1), 'no_show',
        'Da đầu nhiều gàu, ngứa, rụng tóc nhiều hơn bình thường.', NULL, pg_temp.slot(-4, '18:05')),
    ('seed2-appt-mai-exam', 'pp-user-2-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.shift(0), 'in_progress',
        E'Vùng má và mũi đỏ, nổi mụn nhỏ, nóng rát khi ra nắng khoảng 2 tháng nay. Đang bôi kem trị mụn tự mua.\nTriệu chứng: Mụn viêm / mụn ẩn.\nTiền sử dị ứng / thuốc: Dị ứng Corticoid bôi.', NULL, pg_temp.slot(-2, '21:30')),
    ('seed2-appt-han-checkin', 'pp-user-2-child', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(0), 'checked_in',
        E'Bé nổi mẩn đỏ thành từng đám ở bụng và lưng sau khi ăn hải sản tối qua, ngứa nhiều.\nTriệu chứng: Ngứa / phát ban.\nThời gian xuất hiện: Dưới 3 ngày.', NULL, pg_temp.slot(-3, '07:50')),
    ('seed2-appt-khoi-checkin', 'pp-user-6-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(0), 'checked_in',
        E'Tái khám mụn sau 1 tuần dùng thuốc, mụn đã giảm nhưng da khô bong.\nTriệu chứng: Khô bong tróc da.', NULL, pg_temp.slot(-1, '15:00')),
    ('seed2-appt-tam-confirmed', 'pp-user-7-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(1), 'confirmed',
        E'Xuất hiện các mảng sạm nâu ở hai bên gò má, đậm hơn sau mùa hè.\nTriệu chứng: Nám / sạm da.\nThời gian xuất hiện: Hơn 1 tháng.', NULL, pg_temp.slot(-3, '10:10')),
    ('seed2-appt-trang-confirmed', 'pp-user-8-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.shift(1), 'confirmed',
        E'Lưng và ngực nổi nhiều mụn đỏ nhỏ, ngứa khi ra mồ hôi.\nTriệu chứng: Mụn viêm / mụn ẩn, Ngứa / phát ban.', NULL, pg_temp.slot(-2, '16:45')),
    ('seed2-appt-spouse-confirmed', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.shift(2), 'confirmed',
        E'Gót chân nứt nẻ, đau khi đi lại, đã bôi kem dưỡng nhưng không đỡ.\nThời gian xuất hiện: Vài tuần.', NULL, pg_temp.slot(-1, '12:20')),
    ('seed2-appt-nam-confirmed', 'pp-user-5-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.shift(2), 'confirmed',
        'Đặt lại lịch: da đầu nhiều gàu, ngứa, rụng tóc nhiều hơn bình thường.', NULL, now() - interval '3 hours'),
    -- các ngày tới: đã hẹn / đã huỷ
    ('seed2-appt-khoi-requested', 'pp-user-6-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(1, '08:00'), 'confirmed',
        'Nổi mề đay từng đợt mỗi khi trời lạnh, ngứa nhiều về đêm.', NULL, now() - interval '3 hours'),
    ('seed2-appt-tam-next', 'pp-user-7-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(1, '08:00'), 'confirmed',
        'Muốn tư vấn điều trị sẹo rỗ sau mụn ở hai má.', NULL, pg_temp.slot(-1, '19:00')),
    ('seed2-appt-trang-requested', 'pp-user-8-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(1, '10:00'), 'confirmed',
        'Vùng cổ và nách sẫm màu, dày lên trong vài tháng gần đây.', NULL, now() - interval '3 hours'),
    ('seed2-appt-mai-followup', 'pp-user-2-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(2, '13:30'), 'confirmed',
        'Tái khám theo hẹn sau khi đổi thuốc bôi.', NULL, now() - interval '3 hours'),
    ('seed2-appt-linh-requested', 'pp-user-4-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(2, '08:00'), 'confirmed',
        'Hai bàn tay vẫn còn khô rát, muốn khám thêm về dị ứng.', NULL, now() - interval '3 hours'),
    ('seed2-appt-self-next', 'pp-user-1-self', 'doctor-2', 'BS. Lê Minh Châu', pg_temp.slot(3, '10:00'), 'confirmed',
        'Kiểm tra lại vùng da khuỷu tay sau đợt điều trị chàm.', NULL, pg_temp.slot(-1, '20:00')),
    ('seed2-appt-bao-cancelled', 'pp-user-3-self', 'doctor-1', 'BS. Trần Thị Bình', pg_temp.slot(2, '08:00'), 'cancelled',
        'Tái khám mụn.', 'Bận việc đột xuất', pg_temp.slot(-1, '11:00')),
    ('seed2-appt-self-cancelled', 'pp-user-1-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(-3, '15:30'), 'cancelled',
        'Da đầu ngứa, có vảy.', 'Bác sĩ bận đột xuất', pg_temp.slot(-6, '08:00')),
    -- tuần trước: đã khám xong, có kết luận
    ('seed2-appt-khoi-done', 'pp-user-6-self', 'doctor-3', 'BS. Hoàng Minh Tuấn', pg_temp.slot(-7, '13:30'), 'done',
        'Mặt nổi nhiều mụn đầu đen và mụn viêm, da dầu.', NULL, pg_temp.slot(-9, '10:00'))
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

-- id mềm tới lần khám ở database encounter (scripts/seed/encounter.sql tạo các lần khám này)
UPDATE appointments a SET encounter_id = v.encounter_id
FROM (VALUES ('seed-appt-self-face', 'seed-enc-self-face'), ('seed-appt-self-tay', 'seed-enc-self-tay'), ('seed-appt-spouse-mat', 'seed-enc-spouse-mat'),
             ('seed-appt-parent-face', 'seed-enc-parent-face'), ('seed2-appt-bao-done', 'seed2-enc-bao'), ('seed2-appt-linh-done', 'seed2-enc-linh'),
             ('seed2-appt-mai-exam', 'seed2-enc-mai'), ('seed2-appt-khoi-done', 'seed2-enc-khoi')) AS v(id, encounter_id)
WHERE a.id = v.id;

COMMIT;
