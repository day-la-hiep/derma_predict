# [Lưu ý] Controlled Vocabulary (bộ value chuẩn dùng chung)

## Quy tắc hiện hành (08/12/2026): mở cho tạo mới mọi loại, LLM tự chọn

- **Bỏ khoá bộ nền.** Lesion/Descriptor không còn giới hạn trong ILDS, BodySite không còn giới hạn trong danh mục vùng, Symptom/SystemicFinding không còn lọc theo phạm vi Huế. Bộ lưu trữ và bộ dùng (trích, đề xuất, API `/vocabulary/terms`, form chẩn đoán) là một. Các value trước đây bị ẩn (khoảng 500, gồm cả value bị xếp nhầm loại như "Viêm da" là Descriptor) hiện lại; chưa dọn.
- **LLM tự chọn thuật ngữ, một chính sách cho cả CLI và worker** (`document_graph_service.run_suggest`, 2 vòng): tự áp dụng mọi đề xuất hợp lệ synonym / new / specialize / compose / reject, giữ mã chuẩn LLM chọn trong danh sách tra từ Reference (mã không còn trong Reference thì tạo value không mã). `insufficient` và đề xuất lỗi để chờ; câu còn thuật ngữ chưa map không được nạp. Màn duyệt chỉ để xem/sửa lại.
- **ILDS vẫn là điểm khởi đầu và ưu tiên khi tra**: bộ khởi tạo có 142 mục ILDS; `search_reference` xếp ILDS trước khi cùng mức khớp. Value mới đi theo chữ sách nên sách chạy trước quyết định tên và độ mịn: trích lại theo thứ tự cố định để dữ liệu nhất quán.
- **Hạn chế:** value LLM tạo chưa qua bác sĩ duyệt; value mịn hơn (specialize, `parent`) được nạp thành `PART_OF` và so khớp không đi lên value cha.
- Đã bỏ nạp một phần (partial projection) và node `TextAssertion`; `rebuild` xoá các node `TextAssertion` cũ.

- **Một bộ, một ID cho mọi nơi.** `graph/controlled-vocabulary.json` (MinIO) là nguồn duy nhất cho value của graph, ô thuật ngữ màn chẩn đoán (`/doctor/diagnosis`) và bộ test. Reference Vocabulary (`graph_seed/reference/`) chỉ để tra cứu, không phải bộ này.
- **Chốt nguồn nền ngày 2026-12-06:** dùng bảng thuật ngữ ILDS 2016 làm bộ từ vựng nền; tệp khởi tạo `knowledge_service/graph_seed/ilds-baseline.json` gồm 142 mục. Chưa mapping ILDS sang SNOMED/HPO. ILDS ưu tiên cho hình thái và Descriptor khi cùng mức khớp; những loại không thuộc ILDS tiếp tục dùng nguồn khác. ID `<kind>:<slug>` là ID nội bộ, không phải mã do ILDS ban hành. Tên Anh lấy từ ILDS; tạm hiển thị tiếng Anh ở cả `name_vi` khi chưa có bản dịch được duyệt, không coi đó là tên Việt chính thức. Tệp seed chưa đồng nghĩa đã nạp vào bộ đang hoạt động.
- **Khởi tạo mặc định:** khi chưa có bộ đang hoạt động, lấy 142 mục ILDS từ `graph_seed/ilds-baseline.json` và danh sách bệnh từ `graph_seed/graph-values.json`. Bộ đã lưu vẫn được đọc nguyên trạng; cập nhật bằng `init-values` để không đổi ngầm dữ liệu. Bộ cũ `graph/vocabulary-v2.json` vẫn nằm trên MinIO nhưng không đọc nữa. Muốn có value phải chạy lại trích graph → Đề xuất → duyệt ở `/admin/documents`. Node value cũ trong Neo4j vẫn còn cho tới khi rebuild/dọn graph.
- **Evidence ghi theo từng trường** (`label_vi`, `label_en`, `alignment`, `definition_en`): gắn mã Reference thì trường khớp nguồn ghi nguồn đó (SNOMED_VN, HPO, ILDS…); tên Việt không trùng tên nguồn, hoặc không gắn mã, thì ghi `expert_review`. ILDS chỉ ghi locator (bảng, trang), không chép định nghĩa. `expert_review` chưa ghi ai duyệt.
- **Màn chẩn đoán lưu ID, không cho gõ tự do** ở ô thuật ngữ (loại tổn thương, màu, bề mặt, hình dạng, bờ, phân bố, vị trí, triệu chứng, toàn thân, dấu hiệu, dây thần kinh, bệnh đã mắc, dị ứng, thuốc, tiếp xúc, xét nghiệm). Bộ chưa có value thì ô hiện "Chưa có value đã duyệt". Các ô còn lại (giới, đơn vị, kết quả, mức độ, bên, diễn tiến, trạng thái sinh lý, bệnh phẩm) là lựa chọn giao diện cố định.
- **Ô màn chẩn đoán đổi so với bản đầu:** ba ô bờ gộp thành một (Descriptor `bờ`), "Sắp xếp" gộp vào "Phân bố" (schema chỉ có aspect `phân bố`), bỏ loại vảy; dây thần kinh và vị trí vận động lấy từ BodySite.
- **Bộ test** kiểm bằng `uv run python -m app.scripts.standard_graph check-ids --file <tệp.json|jsonl>`: mọi chuỗi dạng `<Loại>:…` / `disease:…` phải có trong bộ.
- API: `GET /api/v1/vocabulary/terms?kind=&aspect=` (bác sĩ, admin); `kind=Disease` trả danh sách bệnh.

