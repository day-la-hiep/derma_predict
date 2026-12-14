# [Pending] Bộ thuật ngữ: 19 tổn thương (sách Huế) và 40 vùng cơ thể (ICD-11), mở dần qua duyệt

Kế hoạch chốt 12/12/2026, sửa lần 5 cùng ngày. Chưa làm xong. Quy ước: LLM chỉ **đề xuất**; code **kiểm chứng**; không qua kiểm thì vào **file chờ người duyệt**; chỉ sau khi người duyệt mới ghi bộ thuật ngữ và nạp Neo4j. Chạy **offline từ notebook**: người chỉ sửa file, các bước sau đọc file, áp dụng quyết định và nạp Neo4j từng sách.

**Thay đổi so với bản trước:** bộ ban đầu không còn là 1011 thuật ngữ cần rà hết, mà là **59 thuật ngữ**: 19 tổn thương cơ bản (chương "Tổn thương da cơ bản" của giáo trình Huế) và 40 vùng cơ thể (loại BodySite) theo cây giải phẫu bề mặt ICD-11 kèm bốn vị trí ISIC. Cấu trúc da và nghiệm pháp khám của sách Huế **không đưa vào bộ ban đầu**; mọi loại khác vào qua duyệt. Bộ không còn "đóng" (quy tắc 09/12): nó **mở dần**, mỗi thuật ngữ mới phải qua kiểm của code và quyết định của nhóm.

## 1. Bộ ban đầu (59 thuật ngữ) và bộ tham khảo

**Tổn thương (19):** khảo sát giáo trình ĐH Y Dược Huế 2024 (12/12/2026). Các dòng cấu trúc da và nghiệm pháp ghi để biết sách còn có gì, **không** vào bộ ban đầu:

| Loại | Số | Nguồn trong sách | Có tên Anh, định nghĩa |
|---|---|---|---|
| **Lesion (bộ ban đầu)** | **19** | Chương "Tổn thương da cơ bản", tr. 19-23: nguyên phát 9 (dát, đám, sần, mảng, cục, mụn nước, bọng nước, mụn mủ, sần phù), thứ phát 10 (vảy da, vảy tiết, vết trợt, vết xước, vết nứt, loét, sẹo, lichen hóa, teo da, nang) | Có |
| BodySite (cấu trúc da), không vào bộ ban đầu | 13 | Chương "Cấu trúc và sinh lý da", tr. 7-17: 3 lớp da, 5 lớp thượng bì, 2 lớp trung bì, 4 phần phụ (tuyến mồ hôi, tuyến bã, nang lông, móng) | Có tên Anh |
| ClinicalSign (nghiệm pháp), không đưa vào bộ ban đầu | 5 | Mục "Các nghiệm pháp", tr. 27: dấu má lúm đồng tiền, Nikolsky, da vẽ nổi, Auspitz, ấn kính | Một phần |
| Descriptor, SystemicFinding, Symptom, vùng cơ thể | 0 | Chỉ có danh sách trục cần hỏi khi khám (màu sắc, ranh giới, hình dạng bờ, số lượng, cách sắp xếp) hoặc nằm rải trong chương bệnh; **không có mục thuật ngữ nền** | Không |

