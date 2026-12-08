-- Dữ liệu mẫu database clinical (không phải migration Flyway nên sửa tự do). Nạp bởi scripts/reseed-user-data.sh sau consultation.sql.
-- Mã hồ sơ/bác sĩ khớp seed identity (V2__seed_demo.sql); mã tin nhắn nguồn khớp consultation.sql.
-- Các tình huống: ca đã khám (3 báo cáo), đang khám, đã hẹn, chưa đặt lịch, lịch bị huỷ.

-- dữ kiện (dị ứng, tiền sử, thuốc, triệu chứng, tổn thương) KHÔNG nằm trong database clinical: chúng lưu ở patient_profiles của identity
-- (long_term_facts, clinical_facts); dữ liệu mẫu ở scripts/seed/patient_facts.json, nạp bởi scripts/migrate-patient-facts.py trong reseed-user-data.sh.

-- ---------------------------------------------------------------- lịch hẹn (confirmed | in_progress | done | cancelled | no_show)
INSERT INTO appointments (id, patient_profile_id, doctor_id, doctor_name, scheduled_at, status, reason, cancel_reason, created_at) VALUES
    ('seed-appt-self-face', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '45 days', 'done', 'Đỏ da hai bên má kéo dài', NULL, now() - interval '46 days'),
    ('seed-appt-self-tay', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '20 days', 'done', 'Ngứa mảng da ở khuỷu tay', NULL, now() - interval '21 days'),
    ('seed-appt-spouse-mat', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '10 days', 'done', 'Mụn viêm ở cằm và má', NULL, now() - interval '11 days'),
    ('seed-appt-spouse-chan', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', now() + interval '3 days', 'confirmed', 'Da cẳng chân khô nứt, ngứa', NULL, now() - interval '12 hours'),
    ('seed-appt-child-tay', 'pp-user-1-child', 'doctor-1', 'BS. Trần Thị Bình', now() + interval '1 day', 'confirmed', 'Con nổi mẩn đỏ ở cánh tay', NULL, now() - interval '2 days'),
    ('seed-appt-parent-face', 'pp-user-1-parent', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '30 minutes', 'in_progress', 'Mẹ bị đỏ rát ở mặt hơn một tháng', NULL, now() - interval '3 days'),
    ('seed-appt-child-old', 'pp-user-1-child', NULL, NULL, now() - interval '35 days', 'cancelled', 'Mụn nước ở lòng bàn tay', 'Bệnh nhân báo bận, đổi sang dịp khác', now() - interval '40 days');

-- ---------------------------------------------------------------- lần khám
INSERT INTO encounters (id, appointment_id, patient_profile_id, doctor_id, status, opened_at, closed_at) VALUES
    ('seed-enc-self-face', 'seed-appt-self-face', 'pp-user-1-self', 'doctor-1', 'closed', now() - interval '45 days', now() - interval '45 days' + interval '40 minutes'),
    ('seed-enc-self-tay', 'seed-appt-self-tay', 'pp-user-1-self', 'doctor-1', 'closed', now() - interval '20 days', now() - interval '20 days' + interval '40 minutes'),
    ('seed-enc-spouse-mat', 'seed-appt-spouse-mat', 'pp-user-1-spouse', 'doctor-1', 'closed', now() - interval '10 days', now() - interval '10 days' + interval '40 minutes'),
    ('seed-enc-parent-face', 'seed-appt-parent-face', 'pp-user-1-parent', 'doctor-1', 'open', now() - interval '30 minutes', NULL);

-- ---------------------------------------------------------------- báo cáo kết luận (snapshot bất biến, khoá JSON snake_case như API)
-- mã chẩn đoán thuộc danh mục lớp CNN/DermO; urgency: emergency | few_days | monitor
INSERT INTO final_reports (id, patient_profile_id, doctor_id, doctor_name, diagnosis, notes, is_reference_case, consultation_session_id, conversation_id, encounter_id, diagnosis_code, snapshot, created_at) VALUES
    ('seed-fr-self-face', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', 'Trứng cá đỏ (rosacea) giai đoạn đỏ mặt', $n$1. Hành chính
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

Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.$n$, FALSE, NULL, NULL, 'seed-enc-self-face', 'Rosacea',
        $j${"patient_profile":{"full_name":"Nguyễn Văn An","dob":"1995-05-20","gender":"male","relationship":"self","phone":null,"allergies":"Penicillin","medical_history":"Viêm da cơ địa mạn tính"},
        "assessment":{"reasoning":"Ban đỏ hai bên má, tăng khi gặp nắng và đồ cay, nóng rát nhẹ, không có mụn mủ: phù hợp trứng cá đỏ giai đoạn đỏ mặt.","urgency":"monitor","instructions":["Dùng kem chống nắng mỗi ngày.","Hạn chế đồ cay nóng và rượu bia.","Rửa mặt dịu nhẹ, tránh chà xát."],"description":"Ban đỏ lan hai bên má, nóng rát nhẹ khi gặp nắng và đồ cay, không thấy mụn mủ."}}$j$,
        now() - interval '45 days' + interval '40 minutes'),
    ('seed-fr-self-tay', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', 'Viêm da cơ địa (chàm thể tạng) mức độ nhẹ', $n$1. Hành chính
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

Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.$n$, TRUE, NULL, NULL, 'seed-enc-self-tay', 'Eczema',
        $j${"patient_profile":{"full_name":"Nguyễn Văn An","dob":"1995-05-20","gender":"male","relationship":"self","phone":null,"allergies":"Penicillin","medical_history":"Viêm da cơ địa mạn tính"},
        "assessment":{"reasoning":"Mảng da khô, ngứa nhiều về đêm ở nếp gấp khuỷu, tiền sử cơ địa: phù hợp viêm da cơ địa mức độ nhẹ.","urgency":"monitor","instructions":["Dưỡng ẩm hai lần mỗi ngày.","Tránh xà phòng mạnh, tắm nước ấm.","Bôi thuốc theo đơn bảy ngày rồi chỉ dùng kem dưỡng ẩm."],"description":"Mảng da khô, bong vảy ở nếp gấp khuỷu tay, ngứa nhiều về đêm; bệnh nhân dị ứng Penicillin."}}$j$,
        now() - interval '20 days' + interval '40 minutes'),
    ('seed-fr-spouse-mat', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', 'Mụn trứng cá mức độ vừa', $n$1. Hành chính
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

Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.$n$, TRUE, NULL, NULL, 'seed-enc-spouse-mat', 'Acne',
        $j${"patient_profile":{"full_name":"Phạm Thu Hà","dob":"1981-06-02","gender":"female","relationship":"spouse","phone":null,"allergies":"","medical_history":""},
        "assessment":{"reasoning":"Nhiều mụn viêm, mụn đầu đen ở cằm và hai má, nặng hơn theo chu kỳ kinh: phù hợp mụn trứng cá mức độ vừa.","urgency":"monitor","instructions":["Rửa mặt hai lần mỗi ngày bằng sữa rửa mặt dịu nhẹ.","Không tự nặn mụn.","Tái khám sau bốn tuần dùng thuốc."],"description":"Nhiều mụn viêm và mụn đầu đen ở cằm và hai má, đau khi chạm, nặng hơn trước kỳ kinh."}}$j$,
        now() - interval '10 days' + interval '40 minutes');
