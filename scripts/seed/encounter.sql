-- Dữ liệu mẫu database encounter (lần khám, tổn thương, phiếu kết luận). Nạp bởi scripts/reseed-user-data.sh sau clinical.sql + clinical_booking.sql.
-- Mã lần khám / lịch hẹn khớp appointments.encounter_id bên clinical; mã hồ sơ / bác sĩ khớp seed identity. Giờ tính theo lúc chạy, cùng công thức với clinical_booking.sql.
BEGIN;

-- giờ bắt đầu ca (giống clinical_booking.sql): ngày lệch so với hôm nay + giờ Việt Nam
CREATE FUNCTION pg_temp.slot(day_offset int, hhmm text) RETURNS timestamptz LANGUAGE sql AS $$
    SELECT ((date_trunc('day', now() AT TIME ZONE 'Asia/Ho_Chi_Minh') + make_interval(days => day_offset) + hhmm::time) AT TIME ZONE 'Asia/Ho_Chi_Minh')
$$;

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

-- ---------------------------------------------------------------- lần khám (giờ mở = giờ check-in bên clinical + 10 phút)
INSERT INTO encounters (id, appointment_id, patient_profile_id, doctor_id, status, opened_at, closed_at) VALUES
    ('seed-enc-self-face', 'seed-appt-self-face', 'pp-user-1-self', 'doctor-1', 'closed', now() - interval '45 days', now() - interval '45 days' + interval '40 minutes'),
    ('seed-enc-self-tay', 'seed-appt-self-tay', 'pp-user-1-self', 'doctor-1', 'closed', now() - interval '20 days', now() - interval '20 days' + interval '40 minutes'),
    ('seed-enc-spouse-mat', 'seed-appt-spouse-mat', 'pp-user-1-spouse', 'doctor-1', 'closed', now() - interval '10 days', now() - interval '10 days' + interval '40 minutes'),
    ('seed-enc-parent-face', 'seed-appt-parent-face', 'pp-user-1-parent', 'doctor-1', 'open', now() - interval '40 minutes', NULL),
    ('seed2-enc-bao', 'seed2-appt-bao-done', 'pp-user-3-self', 'doctor-2', 'closed', pg_temp.shift(-1) - interval '2 minutes', pg_temp.shift(-1) + interval '23 minutes'),
    ('seed2-enc-linh', 'seed2-appt-linh-done', 'pp-user-4-self', 'doctor-1', 'closed', now() - interval '50 minutes', now() - interval '25 minutes'),
    ('seed2-enc-mai', 'seed2-appt-mai-exam', 'pp-user-2-self', 'doctor-2', 'open', now() - interval '30 minutes', NULL),
    ('seed2-enc-khoi', 'seed2-appt-khoi-done', 'pp-user-6-self', 'doctor-3', 'closed', pg_temp.slot(-7, '13:30'), pg_temp.slot(-7, '13:30') + interval '25 minutes');

-- ---------------------------------------------------------------- form khám đang dở của mẹ (nháp: tổn thương + một xét nghiệm)
UPDATE encounters SET draft_updated_at = now() - interval '20 minutes',
    clinical_notes = '{}'
WHERE id = 'seed-enc-parent-face';
INSERT INTO exam_lesions (id, encounter_id, sort_order, types, colors, surfaces, scale, shapes, borders, distribution, sites, site_notes, length_cm, width_cm, lesion_count, other) VALUES
    ('seed-lesion-parent-1', 'seed-enc-parent-face', 0, '["Lesion:plaque"]', '["Descriptor:red"]', '["Descriptor:peeling"]', 'yes', '[]', '["Descriptor:well_circumscribed"]', '[]',
     '["BodySite:face","BodySite:scalp"]', '{"BodySite:face":{"detail":"Trán sát chân tóc","laterality":""},"BodySite:scalp":{"detail":"Rải rác vùng chẩm","laterality":""}}', '3', '2', '5', 'Vảy trắng khô dễ bong');
INSERT INTO test_results (id, encounter_id, sort_order, name, specimen, site, test_date, result, findings) VALUES
    ('seed-test-parent-1', 'seed-enc-parent-face', 0, 'Soi nấm trực tiếp (KOH)', 'Vảy da', 'Da đầu', to_char(now(), 'YYYY-MM-DD'), 'Âm tính', '[]');