**Vùng cơ thể (40), nguồn đã có sẵn trong repo:** `knowledge_service/graph_seed/body-site-baseline.json` (chốt 07/12, mô tả ở `docs/pending/body-site-catalog.md`):
- Cây giải phẫu bề mặt ICD-11 (chương X, Surface topography; gốc là bộ thuật ngữ Kenneweg và cs., JAAD 2019) cắt ở cấp 3: 35 vùng, có mã `ICD11:XA…` và quan hệ cha–con (`PART_OF`).
- Bốn vị trí bổ sung theo ISIC `anatom_site_special`: niêm mạc miệng, niêm mạc sinh dục, móng tay, móng chân. "Sinh dục ngoài" dùng ID nội bộ vì bộ con ICD-11 không có mã.
- Tên Việt đã được đối chiếu với ba giáo trình (khảo sát 12/12): 37/40 tên xuất hiện trong sách (ví dụ "Mặt" 239/109/164 lần, "Bàn tay" 100/44/31 lần theo thứ tự BYT/Huế/HCM). Ba vùng gần như không xuất hiện: "Thân dưới" (0 lần), "Vùng hậu môn – sinh dục" (0), "Trước cổ" (1-2); đây là nút cấu trúc của cây, giữ để có cây đầy đủ.
- 38/40 vùng đã có trong bộ 1011 với đúng ID này; 2 vùng chưa có (`front_of_neck`, `lower_trunk`) được notebook 00 tạo từ file seed.
- **Giới hạn nguồn:** ICD-11 chỉ có tên Anh; tên Việt do nhóm đặt và đối chiếu với sách, **không** lấy từ SNOMED VN (không khớp tên nào trong 40 vùng). Cấp của cây suy ra từ bộ con 71 mã trong FHIR của Đan Mạch, chưa đối chiếu ICD-11 Browser (xem `body-site-catalog.md`, mục Còn phải làm). Phân bố như kẽ ngón, nếp gấp, lòng bàn tay – bàn chân là `Descriptor`, không phải vùng.
- **Hệ quả:** vị trí chi tiết hơn vùng (kẽ ngón, mu bàn tay, vùng tỳ đè...) vẫn thành `unresolved` hoặc ghi vào chi tiết trên cạnh; vào bộ qua duyệt khi cần.
- **Hệ quả:** mọi loại ngoài Lesion và 40 vùng (đặc điểm mô tả, dấu hiệu toàn thân, dấu hiệu khám, triệu chứng, vị trí chi tiết) vào bộ qua duyệt từ các chương bệnh, chưa có định nghĩa chuẩn từ mục nền. Cấu trúc da và nghiệm pháp của sách Huế dùng làm tham chiếu khi nhóm duyệt cụm tương ứng.
- **Trạng thái 1011 thuật ngữ hiện có:** giữ làm nguồn tham khảo/đối chiếu, **không** là bộ khởi tạo. 19 tổn thương và 38/40 vùng đã có trong 1011; riêng "teo da" là `Lesion:dermal_atrophy` chưa có định nghĩa, notebook 00 chép định nghĩa tr.23 từ `Descriptor:atrophy`.
- **Bộ tham khảo (chỉ để ghi mã, không sinh thuật ngữ):** SNOMED CT VN (có tên Việt, 77.393 mã), ILDS 2016 (142 mục, chỉ tên Anh), HPO, UBERON (chỉ tên Anh). Mã ghi vào trường `standard_ids` khi nhóm đọc định nghĩa Anh và định nghĩa Việt thấy khớp; tên Anh sách tự ghi trong ngoặc ("Dát (Macule)") là bằng chứng thêm. Là nhóm tự kiểm, **chưa có chuyên gia xác nhận**, không dùng để chấm điểm. Không làm crosswalk tự động (đã chốt 06/12). Gợi ý mã hiện chỉ theo tên Việt nguyên dấu nên chủ yếu ra từ SNOMED VN; HPO, UBERON phải tra tay hoặc theo tên Anh trong ngoặc.
- **Số thuật ngữ chấm điểm** (đo trên Neo4j 12/12, bộ cũ 1011): 451 thuật ngữ gần 8 bệnh (SystemicFinding 172, BodySite 126, Descriptor 76, Lesion 56, ClinicalSign 12, Pathogen 5, Symptom 4); Drug 138, Test 68 không vào điểm. Đây là mốc để biết phạm vi cần duyệt khi bộ mở dần.
- **Phạm vi duyệt cụm ở bước 3:** nhóm duyệt **tất cả** cụm của ba sách, không giới hạn 8 bệnh; ưu tiên xem trước cụm thuộc loại chấm điểm.

## 2. Chỗ code hiện tại lệch với quy ước

