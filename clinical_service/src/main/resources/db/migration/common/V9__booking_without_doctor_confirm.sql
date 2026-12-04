-- Bỏ bước bác sĩ xác nhận: đặt lịch là giữ suất luôn (status 'confirmed'). Lịch đang chờ cũ chuyển theo, không xoá dòng nào.
UPDATE appointments SET status = 'confirmed' WHERE status = 'requested' AND doctor_id IS NOT NULL;
-- lịch rất cũ chưa chọn bác sĩ (trước khi bệnh nhân chọn bác sĩ lúc đặt) không còn ai nhận được
UPDATE appointments SET status = 'cancelled', cancel_reason = 'Lịch cũ chưa có bác sĩ, hệ thống bỏ bước bác sĩ xác nhận' WHERE status = 'requested';
