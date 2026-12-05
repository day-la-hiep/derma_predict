-- Ca khám chuyển sang nhiều suất mỗi ca (giới hạn kiểm ở AppointmentService), không còn 1 lịch / ca / bác sĩ.
DROP INDEX IF EXISTS uq_appointments_doctor_slot;
