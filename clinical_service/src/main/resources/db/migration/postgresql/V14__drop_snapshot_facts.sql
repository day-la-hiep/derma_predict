-- Báo cáo kết luận đọc theo 10 mục trong notes; danh sách dữ kiện trong snapshot không còn dùng.
-- Chỉ bỏ hai khoá này, giữ nguyên patient_profile và assessment.
UPDATE final_reports
SET snapshot = ((snapshot::jsonb) - 'clinical_facts' - 'removed_facts')::text
WHERE snapshot IS NOT NULL AND ((snapshot::jsonb) ? 'clinical_facts' OR (snapshot::jsonb) ? 'removed_facts');
