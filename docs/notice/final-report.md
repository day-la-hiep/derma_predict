# Báo cáo kết luận (FinalReport)

## Form kết luận theo 10 mục

Form dự đoán giữ nguyên. Form kết luận đi theo cùng thứ tự với báo cáo sinh ra: hành chính, lý do đến khám, quá trình bệnh lý, tiền sử, thăm khám, cận lâm sàng, tóm tắt/biện luận/chẩn đoán, điều trị, tiên lượng, phòng bệnh.

- Hành chính và lý do đến khám hiển thị từ hồ sơ/lịch hẹn, không bắt nhập lại; tiền sử, dị ứng và thuốc được điền sẵn để đối chiếu. Các mục chuyên môn cho phép sửa.
- `reportSections` là state frontend. Khi tạo báo cáo, `toExamReport` điền các mục từ form dự đoán và kết quả AI; khi bác sĩ sửa, `serializeReportSections` dựng lại `notes`, `description`, `instructions` từ cùng một nguồn. Backend vẫn nhận hợp đồng chốt cũ, không thêm bảng/cột.
- `notes` giữ đủ 10 mục và tài liệu tham khảo. `description` chỉ giữ dữ kiện đã nhập/ghi nhận và xét nghiệm đã có; xét nghiệm **đề nghị** chỉ nằm trong báo cáo, không đưa vào mô tả quan sát để AI trích như kết quả đã có.
- Trước khi chốt chỉ cần đủ chẩn đoán, biện luận, mô tả khám và mã chẩn đoán; **không bắt buộc chạy dự đoán hay tạo báo cáo AI** (từ 10/12/2026, chốt thủ công được). Mô tả khám tự điền từ phần Ghi nhận thăm khám (tổn thương, triệu chứng, dấu hiệu), nên phải nhập ít nhất một mục ở đó. Đổi dữ kiện sau khi AI soạn báo cáo chỉ hiện cảnh báo kiểm tra lại các mục có nhãn AI, không chặn nút hoàn thành. Nút bị khoá thì dòng "Còn thiếu: ..." cạnh nút liệt kê trường còn trống.
- Màn khám mới gộp tiếp nhận và thăm khám trên một trang; đã bỏ các tab Hồ sơ/Dữ kiện lần khám và không nhúng màn Chẩn đoán cũ. `ClinicalExamFields` là form riêng, dùng chung API dự đoán/sinh báo cáo và các primitive nhập thuật ngữ.
- Tuổi, giới, lý do đến khám, dị ứng, tiền sử và thuốc từ hồ sơ là dữ liệu nguồn cố định. Phiếu kết luận tự theo dữ kiện đang nhập; các mục nguồn (1–6, trừ xét nghiệm đề nghị) không sửa lần thứ hai ở cột kết luận. Bác sĩ vẫn sửa được phần chuyên môn AI sinh (7–10).
- Bản nháp không tự giữ dữ kiện tổn thương lịch sử của hồ sơ vào lần khám mới; chỉ mang dữ kiện dài hạn làm nguồn. Dữ kiện lần khám mới được trích từ mô tả hiện tại khi chốt. Thay đổi này không xoá dữ liệu cũ.
- Lần khám hoàn thành đọc snapshot báo cáo, không mở form sửa. Lỗi tải API báo cáo phải hiện lỗi, không được suy ra là bệnh nhân chưa có kết luận.


## Đổi tên `finalize_reports` → `final_reports` (2026-12-08)

- Tên cũ là động từ (`finalize`), nay đổi sang danh từ ở mọi lớp: bảng `final_reports`, cột `patient_images.final_report_id`, entity `FinalReport`, route `/doctor/final-reports`, `/patient-profiles/{id}/final-reports`, type FE `FinalReport`. Hành động chốt vẫn là động từ: `POST /doctor/encounters/{id}/finalize`, `finalize-draft`; controller là `FinalReportController` (đọc) và `EncounterController` (nháp, chốt) ở `encounter_service` từ 2026-12-10, xem `appointments-encounters.md`.
- **DB đã triển khai phải chạy Flyway của clinical** (`V11__rename_finalize_reports.sql`, tự chạy khi clinical khởi động). Migration chỉ `RENAME` bảng, cột, constraint, index nên giữ nguyên dữ liệu; không sửa V1/V3 (vẫn ghi tên cũ).
- Clinical bản mới chạy trên DB chưa migrate sẽ lỗi `ddl-auto: validate` (không thấy bảng `final_reports`). Gateway và FE phải cập nhật cùng lúc vì route cũ `/finalize-reports` không còn.
- Collection Qdrant cũ `derma_finalize_reports` giữ nguyên tên (code không còn ghi vào; `scripts/reseed-user-data.sh` vẫn dọn theo tên cũ). Các ghi chú lịch sử và `contracts/openapi.core.json` (sinh từ `archive/core/`) vẫn dùng tên cũ.

