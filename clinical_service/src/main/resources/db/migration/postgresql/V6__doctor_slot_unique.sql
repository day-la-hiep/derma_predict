-- mỗi ca của một bác sĩ chỉ một lịch còn hiệu lực: chặn hai người đặt cùng ca cùng lúc (dịch vụ đã kiểm trước, chỉ mục bắt trường hợp tranh chấp)
CREATE UNIQUE INDEX uq_appointments_doctor_slot ON appointments (doctor_id, scheduled_at)
    WHERE doctor_id IS NOT NULL AND status IN ('requested', 'confirmed', 'checked_in', 'in_progress');