| # | Hiện tại | Vị trí | Cần đổi | Trạng thái |
|---|---|---|---|---|
| 1 | Trích: LLM đề xuất, `TermIndex.lookup` kiểm khớp nguyên dấu, một khớp duy nhất, thuật ngữ nằm trong câu trích; không khớp thành `unresolved` | `extract.py` | Giữ nguyên | Không đổi |
| 2 | Gợi ý: LLM dịch cụm sang Anh, tra chữ bỏ dấu + embedding, trộn RRF | `book_graph_reconciliation.suggest_terms`, `reconcile.rank_lexical` | Bỏ lượt dịch; tra chữ có dấu kèm độ giống; embedding cụm Việt kèm điểm; hai danh sách riêng ≤3 mục | **Mới có trong notebook 03** (3.10), chưa vào service |
| 3-5 | Tự áp dụng mọi đề xuất hợp lệ; `reject` tự áp dụng; hai vòng gợi ý | `document_graph_service.py` | Đề xuất chỉ ghi ra; áp dụng khi người quyết; một vòng | **Xong** (service) |
| 6 | `check_suggestion` chỉ kiểm đích | `reconcile.py` | Thêm: cụm gốc nằm trong câu trích; đích nằm trong ứng viên | **Xong** |
| 7 | Câu tự duyệt kể cả thuật ngữ LLM vừa thêm | `recheck_unresolved`, `publish_approved` | Chỉ nạp mục đủ thuật ngữ khớp theo bộ đã duyệt | Xong gián tiếp (LLM không còn tự thêm) |
| 8 | Ghi bộ không nhật ký | `apply_choices` | Nhật ký thay đổi, giữ bản trước | **Xong** |
| 9 | Dự đoán tra nguyên dấu rồi thử bỏ dấu | `core_prediction_service.find_node` | Bỏ tra bỏ dấu; đo lại 75 ca | **Chưa làm** |
| 10 | Quyết định "nhận" cụm thành thuật ngữ mới: **chưa có** (chỉ đồng nghĩa, ghép, loại, map theo sách) | `apply_choices`, notebook 03 mục 3.14 | Thêm hành động "nhận": tạo thuật ngữ mới với ID nội bộ sinh tự động, tên chính = cụm đã duyệt; code kiểm: tên không trùng thuật ngữ cùng loại, loại hợp lệ, cụm nằm trong câu trích | **Chưa làm, bắt buộc cho hướng mới** |

Tên tiếng Anh (`term_en`) mà bước trích đã ghi trong dữ liệu: giữ nguyên, không dùng nữa. Không sửa prompt trích vì sửa sẽ làm cache trích mất hiệu lực (bước 3a vẫn trích lại vì bộ nằm trong prompt).

## 3. Luồng offline

Chạy từ notebook, **trọn pipeline cho từng sách theo thứ tự**, gọi lại hàm có sẵn. Mỗi bước ghi file ra đĩa và giữ bản cũ.

**Bước 1. Khởi tạo bộ v1 từ 19 tổn thương và 40 vùng cơ thể, người duyệt**
- Chương trình chọn 19 thuật ngữ Lesion từ bộ hiện có và 40 vùng từ `body-site-baseline.json` (38 đã có, tạo thêm 2). Tổn thương giữ tên chính, tên Anh trong ngoặc, định nghĩa và trang sách; vùng giữ mã ICD-11/ISIC và cây cha–con.
- Xuất ra Excel cho nhóm rà: tên chính, cách gọi khác, mã đã đối chiếu (có gợi ý SNOMED VN), ghi chú. Nhóm đối chiếu định nghĩa Anh–Việt và tự quyết khớp.
- Code đọc file, kiểm (ID không đổi, tên không rỗng, không trùng tên trong cùng loại, mã đúng dạng; một lỗi thì dừng), ghi `v1`, giữ bản trước và nhật ký. Notebook `00_ra_soat_bo_thuat_ngu.ipynb` làm phần này (đã sửa 12/12, thử trong thư mục tạm, chưa chạy trên dữ liệu thật): chọn 59 thuật ngữ, ghi lại **chỉ 59 thuật ngữ**; 954 thuật ngữ còn lại của bộ 1011 nằm trong bản sao lưu `data/out/controlled-vocabulary.backup-<giờ>.json`.

