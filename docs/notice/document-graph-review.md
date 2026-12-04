# Trích graph và duyệt thuật ngữ của tài liệu

Trong `/admin/documents/<id>?view=graph`, bấm **Trích graph** sau khi bước Chia đoạn được duyệt. Worker đọc lại `chunks.jsonl` từ MinIO. SHA-256 của file được kiểm lại trước lúc nạp và lúc áp dụng đề xuất, vì TOC hoặc chunks có thể đã được chạy lại.

- `candidate` qua kiểm tra câu trích, schema và tra ID thì được thử nạp Neo4j ngay. Việc nạp dùng MERGE và giữ bằng chứng cũ. Nếu xung đột polarity với một cạnh đã có, ứng viên hiện ở tab **Lỗi** với lý do nạp thất bại. Đúng schema và đúng ID vẫn có thể đi kèm diễn giải sai nội dung sách.
- `unresolved` vào **Duyệt thuật ngữ**. Màn hình gom theo loại và cách gọi nguyên dấu. Tên Anh gợi ý, fuzzy và embedding chỉ dùng tìm ứng viên. **Chọn value cho tài liệu** sửa ánh xạ của sách này. **Thêm đồng nghĩa vào bộ value** thay đổi từ vựng chung cho các lượt chạy sau.
- `invalid` vào **Lỗi** sau lượt sửa bằng LLM. Có thể mở câu trích và trang nguồn để kiểm tra. Lượt trích lại dùng cache phản hồi đã có theo model và prompt để tập trung gọi model cho các lượt còn thiếu.

Số trang trên hàng là trang bắt đầu của chunk. Nút **Tìm đoạn trích** tìm chữ nguyên văn trong dữ liệu OCR, bỏ qua khác biệt xuống dòng và dò tới cuối chunk nếu cần. Khi không khớp, khung văn bản hiện thông báo để người duyệt đối chiếu.

Job chạy qua `knowledge-worker` trên queue tài liệu. API lưu trạng thái và đề xuất ở `document/<id>/graph/state.json`. Bộ value cập nhật qua giao diện được lưu chung ở `graph/vocabulary.json` trong bucket tài liệu. CLI `rebuild` đọc cả các candidate đã nạp qua API và dữ liệu seed. Khi cả hai cách được sử dụng, bộ value mà GUI đã cập nhật được ưu tiên. Các cạnh đã nạp của phiên bản chunk cũ được lưu trong lịch sử để rebuild lại.

Khi mở rộng seed, nếu bucket đã có `graph/vocabulary.json`, bước trích sách vẫn đọc bản trong bucket. Cần đối chiếu ID, mã chuẩn, tên và từ đồng nghĩa rồi hợp nhất các mục seed mới vào bản trong bucket để giữ các mục đã duyệt.

`GRAPH_LLM_CONCURRENCY` mặc định 8. `GRAPH_LLM_TIMEOUT_SECONDS` mặc định 75 giây mỗi lượt HTTP, tối đa một lần retry cho lỗi mạng hoặc đầu ra sai JSON. Nếu draft sai quy tắc, bước trích có thêm một lượt gọi để sửa. ETA trên giao diện ngoại suy từ các lô đã xong và có thể thay đổi nếu một số lô cuối chờ lâu. Worker cần cấu hình cùng Neo4j với API. Gợi ý trên giao diện tìm trong bộ thuật ngữ đang dùng. Bộ giá trị khởi tạo từ tệp JSON điền sẵn bằng lệnh `standard_graph init-values`. Giá trị mới có mã chuẩn được khai báo trực tiếp trong tệp này. Nếu bộ thuật ngữ đổi sau khi tạo gợi ý, cần tạo lại gợi ý trước khi áp dụng.

## Bệnh chủ thể, lượt sửa, kiểm thuật ngữ, gộp trùng (2026-12-01)

