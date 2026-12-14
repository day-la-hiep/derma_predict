# [Pending] Màn chẩn đoán của bác sĩ: phần còn lại

Màn `/doctor/diagnosis` đã gọi pipeline thật tại ai_service qua `POST /api/v1/doctor/diagnosis/predict` và `/report`.
Chi tiết hiện trạng và giới hạn: [doctor-diagnosis-pipeline.md](../notice/doctor-diagnosis-pipeline.md).

## Chưa làm
- Lưu phiên chẩn đoán, gắn lịch hẹn hoặc encounter ở clinical.
- Mở rộng độ phủ graph cho trường người bệnh, xét nghiệm và khám thần kinh chưa resolve được.
- Dùng kết quả xét nghiệm trong so khớp: thêm đường `TEST_FINDING` vào `_PATHS`, value `TestFinding` cho chỉ số hay gặp (Hb, WBC, ALT, IgE, ANA) và cạnh bệnh–kết quả; hiện giá trị số chỉ vào phiếu kết luận, không đổi điểm.
- Khôi phục vòng reflect gọi thêm hybrid_search/graph_expand của agent v3 nếu đánh giá cho thấy một vòng tra cứu chưa đủ.
- Sơ đồ cơ thể thay cho chip vị trí.
- Hiện cạnh tra cứu cạnh mỗi bệnh gợi ý: "cần phân biệt với B: <feature>" (`DIFFERENTIAL_OF`) và "nên làm xét nghiệm X khi …" (`WORKUP`). Graph đã có hai cạnh này sau khi trích lại, nhưng so khớp chỉ cộng điểm, chưa trả kèm. Không đưa `DIFFERENTIAL_OF` vào điểm số.

## Cần chốt
Công cụ chỉ phục vụ tra cứu hay cần lưu toàn bộ input, nguồn và kết quả theo lần khám? Phụ thuộc ranh giới dữ liệu clinical và quy trình bác sĩ duyệt.
