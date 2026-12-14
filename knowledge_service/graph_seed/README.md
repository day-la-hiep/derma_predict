> **Từ 13/12/2026 (schema v3):** bộ khởi tạo là `initial-vocabulary.json` = `ilds-baseline.json` (142 mục ILDS 2016) + `body-site-baseline.json` (40 vùng ICD-11) + 69 bệnh của `book-vocabulary.json`. Bộ mở dần khi trích: LLM đề xuất synonym / compose / new / reject và được áp tự động, mỗi thay đổi ghi vào `graph/vocabulary-changes.json`. Đồ thị theo schema v3 (12 node, 15 quan hệ): `docs/pending/disease-lesion-schema.md`. `book-vocabulary.json` (bộ đóng 09/12) và các mô tả bên dưới là lịch sử.

# Bộ value và graph chuẩn của graph

Nguồn chuẩn mô tả hiện chọn: **ILDS glossary 2016**, seed `ilds-baseline.json` (142 mục). `Lesion` và `Descriptor` là bộ đóng theo ID seed; nguồn khác chỉ dùng cho các loại ngoài hai nhóm này. Đây là bộ từ vựng nền trong phạm vi mô tả tổn thương, chưa bao phủ bệnh, thuốc, vị trí cơ thể và xét nghiệm. Tên Việt chưa dịch thì giữ tiếng Anh; không tự lấy bản dịch SNOMED. Seed không chứa danh sách bệnh, không thay thế danh mục bệnh hiện có.

Nạp bổ sung bằng lệnh hiện có từ `knowledge_service/`:

```bash
uv run python -m app.scripts.standard_graph init-values --file graph_seed/ilds-baseline.json
```

Lệnh merge theo ID và giữ value đã có, không chuyển bộ đang hoạt động thành chỉ còn ILDS. Đã nạp bộ nền vào Controlled Vocabulary trong lần chạy lại pipeline tài liệu ngày 06/12/2026.


### Bổ sung theo khung khám bệnh da liễu

`exam-baseline.json` (9 mục) lấp value còn thiếu khi màn chẩn đoán đi theo khung bệnh án da liễu (Hỏi bệnh → Khám → Cận lâm sàng): dấu má lúm đồng tiền, dấu da vẽ nổi (ClinicalSign); ấn kính và kính soi da (Test); hai kết quả ấn kính (mất màu / không mất màu), hai hình ảnh Tzanck (tế bào sừng đa nhân khổng lồ, tế bào li gai), soi tươi KOH có nấm (TestFinding). Ấn kính xếp vào Test, kết quả của nó là TestFinding nhập ở bước Cận lâm sàng; nghiệm pháp có tên (Nikolsky, Auspitz, da vẽ nổi, má lúm đồng tiền) vẫn là ClinicalSign. Nikolsky, Auspitz, đèn Wood, test áp, nhuộm Gram, nuôi cấy, mô bệnh học, miễn dịch huỳnh quang trực tiếp đã có trong bộ đang hoạt động nên không thêm. Các loại ClinicalSign, TestFinding, Test không bị giới hạn bởi `hue-findings-scope.json`, nạp xong là hiện trên form.

```bash
uv run python -m app.scripts.standard_graph init-values --file graph_seed/exam-baseline.json
```

Bằng chứng của từng mục ghi trang và mục của khung khám; chưa có `chunk_id` nên chưa ghi vào `definitions`. Khi sách đã qua pipeline tài liệu thì thêm định nghĩa bằng `POST /vocabulary/terms/{id}/definitions`.


### Danh mục vị trí (BodySite)

`body-site-baseline.json` (40 vùng) là danh mục BodySite đóng: cây giải phẫu bề mặt ICD-11 (chương X, Surface topography) cắt ở cấp 3, cộng vị trí đặc biệt theo ISIC (niêm mạc miệng, niêm mạc sinh dục, móng tay, móng chân), các nhánh này được sâu hơn cấp 3. `parent` dựng cây `PART_OF`. `vocabulary_policy.is_allowed_term` chỉ cho chọn BodySite trong danh mục này, cả trên form lẫn khi trích sách. Chi tiết hơn vùng (mu, lòng, mặt duỗi…) và bên (trái, phải, hai bên) ghi trên cạnh, không tạo node. Phân bố như kẽ ngón, nếp gấp, lòng bàn tay – bàn chân vẫn là `Descriptor` của ILDS. Cấp của cây suy ra từ bộ con 71 mã ICD-11 trong FHIR của Đan Mạch, cần đối chiếu lại với ICD-11 Browser. Quy ước và việc còn lại: [docs/pending/body-site-catalog.md](../../docs/pending/body-site-catalog.md).

