-- Vai trò lễ tân: check-in khi bệnh nhân đến khám (cùng dạng bảng admins).
CREATE TABLE receptionists (
    user_id VARCHAR(64) NOT NULL,
    CONSTRAINT pk_receptionists PRIMARY KEY (user_id),
    CONSTRAINT fk_receptionists_user_id_users FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);
