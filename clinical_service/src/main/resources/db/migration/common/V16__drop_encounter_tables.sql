-- Lần khám, phiếu kết luận, ảnh đã chuyển sang database encounter (scripts/split-encounter-data.sh); clinical không còn đọc ghi các bảng này.
-- DB còn dữ liệu chưa chép thì phải chạy script chép trước khi clinical khởi động với migration này.
DROP TABLE IF EXISTS patient_images;
DROP TABLE IF EXISTS final_reports;
DROP TABLE IF EXISTS encounters;