```bash
uv run python -m app.scripts.standard_graph init-values --file graph_seed/body-site-baseline.json
```

`init-values` chỉ merge, nên ngày 07/12/2026 đã bỏ hẳn 148 BodySite cũ khỏi bộ đang hoạt động trước khi nạp danh mục này (tên trùng với vùng mới làm kiểm tra bảng từ chối); bản trước đó lưu ở `graph/controlled-vocabulary.backup-20261207-140459.json` trên MinIO. Graph cần chạy lại theo bộ value nền.

Graph dùng bộ seed `graph-values.json` cùng các assertion đã nạp của từng sách. CLI `run-book` và tab Graph trên trang tài liệu (worker) chạy cùng một luồng: trích, LLM đề xuất thuật ngữ (chờ người duyệt, không tự áp dụng), nạp mục đã khớp. Xem [luồng qua giao diện](../../docs/notice/document-graph-review.md).

Bộ thuật ngữ được điền trực tiếp trong tệp JSON. Dùng `graph-values.json` làm mẫu hoặc tạo tệp chỉ gồm `version` và các mục `terms` cần cập nhật. Một mục thuật ngữ gồm `id`, `kind`, `name_vi`, `name_en`, `source` và có thể kèm `synonyms`, `standard_ids` hoặc `parent`. Nếu điền `diseases`, dùng ID thuộc bảng bệnh chuẩn dùng chung.

Chạy từ thư mục `knowledge_service/`:

```bash
uv run python -m app.scripts.standard_graph init-values --file graph_seed/graph-values.json
```

Lệnh mặc định đọc `graph_seed/graph-values.json` khi bỏ `--file`. Hệ thống cập nhật theo ID và giữ các mục ngoài tệp. Bộ thuật ngữ chuyển sang bản mới trên MinIO sau khi cập nhật xong chỉ mục Qdrant. Luồng trích từ giao diện và CLI dùng bộ đang hoạt động. Bước nạp tri thức từ sách đưa nút và quan hệ phân cấp vào Neo4j. Các lệnh ngoại tuyến dưới đây phục vụ bảo trì seed và danh mục tham khảo.

```bash
uv run python -m app.scripts.build_graph_values build                                          # đổi value: sinh graph-values.json
uv run python -m app.scripts.standard_graph run-book --document-id <id>                        # sách: trích → LLM tự chọn thuật ngữ → nạp Neo4j
uv run python -m app.scripts.standard_graph rebuild                                            # graph = value + mọi assertion đã nạp
```

Không sửa tay trong Neo4j (sẽ bị ghi đè ở lần dựng sau). Candidate và assertion của từng sách nằm trong state graph của tài liệu trên MinIO (`document/<id>/`), không còn file `books/*.json`.

| File | Ai ghi | Vai trò | Git |
|---|---|---|---|
| `vocabulary.json` | người soạn | Danh sách value đã chọn: tên, đồng nghĩa, nhãn cần tra (`match`), vị trí cha (`parent`), lý do dùng ID nội bộ (`source`). Không chứa mã chuẩn. | commit |
| `scope-mvp-v1.json` | người soạn | 123 disease ID trong phạm vi (121 bệnh/thể và 2 nhóm). Tên, đồng nghĩa, MONDO và quan hệ nhóm–thể lấy từ bảng bệnh chuẩn `shared/derma_shared/data/disease_concepts.json`. Builder chỉ đọc bảng này. | commit |
| `sources/` | `build_graph_values fetch` | Mọi nguồn ngoài cùng `manifest.json` (URL và phiên bản). Cách tải từng nguồn: `sources/README.md`. | file lớn không commit; snapshot nhỏ và manifest thì commit |
| `graph-values.json` | `build_graph_values build` | **Bộ value nạp vào graph**: value kèm `standard_ids`, `source`; 123 nút Disease, kèm ICD-10 khi có ánh xạ; `sources` chép từ manifest. Không sửa tay. | commit |

