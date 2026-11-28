# Nguồn của bộ value graph

Mọi dữ liệu ngoài dùng để sinh `graph_seed/graph-values.json` nằm trong thư mục này. `build_graph_values build` chỉ đọc ở đây (không gọi mạng, không đọc Neo4j) và dừng nếu một file khác SHA-256 trong `manifest.json`.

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
| `manifest.json` | do `fetch` ghi | — | — | — | commit |

Thêm một tác nhân hay một thuốc mới vào `vocabulary.json`:
- Tác nhân: phải chạy lại `fetch`, vì NCBI chỉ được tra theo danh sách trong bảng. `build` sẽ báo "chưa có trong snapshot".
- Thuốc: chỉ cần chạy `build`, vì `drugbank-drugs.csv` chứa mọi thuốc của PrimeKG.

## Chưa dùng

ICD-10 Việt Nam (Thông tư 06/2026), LOINC (cần tài khoản), ATC (bản tải có phí), ILDS glossary 2016 (bảng trong bài báo, không có file máy đọc). ILDS chỉ là căn cứ chọn thuật ngữ cho ID nội bộ trong `vocabulary.json`.
