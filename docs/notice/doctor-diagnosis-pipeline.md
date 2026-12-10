# Pipeline gợi ý bệnh của bác sĩ

Màn `/doctor/diagnosis` gửi nguyên `DiagnosisInput` tới `POST /api/v1/doctor/diagnosis/predict` qua gateway → ai_service; bác sĩ chọn một bệnh rồi gọi `POST .../report` để sinh bệnh án (mục 3.6–3.10). Đã bỏ `/suggest` (gộp dự đoán + bệnh án bệnh đứng đầu): bệnh án chỉ sinh cho bệnh bác sĩ chọn. Ca lưu tạm trong trình duyệt chỉ giữ kết quả dự đoán, không giữ bệnh án đã tạo. API tự verify JWT và giới hạn doctor/admin. Đây là công cụ tra cứu theo lần nhập, chưa lưu phiên hoặc gắn encounter.

Pipeline nằm tại `ai_service/app/flows/prediction.py`: intake → graph_match → gather → label → reflect → answer. Khôi phục các bước chính của luồng lập luận cũ dưới dạng pipeline một lần chạy; không khôi phục agent chat v3, checkpoint hoặc vòng hỏi đáp. Chat bệnh nhân vẫn chỉ hỏi đáp.

- ID Controlled Vocabulary được chuyển trực tiếp thành dữ kiện. Từng tổn thương giữ nhóm riêng; triệu chứng, tiền sử, thuốc là dữ kiện chung. `no` là âm tính; `unknown` bỏ qua.
- Các trường bổ sung (người bệnh, kích thước, khám thần kinh, xét nghiệm…) được LLM chuẩn hoá và knowledge resolve lại từ vựng. Chỉ dữ kiện resolve được mới tham gia so khớp. Chuẩn hoá vẫn có thể sai về ngữ nghĩa; cần bác sĩ kiểm tra. Không diễn giải ô trống thành âm tính. Chuẩn hoá lỗi thì trả cảnh báo và dùng dữ kiện ID đã chọn.
- Ứng viên chính do graph tạo (qua cổng IDF); CNN ngang vai: chiếm nửa điểm tổng và đề xuất thêm bệnh (top 3 nhãn mà graph chưa có bệnh thuộc họ nhãn đó, không có mẫu khớp và không có câu trích). Rồi mới cắt top 3, công thức ở mục "Công thức điểm". Điểm không phải xác suất mắc bệnh. LLM không thay đổi danh sách hoặc điểm. Không có ứng viên thì không tự đoán thêm bệnh.
- Gather mở rộng hồ sơ ứng viên trong graph và tra semantic tài liệu. Reflect giải thích, chỉ ra dữ kiện cần bổ sung. Bản đầu dùng một vòng đối chiếu, chưa khôi phục vòng gọi thêm tool của v3. Lỗi reflect thì còn kết quả graph và cảnh báo. Nội dung giải thích do LLM sinh; tên bệnh trong văn bản tự do chưa được kiểm bằng code.
- Nhận định ban đầu của bác sĩ chỉ đưa cho bước đối chiếu, không làm dữ kiện tạo ứng viên. Trích dẫn hiển thị trên thẻ lấy trực tiếp từ kết quả graph.
- Mọi kết quả là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Chất lượng phụ thuộc độ phủ graph; trường chưa ánh xạ được không được tính điểm.

## Ảnh tổn thương: CNN

Màn bác sĩ có Chụp ảnh bằng camera trình duyệt và Chọn ảnh có sẵn, xem trước và xoá (tối đa 3 ảnh JPEG/PNG/WebP, mỗi ảnh 10 MB). Camera cần HTTPS hoặc localhost; đóng camera hoặc rời trang sẽ dừng stream. Ảnh chỉ gửi khi bấm Gợi ý, endpoint `POST /api/v1/doctor/diagnosis/classify-images` kiểm JWT doctor/admin và kiểm dữ liệu ảnh thực tế trước inference.

