-- Thứ tự khám theo giờ check-in (FIFO), không theo giờ đặt lịch. Chỉ thêm cột, dữ liệu cũ giữ nguyên.
ALTER TABLE appointments ADD COLUMN checked_in_at TIMESTAMP WITH TIME ZONE;
-- lịch đã qua check-in trước khi có cột: lấy giờ hẹn làm giờ check-in gần đúng
UPDATE appointments SET checked_in_at = scheduled_at WHERE status IN ('checked_in', 'in_progress', 'done');
