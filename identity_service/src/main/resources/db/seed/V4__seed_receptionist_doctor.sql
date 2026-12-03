-- Lễ tân mẫu và bác sĩ thứ hai để bệnh nhân có lựa chọn khi đặt lịch; mật khẩu 123456 như các tài khoản mẫu khác.
INSERT INTO users (id, username, full_name, dob, gender, password_hash, created_at) VALUES
    ('receptionist-1', 'receptionist-1', 'Lễ tân Phạm Thu Hà', DATE '1998-07-02', 'female', '$2b$12$ymkigmKPYbNaXHsE8szb1.VWGKi0HJ3UzauJBnFCpv.vt7zXHM6ou', CURRENT_TIMESTAMP),
    ('doctor-2', 'doctor-2', 'BS. Lê Minh Châu', DATE '1979-11-23', 'male', '$2b$12$ymkigmKPYbNaXHsE8szb1.VWGKi0HJ3UzauJBnFCpv.vt7zXHM6ou', CURRENT_TIMESTAMP);
INSERT INTO receptionists (user_id) VALUES ('receptionist-1');
INSERT INTO doctors (user_id, description) VALUES ('doctor-2', 'Bác sĩ Da liễu, khám mụn và sẹo (dữ liệu mẫu).');
