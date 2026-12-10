# [Pending] Ảnh đặt lịch và ảnh khám: phần chưa làm

Luồng hiện tại: bệnh nhân gửi ảnh kèm lịch hẹn (clinical), bác sĩ chụp ảnh trong lần khám (encounter). Xem `docs/notice/appointments-encounters.md`.

## Chưa làm
- **Đưa ảnh đặt lịch sang CNN ở trang khám.** Bác sĩ đang chỉ xem ảnh đặt lịch; muốn chạy CNN phải chụp lại. Có thể thêm nút "Dùng ảnh này" lấy blob từ link tạm rồi gửi cùng ảnh khám.
- **Bệnh nhân xem lại ảnh.** API lịch hẹn và phiếu của bệnh nhân không trả ảnh; bệnh nhân chỉ thấy ảnh lúc đang chọn trước khi gửi.
- **Gửi thêm ảnh sau khi đặt lịch** từ danh sách lịch của bệnh nhân (API đã cho phép tới lúc bắt đầu khám, FE chưa có nút).
- **Dọn file mồ côi** trên MinIO khi ghi DB lỗi sau upload.
- **Link ảnh khi chạy Docker:** presigned URL ký theo `minio:9000`; cần endpoint công khai riêng (biến `MINIO_PUBLIC_ENDPOINT`) hoặc proxy qua gateway.

## Câu hỏi cần chốt
- Ảnh đặt lịch có nên hiện trong phiếu kết luận (bệnh nhân xem) không?
