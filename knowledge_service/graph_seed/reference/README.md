# Reference Vocabulary

Thuật ngữ lấy nguyên từ các nguồn chuẩn, dùng để **tra cứu** khi trích graph từ sách và khi dựng bộ value chuẩn (Canonical) cho màn nhập liệu. Đây không phải bộ value của graph: một dòng ở đây chưa được dùng làm node graph và chưa được ai duyệt.

Ba lớp và vai trò:

| Lớp | Ở đâu | Vai trò |
|---|---|---|
| Reference | `reference/terms.jsonl` (thư mục này) | Mục thuật ngữ nguyên gốc của nguồn chuẩn: mã, tên Anh/Việt, định nghĩa nếu có, locator. Chỉ tra cứu. |
| Pending | (chưa làm) | Thuật ngữ trích từ sách chưa tìm được trong Reference, hoặc mapping có xung đột |
| Controlled | `graph/controlled-vocabulary.json` (MinIO) | Value đã duyệt, kèm evidence; graph, màn chẩn đoán, bộ test dùng chung ID (xem `docs/notice/controlled-vocabulary.md`) |

Quy ước: evidence về tên, định nghĩa, tương đương Anh–Việt **chỉ lấy từ nguồn chuẩn**, không lấy từ sách đã nạp. Thuật ngữ không có tên Việt trong nguồn chuẩn (phần lớn hình dạng, phân bố, bờ của ILDS) thì tên Việt do bác sĩ duyệt (`expert_review`).

## Dựng và tra

Chạy từ `knowledge_service/` (cần `pdftotext` của poppler, không cần mạng):

```bash
uv run python -m app.scripts.build_reference build                              # → terms.jsonl + manifest.json (~20 giây)
uv run python -m app.scripts.build_reference search "da mặt" --kind BodySite     # tra thử theo loại graph
```

Tra cứu trong code: `app/pipeline/standard_graph/reference.py` (`load_reference` nạp một lần cho cả tiến trình, `search_reference`). Thứ tự: khớp giữ dấu → bỏ dấu → gần đúng (difflib) → tên chứa nguyên cụm (tên ngắn trước). Chỉ so chữ, chưa có embedding.

Hai nơi đang dùng:
- **API** `GET /api/v1/reference/search?q=&kind=&limit=` (bác sĩ hoặc admin, qua gateway). Lần gọi đầu mất ~5 giây để nạp.
- **Đề xuất thuật ngữ khi trích graph từ sách** (`book_graph_reconciliation.suggest_terms`): mỗi cụm chưa khớp được tra theo tên Anh và cách gọi, tối đa 5 mục cùng loại, thêm vào `candidates` với `active=false`. LLM được chọn một mục làm `code` cho value mới khi đúng nghĩa và không `ambiguous`; người duyệt sửa ở ô "Mã chuẩn". Khi áp dụng, mã ghi vào `standard_ids` và `source` của value. Thiếu `terms.jsonl` thì bước đề xuất chạy tiếp với value đang có và ghi cảnh báo.

`terms.jsonl` (~100k dòng, ~60 MB) không commit; `manifest.json` (số dòng, phiên bản, SHA-256 từng file nguồn, kết quả đối chiếu SNOMED) thì commit.

## Nguồn

File nguồn nằm ở `graph_seed/sources/` (xem `sources/README.md`).

