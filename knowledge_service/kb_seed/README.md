# Graph chuẩn từ sách

Chuẩn bị mục lục đã giới hạn bên ngoài pipeline. Mỗi mục xác định một bệnh hoặc thể bệnh và khoảng trang cần trích. Đọc chữ từ PDF đã cắt hoặc dùng lại `pages.jsonl` trong MinIO. Hai mục chung một trang có thể dùng `start_text` và `end_text` để khoanh đúng phần chữ. Quy trình này chạy riêng với pipeline tài liệu hiện có.

## Đầu vào

- `scope-mvp-v1.json` là bản chốt kỹ thuật của 96 ID đã trao đổi. Trong 96 ID có 94 bệnh/thể và hai nhóm. Hai nhóm giữ để tham chiếu, còn mục sách dùng ID bệnh hoặc thể cụ thể. CLI đọc manifest này trực tiếp.
- `vocabulary-pilot-v2.json` có 27 thuật ngữ phục vụ lượt chạy thử đầu tiên, gồm ID HPO và ID nội bộ. Bổ sung thuật ngữ theo từng sách rồi chạy lại với phiên bản vocabulary mới. Một thuật ngữ map mơ hồ hoặc thiếu ID đưa cả candidate về `unresolved`.
- Mục lục có tọa độ trang bắt đầu từ 1. `original_pages` ghi thứ tự trang PDF gốc đã chọn. Khi dùng MinIO, CLI lấy các trang theo mảng này từ `document/<id>/pages.jsonl`. Gán `document_id` riêng cho từng cặp nguồn/TOC.

```json
{
  "document_id": "byt-75-2015-impetigo-pilot",
  "title": "Hướng dẫn chẩn đoán và điều trị bệnh da liễu",
  "edition": "75/QĐ-BYT (2015)",
  "original_pages": [9],
  "sections": [
    {"id": "impetigo", "title": "Bệnh chốc", "disease_id": "disease:4592", "start_page": 1, "end_page": 1}
  ]
}
```

## Trích, duyệt và truy vấn

Chốt bộ value trước khi tạo MVP. Chạy `python -m app.scripts.audit_standard_kb --help` để đối chiếu bản từ vựng với snapshot HPO, UBERON và MONDO. Audit liệt kê ứng viên cần xét nghĩa. Chuyển kết quả đã duyệt sang file gồm `approved_by`, `scope_sha256`, `vocabulary_sha256` và `values`. Mỗi ID có một mục `{"mapping":"standard","standard_ids":["HP:0000989"],"reference":"HPO phiên bản 2026-09-01"}` hoặc `{"mapping":"internal","reference":"định nghĩa và căn cứ dùng ID nội bộ"}`. Truyền file đó qua `--normalization` khi trích MVP. Mã đã duyệt được lưu ở `standard_ids` của node.

Chạy từ `knowledge_service/` với `pdftotext` và cấu hình LLM của service.

```bash
uv run python -m app.scripts.standard_kb extract \
  --pilot \
  --pdf ../tmp/kb-pilot/byt-impetigo.pdf \
  --toc ../tmp/kb-pilot/byt-impetigo.toc.json \
  --scope kb_seed/scope-mvp-v1.json \
  --vocabulary kb_seed/vocabulary-pilot-v2.json \
  --out ../tmp/kb-pilot/candidates.json
```

Để tái sử dụng bản extract Bộ Y tế ở MinIO, thay đối số `--pdf ...` bằng `--minio-document-id 742d810f-a1c1-4096-9029-0297d51745e1`. File staging lưu đường dẫn và checksum của nguồn chữ. Bản MinIO Fitzpatrick hiện có 300 trang. Với mục trang 569 trong pilot, dùng PDF đầy đủ bên ngoài.

File staging chứa `candidate`, `unresolved` và `invalid`. Mỗi candidate có đoạn trích, sách, mục, trang gốc và mã chunk. Người duyệt đối chiếu nội dung với sách và ghi quyết định vào file riêng.

```json
{
  "snapshot": "<giá trị snapshot của file staging>",
  "decisions": [
    {"candidate_id": "<id>", "reviewer": "<id người duyệt>", "decision": "approved"}
  ]
}
```

Các quyết định hỗ trợ `approved`, `rejected` và `conflict`. `publish` nhận các cặp file theo thứ tự, gộp candidate đã duyệt vào một release và in ID release.

```bash
uv run python -m app.scripts.standard_kb publish \
  --snapshot ../tmp/kb-pilot/candidates.json --review ../tmp/kb-pilot/review.json
uv run python -m app.scripts.standard_kb profile --release <id-release> --disease-id disease:4592
uv run python -m app.scripts.standard_kb sync-patient --release <id-release> --patient-id <id-ho-so>
```

`profile` trả quan hệ và đoạn sách làm căn cứ từ release đã duyệt. `sync-patient` đọc một hồ sơ và gắn ID KB vào kết quả trả về, giữ nguyên fact gốc.

## Phạm vi triển khai

Graph nghiệp vụ dùng đúng 19 loại node và 27 loại quan hệ core. Bước trích và phát hành áp dụng giới hạn này. Tra tổn thương của bệnh qua `HAS_PRESENTATION → LESION` để lấy đúng biểu hiện. Trong core, `PART_OF` nối hai vị trí giải phẫu. `CriteriaSet.rule` hỗ trợ `required_all`, `min_of(N, optional)` và tổ hợp `required_all + min_of(N, optional)`. Người duyệt lâm sàng kiểm từng luật trước khi phát hành.

Candidate có `source.release_blocker` được giữ trong staging để đối chiếu. Ví dụ, sách chỉ mô tả quan hệ tiền thân trong bối cảnh sinh dục, trong khi hai disease ID hiện có rộng hơn. Khi sửa bản ghi, cần giữ được phạm vi mà đoạn nguồn mô tả.

Pilot chỉ chọn một vài mục sách để rà nội dung. Tra cứu hiện có qua CLI `profile` và `sync-patient`. Tích hợp agent và lập chỉ mục vector là bước mở rộng. Kết quả AI chỉ là gợi ý tham khảo, không phải chẩn đoán y khoa.

`core-demo-v2/` chứa scope, bộ value đã đối chiếu và mục lục của bản xem nghiệp vụ. Cú pháp `extract --drafts <file>` kiểm từng draft với chính đoạn sách ở mục và trang đã khai báo. Neo4j đối soát hiển thị mỗi node bằng một nhãn core và giữ đoạn trích, tên sách, số trang ở trên cạnh.
