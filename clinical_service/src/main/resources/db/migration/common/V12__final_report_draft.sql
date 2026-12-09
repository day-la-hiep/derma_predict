-- Nháp dữ kiện khám lưu ngay trong bảng kết luận: một dòng status 'draft' cho mỗi lần khám, chốt thì chính dòng đó thành 'final'.
-- Chỉ thêm cột và nới check; báo cáo đã có mặc định 'final' nên không đổi dữ liệu.
ALTER TABLE final_reports ADD COLUMN status VARCHAR(16) DEFAULT 'final' NOT NULL;
ALTER TABLE final_reports ADD COLUMN exam_input TEXT;
ALTER TABLE final_reports ADD COLUMN updated_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE final_reports ADD CONSTRAINT ck_final_reports_status_valid CHECK (status IN ('draft', 'final'));
-- nháp chưa có mã chẩn đoán
ALTER TABLE final_reports DROP CONSTRAINT ck_final_reports_code_when_encounter;
ALTER TABLE final_reports ADD CONSTRAINT ck_final_reports_code_when_encounter CHECK (status = 'draft' OR encounter_id IS NULL OR diagnosis_code IS NOT NULL);
