-- lịch đã check-in vẫn còn hiệu lực; lịch chưa gắn đợt (episode_id NULL) không bị chỉ mục này giới hạn
DROP INDEX uq_appointments_active_episode;
CREATE UNIQUE INDEX uq_appointments_active_episode ON appointments (episode_id) WHERE status IN ('requested', 'confirmed', 'checked_in', 'in_progress');
