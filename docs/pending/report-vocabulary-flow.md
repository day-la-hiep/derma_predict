# [Pending] Báo cáo: nội dung cần đổi theo luồng hai lượt có duyệt tay

Ghi 12/12/2026. Chưa sửa `.tex`. Luồng và quyết định gốc: `vocabulary-review-flow.md` (mục 3b). Văn phong theo skill `derma-report-writing`: câu ngắn, không tên file/hàm/notebook trong lời văn, không tính từ đánh giá, số chưa có thì `% TODO`. Không đi sâu hạ tầng (bảng tính, bộ nhớ đệm, chạy song song). Không viết "đã kiểm chứng"; chỉ viết "đã được nhóm duyệt".

## 0. Điều kiện trước khi viết

Chỉ viết như "đã làm" sau khi nhóm chạy xong cả ba sách (duyệt thuật ngữ, duyệt quan hệ, nạp, đo lại 75 ca). Chưa xong thì để `% TODO`. Số cần đo lại: số thuật ngữ cuối, số cụm đã duyệt theo từng quyết định, số câu đưa duyệt / nhận / loại theo sách, tỉ lệ cụm chưa duyệt, kết quả 75 ca.

## 1. Mục 4.2.2 hiện tại: giữ, sửa, bỏ, thêm

**Giữ:** ba tài liệu và hình bìa (738/311/171 đoạn); hình luồng tổng; Bước 1 (OCR, chia đoạn); Bước 2 (Qdrant); bệnh chủ thể lấy từ đường dẫn mục lục; ba nhóm mục (biểu hiện, quan hệ khác, tác động); câu trích nguyên văn và câu trích bổ sung; tra thuật ngữ nguyên dấu, một khớp duy nhất; danh sách kiểm từng mục; nạp bằng `MERGE`.

**Sửa:**
- Đoạn đầu Bước 3: bỏ "tiến trình nền, cả ba việc dùng chung một bộ"; thay bằng hai lượt trích, mỗi lượt một lần duyệt.
- "Bộ thuật ngữ chuẩn": bộ ban đầu 59 thuật ngữ (19 tổn thương cơ bản của giáo trình Huế, 40 vùng cơ thể theo ICD-11), mở dần qua duyệt. Số thuật ngữ cuối: `% TODO`.
- "Trích dữ kiện bằng LLM": tách thành lượt 1 (liệt kê thuật ngữ) và lượt 2 (nối quan hệ).
- Ví dụ đoạn `c00004` và hình mục trích (mã tiếng Anh): dựng lại hình sau khi chạy xong, mã thuật ngữ mới có dạng tiếng Việt không dấu.
- Kiểm từng mục: thêm điều kiện thuật ngữ phải thuộc danh sách của đoạn có câu trích.
- Nạp vào Neo4j: chỉ nạp câu đã duyệt `nhận`; nạp từng sách theo thứ tự BYT, HCM, Huế.

**Bỏ:** tách đôi lô khi kết quả quá dài; gửi lại LLM mục lỗi một lượt; bỏ mục có câu trích nằm trong mục khác. Notebook không làm các việc này. Việc loại mục tạo vòng phân cấp hoặc trái chiều khi nạp: kiểm lại ở bước nạp trước khi giữ câu.

**Thêm:** các mục ở phần 2 dưới đây. Sơ đồ ba màu (người, code, LLM) đặt đầu Bước 3. Mã nguồn trích hiện lấy từ dịch vụ; luồng mới chạy ở notebook nên cần quyết định giữ nguồn dịch vụ hay đổi sang đoạn mã của bước kiểm (nhóm quyết).

## 2. Bản nháp lời văn cho Bước 3 (chỉnh khi có số)

### Nguyên tắc chung
Bước 3 gồm hai lượt trích, mỗi lượt có một lần duyệt. Mô hình ngôn ngữ chỉ đề xuất. Chương trình kiểm tra. Nhóm đồ án quyết định. Chỉ sau khi có quyết định, bộ thuật ngữ và đồ thị mới thay đổi. Hình `% TODO` (sơ đồ ba màu) cho thấy phần việc của ba bên.

### Bộ thuật ngữ ban đầu
Bộ thuật ngữ bắt đầu với 59 thuật ngữ. Mười chín thuật ngữ là các tổn thương cơ bản, lấy từ chương ``Tổn thương da cơ bản'' của giáo trình Đại học Y Dược Huế. Bốn mươi thuật ngữ là các vùng cơ thể, lấy từ cây giải phẫu bề mặt của ICD-11, kèm bốn vị trí bổ sung: niêm mạc miệng, niêm mạc sinh dục, móng tay và móng chân. Bộ không đóng. Thuật ngữ mới vào bộ qua bước duyệt bên dưới. Bộ có `% TODO: số thuật ngữ cuối` thuật ngữ sau khi xử lý ba giáo trình.

