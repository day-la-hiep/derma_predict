# [Pending] Danh mục BodySite cố định theo ICD-11

## Vấn đề

BodySite hiện mở và không đều độ mịn (81 vị trí trong `graph-values.json`, 164 trong `graph_seed/common/terms.json`): có cả "bàn tay" lẫn "mu bàn tay". Lời kể hoặc câu sách cụ thể hơn danh mục thì hoặc không khớp, hoặc sinh value mới.

## Quy ước đã chốt

- **Vùng (node `BodySite`)**: cây giải phẫu bề mặt ICD-11 (chương X, Surface topography; gốc là bộ thuật ngữ Kenneweg và cs., JAAD 2019, doi:10.1016/j.jaad.2018.08.035), cắt ở **cấp 3**. Giữ `PART_OF` theo cây gốc. `standard_ids` ghi mã `XA…`.
- **Bổ sung theo ISIC `anatom_site_special`** (vị trí có giá trị chẩn đoán mà bộ ICD-11 đang có thiếu), đặt dưới nhánh ICD-11 tương ứng, `source` ghi ISIC: móng tay (dưới ngón tay), móng chân (dưới ngón chân), niêm mạc miệng (dưới mặt), niêm mạc sinh dục (dưới vùng hậu môn – sinh dục). Các nhánh này được sâu hơn cấp 3.
- **Phân bố ILDS không vào cây vùng**: kẽ ngón, nếp gấp, lòng bàn tay – bàn chân, quanh hốc tự nhiên, đầu chi… vẫn là `Descriptor` (aspect "phân bố"), gắn qua cạnh `DESCRIPTOR`. Lý do: một phân bố trải nhiều vùng (nếp gấp gồm nách, bẹn, khoeo), nhét vào cây thì một node có nhiều cha.
- **Chi tiết nằm trên cạnh, không tạo node**:
  - `detail`: chữ tự do (mu, lòng, mặt duỗi, gần cổ tay, trán, má…).
  - `laterality`: giá trị cố định trái / phải / hai bên (trục Laterality của ICD-11).
  - So khớp chỉ theo ID vùng và vùng cha; `detail`, `laterality` không tính điểm, chỉ đưa vào giải thích.

## Đã làm

- `knowledge_service/graph_seed/body-site-baseline.json`: 40 vùng, ID mới (không ánh xạ node cũ; graph sẽ dựng lại từ bộ value nền). 35 vùng có mã `ICD11:XA…`, 4 vùng theo ISIC, "Sinh dục ngoài" dùng ID nội bộ vì bộ con ICD-11 đang có không có mã.
- `vocabulary_policy.is_allowed_term`: BodySite chỉ nhận ID trong danh mục (form và trích sách đều đóng). Test: `tests/test_body_site_catalog.py`.
- Form chẩn đoán: ô Vị trí chọn theo cấp (duyệt cây theo `parent` của BodySite đang hoạt động), mỗi vùng có bên và chi tiết, lưu ở `lesions[].siteNotes`. Pipeline chưa gửi `siteNotes` vào graph.

## Còn phải làm

1. Đối chiếu cấp của cây với ICD-11 Browser (đang suy ra từ thứ tự và tên trong bộ con), lấy danh sách đầy đủ cấp 1–3 của Surface topography (ICD-11 API miễn phí; bộ con 71 mã trong FHIR của Đan Mạch thiếu móng, niêm mạc, mi mắt, tai, môi, bẹn). Anatomy Mapper cấm dùng cho AI nếu không có giấy phép, không lấy từ đó.
2. Dịch tên Việt theo sách Bộ Y tế.
3. Chạy lại graph theo bộ value nền đã chốt (không ánh xạ BodySite cũ).
4. Schema: `EDGE_FIELDS` thêm `detail` cho `SITE`, `detail`/`laterality` cho `HAS_SITE`; prompt trích sách thêm quy tắc "chỉ chọn vùng trong danh mục, phần cụ thể hơn ghi vào detail"; `PatientComponent` (derma_shared) thêm `detail`, `laterality`.
5. Dựng lại cạnh `SITE` / `HAS_SITE` của graph sách (`rebuild` hoặc trích lại).

## Câu hỏi còn mở

- "Mặt" có quá rộng không: tách mi mắt, tai, môi thành vùng riêng nếu có bệnh phân biệt nhờ chúng (ban tím quanh mắt, chàm vành tai)?
- Có dùng `laterality` làm điều kiện phụ khi so khớp (zona một bên) không?
