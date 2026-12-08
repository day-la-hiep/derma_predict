-- Dữ liệu mẫu database clinical (không phải migration Flyway nên sửa tự do). Nạp bởi scripts/reseed-user-data.sh sau consultation.sql.
-- Mã hồ sơ/bác sĩ khớp seed identity (V2__seed_demo.sql); mã tin nhắn nguồn và lần khám khớp consultation.sql.
-- Các tình huống: ca đã khám (3 báo cáo, kênh theo dõi mở/hết hạn), đang khám, đã hẹn, chưa đặt lịch, lịch bị huỷ.

-- dữ kiện lâm sàng (dị ứng, tiền sử, thuốc, triệu chứng, tổn thương) KHÔNG nằm trong database clinical: chúng ở graph theo dõi (Neo4j) do knowledge giữ;
-- dữ liệu mẫu ở scripts/seed/patient_facts.json, nạp bởi scripts/reseed-user-data.sh qua POST /internal/patient-facts/apply. Bảng clinical_facts / clinical_provenances chỉ còn là dữ liệu cũ.

-- ---------------------------------------------------------------- lịch hẹn (confirmed | in_progress | done | cancelled | no_show)
INSERT INTO appointments (id, patient_profile_id, doctor_id, doctor_name, scheduled_at, status, reason, cancel_reason, created_at) VALUES
    ('seed-appt-self-face', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '45 days', 'done', 'Đỏ da hai bên má kéo dài', NULL, now() - interval '46 days'),
    ('seed-appt-self-tay', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '20 days', 'done', 'Ngứa mảng da ở khuỷu tay', NULL, now() - interval '21 days'),
    ('seed-appt-spouse-mat', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '10 days', 'done', 'Mụn viêm ở cằm và má', NULL, now() - interval '11 days'),
    ('seed-appt-spouse-chan', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', now() + interval '3 days', 'confirmed', 'Da cẳng chân khô nứt, ngứa', NULL, now() - interval '12 hours'),
    ('seed-appt-child-tay', 'pp-user-1-child', 'doctor-1', 'BS. Trần Thị Bình', now() + interval '1 day', 'confirmed', 'Con nổi mẩn đỏ ở cánh tay', NULL, now() - interval '2 days'),
    ('seed-appt-parent-face', 'pp-user-1-parent', 'doctor-1', 'BS. Trần Thị Bình', now() - interval '30 minutes', 'in_progress', 'Mẹ bị đỏ rát ở mặt hơn một tháng', NULL, now() - interval '3 days'),
    ('seed-appt-child-old', 'pp-user-1-child', NULL, NULL, now() - interval '35 days', 'cancelled', 'Mụn nước ở lòng bàn tay', 'Bệnh nhân báo bận, đổi sang dịp khác', now() - interval '40 days');

-- ---------------------------------------------------------------- lần khám (id khớp kênh theo dõi trong consultation.sql)
INSERT INTO encounters (id, appointment_id, patient_profile_id, doctor_id, status, opened_at, closed_at) VALUES
    ('seed-enc-self-face', 'seed-appt-self-face', 'pp-user-1-self', 'doctor-1', 'closed', now() - interval '45 days', now() - interval '45 days' + interval '40 minutes'),
    ('seed-enc-self-tay', 'seed-appt-self-tay', 'pp-user-1-self', 'doctor-1', 'closed', now() - interval '20 days', now() - interval '20 days' + interval '40 minutes'),
    ('seed-enc-spouse-mat', 'seed-appt-spouse-mat', 'pp-user-1-spouse', 'doctor-1', 'closed', now() - interval '10 days', now() - interval '10 days' + interval '40 minutes'),
    ('seed-enc-parent-face', 'seed-appt-parent-face', 'pp-user-1-parent', 'doctor-1', 'open', now() - interval '30 minutes', NULL);

-- ---------------------------------------------------------------- báo cáo kết luận (snapshot bất biến, khoá JSON snake_case như API)
-- mã chẩn đoán thuộc danh mục lớp CNN/DermO; urgency: emergency | few_days | monitor
INSERT INTO finalize_reports (id, patient_profile_id, doctor_id, doctor_name, diagnosis, notes, is_reference_case, consultation_session_id, conversation_id, encounter_id, diagnosis_code, snapshot, created_at) VALUES
    ('seed-fr-self-face', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', 'Trứng cá đỏ (rosacea) giai đoạn đỏ mặt', 'Theo dõi sau hai tuần, tránh yếu tố kích thích.', FALSE, NULL, NULL, 'seed-enc-self-face', 'Rosacea',
        format($j${"patient_profile":{"full_name":"Nguyễn Văn An","dob":"1995-05-20","gender":"male","relationship":"self","phone":null,"allergies":"Penicillin","medical_history":"Viêm da cơ địa mạn tính"},
        "assessment":{"reasoning":"Ban đỏ hai bên má, tăng khi gặp nắng và đồ cay, nóng rát nhẹ, không có mụn mủ: phù hợp trứng cá đỏ giai đoạn đỏ mặt.","urgency":"monitor","instructions":["Dùng kem chống nắng mỗi ngày.","Hạn chế đồ cay nóng và rượu bia.","Rửa mặt dịu nhẹ, tránh chà xát."],"description":"Ban đỏ lan hai bên má, nóng rát nhẹ khi gặp nắng và đồ cay, không thấy mụn mủ."},
        "clinical_facts":[
          {"fact_type":"lesion","label":"Da đỏ hai bên má","detail":"Ban đỏ lan hai bên má, tăng khi gặp nắng","origin":"patient_reported","provenances":[{"message":{"id":"seed-msg-face-1","sender":"patient","content":"Mấy tuần nay hai bên má tôi hay đỏ, nhất là khi ra nắng hoặc ăn đồ cay.","created_at":"%s","files":[]}}]},
          {"fact_type":"symptom","label":"Nóng rát","detail":"Nóng rát nhẹ khoảng 3 tuần, tăng khi ăn đồ cay","origin":"patient_reported","provenances":[{"message":{"id":"seed-msg-face-3","sender":"patient","content":"Có cảm giác nóng rát nhẹ, khoảng 3 tuần rồi, không có mụn mủ.","created_at":"%s","files":[]}}]}],
        "removed_facts":[]}$j$, to_char(now() - interval '47 days', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'), to_char(now() - interval '47 days' + interval '3 minutes', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')),
        now() - interval '45 days' + interval '40 minutes'),
    ('seed-fr-self-tay', 'pp-user-1-self', 'doctor-1', 'BS. Trần Thị Bình', 'Viêm da cơ địa (chàm thể tạng) mức độ nhẹ', 'Ngứa nhiều về đêm, mảng da khô ở khuỷu tay. Dưỡng ẩm hai lần mỗi ngày.', TRUE, NULL, NULL, 'seed-enc-self-tay', 'Eczema',
        format($j${"patient_profile":{"full_name":"Nguyễn Văn An","dob":"1995-05-20","gender":"male","relationship":"self","phone":null,"allergies":"Penicillin","medical_history":"Viêm da cơ địa mạn tính"},
        "assessment":{"reasoning":"Mảng da khô, ngứa nhiều về đêm ở nếp gấp khuỷu, tiền sử cơ địa: phù hợp viêm da cơ địa mức độ nhẹ.","urgency":"monitor","instructions":["Dưỡng ẩm hai lần mỗi ngày.","Tránh xà phòng mạnh, tắm nước ấm.","Bôi thuốc theo đơn bảy ngày rồi chỉ dùng kem dưỡng ẩm."],"description":"Mảng da khô, bong vảy ở nếp gấp khuỷu tay, ngứa nhiều về đêm; bệnh nhân dị ứng Penicillin."},
        "clinical_facts":[
          {"fact_type":"lesion","label":"Mảng da khô ở khuỷu tay","detail":"Mảng da khô, bong vảy ở nếp gấp khuỷu","origin":"doctor_observed","provenances":[{"message":{"id":"seed-msg-tay-1","sender":"patient","content":"Khuỷu tay tôi nổi mảng da khô, ngứa nhiều về đêm, đã khoảng hai tuần.","created_at":"%s","files":[]}}]},
          {"fact_type":"symptom","label":"Ngứa","detail":"Ngứa nhiều về đêm, khoảng hai tuần","origin":"patient_reported","provenances":[{"message":{"id":"seed-msg-tay-1","sender":"patient","content":"Khuỷu tay tôi nổi mảng da khô, ngứa nhiều về đêm, đã khoảng hai tuần.","created_at":"%s","files":[]}}]},
          {"fact_type":"allergy","label":"Penicillin","detail":"Dị ứng thuốc Penicillin","origin":"patient_reported","provenances":[{"message":{"id":"seed-msg-tay-3","sender":"patient","content":"Tôi bị viêm da cơ địa từ nhỏ và dị ứng Penicillin.","created_at":"%s","files":[]}}]}],
        "removed_facts":[]}$j$, to_char(now() - interval '22 days', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'), to_char(now() - interval '22 days', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'), to_char(now() - interval '22 days' + interval '3 minutes', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')),
        now() - interval '20 days' + interval '40 minutes'),
    ('seed-fr-spouse-mat', 'pp-user-1-spouse', 'doctor-1', 'BS. Trần Thị Bình', 'Mụn trứng cá mức độ vừa', 'Hướng dẫn rửa mặt dịu nhẹ, không tự nặn mụn. Tái khám sau bốn tuần.', TRUE, NULL, NULL, 'seed-enc-spouse-mat', 'Acne',
        format($j${"patient_profile":{"full_name":"Phạm Thu Hà","dob":"1981-06-02","gender":"female","relationship":"spouse","phone":null,"allergies":"","medical_history":""},
        "assessment":{"reasoning":"Nhiều mụn viêm, mụn đầu đen ở cằm và hai má, nặng hơn theo chu kỳ kinh: phù hợp mụn trứng cá mức độ vừa.","urgency":"monitor","instructions":["Rửa mặt hai lần mỗi ngày bằng sữa rửa mặt dịu nhẹ.","Không tự nặn mụn.","Tái khám sau bốn tuần dùng thuốc."],"description":"Nhiều mụn viêm và mụn đầu đen ở cằm và hai má, đau khi chạm, nặng hơn trước kỳ kinh."},
        "clinical_facts":[
          {"fact_type":"lesion","label":"Mụn viêm ở cằm và má","detail":"Nhiều mụn viêm, có mụn đầu đen, đau khi chạm","origin":"patient_reported","provenances":[{"message":{"id":"seed-msg-mat-1","sender":"patient","content":"Cằm và hai má tôi nổi nhiều mụn viêm, có mụn đầu đen, đau khi chạm vào.","created_at":"%s","files":[]}}]},
          {"fact_type":"symptom","label":"Nặng hơn trước kỳ kinh","detail":"Kéo dài khoảng 2 tháng, nặng lên trước kỳ kinh","origin":"patient_reported","provenances":[{"message":{"id":"seed-msg-mat-3","sender":"patient","content":"Khoảng 2 tháng, nặng hơn trước kỳ kinh.","created_at":"%s","files":[]}}]}],
        "removed_facts":[]}$j$, to_char(now() - interval '12 days', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'), to_char(now() - interval '12 days' + interval '3 minutes', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')),
        now() - interval '10 days' + interval '40 minutes');