### Lượt 1: trích thuật ngữ
Mô hình ngôn ngữ đọc từng đoạn và liệt kê thuật ngữ trong đoạn. Mỗi thuật ngữ gồm loại, tên đúng như chữ của sách và một câu trích chép nguyên văn. Mô hình thấy các thuật ngữ đã có để gọi đúng tên khi cùng nghĩa, nhưng không bị bắt buộc. Lượt này không ghi quan hệ.

Chương trình kiểm từng thuật ngữ. Loại phải hợp lệ. Câu trích phải nằm nguyên văn trong đoạn. Tên phải nằm trong câu trích. Thuật ngữ lỗi bị loại. Chương trình tra tên theo loại, nguyên dấu, và chỉ nhận khi tìm được đúng một thuật ngữ. Tên chưa khớp được gom thành cụm theo loại và chữ. Với sách Bộ Y tế, lượt này cho `% TODO: số thuật ngữ` thuật ngữ và `% TODO: số cụm` cụm chưa khớp.

### Duyệt thuật ngữ
Mỗi cụm chưa khớp là một việc nhóm phải quyết. Bảng duyệt cho mỗi cụm số lần gặp, ba câu trích ví dụ và hai danh sách ứng viên cùng loại. Danh sách thứ nhất so chữ có dấu. Danh sách thứ hai so nghĩa bằng vector của chính cụm tiếng Việt. Hai danh sách giữ riêng để người duyệt biết ứng viên đến từ đâu.

Mô hình ngôn ngữ đề xuất một cách xử lý cho từng cụm, chỉ chọn trong các ứng viên. Đề xuất chưa có hiệu lực. Nhóm chọn một trong bốn quyết định:
\begin{itemize}
  \item \textbf{Thêm:} tạo thuật ngữ mới cho cụm.
  \item \textbf{Đồng nghĩa:} thêm cụm làm cách gọi khác của một thuật ngữ đã có.
  \item \textbf{Ghép:} thay cụm bằng nhiều thuật ngữ thành phần, ví dụ ``dát đỏ'' thành ``dát'' và ``đỏ''.
  \item \textbf{Loại:} bỏ cụm; các câu chứa cụm không được dùng.
\end{itemize}

Một quyết định áp cho mọi đoạn có cụm đó và cho cả ba sách. Chương trình kiểm toàn bộ quyết định trước khi ghi. Thuật ngữ đích phải tồn tại và cùng loại. Cụm gốc phải nằm trong câu trích. Tên thuật ngữ mới không được trùng thuật ngữ cùng loại. Chỉ cần một quyết định sai thì chương trình không áp dụng quyết định nào. Khi áp dụng, chương trình lưu bản trước của bộ thuật ngữ và ghi nhật ký từng quyết định. Nhóm lặp lại lượt 1 và bước duyệt cho tới khi không còn cụm cần xử lý. Nhóm đã duyệt `% TODO: số cụm` cụm: `% TODO: số cụm theo từng quyết định`.

### Lượt 2: trích quan hệ
Sau khi duyệt, mỗi đoạn có danh sách thuật ngữ chốt, gồm các thuật ngữ khớp bộ và các thành phần của cụm đã ghép. Cụm đã loại hoặc chưa duyệt không có trong danh sách. Mô hình ngôn ngữ nhận từng đoạn kèm danh sách của đoạn đó và chỉ nối các thuật ngữ trong danh sách thành mục tri thức: biểu hiện, dấu hiệu, xét nghiệm, điều trị, lời khuyên chăm sóc, chẩn đoán phân biệt. Bệnh chủ thể lấy từ đường dẫn mục lục.

Chương trình loại mục có câu trích không nguyên văn hoặc dùng thuật ngữ ngoài danh sách của đoạn. Mục còn lại qua các kiểm tra ở lược đồ: loại nút và loại cạnh đúng, thuật ngữ nằm trong câu trích, mọi nút nối về bệnh chủ thể, câu trích không chỉ là tên bệnh. Mỗi thuật ngữ khớp đúng một thuật ngữ trong bộ thì được thay bằng mã chuẩn.