**Bước 2. Dọn Neo4j một lần, trước sách đầu**
- Sao lưu Neo4j hiện tại, rồi dọn node mẫu và cạnh có câu trích của lần nạp cũ (cờ `XOA_MAU_CU` ở notebook 04). Người dùng xác nhận riêng lần này vì đó là xoá dữ liệu.

**Bước 3. Chạy trọn pipeline cho từng sách, thứ tự cố định BYT (742d810f), HCM (4ceeae89), Huế (9d4b27ee)**
Mỗi sách chạy a-f rồi mới sang sách kế, luôn trên bộ mới nhất:
- a. **Trích:** LLM trích lại sách theo bộ hiện tại. Code kiểm: khớp nguyên dấu, một khớp duy nhất, thuật ngữ có trong câu trích. Mục đủ thuật ngữ khớp thành `candidate`; còn cụm lạ thành `unresolved`. Với bộ chỉ 59 thuật ngữ, **phần lớn mục sẽ ở `unresolved` ở sách đầu**: đây là hành vi mong đợi, không phải lỗi.
- b. **File đề xuất** (notebook 03, 3.9-3.13): gom cụm theo (loại, chữ nguyên dấu), đếm số lần, ứng viên theo chữ và theo nghĩa kèm điểm, đề xuất LLM chọn trong ứng viên (synonym / compose / reject / insufficient), kết quả kiểm của code, cột quyết định để trống.
- c. **Người điền quyết định:** nhận thành thuật ngữ mới, chọn ứng viên khác (đồng nghĩa), ghép, bỏ, hoặc để trống.
- d. **Kiểm và áp dụng** (3.14): quyết định hợp lệ; đích có thật và cùng loại; cụm có trong câu trích; bộ chưa đổi từ lúc tạo file. Có dòng lỗi thì dừng, không áp dụng một phần. Hợp lệ thì ghi bộ mới, nhật ký, bản trước.
- e. **Gắn lại** mục `unresolved` của chính sách này theo bộ mới, không gọi LLM (3.15).
- f. **Nạp Neo4j** `candidate` của sách bằng `MERGE` (notebook 04, cờ `SACH`). In bảng đếm.
- Dòng để trống: mục giữ `unresolved`, không nạp.

**Bước 4. Gắn lại cả ba sách theo bộ cuối**
- Gắn lại mục `unresolved` của cả ba sách theo bộ cuối (không trích lại), nạp phần `candidate` mới bằng `MERGE`. Số mục còn dư và bị bỏ của từng sách đưa vào báo cáo.

**Bước 5. Đo lại**
- Đo lại 75 ca, nguyên dấu cả hai phía. Mốc: graph 37/48, fused 40/56. Với bộ nhỏ và mở dần, độ phủ có thể thấp hơn mốc cũ; phải báo cả hai số.
- Kiểm mẫu gắn thuật ngữ đúng nghĩa: để sau, thuộc phần đánh giá.

Phân vai: tên chính tự động (cách gọi gặp nhiều nhất); nhận thuật ngữ mới, gộp đồng nghĩa, gán loại, dọn trùng, đối chiếu mã, duyệt cụm do người; LLM chỉ đề xuất.

## 3b. Thiết kế hai lượt (chốt 12/12/2026, thay bước 3a "trích một lần")

Trích tách thành hai lượt LLM, **mỗi lượt có duyệt tay**, thuật ngữ trước quan hệ sau:

| Lượt | LLM làm | Code kiểm | Người duyệt tay | File |
|---|---|---|---|---|
| 1. Thuật ngữ | Liệt kê thuật ngữ, loại, câu trích nguyên văn trong từng đoạn (thấy bộ hiện có để ghi đúng tên) | Loại hợp lệ; câu trích nằm nguyên văn trong đoạn; tên nằm trong câu trích; khớp nguyên dấu một khớp duy nhất | Cụm chưa khớp: thêm / gộp / ghép / loại | `02_trich_thuat_ngu.ipynb` → `cum-<sách>.json` → notebook 03 → `de-xuat-<sách>.xlsx` |
| 2. Quan hệ | Nối các thuật ngữ **của đúng đoạn đó** (danh sách ID từ lượt 1, đã duyệt) thành mục biểu hiện, xét nghiệm, điều trị, chăm sóc... | Câu trích nguyên văn; mọi nút thuộc danh sách của đoạn; loại và hướng cạnh; mọi nút nối về bệnh | **Toàn bộ mục, mọi bệnh, mọi loại mục** (đã chốt): nhận / loại / sửa | chưa làm: `quan-he-<sách>.xlsx` |