| `source` | Nội dung | `kinds` | `supports` |
|---|---|---|---|
| `SNOMED_VN` | Phụ lục QĐ 2493 (bất thường hình thái), 2427 (cấu trúc cơ thể), 2805 (phát hiện, dị ứng) của Bộ Y tế: mã SNOMED CT, tên Việt, tên Anh | hình thái → Lesion, Descriptor; cấu trúc cơ thể → BodySite; phát hiện → Symptom, ClinicalSign, SystemicFinding, Descriptor; dị ứng → Allergen | label_en, label_vi, alignment |
| `HPO` | Nhánh Phenotypic abnormality, Clinical course, Severity, Laterality; kèm định nghĩa | Symptom, ClinicalSign, SystemicFinding, Lesion, Descriptor; Course; Qualifier | label_en (+ definition_en nếu có) |
| `UBERON` | Vùng cơ thể + pheno_slim; kèm định nghĩa | BodySite | label_en (+ definition_en) |
| `DrugBank` | Thuốc trong PrimeKG v2 | Drug | label_en |
| `NCBI Taxonomy` | Tên khoa học và TaxID từ snapshot truy vấn duy nhất | Pathogen | label_en |
| `ILDS` | 142 thuật ngữ glossary 2016 (`sources/ilds-2016-terms.json`); định nghĩa **không** chép vào, locator trỏ bảng và trang | Lesion, Descriptor (có `aspect`), một số ClinicalSign / Symptom | label_en, definition_en (qua locator) |

`Qualifier` (mức độ, bên) không phải loại node graph; dùng cho ô nhập của màn chẩn đoán.

## Một dòng

```json
{"id": "SNOMEDCT:271805006", "source": "SNOMED_VN", "source_version": "QĐ 2805/QĐ-BYT năm 2025, Phụ lục 02",
 "kinds": ["Symptom", "ClinicalSign", "SystemicFinding", "Descriptor"], "hierarchy": "finding",
 "label_en": "Anesthesia of skin", "label_vi": "Mất cảm giác da", "synonyms_en": [], "synonyms_vi": [],
 "definition_en": null, "parents": [],
 "locator": {"decision": "QĐ 2805/QĐ-BYT năm 2025, Phụ lục 02", "file": "qd_2805_finding.pdf", "page": 176, "local_code": "2003715"},
 "supports": ["label_en", "label_vi", "alignment"], "ambiguous": false}
```

- `id`: `SNOMEDCT:<SCTID>`, `HP:…`, `UBERON:…`, `DrugBank:…`, `ILDS:<slug>`. Một SCTID có ở nhiều phụ lục thì gộp `kinds`, giữ locator đầu.
- `aspect`: chỉ dòng ILDS loại Descriptor (màu, hình dạng, phân bố, bề mặt, bờ, mật độ, khác).
- `ambiguous`: cùng nguồn, cùng loại, cùng tên mà khác mã (vd "Giảm sắc tố" là cả Depigmentation, Hypochromatism, Hypopigmentation). Bước tra cứu không được tự chọn mã khi cờ này bật.

## Điểm cần biết

- **Văn bản Bộ Y tế có lỗi chữ.** Build đối chiếu tên Việt với VN Core: 1.611 mã khác, phần lớn do chính phụ lục ("ChorioUng thư biểu mô", "lát cắt phẫu tích" thay cho "vị trí kết hợp", "Dị ứng với …"), không phải lỗi đọc bảng. Reference giữ nguyên văn bản Bộ Y tế; sửa (nếu có) thuộc bước Canonical.
- **Bản dịch chưa hợp thuật ngữ da liễu ở vài chỗ**: Papule → "Mụn cóc nhỏ (papule)", Vesicle và Blister đều "Bóng nước". Tra tiếng Việt "sẩn", "mụn nước" sẽ không ra các mã này; tra theo tên Anh thì ra.
- **Không có trong SNOMED VN**: qualifier (mức độ, bên, dương/âm), bệnh (disorder), thủ thuật/xét nghiệm, chất, tác nhân, và phần lớn màu / hình dạng / phân bố.
- Cột tên Anh của QĐ 2493 và 2427 đọc từ PDF theo toạ độ chữ (`parse_snomed_pdf`); QĐ 2805 đọc từ XLSX. Đổi bản PDF thì chạy lại và xem `snomed_check` trong `manifest.json`.

Nền của pipeline trích tài liệu là ILDS (`graph_seed/ilds-baseline.json`). Thuật ngữ ngoài phạm vi ILDS tiếp tục tra các nguồn khác theo loại; bảng bệnh hiện có dùng MONDO/ICD, không sinh lại mã bệnh qua Reference. LLM chỉ đề xuất tương đương, người duyệt quyết định mở rộng bộ.