## Nháp thăm khám nằm trong `final_reports` (2026-12-09)

- Nút "Lưu nháp" ở trang `/doctor/cases/{id}` ghi các trường đã nhập (nguyên `DiagnosisInput` của FE) vào cột `exam_input` của **một dòng `status = 'draft'`** trong `final_reports`, theo `encounter_id` (unique). Không tự lưu khi gõ; FE báo "Có thay đổi chưa lưu".
- Chốt dùng lại chính dòng nháp đó (chuyển `final`, giữ `exam_input`), nên báo cáo đã chốt vẫn giữ dữ kiện nhập. Chưa lưu nháp thì chốt tạo dòng mới như cũ.
- **Mọi truy vấn danh sách báo cáo phải lọc `status = 'final'`** (`listMine`, lịch sử theo hồ sơ, phía bệnh nhân); kiểm "đã có kết luận" dùng `existsByEncounterIdAndStatus(..., "final")`. Dòng nháp có `diagnosis = ''`, chưa có `diagnosis_code`/`snapshot` (check `ck_final_reports_code_when_encounter` đã nới cho `draft`).
- `has-data` (identity hỏi trước khi xoá hồ sơ) vẫn đếm cả nháp, nên hồ sơ có nháp không xoá được.
- Mở lại nháp: phần tiếp nhận (tuổi, giới, lý do, tiền sử, dị ứng, thuốc) luôn lấy từ hồ sơ/lịch hẹn hiện tại, không lấy từ nháp. Ảnh và kết quả dự đoán không lưu trong nháp. Lần khám đã đóng thì `PUT exam-draft` trả 409.
- Migration `V12__final_report_draft.sql` chỉ thêm cột (`status` mặc định `final`) và nới check, không đổi dữ liệu cũ.

## Chốt theo lần khám (hiện tại, encounter_service)
- **Chốt không gọi AI.** Bước "mô tả của bác sĩ → dữ kiện" (gọi ai `extract-facts-from-description`, origin `doctor_observed`/`doctor_corrected`, ai lỗi → 502) đã bỏ cùng graph bệnh nhân từ 08/12/2026; endpoint `extract-facts-from-description` cũng đã xoá khỏi ai (10/12/2026).
- **Dữ kiện chỉ xoá hoặc giữ.** Form chốt chỉ liệt kê dữ kiện dài hạn đọc từ hồ sơ ở identity (`long_term_facts`: dị ứng, tiền sử, thuốc; `clinical_facts` và dữ kiện AI trích lúc đặt lịch đã bỏ ngày 10/12/2026). Form chốt không còn chọn ảnh đính kèm; `facts` gửi lên là các dòng bác sĩ giữ. Encounter chỉ kiểm tra (không trùng loại + nhãn, `source_fact_id` còn tồn tại trong `long_term_facts`, dữ kiện có nguồn phải thuộc nhóm dài hạn) rồi ghép dị ứng / tiền sử vào `snapshot.patient_profile`. **Không ghi ngược dữ kiện sang identity**, nên dòng bác sĩ bỏ vẫn hiện ở lần khám sau.
- **Bắt buộc:** `diagnosis`, `reasoning`, `description` (mô tả tự do của bác sĩ), `diagnosis_code`, `urgency`; thiếu thì 422. `description` lưu nguyên văn trong `snapshot.assessment.description` (báo cáo cũ là null).
- **Lỗi khi chốt:** đọc hồ sơ ở identity lỗi hoặc clinical `complete` lỗi → 502, không lưu gì; bác sĩ bấm lại được. Thứ tự gọi xem `appointments-encounters.md`.

## Đồng bộ đồ thị bệnh nhân

- Khi chốt báo cáo, Clinical lưu kết quả rồi gửi dữ kiện lần khám sang Knowledge để cập nhật đồ thị hành trình của chính bệnh nhân. Nếu cuộc gọi thất bại, dùng `make reindex-cases` để đồng bộ bù từ các báo cáo đã lưu.
- Nhánh tra ca tương tự và việc ghi vector báo cáo vào Qdrant đã được gỡ. Collection `derma_finalize_reports` của bản cũ có thể còn trên hệ thống đã triển khai. Việc nâng cấp mã nguồn không tự xóa dữ liệu trong collection này.

## Ghi chú cũ (luồng chốt theo phiên tư vấn, đã gỡ)

