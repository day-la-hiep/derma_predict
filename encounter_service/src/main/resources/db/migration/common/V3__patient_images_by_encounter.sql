-- Ảnh được chụp trong lúc khám, khi phiếu kết luận chưa tồn tại, nên ảnh gắn với lần khám thay vì phiếu.
ALTER TABLE patient_images ADD COLUMN encounter_id VARCHAR(64);
UPDATE patient_images SET encounter_id = (SELECT f.encounter_id FROM final_reports f WHERE f.id = patient_images.final_report_id);
ALTER TABLE patient_images ALTER COLUMN encounter_id SET NOT NULL;
ALTER TABLE patient_images ADD CONSTRAINT fk_patient_images_encounter FOREIGN KEY (encounter_id) REFERENCES encounters (id) ON DELETE CASCADE;
CREATE INDEX ix_patient_images_encounter_id ON patient_images (encounter_id);
-- bỏ cột thì chỉ mục và khoá ngoại của cột cũng bị bỏ theo (cả PostgreSQL và H2)
ALTER TABLE patient_images DROP COLUMN final_report_id;
