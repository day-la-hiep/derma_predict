-- Ảnh bệnh nhân gửi kèm khi đặt lịch; file nằm ở MinIO (khoá dưới `appointment/`), bảng chỉ lưu khoá và tên.
CREATE TABLE appointment_images (
    id             VARCHAR(64) PRIMARY KEY,
    appointment_id VARCHAR(64)  NOT NULL REFERENCES appointments (id) ON DELETE CASCADE,
    storage_key    VARCHAR(512) NOT NULL,
    file_name      VARCHAR(255) NOT NULL DEFAULT '',
    content_type   VARCHAR(128) NOT NULL,
    created_at     TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE INDEX ix_appointment_images_appointment_id ON appointment_images (appointment_id);