Theo yêu cầu người dùng, ảnh chỉ đi qua CNN: top 5 nhãn và softmax score của model mặc định. Không gọi model đọc ảnh/LLM, không trích hình thái hoặc dùng nhãn CNN làm dữ kiện graph. Chỉ có ảnh thì không gọi pipeline graph. Có dữ kiện nhập tay thì FE gọi CNN **trước**, gửi softmax mọi lớp (`cnn_scores`, max qua các ảnh) kèm form sang `/predict`; CNN lỗi thì vẫn dự đoán bằng graph với `cnn_scores` rỗng. Vì chạy nối tiếp nên tổng thời gian = CNN + pipeline graph. Ảnh không được lưu vào DB/MinIO trong công cụ này. Điểm CNN không phải xác suất mắc bệnh; mọi kết quả là gợi ý, không phải chẩn đoán y khoa.

## Công thức điểm (2026-12-09)

`S(d) = 0.5·max(S_graph(d), 0)/max S_graph + 0.5·p(d)` (không có ảnh: chỉ phần graph chuẩn hoá, không nhân 0.5)

- `S_graph = Σ IDF node khớp − Σ IDF node trái tài liệu + Σ ±IDF xét nghiệm`, `IDF = ln((D+1)/(df+1))` (đã bỏ `+1` cũ: node có ở mọi bệnh thì 0). Giải thích: với prior đều, IDF ≈ `ln(P(d|v)/P(d))`, tổng là log-odds kiểu naive Bayes (giả định độc lập). Node trái tài liệu = người bệnh có mà sách ghi không có, hoặc người bệnh phủ nhận mà mẫu của bệnh có; tính một lần, bỏ nếu node đó cũng đã khớp. Cổng vào `MIN_SPECIFICITY = 2.0`, tương đương ngưỡng 3.0 cũ.
- Phần ảnh: p là softmax cao nhất của nhãn CNN có họ concept chứa mã bệnh hoặc bệnh cha; K = số lớp (độ dài `cnn_scores`, nên FE phải gửi đủ mọi lớp, không chỉ top 5). CNN không có lớp cho bệnh thì p = 1/K (đoán ngẫu nhiên). Bệnh chỉ do CNN đề xuất có phần graph bằng 0 và `evidence` null; điểm thang 0–1, không phải xác suất mắc bệnh. Hệ số 0.5/0.5 là lựa chọn thiết kế, chưa đánh giá.
- Knowledge trả tối đa `TOP_K = 10` bệnh đã qua cổng; AI gộp điểm graph chuẩn hoá với p CNN (`GRAPH_SHARE = 0.5`, chưa hiệu chỉnh trên bộ ca có đáp án), sắp xếp ổn định (bằng điểm giữ thứ tự phân xử của knowledge), rồi cắt top 3. `graph_ranking` vẫn là thứ hạng chỉ theo `S_graph`.
- Response: `score` = tổng, `graph_score` = S_graph, `graph_weight` = phần graph trong `score`, `cnn = {label, confidence, weight = 0.5·p}`; `score_parts` có phần âm "(trái tài liệu)", cộng lại bằng `graph_score`. Công thức ở hai nơi phải khớp: `build_candidate` (knowledge) và `run_diagnosis` (AI).

