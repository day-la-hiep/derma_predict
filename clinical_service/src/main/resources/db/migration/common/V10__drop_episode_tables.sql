-- Bỏ đợt bệnh và giả thuyết AI theo đợt: code không còn dùng (lịch hẹn, lần khám, báo cáo kết luận đứng riêng).
-- Bỏ FK trước rồi mới bỏ cột/bảng; chỉ mục có điều kiện trên episode_id (Postgres) tự mất theo cột.
ALTER TABLE appointments DROP CONSTRAINT fk_appointments_episode_id_clinical_episodes;
ALTER TABLE appointments DROP COLUMN episode_id;
DROP TABLE ai_hypotheses;
DROP TABLE clinical_episodes;
