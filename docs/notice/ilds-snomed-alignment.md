# Đối chiếu ILDS và danh mục SNOMED CT tiếng Việt

Khảo sát ngày 06/12/2026 trên Reference Vocabulary cục bộ: 142 mục ILDS, 33 mục có ứng viên trùng tên Anh hoặc synonym với SNOMED_VN (31 mục có một mã, 2 mục có nhiều mã: Ecchymosis và Swelling). Đây là kết quả so chữ, chưa phải mapping ngữ nghĩa được duyệt. Không trùng tên không có nghĩa thiếu khái niệm trong toàn bộ SNOMED CT.

Chạy lại: `python3 experiments/knowledge_base/vocabulary/ilds/check_snomed_overlap.py`; kết quả nằm cạnh script ở `snomed-lexical-overlap.json`. Đầu vào là `knowledge_service/graph_seed/reference/terms.jsonl` đã build. Có 10/13 tên cơ bản ILDS có ứng viên; Bulla, Scale, Erosion chưa khớp theo cách này. Blister có trong nguồn nhưng không được tự xem là tương đương Bulla.

Không tìm thấy bảng mapping SNOMED trong glossary ILDS 2016 đã kiểm tra (https://ilds.contentfiles.net/media/documents/ILDS-Glossary-Cutaneous-Lesions.pdf). Khi nối phải kiểm định nghĩa, loại khái niệm và mức độ chi tiết, rồi ghi quan hệ exact/broader/narrower hoặc chưa xác định. Danh mục Việt chỉ là tập con có mã tham chiếu SNOMED, không đại diện toàn bộ SNOMED CT.

Tên Việt trong phụ lục không tự động thành nhãn hiển thị phù hợp da liễu: Papule được chép là “Mụn cóc nhỏ (papule)”, Vesicle là “Bóng nước”; cần giữ nhãn gốc làm provenance và duyệt nhãn dùng trong hệ thống riêng. Khảo sát không sửa Controlled Vocabulary hoặc Neo4j.