**Hiển thị điểm từng ứng viên:** thẻ ứng viên hiện Điểm tổng, Điểm tri thức và Điểm ảnh.
- Graph: `score_parts` liệt kê từng node giá trị khớp kèm trọng số IDF, mỗi node tính một lần. Tổng các phần bằng `score` (cùng công thức `build_candidate` của knowledge).
- CNN: `/classify-images` trả `top` (5 nhãn để hiển thị) và `scores` (mọi lớp), mỗi nhãn kèm `disease_ids` (họ concept trong `disease_concepts.json`: nhóm, bệnh cha, bệnh con). AI ghép với `graph_ids` của ứng viên (mã bệnh + bệnh cha theo IS_A, đã quy về concept). Nhãn là nhóm nên một nhãn có thể khớp nhiều ứng viên và cùng cộng một lượng; `Unknown_Normal` không ghép với bệnh nào. Không khớp thì ghi "CNN không có lớp này".
- Tiêu đề hiển thị: "Điểm tri thức" (graph) và "Điểm ảnh" (CNN). Bảng "Xếp hạng theo từng cách tính" có hai danh sách riêng: `graph_ranking` (tối đa 10 bệnh theo điểm tri thức, rộng hơn top 3 của danh sách cuối) và nhãn CNN gộp qua các ảnh (lấy softmax cao nhất). Danh sách cuối "Bệnh phù hợp" xếp theo điểm tổng.
- Bác sĩ chọn mô hình CNN ngay trên trang (danh sách `IMAGE_MODEL_OPTIONS` dùng chung với chat); `/classify-images` nhận field form `model`, sai id trả 422. Đổi mô hình thì kết quả cũ bị xoá. Trang chẩn đoán và trang chi tiết lịch khám (`AppointmentDetailPage`) dùng chung ô chọn, ô điểm và bảng xếp hạng (`ScoreViews.tsx`).

## Mô tả tổn thương theo ILDS

Form giữ loại tổn thương, màu, bề mặt, vảy, hình dạng, bờ, phân bố và vị trí. Đã bỏ lông, mồ hôi và bên khỏi nhóm tổn thương và hợp đồng JSON tương ứng; bên của khám thần kinh vẫn giữ vì thuộc nghiệp vụ khác. Các ô mô tả `Lesion`/`Descriptor` chỉ nhận bộ ILDS; vị trí `BodySite` vẫn dùng nguồn giải phẫu riêng. Value cũ ngoài ILDS không bị xoá hoặc tự ánh xạ lại.

## Chọn thuật ngữ và mô tả tự do

Các ô danh mục dài dùng tìm kiếm theo tên Việt/Anh/đồng nghĩa, có hỗ trợ gõ không dấu. Chỉ chọn một kết quả mới ghi ID; gõ rồi rời ô không tự tạo dữ kiện hoặc value mới. Triệu chứng cơ năng chỉ hiện các mục bác sĩ đã thêm; mục mới mặc định Chưa rõ, Có mới mở mức độ, Không/Chưa rõ xoá mức độ. Bỏ một mục xoá luôn trạng thái và mức độ của mục đó. Toàn thân, vị trí và các danh mục chọn nhiều giữ dạng chip đã chọn.

Hình thái cơ bản hiển thị 13 mục ILDS; phần Lesion bổ sung chọn bằng tìm kiếm. `lesions[].other` giữ mô tả tự do riêng với `impression` (giả thuyết bệnh); mô tả được đưa vào bước chuẩn hoá dữ kiện, không tự bổ sung Controlled Vocabulary. Backend chấp nhận không gửi `other` để tương thích input cũ.

### Tìm rồi chọn theo từng trường

- Các trường thuật ngữ dùng ô tìm kiếm rồi chọn. Tổn thương tra bộ ILDS đang active theo từng nhóm, gồm cả loại cơ bản và bổ sung.
- Gõ tìm chưa tạo dữ kiện; chỉ chọn kết quả mới lưu ID. Có thể chọn nhiều và bỏ từng chip. Trạng thái Có/Không/Chưa rõ và mức độ vẫn chọn trực tiếp.
- Mô tả khác không tự tạo thuật ngữ active; pipeline chuẩn hoá phần bổ sung hiện có vẫn có thể xử lý ghi chú khi chạy gợi ý.

### Triệu chứng cơ năng chỉ chọn

Phần cơ năng dùng tìm rồi chọn nhiều triệu chứng, không hỏi mức độ hoặc Có/Không/Chưa rõ. Mỗi triệu chứng được chọn gửi `state=yes`, `severity=""`; bỏ chọn là chưa ghi nhận, không phải phủ định. Schema vẫn giữ trạng thái để tương thích các đầu vào cũ.

