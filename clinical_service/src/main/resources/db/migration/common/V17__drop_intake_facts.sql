-- Bỏ bước AI trích dữ kiện từ mô tả đặt lịch: bác sĩ đọc thẳng mô tả (reason), danh sách trích ra không hiện ở đâu.
ALTER TABLE appointments DROP COLUMN intake_facts;
