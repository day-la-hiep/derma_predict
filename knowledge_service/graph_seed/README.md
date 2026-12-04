# Bộ value và graph chuẩn của graph

Graph dùng bộ seed `graph-values.json` và `books/*.json` cùng các candidate đã nạp qua trang quản trị tài liệu. Luồng CLI bên dưới lưu kết quả vào file. Tab Graph trên trang tài liệu dùng worker để trích, duyệt thuật ngữ và nạp tự động. Xem [luồng qua giao diện](../../docs/notice/document-graph-review.md).

Bộ thuật ngữ được điền trực tiếp trong tệp JSON. Dùng `graph-values.json` làm mẫu hoặc tạo tệp chỉ gồm `version` và các mục `terms` cần cập nhật. Một mục thuật ngữ gồm `id`, `kind`, `name_vi`, `name_en`, `source` và có thể kèm `synonyms`, `standard_ids` hoặc `parent`. Nếu điền `diseases`, dùng ID thuộc bảng bệnh chuẩn dùng chung.

Chạy từ thư mục `knowledge_service/`:

```bash
uv run python -m app.scripts.standard_graph init-values --file graph_seed/graph-values.json
```

Lệnh mặc định đọc `graph_seed/graph-values.json` khi bỏ `--file`. Hệ thống cập nhật theo ID và giữ các mục ngoài tệp. Bộ thuật ngữ chuyển sang bản mới trên MinIO sau khi cập nhật xong chỉ mục Qdrant. Luồng trích từ giao diện và CLI dùng bộ đang hoạt động. Bước nạp tri thức từ sách đưa nút và quan hệ phân cấp vào Neo4j. Các lệnh ngoại tuyến dưới đây phục vụ bảo trì seed và danh mục tham khảo.

```bash
uv run python -m app.scripts.build_graph_values build                                          # đổi value: sinh graph-values.json
uv run python -m app.scripts.standard_graph extract --document-id <id> --out graph_seed/books/byt.json  # sách → candidate
#   duyệt: đổi "decision" của mục sai thành "rejected"
uv run python -m app.scripts.standard_graph group                                              # gom mẫu theo thể/giai đoạn, loại mục sai → presentation-groups.json
uv run python -m app.scripts.standard_graph rebuild                                            # graph = value + mọi sách đã duyệt + nhóm
```

Muốn sửa graph thì sửa file ở đây rồi `rebuild`; không sửa tay trong Neo4j (sẽ bị ghi đè ở lần dựng sau). Lịch sử thay đổi graph là lịch sử git của thư mục này.

| File | Ai ghi | Vai trò | Git |
|---|---|---|---|
| `vocabulary.json` | người soạn | Danh sách value đã chọn: tên, đồng nghĩa, nhãn cần tra (`match`), vị trí cha (`parent`), lý do dùng ID nội bộ (`source`). Không chứa mã chuẩn. | commit |
| `scope-mvp-v1.json` | người soạn | 123 disease ID trong phạm vi (121 bệnh/thể và 2 nhóm). Tên, đồng nghĩa, MONDO và quan hệ nhóm–thể lấy từ bảng bệnh chuẩn `shared/derma_shared/data/disease_concepts.json`. Builder chỉ đọc bảng này. | commit |
| `sources/` | `build_graph_values fetch` | Mọi nguồn ngoài cùng `manifest.json` (URL và phiên bản). Cách tải từng nguồn: `sources/README.md`. | file lớn không commit; snapshot nhỏ và manifest thì commit |
| `graph-values.json` | `build_graph_values build` | **Bộ value nạp vào graph**: value kèm `standard_ids`, `source`; 123 nút Disease, kèm ICD-10 khi có ánh xạ; `sources` chép từ manifest. Không sửa tay. | commit |
| `presentation-groups.json` | `standard_graph group`, người duyệt sửa | Mỗi bệnh: nhóm *(thể, giai đoạn)* → id candidate, và mục bị loại kèm lý do (`by`: code / llm). `rebuild` dựng một `Presentation` mỗi nhóm, bỏ mục bị loại. | commit |
| `books/<sách>.json` | `standard_graph extract`, người duyệt sửa `decision` | Candidate trích từ một sách (câu trích, trang, bệnh, nodes/edges) cùng quyết định duyệt. **Nguồn sự thật của tri thức sách.** | commit |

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

