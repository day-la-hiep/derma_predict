# Gợi ý bệnh cho bệnh nhân

- Popup "Gợi ý bệnh" ở màn chat gọi `POST /api/v1/patient/suggestion` (ai_service), không mở lượt agent. Kết quả được lưu thành một cặp tin nhắn đã hoàn tất.
- Thứ tự: tính gợi ý, ghi vào conversation qua `POST /internal/conversations/{id}/suggestions` (nơi kiểm quyền sở hữu), rồi mới ghi vào checkpoint của chatbot. Hai nơi lưu lịch sử khác nhau: thiếu bước checkpoint thì chatbot không biết gợi ý vừa đưa.
- Ảnh được FE tải lên `/uploads` để gắn vào tin, đồng thời gửi multipart cho ai để phân loại.
- Nút Stop lúc đang chờ gợi ý không huỷ được, vì không có lượt agent nào.
- Dùng chung `rank_candidates` với luồng bác sĩ. Riêng `min_specificity` = 1.0 (bác sĩ 2.0): ở 2.0 lời mô tả thường gần như không ra bệnh nào. Số 1.0 chọn theo vài ca thử, chưa đo; vài ca (trứng cá, thủy đậu) thứ hạng còn kém.
- Không hiện điểm, xét nghiệm, tên thuốc. Lời khuyên do LLM viết (prompt cấm thuốc, liều); "Đi khám ngay nếu" là danh sách cố định `URGENT_SIGNS`, không xét theo ca. Danh sách bệnh có thể chứa bệnh nặng.
- Khung nhập chỉ bỏ các mục cần thăm khám: dấu hiệu khám, thần kinh, cảm giác vận động, sinh hiệu, xét nghiệm, nhận định. Một nhóm tổn thương duy nhất.
- Đặt lịch chỉ mang theo mô tả và ảnh người bệnh nhập, không gửi tên bệnh cho bác sĩ. Mô tả lưu trong `metadata.booking_description` của tin trả lời; ảnh chỉ nằm trong bộ nhớ trình duyệt, tải lại trang là mất ảnh.
- `GET /api/v1/vocabulary/patient-terms` mở cho mọi người đã đăng nhập, chỉ gồm vị trí, tổn thương, triệu chứng, yếu tố tiếp xúc và đặc điểm (màu, bề mặt, hình dạng, bờ, phân bố). `/vocabulary/terms` vẫn chỉ cho bác sĩ, admin.
- Tiền sử, dị ứng, thuốc lấy từ hồ sơ được đưa vào ô `history.treatments` để bước chuẩn hoá đọc được.