-- ---------------------------------------------------------------- phiếu kết luận (chỉ lần khám đã chốt; snapshot bất biến, khoá JSON snake_case như API)
-- mã chẩn đoán thuộc danh mục bệnh của đồ thị; urgency: emergency | few_days | monitor
INSERT INTO final_reports (id, encounter_id, doctor_name, diagnosis, diagnosis_code, is_reference_case, created_at, snapshot, notes,
                           summary, differential, suggested_tests, local_treatment, systemic_treatment, follow_up, prognosis, prevention) VALUES
    ('seed-fr-self-face', 'seed-enc-self-face', 'BS. Trần Thị Bình', 'Trứng cá đỏ (rosacea) giai đoạn đỏ mặt', 'Rosacea', FALSE, now() - interval '45 days' + interval '40 minutes',
        $j${"patient_profile":{"full_name":"Nguyễn Văn An","dob":"1995-05-20","gender":"male","relationship":"self","phone":null,"allergies":"Penicillin","medical_history":"Viêm da cơ địa mạn tính"},
        "assessment":{"reasoning":"Ban đỏ hai bên má, tăng khi gặp nắng và đồ cay, nóng rát nhẹ, không có mụn mủ: phù hợp trứng cá đỏ giai đoạn đỏ mặt.","urgency":"monitor","instructions":["Dùng kem chống nắng mỗi ngày.","Hạn chế đồ cay nóng và rượu bia.","Rửa mặt dịu nhẹ, tránh chà xát."],"description":"Ban đỏ lan hai bên má, nóng rát nhẹ khi gặp nắng và đồ cay, không thấy mụn mủ."}}$j$,
        $n$1. Hành chính
Nguyễn Văn An · Ngày sinh: 20/05/1995 · Nam

2. Lý do đến khám
Đỏ da hai bên má kéo dài

3. Quá trình bệnh lý
Đỏ hai bên má vài tuần, tăng khi ra nắng hoặc ăn đồ cay.
Nóng rát nhẹ khoảng 3 tuần; chưa dùng thuốc điều trị.

4. Tiền sử
Viêm da cơ địa mạn tính.
Dị ứng: Penicillin

5. Thăm khám hiện tại
Ban đỏ lan hai bên má, giãn mạch nhẹ; không có sẩn, mụn mủ hay nhân mụn.
Nóng rát nhẹ khi gặp nắng và đồ cay.

6. Cận lâm sàng
Chưa ghi nhận
Đề nghị:
- Chưa cần xét nghiệm; chẩn đoán dựa trên lâm sàng

7. Tóm tắt – biện luận – chẩn đoán
- Bệnh cảnh: Nam 31 tuổi, đỏ hai bên má vài tuần, nóng rát nhẹ, tăng khi gặp nắng và đồ cay.
- Căn cứ: Ban đỏ trung tâm mặt có yếu tố khởi phát rõ (nắng, đồ cay), không có mụn mủ hay nhân mụn.
Trứng cá đỏ (rosacea) giai đoạn đỏ mặt
Phân biệt:
- Viêm da dầu – thường có vảy nhờn ở rãnh mũi má, chân mày
- Lupus ban đỏ – cần nghĩ tới nếu có triệu chứng toàn thân

8. Điều trị
Tại chỗ: - Rửa mặt dịu nhẹ, dưỡng ẩm không gây kích ứng.
- Kem chống nắng phổ rộng hằng ngày.
Theo dõi: - Tái khám sau 2 tuần để đánh giá đáp ứng.

9. Tiên lượng
- Bệnh mạn tính, tái phát theo đợt; kiểm soát tốt nếu tránh yếu tố khởi phát.

10. Phòng bệnh
- Tránh nắng, đồ cay nóng, rượu bia.
- Không chà xát mạnh vùng mặt.

Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.$n$,
        'Nam 31 tuổi, đỏ hai bên má vài tuần, nóng rát nhẹ, tăng khi gặp nắng và đồ cay.',
        E'- Viêm da dầu: thường có vảy nhờn ở rãnh mũi má, chân mày\n- Lupus ban đỏ: cần nghĩ tới nếu có triệu chứng toàn thân',
        'Chưa cần xét nghiệm; chẩn đoán dựa trên lâm sàng',
        E'- Rửa mặt dịu nhẹ, dưỡng ẩm không gây kích ứng.\n- Kem chống nắng phổ rộng hằng ngày.', '',
        'Tái khám sau 2 tuần để đánh giá đáp ứng.',
        'Bệnh mạn tính, tái phát theo đợt; kiểm soát tốt nếu tránh yếu tố khởi phát.',
        E'- Tránh nắng, đồ cay nóng, rượu bia.\n- Không chà xát mạnh vùng mặt.'),
    ('seed-fr-self-tay', 'seed-enc-self-tay', 'BS. Trần Thị Bình', 'Viêm da cơ địa (chàm thể tạng) mức độ nhẹ', 'Eczema', TRUE, now() - interval '20 days' + interval '40 minutes',
        $j${"patient_profile":{"full_name":"Nguyễn Văn An","dob":"1995-05-20","gender":"male","relationship":"self","phone":null,"allergies":"Penicillin","medical_history":"Viêm da cơ địa mạn tính"},
        "assessment":{"reasoning":"Mảng da khô, ngứa nhiều về đêm ở nếp gấp khuỷu, tiền sử cơ địa: phù hợp viêm da cơ địa mức độ nhẹ.","urgency":"monitor","instructions":["Dưỡng ẩm hai lần mỗi ngày.","Tránh xà phòng mạnh, tắm nước ấm.","Bôi thuốc theo đơn bảy ngày rồi chỉ dùng kem dưỡng ẩm."],"description":"Mảng da khô, bong vảy ở nếp gấp khuỷu tay, ngứa nhiều về đêm; bệnh nhân dị ứng Penicillin."}}$j$,
        $n$1. Hành chính
Nguyễn Văn An · Ngày sinh: 20/05/1995 · Nam

2. Lý do đến khám
Ngứa mảng da ở khuỷu tay

3. Quá trình bệnh lý
Mảng da khô ở nếp gấp khuỷu tay khoảng 2 tuần, ngứa nhiều về đêm.
Đã tự bôi kem dưỡng không đều; chưa dùng thuốc.

4. Tiền sử
Viêm da cơ địa từ nhỏ.
Dị ứng: Penicillin

5. Thăm khám hiện tại
Mảng da khô, bong vảy mịn ở nếp gấp hai khuỷu tay, có vết gãi; không rỉ dịch, không mụn mủ.

6. Cận lâm sàng
Chưa ghi nhận
Đề nghị:
- Chưa cần xét nghiệm

7. Tóm tắt – biện luận – chẩn đoán
- Bệnh cảnh: Nam 31 tuổi, tiền sử cơ địa, mảng da khô ngứa ở nếp gấp khuỷu 2 tuần.
- Căn cứ: Tổn thương khô, ngứa ở vị trí nếp gấp điển hình, tiền sử viêm da cơ địa từ nhỏ.
Viêm da cơ địa (chàm thể tạng) mức độ nhẹ
Phân biệt:
- Viêm da tiếp xúc – hỏi thêm tiếp xúc hoá chất, vị trí không điển hình
- Vảy nến – mảng đỏ giới hạn rõ, vảy trắng dày ở mặt duỗi

8. Điều trị
Tại chỗ: - Dưỡng ẩm hai lần mỗi ngày.
- Corticoid bôi nhẹ theo đơn trong 7 ngày rồi chỉ dưỡng ẩm.
Toàn thân: - Kháng histamin buổi tối nếu ngứa ảnh hưởng giấc ngủ.
Theo dõi: - Tái khám nếu không đỡ sau 1–2 tuần.

9. Tiên lượng
- Tiên lượng tốt, dễ tái phát khi da khô hoặc gặp yếu tố kích thích.

10. Phòng bệnh
- Tắm nước ấm, tránh xà phòng mạnh.
- Duy trì dưỡng ẩm kể cả khi hết triệu chứng.

Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.$n$,
        'Nam 31 tuổi, tiền sử cơ địa, mảng da khô ngứa ở nếp gấp khuỷu 2 tuần.',
        E'- Viêm da tiếp xúc: hỏi thêm tiếp xúc hoá chất, vị trí không điển hình\n- Vảy nến: mảng đỏ giới hạn rõ, vảy trắng dày ở mặt duỗi',
        'Chưa cần xét nghiệm',
        E'- Dưỡng ẩm hai lần mỗi ngày.\n- Corticoid bôi nhẹ theo đơn trong 7 ngày rồi chỉ dưỡng ẩm.',
        'Kháng histamin buổi tối nếu ngứa ảnh hưởng giấc ngủ.',
        'Tái khám nếu không đỡ sau 1–2 tuần.',
        'Tiên lượng tốt, dễ tái phát khi da khô hoặc gặp yếu tố kích thích.',
        E'- Tắm nước ấm, tránh xà phòng mạnh.\n- Duy trì dưỡng ẩm kể cả khi hết triệu chứng.'),
    ('seed-fr-spouse-mat', 'seed-enc-spouse-mat', 'BS. Trần Thị Bình', 'Mụn trứng cá mức độ vừa', 'Acne', TRUE, now() - interval '10 days' + interval '40 minutes',
        $j${"patient_profile":{"full_name":"Phạm Thu Hà","dob":"1981-06-02","gender":"female","relationship":"spouse","phone":null,"allergies":"","medical_history":""},
        "assessment":{"reasoning":"Nhiều mụn viêm, mụn đầu đen ở cằm và hai má, nặng hơn theo chu kỳ kinh: phù hợp mụn trứng cá mức độ vừa.","urgency":"monitor","instructions":["Rửa mặt hai lần mỗi ngày bằng sữa rửa mặt dịu nhẹ.","Không tự nặn mụn.","Tái khám sau bốn tuần dùng thuốc."],"description":"Nhiều mụn viêm và mụn đầu đen ở cằm và hai má, đau khi chạm, nặng hơn trước kỳ kinh."}}$j$,
        $n$1. Hành chính
Phạm Thu Hà · Ngày sinh: 02/06/1981 · Nữ

2. Lý do đến khám
Mụn viêm ở cằm và má

3. Quá trình bệnh lý
Mụn viêm và mụn đầu đen ở cằm, hai má khoảng 2 tháng, đau khi chạm.
Nặng hơn trước kỳ kinh; chưa điều trị.

4. Tiền sử
Chưa ghi nhận

5. Thăm khám hiện tại
Nhiều sẩn viêm, vài mụn mủ và nhân mụn đầu đen ở cằm và hai má; không có nang hay sẹo lõm.

6. Cận lâm sàng
Chưa ghi nhận
Đề nghị:
- Cân nhắc khám phụ khoa / nội tiết nếu kinh nguyệt không đều

7. Tóm tắt – biện luận – chẩn đoán
- Bệnh cảnh: Nữ 45 tuổi, mụn viêm vùng cằm má 2 tháng, liên quan chu kỳ kinh.
- Căn cứ: Sẩn viêm, mụn mủ kèm nhân mụn ở vùng chữ U, nặng theo chu kỳ kinh; không có nang.
Mụn trứng cá mức độ vừa
Phân biệt:
- Trứng cá đỏ – không có nhân mụn, ban đỏ trung tâm mặt
- Viêm nang lông – mụn mủ quanh nang, không có nhân mụn

8. Điều trị
Tại chỗ: - Thuốc bôi trị mụn theo đơn vào buổi tối.
- Sữa rửa mặt dịu nhẹ hai lần mỗi ngày.
Theo dõi: - Tái khám sau 4 tuần dùng thuốc.

9. Tiên lượng
- Đáp ứng tốt nếu tuân thủ điều trị; có thể tái phát theo chu kỳ kinh.

10. Phòng bệnh
- Không tự nặn mụn.
- Dùng mỹ phẩm không gây bít tắc lỗ chân lông.

Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.$n$,
        'Nữ 45 tuổi, mụn viêm vùng cằm má 2 tháng, liên quan chu kỳ kinh.',
        E'- Trứng cá đỏ: không có nhân mụn, ban đỏ trung tâm mặt\n- Viêm nang lông: mụn mủ quanh nang, không có nhân mụn',
        'Cân nhắc khám phụ khoa / nội tiết nếu kinh nguyệt không đều',
        E'- Thuốc bôi trị mụn theo đơn vào buổi tối.\n- Sữa rửa mặt dịu nhẹ hai lần mỗi ngày.', '',
        'Tái khám sau 4 tuần dùng thuốc.',
        'Đáp ứng tốt nếu tuân thủ điều trị; có thể tái phát theo chu kỳ kinh.',
        E'- Không tự nặn mụn.\n- Dùng mỹ phẩm không gây bít tắc lỗ chân lông.'),
    ('seed2-fr-bao', 'seed2-enc-bao', 'BS. Lê Minh Châu', 'Mụn trứng cá thể viêm mức độ vừa', 'Acne', FALSE, pg_temp.shift(-1) + interval '23 minutes',
        $j${"patient_profile":{"full_name":"Trần Quốc Bảo","dob":"2001-01-30","gender":"male","relationship":"self","phone":"0987 654 321","allergies":"","medical_history":""},
        "assessment":{"reasoning":"Nhiều sẩn viêm và mụn mủ ở trán, cằm; không có nang lớn.","urgency":"monitor","instructions":["Rửa mặt dịu nhẹ hai lần mỗi ngày.","Không nặn mụn.","Bôi thuốc theo đơn vào buổi tối."],"description":"Sẩn viêm rải rác vùng trán và cằm, vài mụn mủ nhỏ."}}$j$,
        $n$1. Hành chính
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
        'Nam 25 tuổi, mụn viêm vùng trán cằm 3 tuần.',
        '- Viêm nang lông: mụn mủ quanh nang lông, không có nhân mụn',
        'Chưa cần xét nghiệm',
        E'- Bôi thuốc theo đơn vào buổi tối.\n- Rửa mặt dịu nhẹ hai lần mỗi ngày.', '',
        'Tái khám sau 4 tuần.', 'Tiên lượng tốt nếu tuân thủ điều trị.',
        E'- Không nặn mụn.\n- Hạn chế mỹ phẩm gây bít tắc.'),
    ('seed2-fr-linh', 'seed2-enc-linh', 'BS. Trần Thị Bình', 'Viêm da tiếp xúc kích ứng ở hai bàn tay', 'Eczema', FALSE, now() - interval '25 minutes',
        $j${"patient_profile":{"full_name":"Hoàng Ngọc Linh","dob":"1997-11-05","gender":"female","relationship":"self","phone":"0903 112 233","allergies":"","medical_history":""},
        "assessment":{"reasoning":"Ban đỏ, khô, nứt nhẹ ở mu và lòng bàn tay, khởi phát sau khi đổi chất tẩy rửa.","urgency":"monitor","instructions":["Đeo găng tay khi tiếp xúc chất tẩy rửa.","Dưỡng ẩm nhiều lần trong ngày."],"description":"Da hai bàn tay đỏ, khô, có vết nứt nhỏ."}}$j$,
        $n$1. Hành chính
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
        'Nữ 29 tuổi, đỏ khô rát hai bàn tay 1 tuần sau khi đổi chất tẩy rửa.',
        E'- Viêm da tiếp xúc dị ứng: ngứa nhiều, mụn nước, lan ra ngoài vùng tiếp xúc\n- Chàm tổ đỉa: mụn nước sâu ở lòng bàn tay, ngón tay',
        'Test áp nếu tái phát dù đã tránh chất nghi ngờ',
        E'- Dưỡng ẩm nhiều lần trong ngày.\n- Corticoid bôi ngắn ngày theo đơn.', '',
        'Tái khám nếu không cải thiện sau 2 tuần.', 'Tiên lượng tốt khi tránh được chất kích ứng.',
        E'- Ngừng dùng nước rửa chén mới.\n- Đeo găng tay khi làm việc nhà.'),
    ('seed2-fr-khoi', 'seed2-enc-khoi', 'BS. Hoàng Minh Tuấn', 'Mụn trứng cá hỗn hợp (đầu đen và viêm) trên nền da dầu', 'Acne', FALSE, pg_temp.slot(-7, '13:30') + interval '25 minutes',
        $j${"patient_profile":{"full_name":"Đặng Minh Khôi","dob":"2004-07-19","gender":"male","relationship":"self","phone":"0868 246 810","allergies":"","medical_history":""},
        "assessment":{"reasoning":"Nhiều nhân mụn đầu đen vùng mũi, sẩn viêm hai má, da tiết nhiều dầu.","urgency":"monitor","instructions":["Dùng sữa rửa mặt cho da dầu.","Bôi thuốc mỏng vào buổi tối, tăng dần."],"description":"Nhân mụn đầu đen và sẩn viêm vùng mũi, má."}}$j$,
        $n$1. Hành chính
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
        'Nam 22 tuổi, da dầu, mụn đầu đen và sẩn viêm vùng mũi má.',
        '- Viêm nang lông: mụn mủ quanh nang, không có nhân mụn',
        'Chưa cần xét nghiệm',
        E'- Bôi thuốc mỏng vào buổi tối, tăng dần.\n- Sữa rửa mặt cho da dầu.', '',
        'Tái khám sau 1 tuần để đánh giá đáp ứng thuốc.', 'Tiên lượng tốt nếu tuân thủ điều trị.',
        E'- Không nặn mụn.\n- Làm sạch da sau khi ra mồ hôi.');

COMMIT;