- **Định nghĩa.** Kết luận cuối do bác sĩ chốt khi "Đóng ca" một phiên tư vấn; tên cũ là `MedicalRecord` / "bệnh án". Bảng `final_reports`, **1 báo cáo / `consultation_session`** (unique); một hội thoại có nhiều phiên nên có nhiều báo cáo.
- **Khác `pre_consultation_reports`.** Bản đó là tóm tắt AI trước tư vấn và có thể bị sinh lại; báo cáo kết luận là của bác sĩ, không sửa sau khi chốt. Không gộp hai bảng để khỏi ghi đè kết luận.
- **Không còn "khám trực tiếp".** Đã xoá `POST /doctor/finalize-reports` và tìm hồ sơ bệnh nhân để ghi tay. Dòng cũ có `consultation_session_id IS NULL` vẫn giữ nguyên (cột còn nullable).
- **Gợi ý từ đồ thị không dùng LLM.** `GET .../finalize-draft` trả `suggestions`: nhận định/lời khuyên các phiên trước (Neo4j PJKG), bệnh ứng viên (`diseases_with_symptom`) và cờ đỏ (`red_flags_risk`) từ KG. Tên triệu chứng không khớp đồ thị thì bỏ qua (`translate=False`), nên triệu chứng tiếng Việt thường ít gợi ý. Lỗi graph không chặn đóng ca. Chỉ là gợi ý, không phải chẩn đoán.
- **Qdrant.** Collection đổi `derma_medical_cases` → `derma_finalize_reports`; collection cũ không tự xoá và collection mới trống cho tới khi chạy `make reindex-qdrant only=finalize-reports` (cần OpenRouter để embedding). Đến lúc đó tool `search_finalize_report*` của agent không tìm được ca nào.
- **Migration** `a7c1e9d4b302` dừng nếu có phiên nào đã có >1 báo cáo (trước khi thêm unique).

- Endpoint trích dữ kiện từ mô tả vẫn dùng cho hai luồng: bệnh nhân đặt lịch (`speaker=patient`) và bác sĩ chốt báo cáo (`speaker=doctor`, mặc định). Đây là trích dữ kiện cho hồ sơ/báo cáo, không ghi graph bệnh nhân. Request DTO nằm trong `ai_service/app/dto/description_facts.py`.

### Yêu cầu riêng khi tạo báo cáo

Màn khám bệnh và màn chẩn đoán có ô “Yêu cầu tạo báo cáo” (không bắt buộc, tối đa 2000 ký tự). FE gửi `doctor_instructions` riêng trong request tạo báo cáo; không gửi vào dự đoán hay biến thành dữ kiện khám. AI dùng yêu cầu để định hướng trọng tâm/cách trình bày trong cấu trúc hiện có, vẫn giữ bệnh đã chọn và giới hạn nguồn chứng cứ. Đổi yêu cầu sau khi tạo làm bản nháp cũ cần tạo lại; không xóa kết quả dự đoán. Nội dung yêu cầu được lưu cùng nháp màn khám khi bấm Lưu nháp; chưa lưu thành tùy chọn cá nhân dùng chung cho các lần khám.

### Cách trình bày bản nháp AI

Prompt tạo báo cáo yêu cầu plain text, câu ngắn và mỗi ý một dòng `- `. Tóm tắt giữ 3–5 ý liên quan; biện luận tách dữ kiện ủng hộ, điểm chưa phù hợp, giới hạn và cần bổ sung. Trích dẫn đặt cuối ý. Các mảng xét nghiệm đề nghị/chẩn đoán phân biệt được thêm dấu đầu dòng khi đưa vào form; textarea giãn dòng để dễ rà soát. Quy tắc prompt áp dụng cho lần tạo mới, không tự sửa nội dung báo cáo cũ hoặc nội dung bác sĩ đã nhập.

Tóm tắt mặc định tối đa 120 từ, chia Bệnh cảnh / Diễn biến–đã xử trí / Khám / Tiền sử liên quan; bỏ dòng không có dữ kiện, không liệt kê các ô trống. Biện luận mặc định tối đa 150 từ, chia Căn cứ / Hạn chế / Nhận định, tập trung dữ kiện đối chiếu với bệnh đã chọn. Không đưa chỉ dẫn vận hành hay cách điền các phần khác vào nội dung bệnh án. Mâu thuẫn dữ kiện phải ghi cần xác minh, không tự chọn giá trị. Đây là quy tắc prompt, chưa phải giới hạn độ dài cưỡng chế; bác sĩ có thể yêu cầu chi tiết hơn.

### Nhãn AI và nháp toàn bộ màn khám

