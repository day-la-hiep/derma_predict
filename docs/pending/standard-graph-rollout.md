# [Pending] Mở rộng graph chuẩn theo sách

Luồng trích và phát hành hiện có ở `knowledge_service/graph_seed/README.md` mục 4 (`standard_graph extract` → `graph_seed/books/*.json` → duyệt `decision` → `standard_graph rebuild`; đọc `chunks.jsonl` của pipeline tài liệu, không cần TOC riêng). Dữ kiện do LLM sinh chờ duyệt.

- Chạy `extract` cho cả BYT, ĐHYD, Andrews; Fitzpatrick cần chạy lại pipeline với PDF 968 trang (bản MinIO chỉ 300 trang, bước `index` đang cancelled). Sau đó đo số disease ID có nội dung của từng nguồn.
- Công cụ duyệt: hiện sửa `decision` trong JSON và xem bằng git diff; cân nhắc màn hình chỉ đọc/ghi đúng các file `books/*.json` ở `/admin`. `unresolved` đã có luồng `suggest` → duyệt `accept` → `apply` (đối chiếu lại không gọi LLM, xem `tmp/graph-data-pipeline/`); file đề xuất cũng đang duyệt bằng JSON.
- Mục `invalid` vì quan hệ có nghĩa nhưng schema chưa có (UNRESOLVED_SCHEMA) đang lẫn với lỗi thật; cân nhắc tách trạng thái riêng để đề xuất mở rộng schema.
- Đề xuất `compose` chỉ áp cho lần `apply` đó; lần trích sau cùng cụm chữ sẽ lại `unresolved`. Nếu gặp nhiều, lưu bảng compose cạnh `vocabulary.json`.
- Xem lại dữ liệu Neo4j `:7687` và file `triples*.jsonl`, `graph/` cũ trên MinIO trước khi dọn hạ tầng. Runtime đã chuyển sang graph mới. Hai script `build_derma_ontology` và `build_disease_concepts` vẫn dùng Neo4j `:7687` khi chạy riêng.
- Mở rộng vocabulary và xref quốc tế theo nội dung đã duyệt. Bổ sung đánh giá CriteriaSet từ fact người bệnh sau khi có bộ luật lâm sàng được duyệt.
- Dùng release đã duyệt cho tra cứu của agent và lập chỉ mục đoạn sách cùng phạm vi. Đánh giá độ phủ và độ đúng sau khi có review lâm sàng.
- Đồng bộ biểu hiện qua nhiều lượt bằng `lesion_id` của patient graph. Dùng ID này để gắn ảnh và lời kể khi xác nhận cùng tổn thương. Đối chiếu thêm dấu hiệu khám, dấu hiệu toàn thân và ngữ cảnh.