Không có bản v2/v3/v4 hay file normalization riêng. Muốn sửa value thì sửa file của người soạn, chạy `build_graph_values build` rồi `standard_graph rebuild`. Giữ `id` ổn định vì cạnh của graph bệnh nhân trỏ tới `id`.

## 1. Một dòng của bảng

```json
// vocabulary.json (người soạn)
{"id": "Lesion:papule", "kind": "Lesion", "name_vi": "sẩn", "name_en": "Papule",
 "synonyms": ["nốt sần", "mụn sần", "papules"], "match": {"HPO": "Papule"}}
// graph-values.json (máy sinh) thêm:
 "standard_ids": ["HP:0200034"], "source": "HPO hp/releases/2026-09-01"
```

- `id`: khoá nghiệp vụ, không đổi. Dạng `<Loại>:<slug>`. Riêng triệu chứng/dấu hiệu khớp HPO được dùng mã HPO làm ID (`HP:0000989`).
- `name_vi`, `name_en`, `synonyms`: tên để so khớp lời kể và chữ trong sách.
- `match`: **người soạn ghi**. Đây là nhãn cần tra trong một nguồn chuẩn. Không có `match` nghĩa là nguồn chuẩn không có thuật ngữ đúng nghĩa, nên dùng ID nội bộ.
- `standard_ids`, `source`: **script ghi vào `graph-values.json`** sau khi tra. Người soạn không gõ tay mã chuẩn.
- `parent`: chỉ có ở `BodySite`, là vị trí cha (tạo cạnh `PART_OF` con → cha).
- Phần đầu `graph-values.json` có `sources`: phiên bản và URL của từng nguồn đã dùng khi tra. Phần cuối có `diseases`: 123 nút Disease với `standard_ids` (ICD-10), `icd10_source`, `icd10_match`, `parent`.

## 2. Từ thực thể đã chọn đến mã chuẩn: `build_graph_values`

Đầu vào là danh sách thực thể đã chọn trong `vocabulary.json` (bước chọn làm tay theo phạm vi bệnh trong `scope-mvp-v1.json`). Chạy từ `knowledge_service/`:

```bash
uv run python -m app.scripts.build_graph_values fetch   # một lần: tải nguồn vào sources/ (xem sources/README.md)
uv run python -m app.scripts.build_graph_values build   # offline: sinh graph-values.json
```

`build` (`app/scripts/build_graph_values.py`) đọc `manifest.json` để xác định các bản lưu dùng khi tra mã. Công cụ thực hiện các bước dưới đây. Có lỗi thì **không ghi file** và liệt kê từng lỗi. Chạy lại với cùng nguồn và cùng đầu vào cho ra đúng cùng một `graph-values.json`.

### 2.1 Nạp snapshot nguồn chuẩn (`Ontology`)

Với HPO, UBERON và MONDO, script đọc file `.obo` đã tải bằng `parse_obo`. Hàm này lấy `id`, `name`, các synonym `EXACT` (bỏ ABBREVIATION), `is_a` và cờ obsolete. Term obsolete bị loại ngay. Từ phần còn lại, script dựng chỉ mục **tên chuẩn hoá → tập mã**: `normalize_name` đưa về chữ thường, bỏ dấu, gộp ký tự không phải chữ/số. `fetch` ghi phiên bản (`data-version`) vào manifest.

### 2.2 Tra mã theo từng nguồn (`resolve`)

Mỗi dòng có `match = {nguồn: nhãn}`. **Quy tắc chung: chỉ nhận khi khớp đúng một mã**. Có 0 mã hoặc từ 2 mã trở lên thì báo lỗi; người soạn phải đổi nhãn tra hoặc bỏ `match`. Code không bao giờ tự chọn giữa nhiều ứng viên, không lấy mã cha, không dùng embedding.

