-- Đổi mật khẩu tài khoản mẫu từ 123456 sang Derma@2026; chỉ đụng tài khoản còn dùng mật khẩu mẫu cũ (ai đã tự đổi thì giữ nguyên).
UPDATE users SET password_hash = '$2b$12$3jEu8bur/ar2TqeMOnVseuFj3v8teAnzHsxOIZIWWjFMPXdixvPla' WHERE password_hash = '$2b$12$ymkigmKPYbNaXHsE8szb1.VWGKi0HJ3UzauJBnFCpv.vt7zXHM6ou';
