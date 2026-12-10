-- Bệnh nhân chỉ chat với trợ lý AI: bỏ phân loại hội thoại và các cột của kênh theo dõi bác sĩ (dev đã kiểm: mọi dòng đều ai_chat, các cột này rỗng).
ALTER TABLE conversations DROP CONSTRAINT ck_conversations_followup_has_encounter;
ALTER TABLE conversations DROP CONSTRAINT ck_conversations_kind_valid;
ALTER TABLE conversations DROP CONSTRAINT uq_conversations_encounter_id;
DROP INDEX ix_conversations_doctor_id;
DROP INDEX ix_conversations_patient_profile_id;
ALTER TABLE conversations DROP COLUMN kind;
ALTER TABLE conversations DROP COLUMN encounter_id;
ALTER TABLE conversations DROP COLUMN doctor_id;
ALTER TABLE conversations DROP COLUMN followup_until;
ALTER TABLE conversations DROP COLUMN patient_profile_id;

-- Mỗi lượt là hai dòng: tin bệnh nhân và câu trả lời AI; role phân biệt hai dòng đó.
DROP INDEX ix_messages_consultation_session_id;
ALTER TABLE messages DROP COLUMN video_call_id;
ALTER TABLE messages DROP COLUMN consultation_session_id;
ALTER TABLE messages RENAME COLUMN sender TO role;
ALTER TABLE messages ADD CONSTRAINT ck_messages_role_valid CHECK (role IN ('patient', 'ai'));