| Nguồn | Áp dụng cho | Cách tra | Mã ghi vào |
|---|---|---|---|
| **HPO** `hp/releases/2026-09-01` | `Symptom`, `ClinicalSign`, `SystemicFinding`; xref của tổn thương khi HPO có đúng khái niệm (sẩn, mụn mủ, vết trợt…) | Nhãn khớp `name` hoặc synonym EXACT trong chỉ mục HPO. Ví dụ "Eosinophilia" là synonym EXACT của *Increased total eosinophil count*. | `HP:nnnnnnn`. Dòng không ghi `id` thì lấy luôn mã này làm ID (chỉ với 3 loại trên). |
| **UBERON** `2026-11-05` | `BodySite` | Như HPO. Ví dụ "hand" là synonym EXACT của *manus*, "groin" là synonym EXACT của *inguinal part of abdomen*. | `UBERON:nnnnnnn` |
| **NCBI Taxonomy** | `Pathogen` | Đọc `sources/ncbi-taxonomy.json` (kết quả `esearch db=taxonomy` với `"<tên>"[Scientific Name]` do `fetch` lưu). Tên chưa có trong snapshot thì báo chạy lại `fetch`. Nếu tên trùng nhiều bậc phân loại thì ghi truy vấn đầy đủ trong `match`, ví dụ `"Leishmania"[Scientific Name] AND genus[Rank]` (genus 5658, không lấy subgenus 38568). Virus dùng tên loài ICTV hiện hành (`Simplexvirus humanalpha1`). | `NCBITaxon:nnnn` |
| **DrugBank** qua PrimeKG | `Drug` | Tra tên (không phân biệt hoa thường) trong `sources/drugbank-drugs.csv`, file thuốc lọc từ `nodes.csv` của PrimeKG. Tên phải đúng tên DrugBank (vd "Valaciclovir", "Acetaminophen"); tên tiếng Việt và tên thương mại để ở `name_vi`/`synonyms`. | `DrugBank:DBnnnnn` |
| **MONDO** `2026-11-03` | `Disease` | Không tra theo tên. Lấy cột `mondo` của bảng bệnh chuẩn và kiểm từng mã còn trong MONDO và chưa obsolete. Lần chạy đầu bắt được `MONDO:0016767` và `MONDO:0017036` đã obsolete; hai mã này đã được xoá khỏi bảng bệnh, hai bệnh liên quan vẫn còn các mã MONDO khác. | giữ cột `mondo` |
| **ICD-10 WHO** (danh mục và ánh xạ trong bộ mapping ICD-11 2026-01) | `Disease` | Chọn **MONDO đại diện** của bệnh: mã trong cột `mondo` có tên trùng `name_en`; không có thì mã cùng số với `concept_id`. Không đọc xref của các thành viên gộp, vì node 18056 của lichen phẳng là *bullous lichen planus*. (1) Lấy xref `ICD10WHO` loại tương đương; không có thì lấy `ICD10CM`. Chỉ nhận mã có trong danh mục category ICD-10 WHO (mã CM sâu hơn WHO như L01.03 bị bỏ, không tự lên mã cha). Nếu có mã cha và con cùng lúc thì giữ mã con. (2) Không có thì dùng ánh xạ ICD-11→ICD-10 của WHO (`sources/icd10-who/`) từ cột `icd11` của bảng bệnh. Mã nào map được đều được nhận làm chuẩn; `icd10_source` ghi đường nào ra mã. | `standard_ids` chỉ chứa mã `ICD10:<mã>`. Khi không tìm được mã, danh sách rỗng và hai trường `icd10_source`, `icd10_match` để trống. |
| **ILDS glossary 2016** | `Lesion`, `Color`, `Configuration`, `Distribution` | ILDS chỉ là bảng thuật ngữ trong bài báo (doi:10.1111/bjd.14419), không cấp mã máy. Thuật ngữ được chọn theo ILDS và dịch theo cách gọi trong sách Bộ Y tế. | ID nội bộ; `source` ghi ILDS. Tổn thương nào HPO có đúng khái niệm thì vẫn có `match` HPO làm xref. |
| **Nội bộ** | Xét nghiệm (LOINC cần đăng ký và license nên chưa dùng), mức xử trí, các value không có thuật ngữ exact (nóng rát, dấu hiệu Nikolsky, nếp mũi má, mu bàn chân…) | Không tra. `source` ghi lý do dùng ID nội bộ. | không có |