Ô thời gian bệnh đã bỏ khỏi form và tóm tắt. Các trường `symptoms.duration`/`durationUnit` còn trong hợp đồng API để tương thích; form mới luôn để duration rỗng.

Ô diễn tiến cũng đã bỏ khỏi form và tóm tắt; `symptoms.course` giữ trong API để tương thích và form mới để rỗng.

## Bố cục hỏi bệnh và thăm khám

Form có 6 bước: Người bệnh → Hỏi bệnh → Tổn thương → Thăm khám → Cận lâm sàng → Nhận định. Cơ năng là người bệnh cảm nhận/kể lại; dấu hiệu khám là bác sĩ ghi nhận và có kết quả. Bỏ nhóm thần kinh ngoại biên/vận động-cảm giác riêng; API vẫn nhận trường cũ để tương thích nhưng form mới không nhập chúng. Không thêm lại ô thời gian/diễn tiến riêng; quá trình bệnh là lời kể tự do.

Số lượng và số đo đặt theo từng nhóm tổn thương, gồm lesions[].count, length/width/diameter (cm), palpation (ID Descriptor), depth (text). Các trường mới mặc định rỗng khi nhận input cũ. Palpation vào graph dưới vai trò FEATURE; số lượng/độ sâu cùng các trường hỏi bệnh mới đi qua chuẩn hoá phần bổ sung hiện có, chưa bảo đảm đều ánh xạ được vào graph. Ảnh chỉ nằm tại bước Tổn thương và tiếp tục dùng CNN; rời bước dừng camera. Nhận định là giả thuyết, không thành bằng chứng.

## Trích nguồn trong giải thích và bệnh án

Chunk tra được đánh số `E1…En` (gộp trùng theo `chunk_id`). LLM chỉ được ghi `[E…]` có trong danh sách; code bỏ id không tồn tại khỏi `explanation` và mọi trường `record`, response chỉ trả `sources` thực sự được trích. FE biến `[E1]` thành nút mở PDF đúng trang (`CitationButton`). Code chỉ kiểm id có tồn tại, **không** kiểm câu văn có đúng nội dung chunk.

## Nhớ tạm ca gần nhất

FE lưu dữ kiện, bước đang ở và kết quả gợi ý vào `localStorage` (`derma-diagnosis-last-case`) để tải lại trang không mất. Ảnh không lưu (File không serialize được); kết quả CNN cũ vẫn hiện. Chỉ một ca, ghi đè liên tục; sửa dữ kiện thì kết quả cũ bị xoá. Dữ liệu người bệnh nằm trên máy bác sĩ: bị xoá khi bấm "Nhập lại" hoặc đăng xuất, nhưng đóng trình duyệt thì vẫn còn.

## Tích hợp vào buổi khám (2026-12-07)

Tab Thăm khám tại `/doctor/cases/{appointmentId}` dùng lại form của màn dự đoán. Chỉ ca `in_progress` có `encounter_id` mới mở form; tuổi, giới và lý do đến khám được điền từ hồ sơ/lịch hẹn. Các giá trị còn lại do bác sĩ nhập.

Luồng: nhập thông số → Dự đoán (`POST /doctor/diagnosis/predict`, không sinh record) → chọn một bệnh trong kết quả graph → Tạo báo cáo (`POST /doctor/diagnosis/report`, gửi form và `disease_id`) → bác sĩ sửa phiếu kết luận → Hoàn thành buổi khám. API sinh báo cáo lấy lại tên bệnh từ graph, không tự đổi sang bệnh đứng đầu. Chưa chọn bệnh thì không sinh báo cáo. Sửa thông số, ảnh hoặc chọn bệnh khác làm bản nháp cũ hết hiệu lực, phải tạo lại trước khi chốt.

Bản nháp có đủ 10 phần của mẫu bệnh án và nguồn tham khảo, được lưu bằng các field hiện có: nhận định, biện luận, mô tả, hướng dẫn và `notes` chứa toàn bộ báo cáo. Không thêm bảng hay tự chốt kết luận. Mô tả dùng trích fact chỉ chứa dữ kiện đã nhập, không chép xét nghiệm đề nghị/hướng điều trị vào phần dữ kiện đã có. Mã chẩn đoán khớp đúng tên trong danh mục thì điền mã đó; không khớp dùng `OTHER`, bác sĩ vẫn sửa được.

