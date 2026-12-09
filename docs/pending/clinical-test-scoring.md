# [Pending] Đưa chứng cứ cận lâm sàng vào điểm dự đoán

## Phần đã thực hiện

Đã nối lựa chọn kết quả chính xác theo xét nghiệm vào điểm graph để xếp hạng lại bệnh ứng viên lâm sàng, có dấu cộng/trừ và câu trích. Quy tắc đang chạy trong code xem `docs/notice/doctor-diagnosis-pipeline.md`. Các bước chuẩn hóa ngưỡng số, duyệt mẫu diễn giải và tự xác minh `when` bên dưới vẫn chưa thực hiện.

## Hiện trạng kiểm tra ngày 09/12/2026

Graph đang có 147 Test, 133 TestInterpretation, 5 TestFinding; 133 OF_TEST, 133 INDICATES, 103 WORKUP. INDICATES gồm 130 supports và 3 rules_out; cả 133 có câu trích, 4 mục supports có when. Không thấy thuộc tính strength trong dữ liệu đang chạy.

Schema hiện dùng `TestInterpretation -OF_TEST-> Test`, `TestInterpretation -INDICATES-> Disease`, kết quả và điều kiện nằm ở `result`/`when`. TestFinding không có cạnh nối với diễn giải trong schema core; không lấy nó làm đường chấm điểm trực tiếp.

Một số result là mô tả hiệu năng chẩn đoán (IgE/prick, ELISA), tần suất trong quần thể (dương tính >95% trường hợp) hoặc giới hạn của xét nghiệm (Đèn Wood có thể âm tính ở người mới tắm). Chúng không phải ngưỡng/kết quả bệnh nhân và không đủ để tự động cộng điểm.

## Luồng đề xuất

- Gửi mỗi dòng xét nghiệm như một observation riêng: test_id, outcome, value, unit, mô tả/findings, bệnh phẩm, vị trí, ngày. Không flatten rời tên xét nghiệm và kết quả; không mặc định mọi TestFinding đã chọn là present=true.
- Lấy các TestInterpretation thuộc đúng test_id, INDICATES tới bệnh và câu sách kèm điều kiện. Chỉ dùng mẫu đã kiểm tra đủ căn cứ từ câu trích để chấm điểm; WORKUP chỉ phục vụ đề nghị xét nghiệm.
- Chuẩn hoá kết quả thành dương/âm, ngưỡng số có đơn vị, hoặc dấu hiệu mô tả. Không lấy phần trăm nhạy/đặc hiệu/tần suất làm ngưỡng. Ngưỡng/tỉ số/đơn vị không rõ thì abstain.
- Khớp mẫu và đủ điều kiện: supports cộng; rules_out trừ. Không khớp hoặc thiếu kết quả/điều kiện: không tính. Đối nghịch với một mẫu supports không tự trở thành rules_out.
- IDF theo cặp xét nghiệm + kết quả chuẩn hoá và số bệnh khác nhau, không theo id TestInterpretation hoặc số câu trích. Một xét nghiệm-bệnh chỉ đóng góp một lần; kết quả/mẫu mâu thuẫn cần được nêu rõ và chưa tự chốt chiều điểm.
- Bắt đầu bằng rerank các ứng viên có căn cứ lâm sàng, áp dụng điểm xét nghiệm trước khi cắt TOP_K. Không chỉ rerank top 3 đã cắt, không tự mở bệnh mới chỉ từ xét nghiệm khi chưa có strength đã rà soát.
- Giữ riêng điểm lâm sàng, điểm xét nghiệm ủng hộ, điểm loại trừ và chi tiết quote/trang. Hệ số IDF là trọng số xếp hạng kỹ thuật, không phải xác suất hoặc độ mạnh chẩn đoán được kiểm định.

## Cần chốt trước khi triển khai

Tập diễn giải nào đủ điều kiện chấm điểm; cách duyệt và lưu mẫu chuẩn hoá; cách xử lý kết quả định tính phức hợp, đơn vị và kết quả nhiều thời điểm. Hệ số điểm cần đánh giá trên ca có đáp án trước khi diễn giải thành mức tin cậy.

Chưa thay đổi thuật toán đang chạy. Không cần tạo bảng nghiệp vụ mới để thiết kế luồng này; có thể bổ sung thuộc tính đã duyệt trên node diễn giải hoặc dùng artifact chuẩn hoá có provenance.