- **Đã cài (12/12/2026), thứ tự notebook mỗi sách:** `02_trich_thuat_ngu` (lượt 1, ghi `cum-<sách>.json`) → `03_duyet_thuat_ngu` (duyệt cụm bằng Excel, có `thêm`; lặp 02/03 tới hết cụm) → `04_trich_quan_he_theo_thuat_ngu` (lượt 2, ghi `ung-vien-<sách>.json`, lệnh `prompt_quan_he.txt`) → `05_duyet_quan_he` (kiểm tự động, Excel `quan-he-<sách>.xlsx`, `nhận`/`loại`, ghi `assertions-<sách>.json`) → `06_nap_neo4j`. `00` chọn bộ ban đầu, `01` chia đoạn. Notebook trích một lần cũ và `prompt_trich.txt` đã xoá; dữ liệu cũ chuyển vào `data/_cu/`.
- Đã thử trong thư mục thử: `thêm` tạo thuật ngữ (59 → 63), 11 câu lượt 2 từ 6 đoạn đầu BYT, Excel quan hệ, ghi 7 câu `nhận` / 4 `loại`. Chưa chạy cả sách; sách thật chưa bị đổi.
- Lượt 2 phải chạy lại sau mỗi lần duyệt thuật ngữ làm đổi bộ (thuật ngữ mới thì câu mới mới xuất hiện). Quan hệ chỉ có `nhận` / `loại`, chưa có `sửa` (sai thì loại, ghi lý do ở GHI CHÚ).
- Lượt 2 **không** đưa cả bộ thuật ngữ vào prompt, chỉ các thuật ngữ của đoạn đó. Thuật ngữ bị loại hoặc để trống ở lượt 1 thì không có trong danh sách, nên quan hệ cần nó không được tạo (hành vi của bộ đóng).
- Lượt 1 đã thử 12/12 trên 6 đoạn đầu sách BYT: 107 thuật ngữ, 105 đạt kiểm, 61 cụm chưa khớp với bộ 59 thuật ngữ. Toàn sách 738 đoạn, khoảng 185 lượt gọi (4 đoạn mỗi lượt).
- Hành động duyệt cụm thêm giá trị **`thêm`**: tạo thuật ngữ mới (ID = loại + tên không dấu; tên chính = cột ĐÍCH, nếu trống thì chính cụm gốc). Cột "ID nếu thêm" trong Excel cho biết ID để dùng trong `compose` ở cùng lượt.
- Khối lượng duyệt quan hệ: sách BYT bản trích cũ có 2524 mục; ba sách cộng lại hàng nghìn dòng. Để nhẹ có thể gộp mục trùng (cùng bệnh, cùng tập thuật ngữ) thành một dòng kèm số câu. Chưa quyết.
- Báo cáo: nêu rõ hai lượt đều có người duyệt tay; LLM chỉ đề xuất; không thuật ngữ hay quan hệ nào vào đồ thị khi chưa qua kiểm và duyệt.

## 4. Báo cáo