- **Bệnh chủ thể** tra theo tiêu đề mục (mục gần nhất khớp đúng một bệnh trong `vocabulary.diseases`, không tính nhóm bệnh); khi có thì mọi mục của lô phải dùng `disease_id` đó. Không tra được thì quay về dò tên bệnh trong chữ. Kết quả trả `unmatched_sections`.
- **Lô** gom nhiều mục liền nhau của cùng bệnh chủ thể tới khoảng 3000 token (`unit_tokens`), payload dạng `sections`.
- **Lượt sửa** chỉ gửi chunk có mục lỗi, kèm `accepted` (mục đã nhận của các chunk đó). LLM vẫn có thể trả lại mục đã nhận: code bỏ mục ngoài chunk lỗi hoặc trùng câu trích đã nhận. Gửi cả lô (cách cũ) làm LLM trích lại thành bản trùng và bịa node để qua kiểm tra.
- **Thuật ngữ phải có trong câu trích**: ít nhất một từ (giữ dấu hoặc bỏ dấu, trừ từ quá chung) của tên LLM ghi, tên chuẩn hoặc đồng nghĩa. Trượt oan khi bộ thuật ngữ thiếu đồng nghĩa ("củ" → `Lesion:nodule`) hoặc OCR sai chữ ("các bạn đỏ"); node người duyệt gắn thẳng ID (bindings) được bỏ qua.
- **Gộp trùng**: candidate nằm gọn trong candidate khác cùng chunk (câu trích chứa trong câu kia, dữ kiện là tập con) bị bỏ, ghi ở `duplicates`. Không gộp giữa các chunk.
- Sách BYT, gemma: 294 → 215 candidate sau ba thay đổi trên (hết bản trùng nhưng mất một phần recall, xem `docs/pending/graph-extraction-recall.md`).
- **Định dạng `stages`** (prompt mục C): LLM liệt kê các giai đoạn của một tổn thương theo thứ tự, mỗi giai đoạn viết như `parts`; code (`build_stages_draft`) dựng một `Presentation` mỗi giai đoạn, `HAS_PRESENTATION` từ bệnh, nối liền kề bằng `EVOLVES_TO` (kèm `interval` nếu có). Thuật ngữ lặp ở nhiều giai đoạn dùng chung một node. ID `Presentation` không tính `EVOLVES_TO` nên trùng với biểu hiện đơn lẻ cùng thành phần. Chỉ bắt giai đoạn trong cùng câu trích.
- **Bệnh → bệnh**: `PRECURSOR_OF` (bệnh nguồn có thể tiến triển thành bệnh đích) và `COMPLICATION_OF` được đưa vào `CORE_RELATION_NAMES` (2026-12-01), nên có trong prompt và được nạp Neo4j. Bệnh đích phải có trong bộ bệnh và được nhắc tên trong lô (`diseases`). `EVOLVES_TO` chỉ dùng giữa hai biểu hiện.

## Nạp lại, bản trích cũ và tham chiếu chunk (2026-12-03)

- **`rebuild` có xoá**: xoá mọi node mẫu (`PATTERN_LABELS`) và cạnh mang `doan_trich`, rồi nạp lại từ seed + `published_books()`. Node value, bệnh, cây vị trí, graph bệnh nhân giữ nguyên. Nạp qua API (publish) thì chỉ MERGE, không xoá: mẫu đã nạp vẫn còn đến lần `rebuild` sau.
- **`published_archive`**: khi trích lại vì chunks đổi, các mục đã nạp của lần trích trước được chép vào `published_archive` trong `state.json` và **được nạp lại ở mọi lần `rebuild`** cùng bản mới. Hệ quả: hai bản trích của cùng nội dung chồng nhau (mẫu trùng, bản cũ gán nhầm bệnh, chữ OCR cũ "ƣ"). Ngày 2026-12-03 đã xoá archive của sách BYT (243 mục: 161 trùng/nằm gọn trong bản mới, 82 chỉ bản cũ có, phần lớn gán sai bệnh hoặc nhiễu, khoảng 20 mục đúng bị mất); sao lưu ở `tmp/graph_backup/`. Code vẫn tự giữ archive ở lần trích lại sau.
- **Bản trích có thể trỏ chunk cũ**: `source.chunk_id`, `original_page`, `section_title` ghi theo lần cắt chunk lúc trích. Nếu chạy lại TOC/chunks sau khi đã nạp, mã chunk được dùng lại cho nội dung khác nhưng bản trích không đổi. Kiểm tra: `book.source_sha256` so với SHA của `chunks.jsonl` hiện tại. Sách BYT (2026-12-03): lệch SHA, 365/366 câu trích nằm ở chunk khác chunk ghi, 52 sai trang; bệnh vẫn đúng (mục thật của câu trích khớp mục ghi, chỉ khác lỗi OCR). Ảnh hưởng: truy câu trích → chunk và số trang hiển thị cho người dùng. Chưa sửa (chờ chọn gán lại theo câu trích hay trích lại).
- **Mẫu vụn**: khoảng 28% mẫu (145/510) chỉ có một thành phần ('ngứa', 'đau'). Mở rộng ứng viên (`expand_diseases` → `build_expand_items`) trả mọi mẫu của bệnh, không trần số lượng, nên một bệnh nhiều mẫu (viêm da cơ địa 52) chiếm phần lớn ngữ cảnh bước đánh giá.
- Candidate cùng bệnh + cùng tập thành phần (khác câu trích) gộp về một node `Presentation` vì ID mẫu băm theo thành phần: 510 mục → 369 node; không phải trùng trong graph.