### Duyệt quan hệ
Chương trình không kiểm được nghĩa của quan hệ, ví dụ đặc điểm ``đỏ'' thuộc về tổn thương nào trong câu. Nhóm duyệt từng câu đã qua kiểm tra. Bảng duyệt cho mỗi câu bệnh, vị trí trong sách, câu trích và tóm tắt các quan hệ. Nhóm chọn nhận hoặc loại. Câu chưa duyệt không được nạp. Với sách Bộ Y tế, nhóm duyệt `% TODO: số câu`, nhận `% TODO`, loại `% TODO`.

### Nạp vào Neo4j
Chương trình nạp riêng từng sách theo thứ tự Bộ Y tế, Đại học Y Dược TP.HCM, Đại học Y Dược Huế. Chỉ câu đã nhận được nạp. Nạp bằng `MERGE` nên chạy lại không sinh trùng. Trước khi xóa mẫu cũ, chương trình sao lưu. Sau sách cuối, chương trình kiểm lại các câu với bộ thuật ngữ cuối cùng của cả ba sách.

## 3. Hạn chế cần nêu (trước khi bị hỏi)

- Người duyệt là nhóm đồ án, chưa có bác sĩ xác nhận bộ thuật ngữ và quan hệ.
- Chương trình kiểm được thuật ngữ có thật, có trong câu trích và đúng lược đồ; không kiểm được nghĩa của quan hệ. Phần nghĩa dựa vào nhóm duyệt.
- Khối lượng duyệt lớn (hàng nghìn cụm và hàng nghìn câu). Phần chưa duyệt không vào đồ thị, độ phủ giảm. Nếu có kiểm mẫu độ chính xác thì nêu cỡ mẫu và khoảng tin cậy; chưa làm thì không viết như đã làm.
- Một thuật ngữ chỉ dùng được ở đoạn mà lượt 1 đã tìm thấy nó. Thuật ngữ lượt 1 bỏ sót thì lượt 2 không dùng được.
- Tìm theo nghĩa chỉ dùng cụm tiếng Việt, không dịch sang tiếng Anh; cụm cùng nghĩa khác chữ có thể không vào danh sách ứng viên.
- Sách xử lý trước ảnh hưởng tên và độ mịn của sách sau.
- Mã tham chiếu chuẩn (SNOMED CT VN, ILDS, HPO, UBERON) chỉ ghi lại khi nhóm tự đối chiếu; không dùng để chấm điểm và không phải nguồn của thuật ngữ. Không viết bộ ban đầu "lấy từ ILDS, HPO hay UBERON".

## 4. Chương 5, mở đầu, kết luận

- Chương 5 dòng 106 ("tra lại theo quy tắc ở Mục 4.x"): chỉ đúng sau khi code dự đoán bỏ nhánh khớp không dấu và đo lại 75 ca. Chưa làm thì giữ chữ mô tả đúng code hiện tại.
- Chương 5 dòng 269 ("chọn trong 680 thuật ngữ"): cập nhật theo số thuật ngữ sau khi duyệt.
- Mục 5.5: sửa mô tả cách chọn thuật ngữ cho khớp bộ mới; nêu rõ tập 75 ca đã dùng khi chỉnh luật vị trí (tập phát triển); mọi bảng kết quả đo lại.
- Chương 5 dòng 369 (lichen phẳng loại do sai dấu OCR): kiểm lại sau khi trích lại.
- `mo_dau.tex` dòng 11 nhắc ILDS như bộ chuẩn hoá lâm sàng: không mâu thuẫn, giữ.
- `ket_luan.tex` dòng 30: thêm hướng "bác sĩ duyệt bộ thuật ngữ và quan hệ". Nếu kết quả 75 ca đổi thì sửa câu kết quả ở kết luận chương 5 và kết luận chung.

## 5. Ngân sách trang

Chương 4 hiện 21 trang, mục tiêu tối đa khoảng 20. Các mục duyệt cần 3-4 trang, nên cắt khoảng 4-5 trang. Ứng viên cắt (chọn khi viết): ba bảng loại nút, nút mẫu, kiểu cạnh ở mục lược đồ Neo4j rút còn một bảng; bỏ bớt khung mã ở Bước 3; rút các tiểu mục khái niệm ở mục 4.1.

## 6. Việc ngoài báo cáo nhưng phải khớp

- Code dịch vụ chưa cập nhật theo hai lượt: hai danh sách ứng viên có điểm, bỏ lượt dịch, bỏ nhánh khớp không dấu ở dự đoán (`find_node`), đo lại 75 ca.
- Phần đánh giá kiểm mẫu (cỡ mẫu dự kiến 50, báo tỉ lệ sai kèm khoảng tin cậy) để sau.
- Dựng lại hình: sơ đồ ba màu, mục trích của `c00004`, mẫu biểu hiện trong Neo4j.