### 2.3 Kiểm cả bảng (`check_table`, `build_diseases`)

Bảng được validate bằng schema `Vocabulary`/`Term` và `TermIndex`, rồi kiểm thêm:

- ID không trùng, loại node hợp lệ, không dùng tiền tố dành riêng `disease:`/`pattern:`.
- **Trùng tên nguyên dấu trong cùng loại là lỗi.** Ví dụ hai vị trí cùng tên "cánh tay" thì lời kể không thể chọn đúng một value.
- Trùng tên **chỉ khi bỏ dấu** thì chỉ cảnh báo. Hiện có một ca: "mông"/"móng" cùng thành `mong`. Lúc tra cứu, graph khớp nguyên dấu trước nên lời kể có dấu vẫn ra đúng value; lời kể gõ không dấu "mong" thì không đoán.
- Một mã chuẩn không được gắn cho hai value.
- `parent` phải là `BodySite` có trong bảng, và cây vị trí không có chu trình.

Đạt hết thì script ghi `graph-values.json` (mỗi value và mỗi bệnh một dòng để dễ duyệt bằng diff), rồi in số value theo loại × chuẩn/nội bộ. Script không sửa file đầu vào và không sửa bảng bệnh.

Bộ seed hiện có 382 value, trong đó 247 value có mã chuẩn. Lô bổ sung gồm 59 value, tra mã từ snapshot UBERON (22 vị trí), HPO (12 dấu hiệu, 10 biểu hiện toàn thân, 3 hình thái) và DrugBank qua PrimeKG (12 thuốc). Tên tiếng Việt của lô bổ sung chờ bác sĩ duyệt.

Bộ seed giữ đủ 123 nút Disease. Trong đó, 71 nút lấy mã qua tham chiếu tương đương của MONDO và 14 nút qua ánh xạ ICD-11 sang ICD-10 của WHO. 38 nút còn lại dùng mã nội bộ. Tra cứu và liên kết trong đồ thị dùng `disease:<concept_id>`.

| Loại | Chuẩn | Nội bộ | Nguồn mã |
|---|---:|---:|---|
| BodySite | 73 | 8 | UBERON |
| Lesion | 25 | 10 | HPO (xref), ILDS |
| Color / Configuration / Distribution | 0 | 20 / 18 / 16 | ILDS |
| Symptom | 10 | 4 | HPO |
| SystemicFinding | 36 | 0 | HPO |
| ClinicalSign | 38 | 25 | HPO; 21 term nội bộ đến từ bản pilot (chủ yếu tiêu chí viêm da cơ địa) |
| Pathogen | 17 | 0 | NCBI Taxonomy |
| Drug | 48 | 0 | DrugBank |
| Test / CareLevel | 0 | 16 / 4 | nội bộ |
| Loại ngoài core của bản demo (AgeGroup, Allergen, Advice…) | 0 | 14 | giữ để graph demo không mất node |

Tên tiếng Việt do người soạn ghi theo sách Bộ Y tế, **chưa có bác sĩ duyệt**. Một số term của bản pilot vẫn có `name_vi` tiếng Anh (tiêu chí viêm da cơ địa); tên Việt được đưa vào `synonyms` để vẫn khớp được.

## 3. Trích sách: `standard_graph run-book` (hoặc tab Graph ở `/admin/documents/<id>`)

Đầu vào là sách đã qua `ingest → toc → chunks`. CLI và worker chạy cùng một luồng (`DocumentGraphService`):