## Gom mẫu theo bệnh, bỏ IS_A từ sách, xếp hạng theo độ đặc hiệu (2026-12-04)

- **IS_A không trích từ sách nữa**: phân cấp bệnh chỉ lấy từ bảng bệnh chuẩn (`load_values`, cạnh có `nguon`). LLM từng đọc "phối hợp / liên quan với" thành IS_A (viêm da cơ địa → vảy nến, mày đay → hội chứng Sweet), làm `expand_diseases` kéo theo toàn bộ mẫu của bệnh "con" sai. `LLM_RELATIONS` (prompt + kiểm) bỏ IS_A; `CORE_RELATIONS` vẫn giữ để nạp cây bệnh.
- **Câu trích chỉ là tên bệnh / tên thể** ("Vảy nến mủ", "Viêm da cơ địa | 100") bị loại cả ở bước trích lẫn khi gom (`is_name_only_quote`).
- **Lượt gom theo bệnh** (`standard_graph group` → `graph_seed/presentation-groups.json`): mỗi bệnh một lượt LLM xem mọi mục biểu hiện đã nạp (câu trích + mục lục + thành phần), loại mục sai (tả bệnh khác, mô bệnh học, điều trị, thống kê) kèm lý do và xếp mục còn lại vào nhóm *(thể, giai đoạn)*. `rebuild` đọc file này: mục bị loại không nạp; mục cùng nhóm dùng chung một `Presentation` (`IN_CONTEXT` → `Context`), mỗi cạnh thành phần vẫn mang câu trích của mục đã nêu nó. Nhóm thể/giai đoạn rỗng = "đặc điểm chung". Mục tiến triển (`stages`), phủ định, Contrast không gom.
  - Lần chạy 2026-12-04 (gemma): 46 bệnh → 117 nhóm, loại 82 mục (LLM) + 8 (code). Mẫu mỗi bệnh: trung bình 9,6 → 2,7, tối đa 51 → 10. Sao lưu graph trước đó ở `tmp/graph_backup/`.
  - LLM loại oan khi `section_title` của mục sai do tham chiếu chunk cũ (vd câu tả zona nhưng chunk ghi mục "BỆNH CHỐC"); rà mục `rejected` trong file trước khi `rebuild`.
  - Nạp qua giao diện (publish) chỉ MERGE, không áp file gom: sau khi trích sách mới phải chạy lại `group` rồi `rebuild`.
- **So khớp theo cả mẫu**: thành phần từ nhiều câu trích của **cùng** mẫu (cùng thể/giai đoạn) được ghép; khác mẫu thì không. Câu trích hiển thị là câu phủ nhiều thành phần khớp nhất. `contextual` không còn làm coverage thành partial (hầu hết mẫu đã có Context).
- **Xếp hạng theo độ đặc hiệu**: `rank_candidate` cộng trọng số IDF của dữ kiện khớp (`log((N+1)/(df+1)) + 1`, `df` = số bệnh có giá trị đó), bằng nhau thì mẫu thiếu ít thành phần hơn đứng trước. Thiếu bước này, nhóm "đặc điểm chung" (nhiều thành phần) của bệnh nào cũng khớp "đỏ + ngứa" như nhau.