- Phiếu kết luận đánh dấu `Sparkles + AI` ở ô có nội dung từ bản gợi ý AI; sau khi bác sĩ sửa, nhãn thành `AI · đã sửa`. Ô lấy từ tiếp nhận/thăm khám và ô chỉ nhập tay không có nhãn AI. Nhãn theo nguồn gốc bản nháp, không có nghĩa đã xác nhận tính đúng.
- Nút Lưu nháp lưu đồng thời `exam_input` và `report_output` trên cùng dòng final_reports của lần khám. Output gồm phiếu đang điền (kể cả chưa đủ trường bắt buộc), mã chẩn đoán, bản AI ban đầu để đối chiếu nhãn, yêu cầu tạo báo cáo, bệnh đã chọn, kết quả dự đoán và cờ bản nháp đã cũ. Mở lại ưu tiên phần bác sĩ đã sửa, không ghi đè bằng bản AI ban đầu.
- `V13__final_report_output_draft.sql` chỉ thêm cột nullable, nháp cũ vẫn đọc được. Client cũ chỉ gửi exam_input không xóa report_output đã có. Nháp vẫn không xuất hiện trong danh sách báo cáo đã chốt và không thể ghi sau khi lần khám đóng.
- Đây là lưu thủ công khi bấm Lưu nháp. **Ảnh khám thì không chờ Lưu nháp** (từ 10/12/2026): chọn ảnh là upload ngay vào lần khám (`patient_images`, gắn `encounter_id`), xoá cũng gọi API ngay. Phiếu kết luận hiện ảnh của lần khám nên không cần chọn lại ảnh lúc chốt. Tải lại trang thì FE lấy lại ảnh từ link tạm của MinIO để gửi CNN (MinIO trả CORS cho localhost).

### Chọn bệnh và nguồn đối chiếu

- Khung Tạo báo cáo gom ô tìm bệnh, yêu cầu của bác sĩ và nút tạo. Tìm trong danh mục chuẩn (hỗ trợ không dấu); bệnh được dự đoán gợi ý được đẩy lên đầu theo thứ hạng và gắn nhãn Gợi ý. Có thể chọn bệnh ngoài gợi ý, khi đó không gán điểm dự đoán cho bệnh đó. Đổi bệnh/yêu cầu vẫn làm bản AI cũ cần tạo lại và được lưu trong nháp như trước.
- Khi đưa bản AI mới vào phiếu, FE tách nhãn `[E1, E2]` khỏi nội dung từng trường thành `sourceLinks` của bản gợi ý. Nút nguồn nằm ngoài textarea, mở viewer trích dẫn; mã E không đi vào nội dung báo cáo từ bản mới. Metadata này theo bản AI trong nháp, không được ghép vào notes/description/instructions. Bản cũ chưa tách nguồn cần tạo lại; không tự sửa nội dung báo cáo đã chốt.
- Biện luận mặc định tối đa 90 từ, ba dòng Căn cứ / Hạn chế / Nhận định, mỗi dòng một câu; không kể lại mô tả bệnh điển hình hay danh sách các thể bệnh. Đây vẫn là quy tắc prompt cần bác sĩ rà soát, chưa phải giới hạn cưỡng chế.

Vùng gợi ý và tạo báo cáo hiển thị theo ba bước: chạy dự đoán → chọn bệnh → yêu cầu/tạo báo cáo. Khi dự đoán hoàn tất, thông báo số bệnh và danh sách chọn trực tiếp xuất hiện ngay, không cần mở ô tìm hoặc chọn bệnh trước mới thấy gợi ý. Có trạng thái đang chạy, chưa có bệnh và nút dự đoán lại; danh sách không tự chọn bệnh thay bác sĩ. Cảnh báo chưa ánh xạ và bảng so sánh xếp hạng được thu gọn để không che trạng thái kết quả.

### Topbar màn khám

Màn khám đưa trạng thái bệnh nhân, Lưu nháp và Huỷ tiếp nhận lên Topbar portal của SidebarShell (cao 56px, sticky top 0). Họ tên, ngày sinh, giới tính/tuổi, số điện thoại và lịch khám hiển thị trong Thông tin tiếp nhận. Phiếu kết luận sticky chừa khoảng trống bên dưới topbar. Lưu nháp vẫn gửi đồng thời dữ kiện nhập và phiếu đang soạn; phải chạy clinical có migration V13 mới lưu được report_output (bản backend cũ chỉ giữ exam_input). Đã áp dụng V13 ở môi trường dev ngày 09/12/2026 và kiểm tra lưu–tải lại phiếu qua giao diện.
