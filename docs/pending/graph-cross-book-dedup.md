# [Pending] Gộp dữ kiện trùng nghĩa giữa các sách

## Vấn đề
Cạnh chỉ gộp nguồn khi trùng y hệt (nguồn, quan hệ, đích). Hai sách mô tả cùng một biểu hiện bằng tập thành phần khác nhau
(Huế "dát đỏ, vảy trắng" / BYT "dát đỏ giới hạn rõ … vảy trắng dễ bong") sinh hai node `Presentation` khác ID, mỗi cái một nguồn.
Phase 2 chỉ so trong cùng sách nên không bắt được. Ngày 08/12/2026: 29 cạnh có nguồn từ 2 sách, toàn bộ là trùng y hệt.

## Luồng đề xuất (chưa làm)
- Phase 2 nhận `existing` = assertion của mọi sách cùng bệnh (`published_assertions()`), kèm tên sách.
- `equivalent` trỏ được tới K# (sách bất kỳ) hoặc E# (cùng lượt nạp).
- Mục `equivalent` lấy nodes/edges của assertion được trỏ, giữ evidence của mình, ghi `same_as: {document_id, key}`;
  lúc nạp cạnh trùng y hệt nên `merge_edge_properties` tự nối nguồn sách mới.
- Trái nghĩa với sách khác → `conflict` để người duyệt xem.

## Câu hỏi cần chốt
- Trích lại sách cũ sau khi sách mới đã `same_as` vào nó: key cũ mất thì mục `same_as` xử lý thế nào.
- Đọc state mọi sách mỗi lần nạp: chậm khi nhiều sách; khi đó cân nhắc bảng assertion chung (Postgres JSONB).

## Phụ thuộc
- Không đổi schema cạnh Neo4j (`sach` / `trang_goc` / `doan_trich`).