- **Cách giải thích bộ ban đầu** (ba ý): (1) bộ ban đầu là 19 tổn thương cơ bản có định nghĩa trong giáo trình Huế (truy được về trang sách) và 40 vùng cơ thể theo cây giải phẫu bề mặt ICD-11; (2) phần còn lại thêm dần: LLM đề xuất, code kiểm, nhóm quyết định, không thuật ngữ nào vào đồ thị khi chưa qua kiểm hoặc duyệt; (3) chuẩn quốc tế dùng để đối chiếu và ghi mã khi nhóm thấy khớp, không dùng chấm điểm.
- **Đoạn viết thử:** "Nhóm lập bộ thuật ngữ theo hai bước. Bước đầu lấy 19 tổn thương cơ bản có định nghĩa trong giáo trình Đại học Y Dược Huế và 40 vùng cơ thể theo phân loại ICD-11. Bước sau mở rộng bộ bằng các cách gọi gặp khi trích từ ba giáo trình; mỗi cách gọi mới do mô hình ngôn ngữ đề xuất, chương trình kiểm và nhóm quyết định."
- **Chỉ viết như đã làm** sau khi bước "nhận" (mục 2, dòng 10) có trong code/notebook và nhóm đã chạy xong ba sách. Nếu chưa, ghi là hướng thực hiện.
- **Câu hội đồng có thể hỏi:** vì sao sách Huế (có chương thuật ngữ nền kèm tên Anh; hai sách kia không có; lý do thực tế, không phải ý nghĩa y học); vùng cơ thể, cấu trúc da, đặc điểm mô tả, dấu hiệu toàn thân, dấu hiệu khám từ đâu (qua duyệt từ chương bệnh, chưa có định nghĩa chuẩn: nêu là hạn chế); ai duyệt (nhóm, chưa có bác sĩ).
- **Ngân sách trang:** chương 4 tối đa khoảng 20 trang (lệch 1 được); hiện 21 trang. Cắt chi tiết schema ở mục 4.2 để nhường 3-4 trang. Chương 5 mục 5.3 chỉ còn một đoạn trỏ sang chương 4. Chương 5 hiện 16 trang.
- **Bố cục:** theo luồng chạy thật; sơ đồ ba màu (người, code, LLM); nguyên tắc nằm trên sơ đồ.
- **Phân vai:** Nhóm: chọn bộ ban đầu (59 thuật ngữ), rà thuật ngữ, đối chiếu Anh–Việt, quyết cụm chưa khớp. Code: tra khớp nguyên dấu một khớp duy nhất, kiểm câu trích, tìm ứng viên theo chữ và nghĩa kèm điểm. LLM: đọc câu sách, đề xuất thuật ngữ và chọn ứng viên; chưa có hiệu lực nếu chưa qua kiểm và duyệt.
- **Nêu trước hạn chế:** nhóm rà chủ yếu bằng đọc định nghĩa Anh–Việt rồi tự khớp; mã tham chiếu chưa có chuyên gia xác nhận; bác sĩ chưa duyệt; chỉ tổn thương có định nghĩa từ mục nền; vùng cơ thể lấy từ ICD-11 và chưa có định nghĩa tiếng Việt, tên Việt do nhóm đặt; các loại còn lại chưa có định nghĩa chuẩn; code kiểm thuật ngữ có thật và có trong câu trích, không kiểm nghĩa; cụm chưa duyệt thì mục chứa nó không vào đồ thị; sách duyệt trước quyết định tên và độ mịn cho sách sau (ghi thứ tự BYT, HCM, Huế).
- Không lặp câu miễn trừ. Không đưa tên file, hàm vào lời văn.

## 5. Rủi ro và việc để sau

- **Khối lượng duyệt tăng:** bộ khởi tạo chỉ 59 thuật ngữ nên số cụm chưa khớp của sách đầu có thể lên hàng nghìn (bộ cũ 1011 chỉ để lại 227 cụm ở sách BYT). Cần đo ở lần trích đầu rồi mới quyết có giới hạn ngưỡng đếm hay không.
- Hành động "nhận" tạo thuật ngữ mới và việc bỏ quy tắc "bộ đóng" làm bộ phụ thuộc thứ tự duyệt; tên và độ mịn do nhóm quyết nên cần thống nhất quy ước đặt tên trước khi duyệt hàng loạt.
- Trích lại từng sách có thể làm số liệu 75 ca đổi so với bản đã đo.
- Cỡ mẫu kiểm gắn thuật ngữ (dự kiến 50 mục): thuộc phần đánh giá, để sau.
- Embedding chỉ dùng tiếng Việt có thể bỏ sót cụm cùng nghĩa khác chữ; người duyệt vẫn chọn ứng viên khác từ cột theo chữ hoặc nhập tay.