Form tích hợp giữ tạm trong bộ nhớ theo ca đang mở, không đọc/ghi ca độc lập `derma-diagnosis-last-case`. Chuyển tab giữ dữ kiện; tải lại hoặc rời ca sẽ mất phần chưa bấm "Lưu nháp" (nháp lưu ở `final_reports`, xem `final-report.md`). Ảnh tiếp tục chỉ phục vụ CNN, không được đưa vào graph hoặc tự lưu vào báo cáo. Nút Tạo báo cáo ghi đè phần văn bản bản nháp trước đó; giữ dữ kiện nguồn và ảnh đã chọn trong phiếu. Kết quả AI luôn là gợi ý hỗ trợ, không phải chẩn đoán y khoa.

### Gợi ý kết luận xét nghiệm

- `GET /vocabulary/test-results?test_id=...` đọc `TestInterpretation.result` và `when` theo cạnh `OF_TEST` của đúng xét nghiệm trong Neo4j; yêu cầu quyền doctor/admin.
- Hai màn khám bệnh và chẩn đoán giữ thông số, đơn vị, bệnh phẩm; kết luận chọn từ gợi ý hoặc nhập kết quả khác. Ghi chú lưu ở `description`, kết luận lưu ở `result`, đi cùng xét nghiệm vào dự đoán và báo cáo. Đổi xét nghiệm xóa kết luận và findings cũ.
- `when` hiển thị để đối chiếu, chưa được máy xác minh. Gợi ý là chữ trích xuất, chưa phải danh mục kết quả đã chuẩn hóa; lựa chọn chỉ cộng/trừ điểm khi thỏa quy tắc ở mục tính điểm bên dưới. Không còn chọn TestFinding không gắn với xét nghiệm trong hai form này.

### Tính điểm cận lâm sàng

- AI gửi riêng từng `test_id`, `result`, `source_ref` sang knowledge; không đưa phần xét nghiệm qua LLM chuẩn hóa thành dữ kiện chung để tính điểm hai lần. Thông số và ghi chú vẫn giữ trong form để đối chiếu và tạo báo cáo.
- Knowledge khớp chính xác kết quả (chuẩn hóa hoa/thường và khoảng trắng) theo `TestInterpretation -OF_TEST-> Test`, rồi đọc `INDICATES` tới bệnh. Chỉ xếp hạng lại các bệnh đã qua cổng dữ kiện lâm sàng, trước khi cắt top 3; chưa tìm bệnh chỉ từ xét nghiệm.
- `supports` cộng IDF, `rules_out` trừ IDF. IDF theo cặp xét nghiệm/kết quả: `ln((D+1)/(df+1))` (cặp gắn với mọi bệnh có diễn giải thì 0), D là số bệnh có đường diễn giải xét nghiệm trong graph, df là số bệnh gắn cặp đó. Mỗi xét nghiệm/bệnh chỉ tính một lần dù nhiều mẫu giống nhau hay nhiều câu trích. Điểm có thể âm; đây không phải xác suất mắc bệnh.
- Không suy ngược từ âm tính thành loại trừ. Có điều kiện `when` chưa được xác minh, kết quả chứa `%`, thiếu trích dẫn, polarity mâu thuẫn hoặc các mẫu xét nghiệm cho kết quả khác nhau thì không tính điểm; trả cảnh báo. Giá trị số chưa được so ngưỡng tự động. `WORKUP` không cộng điểm.
- Giao diện hiển thị đóng góp có dấu cộng/trừ và câu trích/trang sách cho từng xét nghiệm. Gợi ý chưa được chuẩn hóa hoàn toàn nên bác sĩ vẫn phải kiểm tra; kết quả AI không phải chẩn đoán y khoa.
