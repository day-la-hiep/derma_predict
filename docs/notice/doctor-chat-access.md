# [Lưu ý] Phạm vi bác sĩ xem hội thoại

Bác sĩ **không** xem hội thoại AI của bệnh nhân. Bác sĩ chỉ vào được kênh theo dõi sau khám mà mình là `doctor_id`
(logic ở `FollowupService.requireAccess`, dùng chung cho `GET /conversations/{id}/messages` và `/stream`).
Quy tắc đầy đủ: [followup-channel.md](followup-channel.md).

| Người xem | Hội thoại AI (`ai_chat`) | Kênh theo dõi (`doctor_followup`) |
|---|---|---|
| Chủ hội thoại (bệnh nhân) | xem hết | xem hết, kể cả khi đã hết hạn |
| Bác sĩ `doctor_id` của kênh | 403 | xem và gửi tin khi kênh còn mở |
| Bác sĩ/người khác | 403 | 403 (đọc), 404 (gửi) |

- Bác sĩ thấy dữ kiện lâm sàng của bệnh nhân qua lịch hẹn/lần khám (clinical), không qua chat AI.
- Phiên tư vấn cũ (`consultation_sessions`) không còn tham gia kiểm quyền; tin cũ của phiên vẫn nằm trong hội thoại AI cũ.

## Tra cứu nhanh của bác sĩ

- Panel "Tra cứu" ở cổng bác sĩ là hội thoại `ai_chat` do chính tài khoản bác sĩ sở hữu, không gắn bệnh nhân hay lần khám.
- conversation gửi vai trò người hỏi sang ai qua trường `audience` của `/internal/turns`; `doctor` thì dùng `DOCTOR_ANSWER_SYSTEM`,
  còn lại dùng prompt cho bệnh nhân. Sửa prompt chatbot thì nhớ có hai bản.
- Nguồn dẫn chỉ có ở câu trả lời cho bác sĩ. Bệnh nhân vẫn được trả lời theo giáo trình nhưng ai không gắn `[E#]` hay danh sách nguồn;
  fe gỡ thêm nguồn trong tin cũ khi hiển thị.
- Panel đọc vị trí nguồn từ link `#cite/<document_id>/<chunk_id>/<trang đầu>/<trang cuối>` trong nội dung tin nhắn; đổi định dạng ở
  `render_sources` thì đổi cả `LookupPanel`.
