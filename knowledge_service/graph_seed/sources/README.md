# Nguồn của bộ value graph và Reference Vocabulary

Mọi dữ liệu ngoài đã tải về nằm trong thư mục này. `build_graph_values build` đọc các bản lưu để tra mã cho `graph_seed/graph-values.json`; `build_reference build` đọc các bản lưu để dựng Reference Vocabulary (`graph_seed/reference/`, xem README ở đó).

## Tải một lần

Chạy từ `knowledge_service/`:

```bash
uv run python -m app.scripts.build_graph_values fetch            # tải file còn thiếu, tra NCBI, xuất DrugBank, ghi manifest
uv run python -m app.scripts.build_graph_values fetch --refresh  # tải lại bản mới nhất của mọi nguồn
uv run python -m app.scripts.build_graph_values build            # sinh graph_seed/graph-values.json
```

`fetch` không tải lại file đã có, trừ khi dùng `--refresh`. Đổi bản nguồn thì kết quả tra mã có thể đổi: chạy `build`, xem diff của `graph-values.json` rồi mới nạp vào graph.

## Từng nguồn

| File | Nguồn | Cách tải (fetch làm tự động) | Phiên bản đang dùng | Giấy phép | Git |
|---|---|---|---|---|---|
| `hp.obo` | Human Phenotype Ontology | `curl -L -o hp.obo https://purl.obolibrary.org/obo/hp.obo` | `hp/releases/2026-09-01` | HPO license (miễn phí, ghi nguồn) | không commit |
| `uberon-basic.obo` | UBERON (giải phẫu) | `curl -L -o uberon-basic.obo https://purl.obolibrary.org/obo/uberon/basic.obo` | `uberon/releases/2026-11-05` | CC BY 3.0 | không commit |
| `mondo.obo` | MONDO (bệnh; dùng để tra ICD-10 và kiểm mã bệnh) | `curl -L -o mondo.obo https://purl.obolibrary.org/obo/mondo.obo` | `releases/2026-11-03` | CC BY 4.0 | không commit |
| `icd10-who/10To11MapToOneCategory.txt`, `icd10-who/11To10MapToOneCategory.txt` | WHO: bộ mapping ICD-10 ↔ ICD-11. File 10→11 cũng là danh mục mã ICD-10 WHO 2019 | `curl -L -o mapping.zip https://icdcdn.who.int/static/releasefiles/2026-01/mapping.zip`, rồi giải nén hai file `.txt` vào `icd10-who/` | ICD-11 MMS 2026-01 | CC BY-ND 3.0 IGO (dùng nội bộ, không sửa nội dung) | không commit |
| `ncbi-taxonomy.json` | NCBI Taxonomy, qua E-utilities `esearch` | Mỗi `match.NCBITaxon` trong `vocabulary.json` được tra bằng `"<tên>"[Scientific Name]` (nhãn có `[` là truy vấn đầy đủ). Kết quả lưu dạng `{truy vấn: [taxid]}`. Nghỉ 0,4 giây giữa các lần gọi vì giới hạn 3 request/giây. | ngày tra trong manifest | public domain | commit (nhỏ, để build tái lập) |
| `drugbank-drugs.csv` | DrugBank ID trong PrimeKG v2 (Harvard Dataverse, doi:10.7910/DVN/IXA7BM) | Lọc `type=drug` từ `archive/core/graph_base/data/build/primekg/nodes.csv`. File này sinh bằng `make kg-build`, xem `archive/core/graph_base/README.md`. | PrimeKG v2 | CC0 | commit |
| `snomed_vn/qd_2493_morphologic_abnormality.pdf` | SNOMED CT tiếng Việt, phụ lục QĐ 2493/QĐ-BYT (04/8/2025): bất thường hình thái, 5.155 mã | Tải tay từ cổng văn bản tỉnh Điện Biên (URL, SHA-256 trong `experiments/knowledge_base/vocabulary/snomed_vi/manifest.json`) | QĐ 2493/QĐ-BYT | SNOMED CT; Việt Nam chưa là thành viên SNOMED International | không commit |
| `snomed_vn/qd_2427_body_structure.pdf` | SNOMED CT tiếng Việt, phụ lục QĐ 2427/QĐ-BYT (2025): cấu trúc cơ thể, 35.889 mã | Tải tay từ Sở Y tế Đắk Nông (chứng chỉ TLS hết hạn lúc tải, đã ghi trong manifest experiments) | QĐ 2427/QĐ-BYT | như trên | không commit |
| `snomed_vn/qd_2805_finding.pdf`, `.xlsx` | SNOMED CT tiếng Việt, QĐ 2805/QĐ-BYT (2025) Phụ lục 02: phát hiện, 36.349 dòng | PDF ký từ cổng văn bản Điện Biên; XLSX cùng nội dung từ website Bệnh viện Bồng Sơn (đọc chắc hơn PDF, trang vẫn lấy theo PDF ký) | QĐ 2805/QĐ-BYT | như trên | không commit |
| `snomed_vn/qd_2805_allergy.pdf`, `.xlsx` | SNOMED CT tiếng Việt, QĐ 2805/QĐ-BYT Phụ lục 01: dị ứng, 1.334 dòng | như trên | QĐ 2805/QĐ-BYT | như trên | không commit |
| `snomed_vn/vn_core_snomed_supplement.full.json` | VN Core FHIR 0.10.0 (bên thứ ba, đã đính chính một phần): 76.066 mã, chỉ tên Việt | Tải từ VN Core | 0.10.0 | như trên | không commit; chỉ dùng để đối chiếu lỗi đọc bảng, không làm evidence |
| `ilds_2016.pdf` | ILDS revised glossary 2016 (doi:10.1111/bjd.14419), bản PDF ILDS phát hành | `curl -L -o ilds_2016.pdf https://ilds.contentfiles.net/media/documents/ILDS-Glossary-Cutaneous-Lesions.pdf` | 2016 | chưa rõ quyền phân phối lại: không commit, không chép định nghĩa | không commit |
| `ilds-2016-terms.json` | Danh sách 142 thuật ngữ ILDS (tên, bảng, trang, nhóm cha) do người soạn chép tay từ `ilds_2016.pdf`, kèm `kind`/`aspect` theo schema graph v2 | soạn tay | 2016 | chỉ tên thuật ngữ, không có định nghĩa | commit |
| `manifest.json` | do `fetch` ghi | — | — | — | commit |

Thêm một tác nhân hay một thuốc mới vào `vocabulary.json`:
- Tác nhân: phải chạy lại `fetch`, vì NCBI chỉ được tra theo danh sách trong bảng. `build` sẽ báo "chưa có trong snapshot".
- Thuốc: chỉ cần chạy `build`, vì `drugbank-drugs.csv` chứa mọi thuốc của PrimeKG.

## Chưa dùng

ICD-10 Việt Nam (Thông tư 06/2026), LOINC (cần tài khoản), ATC (bản tải có phí), SNOMED CT International Edition (cần Affiliate License qua MLDS).
Trong `experiments/knowledge_base/` còn ISIC Data Dictionary 2.4 (cây vị trí) và các trang DermNet (nguồn thứ cấp): chưa đưa vào Reference.

`fetch` ghi lại `manifest.json` từ đầu và không biết các file SNOMED VN / ILDS ở trên; phiên bản và SHA-256 của chúng nằm trong `graph_seed/reference/manifest.json` do `build_reference build` ghi.
