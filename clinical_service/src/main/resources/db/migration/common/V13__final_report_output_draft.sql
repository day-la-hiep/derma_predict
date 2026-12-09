-- Giữ nguyên nháp đầu vào và báo cáo cũ; output chỉ có khi bác sĩ lưu nháp mới.
ALTER TABLE final_reports ADD COLUMN report_output TEXT;
