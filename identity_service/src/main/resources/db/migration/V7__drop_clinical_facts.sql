-- Dữ kiện tổn thương/triệu chứng từ chat không còn nơi ghi từ khi bỏ graph bệnh nhân; chỉ giữ dữ kiện lâu dài do bệnh nhân khai.
ALTER TABLE patient_profiles DROP COLUMN clinical_facts;