1. **Trích** (`run_extract`, `book_graph_extraction.py`, `extract.py::extract_unit_async`, prompt ở `prompt.py`): gom chunk liền nhau thành lô, mỗi lô một lượt gọi LLM; chỉ đưa vào prompt các bệnh có tên trong mục lục hoặc chữ của lô. Mỗi câu một mục: biểu hiện dạng `parts` (mỗi tổn thương thành một `DiseaseLesion` của cặp bệnh–tổn thương, gộp mọi câu; vị trí, triệu chứng, phân bố gắn thẳng vào bệnh), tác động dạng `exposure` (cạnh `TRIGGERED_BY`), quan hệ khác dạng `nodes/edges`. Code kiểm `chunk_id`, `disease_id`, câu trích nguyên văn, cạnh thuộc schema core; mục lỗi được gửi lại LLM một lượt sửa.
2. **Chọn thuật ngữ** (`run_suggest`, 2 vòng; job `suggest` hoặc `run-book`, không tự chạy sau extract): term không khớp đúng một value → tra vocabulary (lexical + Qdrant, gộp RRF); LLM chọn `synonym` / `compose` / `reject` / `insufficient`. Mọi đề xuất hợp lệ được nhận tự động và ghi vào vocabulary; `insufficient` để chờ.
3. **Nạp** (`publish_approved`): candidate đủ value thành assertion, MERGE vào Neo4j.

Value do LLM tạo **chưa có bác sĩ duyệt**. Chi tiết quy tắc: `docs/notice/controlled-vocabulary.md`, `docs/notice/document-graph-review.md`.

## 4. Dựng lại graph: `standard_graph rebuild`

Code: `app/scripts/standard_graph.py::rebuild`, `app/scripts/load_graph_vocabulary.py::load_values`, `app/services/standard_graph_service.py::build_release`, `publish_release`. Ghi vào graph business (`NEO4J_URL`). Chạy lại bao nhiêu lần cũng ra cùng một graph.

1. **Nạp bộ value** (`load_values`, chỉ MERGE):
   - tạo constraint `id` duy nhất cho mọi nhãn `graph*`;
   - mỗi value `MERGE (n:<kind> {id})`: node mới nhận `name`, `name_en`; node đã có giữ tên hiển thị, nhưng `synonyms`, `standard_ids`, `source` luôn theo bảng;
   - 123 nút `Disease` có `name` tiếng Việt, `name_en`, `disease_kind`, `synonyms`. `standard_ids` chứa mã ICD-10 nếu có; `icd10_source` và `icd10_match` chỉ có khi tra được mã.
   - cạnh cấu trúc mang `nguon`: `PART_OF` con → cha từ cột `parent` (`nguon='tu_vung'`, 47 cạnh), `IS_A` thể → bệnh khi cả hai trong scope (`nguon='bang_benh'`, 9 cạnh).
2. **Xoá tri thức sách cũ:** node mẫu (`DiseaseLesion`, `TestInterpretation`, `CareAdvice`) và cạnh graph–graph có `doan_trich`. Node value, node bệnh, cây vị trí và graph bệnh nhân (`Patient`, `Pt*`) không bị chạm.
3. **Publish mọi assertion đã nạp** của các sách: kiểm schema core, chặn chu trình `IS_A`/`PART_OF`; MERGE node theo `id`; MERGE cạnh theo (nguồn, quan hệ, đích), nối câu trích, tên sách, trang vào bốn mảng `doan_trich` / `sach` / `trang_goc` / `chunk_id`, bỏ trùng.

Cây vị trí được dùng ở hai chỗ: so khớp bệnh (vị trí người bệnh kể cụ thể hơn sách vẫn khớp, ví dụ "móng tay" khớp "ngón tay", "bàn tay", "chi trên") và graph bệnh nhân (nối tổn thương cũ qua quan hệ cha/con). Sau khi thêm value, chạy `uv run python -m app.scripts.renormalize_unmapped` để ghi bù các lời kể trong `graph_unmapped_terms` nay đã khớp (không gọi LLM). AI Service cache bộ value, nên cần khởi động lại để prompt intake thấy value mới.

```bash
uv run python -m app.scripts.standard_graph profile --disease-id disease:4592    # xem lại một bệnh trong graph
```

Graph dùng 12 loại node và 15 quan hệ (`schema.py`, schema v3 từ 13/12/2026). Kết quả AI chỉ là gợi ý tham khảo, không phải chẩn đoán y khoa.
