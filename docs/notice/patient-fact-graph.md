# [Lưu ý] Đã bỏ graph bệnh nhân

Từ 08/12/2026, knowledge không còn API patient facts, case hoặc journey graph. Đã bỏ service, DTO, cơ chế đồng bộ báo cáo sang graph và giao diện đồ thị hành trình. Graph tri thức sách và bệnh vẫn phục vụ tra cứu, dự đoán và sinh báo cáo.

- Identity lưu dị ứng, tiền sử, thuốc trong `patient_profiles.long_term_facts`; form hồ sơ đọc/ghi trực tiếp tại identity.
- Dữ kiện khám cũ được chuyển sang `patient_profiles.clinical_facts` để giữ nguồn tham chiếu khi chốt báo cáo. Đây là dữ liệu chuyển tiếp, không còn kho fact sống từ chat. Khám mới nhập thông số tại màn khám và lưu trong báo cáo clinical.
- Clinical lấy hồ sơ qua identity; báo cáo đã chốt và snapshot không thay đổi. Không còn gọi knowledge sau khi chốt.
- Migration Flyway V6 chỉ thêm hai cột TEXT chứa JSON, không thêm bảng và không xoá dữ liệu.
- Trước khi ngắt bản knowledge cũ, chạy từ `knowledge_service/`: `uv run python ../scripts/migrate-patient-facts.py --apply`. Mặc định đọc API cũ tại :3054; dùng `--source` để đổi địa chỉ. Script sao lưu vào `tmp/` với quyền 600 trước khi ghi, giữ giá trị đích nếu trùng ID, không xoá nguồn. Lỗi đọc bất kỳ hồ sơ nào thì không ghi DB.
- Dữ liệu Neo4j bệnh nhân và bảng `graph_unmapped_terms` cũ được giữ nguyên để đối chiếu; ứng dụng không dùng nữa. Chưa chạy lệnh xoá vật lý.
