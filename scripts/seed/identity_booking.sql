-- Dữ liệu mẫu cho luồng đặt lịch / lễ tân: thêm bác sĩ thứ ba và 7 tài khoản bệnh nhân (mật khẩu Derma@2026 như các tài khoản mẫu).
-- Chạy lại được (ON CONFLICT DO NOTHING); không phải migration Flyway nên sửa nội dung thoải mái.
INSERT INTO users (id, username, full_name, dob, gender, password_hash, created_at) VALUES
    ('doctor-3', 'doctor-3', 'BS. Hoàng Minh Tuấn', DATE '1985-02-17', 'male', '$2b$12$3jEu8bur/ar2TqeMOnVseuFj3v8teAnzHsxOIZIWWjFMPXdixvPla', CURRENT_TIMESTAMP),
    ('user-2', 'user-2', 'Lê Thị Mai', DATE '1992-08-14', 'female', '$2b$12$3jEu8bur/ar2TqeMOnVseuFj3v8teAnzHsxOIZIWWjFMPXdixvPla', CURRENT_TIMESTAMP),
    ('user-3', 'user-3', 'Trần Quốc Bảo', DATE '2001-01-30', 'male', '$2b$12$3jEu8bur/ar2TqeMOnVseuFj3v8teAnzHsxOIZIWWjFMPXdixvPla', CURRENT_TIMESTAMP),
    ('user-4', 'user-4', 'Hoàng Ngọc Linh', DATE '1997-11-05', 'female', '$2b$12$3jEu8bur/ar2TqeMOnVseuFj3v8teAnzHsxOIZIWWjFMPXdixvPla', CURRENT_TIMESTAMP),
    ('user-5', 'user-5', 'Vũ Đức Nam', DATE '1988-03-22', 'male', '$2b$12$3jEu8bur/ar2TqeMOnVseuFj3v8teAnzHsxOIZIWWjFMPXdixvPla', CURRENT_TIMESTAMP),
    ('user-6', 'user-6', 'Đặng Minh Khôi', DATE '2004-07-19', 'male', '$2b$12$3jEu8bur/ar2TqeMOnVseuFj3v8teAnzHsxOIZIWWjFMPXdixvPla', CURRENT_TIMESTAMP),
    ('user-7', 'user-7', 'Bùi Thanh Tâm', DATE '1990-12-01', 'female', '$2b$12$3jEu8bur/ar2TqeMOnVseuFj3v8teAnzHsxOIZIWWjFMPXdixvPla', CURRENT_TIMESTAMP),
    ('user-8', 'user-8', 'Ngô Thu Trang', DATE '1999-04-25', 'female', '$2b$12$3jEu8bur/ar2TqeMOnVseuFj3v8teAnzHsxOIZIWWjFMPXdixvPla', CURRENT_TIMESTAMP)
ON CONFLICT DO NOTHING;

INSERT INTO doctors (user_id, description) VALUES
    ('doctor-3', 'Bác sĩ Da liễu, viêm da cơ địa và dị ứng (dữ liệu mẫu).')
ON CONFLICT DO NOTHING;

INSERT INTO patient_profiles (id, user_id, full_name, dob, gender, relationship, phone, created_at) VALUES
    ('pp-user-2-self', 'user-2', 'Lê Thị Mai', DATE '1992-08-14', 'female', 'self', '0912 345 678', CURRENT_TIMESTAMP),
    ('pp-user-2-child', 'user-2', 'Lê Gia Hân', DATE '2019-02-09', 'female', 'child', '0912 345 678', CURRENT_TIMESTAMP),
    ('pp-user-3-self', 'user-3', 'Trần Quốc Bảo', DATE '2001-01-30', 'male', 'self', '0987 654 321', CURRENT_TIMESTAMP),
    ('pp-user-4-self', 'user-4', 'Hoàng Ngọc Linh', DATE '1997-11-05', 'female', 'self', '0903 112 233', CURRENT_TIMESTAMP),
    ('pp-user-5-self', 'user-5', 'Vũ Đức Nam', DATE '1988-03-22', 'male', 'self', '0935 778 899', CURRENT_TIMESTAMP),
    ('pp-user-6-self', 'user-6', 'Đặng Minh Khôi', DATE '2004-07-19', 'male', 'self', '0868 246 810', CURRENT_TIMESTAMP),
    ('pp-user-7-self', 'user-7', 'Bùi Thanh Tâm', DATE '1990-12-01', 'female', 'self', '0977 135 790', CURRENT_TIMESTAMP),
    ('pp-user-8-self', 'user-8', 'Ngô Thu Trang', DATE '1999-04-25', 'female', 'self', '0945 102 030', CURRENT_TIMESTAMP)
ON CONFLICT DO NOTHING;

-- số điện thoại cho hồ sơ của user-1 (seed Flyway V2 để trống) để màn lễ tân có thông tin đối chiếu
UPDATE patient_profiles SET phone = '0901 234 567' WHERE id = 'pp-user-1-self' AND phone IS NULL;
UPDATE patient_profiles SET phone = '0901 234 568' WHERE id = 'pp-user-1-spouse' AND phone IS NULL;
UPDATE patient_profiles SET phone = '0901 234 567' WHERE id = 'pp-user-1-child' AND phone IS NULL;
UPDATE patient_profiles SET phone = '0901 234 569' WHERE id = 'pp-user-1-parent' AND phone IS NULL;
