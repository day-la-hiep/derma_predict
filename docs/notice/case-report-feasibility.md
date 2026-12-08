# Số đếm nguồn case reports khác số ca dùng được

Khảo sát ở `experiments/case_report_feasibility/` đếm hit từ khóa trên Europe PMC, giới hạn bốn tạp chí và ngày xuất bản. Các hàng có thể trùng bài; một bài có thể chứa nhiều ca.

Không dùng số hit làm số bệnh nhân có kết quả xét nghiệm: từ khóa có thể nằm trong bàn luận, tham khảo, mô tả ca khác hoặc nhắc xét nghiệm chưa thực hiện. Cần evidence ở cấp bệnh nhân và thời điểm trước khi nhận vào tập test. Khảo sát chưa lọc theo danh sách bệnh hỗ trợ hoặc kiểm tra trùng nguồn KB/CNN.

Số đo mm/cm có thể thuộc mẫu sinh thiết; Figure/Fig có thể là ảnh mô học hoặc biểu đồ. Đây chỉ là proxy để tìm ứng viên. OPEN_ACCESS chưa khẳng định mọi hình thức tái sử dụng đều được phép; giữ license từng bài và thông tin hình ảnh riêng.

Tiêu chí bắt buộc đã được siết lại: phải có kết luận của tác giả liên hệ được với bằng chứng chẩn đoán thực tế ở cấp bệnh nhân. Xem `experiments/case_report_feasibility/diagnostic_evidence/`. Ca nhiều xét nghiệm nhưng không có căn cứ xác lập phù hợp không được ưu tiên. Kết luận sàng lọc nguồn chưa phải thẩm định chuyên môn hoặc chấp nhận vào bộ test cuối.

Đợt mở rộng đã lưu 100 ca ứng viên có căn cứ nguồn, gồm tám ca gốc được giữ riêng trong `initial_8_cases.json` và 92 ca mới. Chưa phải 100 input đủ sáu nhóm hoặc 100 bệnh nhân được xác nhận độc lập giữa các công bố. Trạng thái `final_test_eligible=false` giữ cho tới khi hoàn thiện trích input, mapping phạm vi, kiểm trùng/rò rỉ, quyền sử dụng và kiểm tra chuyên môn. Độ phủ modality được gắn từ tóm tắt đã đọc và có tính kết quả âm tính, không phải số xét nghiệm xác nhận dương tính.

Bộ lọc tối thiểu xét nghiệm nằm ở `minimum_test_candidates.json/csv`: 100 ca từ kho101. Ca ghẻ PMC13291211 cạo da âm tính, căn cứ là dermoscopy nên không tính vào100 ca có xét nghiệm hỗ trợ; không dùng A3 vượt phạm vi IACS2020 cho dạng bullous. Bổ sung caPF PMC12807948 ở lần khám tháng10/2022, không trộn giai đoạn chuyểnPV. Chạy `audit_minimum_test.py` sau `build_registry.py` để cập nhật bộ lọc.

Schema input thử nghiệm v1 nằm trong `diagnostic_evidence/test_input_v1.schema.json`: sáu object luôn có mặt nhưng được phép thiếu giá trị; trạng thái availability không đồng nghĩa dữ liệu nguồn đủ. Kiểm tra JSON có ít nhất một test đã làm chỉ xác nhận cấu trúc, không xác nhận test hỗ trợ đúng bệnh. Điều kiện hỗ trợ nhãn và evidence theo JSON Pointer nằm ngoài input, cùng DOI/PMCID/đáp án, để tránh lộ nhãn.
