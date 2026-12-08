# Kho nguồn thử nghiệm da liễu

`experiments/knowledge_base/` là kho tài liệu gốc phục vụ nghiên cứu, chưa nối vào seed, pipeline hay agent. Trạng thái `downloaded_unreviewed` trong manifest chỉ xác nhận tải và kiểm tra định dạng cơ bản, không xác nhận nội dung đã được bác sĩ duyệt.

Pipeline experiment riêng hiện ở `disease_knowledge/fitzpatrick_general_medicine_7e/pipeline.py`: PDF 61–94 → Mistral OCR → DeepSeek → value set theo `value_sets/schema.json`. Folder này là General Medicine 7e (2008), khác Color Atlas 8e. OCR cache có hash PDF/model; LLM cache phụ thuộc nội dung request. Output vẫn là bản nháp chưa rà nghĩa, không tự nhập vocabulary đang chạy. Script kiểm tra trang thuộc batch, chưa kiểm chứng từng diễn giải với quote nguồn; màu chỉ liệt kê có thể thiếu định nghĩa. Không tự coi aliases hoặc group LLM chọn là mapping đã duyệt.

- `snomed_vi/` đã lưu phụ lục Bộ Y tế 2427/2493/2805 và bản VN Core JSON. JSON là bản đóng gói bên thứ ba, không chứa tên Anh và có đính chính riêng; cần dùng phụ lục gốc để xác lập mapping song ngữ. Chưa tạo canonical concept. PDF giải phẫu tải từ host có chứng chỉ TLS hết hạn, đã ghi ngoại lệ vào manifest; chưa xác minh chữ ký số.
- ISIC Data Dictionary 2.4 chứa nhiều cấp anatomy; không dùng danh sách vị trí cũ thay cho hệ phân cấp mới mà không mapping rõ ràng.
- HPO là ontology toàn bộ kiểu hình, chưa phải tập thuật ngữ da liễu đã lọc.
- Các nhánh diagnostic_reasoning hiện chứa tài liệu mẫu eczema, chưa có bộ luật hoặc thuật toán chẩn đoán thực thi.
- PDF Bộ Y tế 2023 là bản lưu từ website bệnh viện; giữ rõ provenance và đối chiếu phiên bản trước khi trích dẫn. Không mặc định còn là hướng dẫn mới nhất.
- Chạy lại bootstrap sẽ thay snapshot và manifest. Cần lưu phiên bản riêng trước khi cập nhật nguồn dùng cho thí nghiệm cần tái lập.

- Fitzpatrick trong kho thử nghiệm là **Color Atlas and Synopsis of Clinical Dermatology 8e**, tải từ MinIO hiện có; khác **Fitzpatrick’s Dermatology 9e** trong liên kết tham khảo ban đầu. Khi trích dẫn phải chọn đúng đầu sách và edition.
