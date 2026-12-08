# [Pending] Mapping Anh–Việt và crosswalk giữa các nguồn chuẩn

Quyết định 2026-12-06: **coi là hạn chế của đồ án**, chưa làm. Bộ Controlled Vocabulary dùng ID nội bộ + tên Việt do bác sĩ duyệt; mã chuẩn (SNOMED VN, HPO, UBERON, ILDS) chỉ là gợi ý, mỗi value tối đa một mã.

Nguồn nền hiện chốt là ILDS 2016 (`graph_seed/ilds-baseline.json`); crosswalk sang SNOMED/HPO và bản dịch tiếng Việt tiếp tục để sau.

## Vấn đề (số liệu lượt BYT 2026-12-06, 1.102 cụm)
- Cùng khái niệm, mỗi cụm LLM chọn mã một nguồn: Papule → `ILDS:papule` / `HP:0200034` / `SNOMEDCT:25694009`; khi áp dụng gộp theo tên Anh thì value chỉ giữ mã cụm đầu tiên.
- 502/1.015 value mới không có mã: Descriptor 196 (ILDS chỉ 142 thuật ngữ), Test 90 (chưa có LOINC).
- Tra nguyên văn tên Việt trong SNOMED VN: chỉ 62 cụm khớp đúng 1 mã, 30 khớp nhiều mã, 1.010 không khớp (sách viết "dát", "mụn nước"; BYT ghi "Nốt dát", "Bóng nước", Papule = "Mụn cóc nhỏ").
- HPO bản 2026-09 không còn xref SNOMED; ILDS không có bản tiếng Việt.

## Hướng đề xuất
1. Crosswalk trong `build_reference`: nối mã qua `xref` (UBERON→SCTID: 4.121) và tên Anh trùng (HPO–SNOMED: 2.873 cặp, chỉ là đề xuất cần duyệt).
2. Nguồn ưu tiên theo loại (Lesion/Descriptor: ILDS → SNOMED VN → HPO; BodySite: SNOMED VN → UBERON; Symptom/SystemicFinding: HPO → SNOMED VN); ứng viên gửi LLM gom theo khái niệm; `standard_ids` lưu mọi mã trong cụm.
3. Cụm khớp đúng 1 tên Việt SNOMED VN: điền sẵn mã, bỏ qua LLM (vẫn người duyệt).
4. `definition_vi`: LLM soạn từ định nghĩa chuẩn, chờ bác sĩ duyệt; hiện tooltip màn chẩn đoán rơi về định nghĩa/tên tiếng Anh.
5. LOINC cho Test (cần tài khoản).

## Câu hỏi cần chốt
- Có cần liên thông mã chuẩn (xuất dữ liệu cho hệ thống khác) không, hay ID nội bộ là đủ?
- Ai duyệt tương đương Anh–Việt khi nguồn không có tên Việt.
