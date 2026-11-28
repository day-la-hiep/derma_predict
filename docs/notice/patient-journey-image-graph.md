# [Đã thay thế 2026-11-24] Đồ thị hành trình bệnh nhân và ảnh

Graph journey riêng (`ConsultationSession`, `ClinicalFact`, `SuspectedCondition`, `Advice`, `PatientImage` trong Neo4j chính) đã bỏ. Hiện trạng:

- Dữ kiện và chẩn đoán bác sĩ chốt nằm trên graph bệnh nhân trong `kb-business` (`PtPresentation`, `DIAGNOSED_AS`), xem `docs/notice/patient-fact-graph.md`.
- Ảnh, lời dặn và báo cáo kết luận chỉ nằm ở Postgres của clinical (lời dặn knowledge đọc qua `/internal/patients/{id}/finalize-advice`).
- Tab "Lịch sử khám" của bác sĩ (`GET /internal/patients/{id}/journey-graph`) dựng đồ thị và dòng thời gian từ graph bệnh nhân; mốc thời gian lấy từ `sources[]` trên cạnh, không còn node phiên khám.
- Nhãn journey cũ còn sót trong Neo4j chính (:7687) được `scripts/reseed-user-data.sh` xoá theo nhãn.
