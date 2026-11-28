# [Pending] Tái phát tổn thương và ngưỡng thời gian theo bệnh

## 1. Vấn đề

Từ 26/11, tổn thương cũ trong hồ sơ được xử lý theo số ngày kể từ lần ghi nhận cuối (`last_confirmed`), xem `ai_service/app/graph/v3/intake.py` (`_SAME_EPISODE_DAYS = 14`, `_OLD_EPISODE_DAYS = 90`):
- ≤ 14 ngày: cùng đợt. Kể tiếp thì cập nhật tổn thương cũ, shortcut theo vùng vẫn nối.
- 15–90 ngày: đợt cũ. Chỉ nối khi người bệnh nói rõ ("vẫn còn", "cái dát cũ"), không nối chỉ vì trùng vùng.
- > 90 ngày, hoặc người bệnh nói "đã khỏi rồi nay lại nổi": luôn tạo `PtPresentation` mới.

Hai chỗ còn thiếu:
- Tổn thương mới **không liên kết** với tổn thương cũ mà nó tái phát. Bác sĩ thấy hai tổn thương rời nhau, không thấy "dát đỏ ở tay tái phát lần 2".
- Ngưỡng **cố định cho mọi bệnh**, trong khi bệnh mạn tính (vảy nến, chàm) kéo dài hàng tháng, còn bệnh cấp tính (chốc, mày đay cấp) chỉ vài ngày.

## 2. Luồng đề xuất

1. Khi tạo tổn thương mới mà cùng vùng, cùng hình thái với một tổn thương cũ (đã `resolved` hoặc quá 14 ngày), ghi thêm cạnh `(:PtPresentation)-[:RECURRENCE_OF {at}]->(:PtPresentation)`.
2. Màn hành trình bệnh nhân (`PatientJourneyView`) vẽ chuỗi các đợt theo cạnh này.
3. Ngưỡng theo bệnh: thêm thuộc tính `episode_days` trên `Disease`, hoặc theo nhóm bệnh. Ngưỡng dùng `max` của các bệnh nghi ngờ của tổn thương, không có thì dùng mặc định 14/90.

## 3. Câu hỏi cần chốt

- Cạnh `RECURRENCE_OF` do AI ghi (theo vùng và hình thái) hay chỉ bác sĩ xác nhận?
- Khi người bệnh nói "tái phát" mà không rõ là tổn thương nào trong nhiều tổn thương cũ cùng vùng thì có hỏi lại không?
- Ngưỡng 14/90 ngày có cần bác sĩ duyệt không?

## 4. Phụ thuộc

- Quy tắc ghi của knowledge (`patient_fact_graph_service.py`, `_RULES`) cần cho phép quan hệ mới giữa hai `PtPresentation`.
- Màn bác sĩ và FE `PatientJourneyCanvas`.