## 3. Chuyển sách thành candidate: `standard_graph extract`

Đầu vào là sách đã qua `ingest → toc → chunks` của pipeline tài liệu (`/admin/documents`); lệnh đọc `chunks.jsonl` trong MinIO. Chạy thử với vài lô rải đều khắp sách bằng `--limit-calls 4`.

Code: `app/services/book_graph_extraction.py::extract_book` chia lô và gọi async, `app/pipeline/standard_graph/extract.py::extract_unit_async` trích từng lô, prompt ở `app/pipeline/standard_graph/prompt.py`.

1. Gom chunk liền nhau thành lô (mặc định 3 chunk, không vượt ranh giới mục nhỏ nhất của mục lục). API mặc định chạy 8 lô async đồng thời, CLI mặc định 4 lô.
2. Chỉ đưa vào prompt những bệnh có tên (Việt, Anh hoặc đồng nghĩa) xuất hiện trong mục lục hoặc chữ của lô. Lô không nhắc bệnh nào trong scope thì bỏ qua, không gọi LLM.
3. Mỗi lô là **một lượt gọi LLM**. Đầu vào: đường dẫn mục lục, các chunk kèm `chunk_id`, danh sách bệnh ở bước 2, bộ value gọn theo loại (chỉ tên và đồng nghĩa). System prompt có quy tắc trích, nghĩa của 27 quan hệ core (đầu mút sinh từ `CORE_RELATIONS`) và hai định dạng đầu ra: biểu hiện dạng `parts`, quan hệ khác dạng `nodes/edges`. Mỗi mục tự nêu `disease_id`, `chunk_id`, câu trích `quote`.
4. Code kiểm từng mục, không tin LLM:
   - `chunk_id` thuộc lô, `disease_id` thuộc danh sách của lô;
   - câu trích có nguyên văn trong đúng chunk; cạnh thuộc schema core (`resolve_graph_candidate`);
   - loại của thuật ngữ lấy theo bộ value: "rải rác" là phân bố dù LLM ghi là hình dạng; "sốt" là biểu hiện toàn thân nên được tách khỏi `parts` thành cạnh `HAS_SYSTEMIC_FINDING`. `polarity` được đặt vào cạnh `HAS_*`;
   - thuật ngữ không khớp đúng một value → `unresolved`.
5. Có mục lỗi thì gửi lại lỗi cho LLM **một lượt sửa**.
6. Lô lỗi LLM (quá thời hạn mỗi lượt gọi, mặc định 75 giây, sau khi đã thử lại) được ghi vào `failed_units`; các lô khác chạy tiếp.

**File `books/<sách>.json`** gồm `book` (tài liệu, object MinIO, SHA-256 của `chunks.jsonl`), `model`, `reviewer` và `candidates`. Mỗi candidate có:
- `status`: `candidate` (dùng được), `unresolved` (thiếu value), `invalid` (bị loại, kèm `error`);
- `source`: sách, `chunk_id`, mục, trang, `disease_id`;
- `quote`, `nodes`, `edges`;
- `id`: băm nội dung;
- `decision`: candidate hợp lệ mặc định `approved`, còn lại `pending`.

**Duyệt:** ghi `reviewer` ở đầu file, đổi `decision` của mục sai thành `rejected` (xem bằng git diff). Chỉ được sửa `decision` và `reviewer`; nội dung bị sửa thì `id` không còn khớp và `rebuild` từ chối.

**Thuật ngữ thiếu:** gom `unresolved`, thêm vào `vocabulary.json`, chạy `build_graph_values build`, rồi `extract` lại sách đó. Candidate không đổi nội dung giữ nguyên `id`, nên quyết định cũ có thể chép sang file mới theo `id`.

## 3b. Term ngoài bộ value: `suggest` → duyệt → `apply`

Term LLM trích được mà không khớp đúng một value thì candidate có `status: "unresolved"` (giữ `draft`, `term_en`). Không có gì ngoài bộ value đi vào graph; muốn nhận thì mở rộng bộ value:

```bash
uv run python -m app.scripts.build_graph_values catalog       # một lần: HPO (nhánh HP:0000118), UBERON (vùng cơ thể + pheno_slim), DrugBank → sources/catalog.jsonl
uv run python -m app.scripts.standard_graph index-terms       # embed value đang có + HPO/UBERON vào Qdrant derma_graph_terms (chỉ dòng mới/đổi chữ)
uv run python -m app.scripts.standard_graph suggest --book graph_seed/books/x.json --out graph_seed/books/x-suggestions.json
#   duyệt: đổi "accept" thành true, sửa action/target/name_vi nếu cần
uv run python -m app.scripts.standard_graph apply --book graph_seed/books/x.json --suggestions graph_seed/books/x-suggestions.json
uv run python -m app.scripts.standard_graph rebuild
```

- `suggest` gom mention cùng loại trùng chữ hoặc trùng `term_en` thành cụm, tìm ứng viên bằng exact + fuzzy (`difflib`) + semantic (Qdrant), gộp RRF lấy top 5, rồi một lượt LLM chọn `synonym` / `new` / `specialize` (chỉ BodySite) / `compose` / `reject`. Không tự accept.
- `apply` ghi `vocabulary.json` chỉ khi `build_graph_values build` đạt trên bản nháp, cập nhật Qdrant, rồi chạy lại `resolve_graph_candidate` trên `draft` đã lưu (không gọi LLM). Mục khớp đủ thành `candidate`, `decision: approved`.
- Value mới có `code` thì vào `match` để build tra mã như dòng do người soạn viết; trùng mã hoặc trùng tên tiếng Anh giữa các cụm thì gộp thành một value.

## 4. Dựng lại graph: `standard_graph rebuild`

Code: `app/scripts/standard_graph.py::rebuild`, `app/scripts/load_graph_vocabulary.py::load_values`, `app/services/standard_graph_service.py::build_release`, `publish_release`. Ghi vào graph business (`NEO4J_URL`). Chạy lại bao nhiêu lần cũng ra cùng một graph.

1. **Nạp bộ value** (`load_values`, chỉ MERGE):
   - tạo constraint `id` duy nhất cho mọi nhãn `graph*`;
   - mỗi value `MERGE (n:<kind> {id})`: node mới nhận `name`, `name_en`; node đã có giữ tên hiển thị, nhưng `synonyms`, `standard_ids`, `source` luôn theo bảng;
   - 123 nút `Disease` có `name` tiếng Việt, `name_en`, `disease_kind`, `synonyms`. `standard_ids` chứa mã ICD-10 nếu có; `icd10_source` và `icd10_match` chỉ có khi tra được mã.
   - cạnh cấu trúc mang `nguon`: `PART_OF` con → cha từ cột `parent` (`nguon='tu_vung'`, 47 cạnh), `IS_A` thể → bệnh khi cả hai trong scope (`nguon='bang_benh'`, 9 cạnh).
2. **Xoá tri thức sách cũ:** node mẫu (`Presentation`, `Context`, `CriteriaSet`, `Contrast`, `TriggerPattern`, `TestInterpretation`) và cạnh graph–graph có `doan_trich`. Node value, node bệnh, cây vị trí và graph bệnh nhân (`Patient`, `Pt*`) không bị chạm.
3. **Publish mọi candidate `approved`** trong `books/*.json`: kiểm schema core, chặn hai claim trái `polarity` và chu trình `IS_A`/`PART_OF`/`EVOLVES_TO`; MERGE node theo `id`; MERGE cạnh theo (nguồn, quan hệ, đích), nối câu trích, tên sách, trang vào ba mảng `doan_trich` / `sach` / `trang_goc`, bỏ trùng.

Cây vị trí được dùng ở hai chỗ: so khớp bệnh (vị trí người bệnh kể cụ thể hơn sách vẫn khớp, ví dụ "móng tay" khớp "ngón tay", "bàn tay", "chi trên") và graph bệnh nhân (nối tổn thương cũ qua quan hệ cha/con). Sau khi thêm value, chạy `uv run python -m app.scripts.renormalize_unmapped` để ghi bù các lời kể trong `graph_unmapped_terms` nay đã khớp (không gọi LLM). AI Service cache bộ value, nên cần khởi động lại để prompt intake thấy value mới.

```bash
uv run python -m app.scripts.standard_graph profile --disease-id disease:4592    # xem lại một bệnh trong graph
```

Graph dùng đúng 19 loại node và 27 quan hệ core. Kết quả AI chỉ là gợi ý tham khảo, không phải chẩn đoán y khoa.