Phân nguồn theo phạm vi: ILDS cho thuật ngữ mô tả tổn thương; HPO cho triệu chứng/dấu hiệu/toàn thân; UBERON hoặc SNOMED_VN cho vị trí giải phẫu; bảng disease concept + MONDO/ICD cho bệnh; DrugBank cho thuốc; NCBI Taxonomy cho tác nhân. Xét nghiệm và thuật ngữ còn thiếu tiếp tục dùng value nội bộ được duyệt khi chưa có nguồn phù hợp. Ưu tiên nguồn không thay cho kiểm tra nghĩa; kết quả khớp đúng của nguồn khác vẫn đứng trước ILDS gần đúng.

## Định nghĩa value từ giáo trình

`Term.definitions[]` lưu nhiều định nghĩa nguyên văn theo nguồn: text, language (vi/en), document_id, chunk_id, page (trang PDF), quote. `definition_vi/en` hiện có giữ nguyên; sách mới không ghi đè chúng. Định nghĩa là nghĩa của khái niệm, không phải mô tả riêng của bệnh. Khi các sách khác nhau về ngưỡng/kích thước, giữ nguồn riêng để duyệt, không gộp thành một định nghĩa chuẩn.

Đường ghi riêng `POST /api/v1/vocabulary/terms/{term_id}/definitions` và `add_value_definition` đã bỏ ngày 08/12/2026 vì không có consumer. Các định nghĩa đã lưu, schema `ValueDefinition`, prompt đọc định nghĩa và cơ chế giữ định nghĩa khi import vẫn giữ nguyên; không xoá dữ liệu đã bổ sung.

Định nghĩa được trả trong vocabulary API và đưa vào prompt trích graph để đối chiếu nghĩa; không tạo quan hệ bệnh hoặc tăng điểm dự đoán chỉ vì có trong định nghĩa. Chưa có nút biên tập trên giao diện, chưa tự trích định nghĩa từ sách và chưa tự phát hiện xung đột giữa các nguồn.

## Bổ sung từ chương tổn thương cơ bản — Huế 2024

Bộ nền mô tả hiện là ILDS cộng các mục bổ sung đã duyệt trong graph_seed/textbook-baseline.json. Đã đối chiếu 19 mục định nghĩa ở trang PDF 19–23: thêm Đám (Lesion:patch), cho phép Sẹo (Lesion:scar) và Nang (Lesion:cyst) hiện hữu đi qua bộ lọc. Giữ mã/nguồn cũ của Sẹo/Nang, bổ sung definition_vi và definitions theo nguồn sách, không gán chúng thành thuật ngữ ILDS. Ba mục này được phép dùng cho form và reconciliation như các value nền khác. Các mục ngoài hai seed vẫn bị lọc để tránh mở toàn bộ dữ liệu cũ chưa kiểm tra. Teo da giữ loại Descriptor theo nền ILDS, không tạo Lesion trùng.

## Phạm vi cơ năng/toàn thân: chỉ giáo trình Huế (đã bỏ 08/12/2026, giữ để tra lịch sử; file scope/excluded chuyển sang backup/removed-code-20261208)

Bộ dùng cho form và pipeline lọc Symptom/SystemicFinding theo graph_seed/hue-findings-scope.json: 7 cơ năng, 30 toàn thân có mentions đã map trong candidate hợp lệ, không bị loại, của sách 9d4b27ee-0830-4760-a635-316bc21d8016. Manifest giữ câu trích/trang/chunk/candidate cho từng ID. Cơ năng loại thêm 7 khái niệm bị gán sai hoặc cần phân loại lại (hồng cầu giảm, thiếu máu huyết tán, các viêm/tràn dịch màng và co giật), lưu riêng needs_classification_review. Đây là lọc phần đã map, không tự bổ sung thuật ngữ còn unresolved trong sách.

Nguồn mã HPO/SNOMED của value giữ nguyên: phạm vi sử dụng theo sách không có nghĩa thay nguồn mã thành sách. Không xoá vocabulary cũ và không đổi graph đã nạp; chỉ 2 nhóm này được lọc trong view dùng cho chọn/đối chiếu. Các nhóm còn lại giữ nguyên. Rà soát phân loại này chưa thay thế duyệt y khoa.
