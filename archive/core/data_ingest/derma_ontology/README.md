/# derma_ontology — ICD-11 chương 14 + MONDO (cầu nối) để liên kết DermO / DermLex với PrimeKG

Nguồn cho pipeline liên kết ontology da liễu (đề xuất: `tmp/plan/tien-chan-doan-v3/07-pipeline-lien-ket-ontology.md`): xác định bệnh da liễu trên PrimeKG và gom mã / tên / synonym thống nhất. `input/` không commit (gitignore `data_ingest/*/input/`), tải lại bằng lệnh bên dưới.

| Nguồn | File (`input/`) | Phiên bản | URL | Giấy phép |
|---|---|---|---|---|
| MONDO | `mondo/mondo.obo` (~53 MB) | `releases/2026-11-03` | https://purl.obolibrary.org/obo/mondo.obo | CC BY 4.0 |
| ICD-11 MMS (bảng) | `icd11/2026-01/SimpleTabulation-ICD-11-MMS-en.zip` → `simple_tabulation/` (`.txt` tab, `.xlsx`, `readme.txt`) | 2026 Jan 17 | https://icdcdn.who.int/static/releasefiles/2026-01/SimpleTabulation-ICD-11-MMS-en.zip | WHO, CC BY-ND 3.0 IGO (dùng nội bộ, không sửa nội dung) |
| ICD-10 ↔ ICD-11 | `icd11/2026-01/mapping.zip` → `mapping/` (`10To11MapToOneCategory.txt`, `11To10MapToOneCategory.txt`, bản foundation…) | 2026-01 | https://icdcdn.who.int/static/releasefiles/2026-01/mapping.zip | như trên |
| DermO | dùng `../dermo/input/dermatology.obo` (đã có) | — | — | — |
| DermLex | `dermlex/dermlex_v1_0.owl` (1,7 MB, OWL kiểu RadLex) | 1.0 (ngừng cập nhật từ 2009) | https://bioportal.bioontology.org/ontologies/DERMLEX (cần tài khoản BioPortal; tải tay) | AAD DermLex License (04/2009): tải miễn phí, có điều khoản phân phối lại — không commit |

## Số liệu nhanh (đếm 2026-11-14)
- ICD-11 chương 14 (`ChapterNo = 14`, "Diseases of the skin"): 863 mục = 1 chapter + 77 block + **785 category có mã** (EA00…). Cột `Parent` cho cây; `Foundation URI` là khoá ổn định.
- Ánh xạ 10→11 (một category): 408 dòng có mã ICD-10 chương L.
- MONDO: xref `icd11.foundation` 4.637, `DOID` 12.091, `OMIM` 10.176, `SCTID` (SNOMED) 9.171, `ICD10CM` 2.205, `UMLS` 21.670; hậu duệ của "skin disease" (MONDO:0005093) theo `is_a`: **1.445**.

### DermLex (`dermlex_v1_0.owl`)
- Mỗi thuật ngữ là một `radlex_metaclass` mã `RID…` (6.101 mã, `RID0`…`RID19173`), có `Preferred_Name` (chữ IN HOA) và cây qua `Is_A` / `rdfs:subClassOf`; gốc `RID1` "DermLex term".
- File **không có** synonym, định nghĩa, `SNOMED_ID`, `UMLS_ID` (thuộc tính khai báo nhưng không dùng) → chỉ đóng góp tên chuẩn + cây phân loại.
- **Mã `RID` khác mã `DERMLEX:` trong xref DermO** (vd "ICHTHYOSIS VULGARIS" là `RID15393` ở đây, `DERMLEX:3017` trong DermO) → nối DermLex ↔ DermO bằng **tên** (so khớp không phân biệt hoa thường), không bằng mã.

## Tải lại
```bash
D=archive/core/data_ingest/derma_ontology/input
mkdir -p $D/mondo $D/icd11/2026-01
curl -sSL -o $D/mondo/mondo.obo https://purl.obolibrary.org/obo/mondo.obo
curl -sSL -o $D/icd11/2026-01/SimpleTabulation-ICD-11-MMS-en.zip https://icdcdn.who.int/static/releasefiles/2026-01/SimpleTabulation-ICD-11-MMS-en.zip
curl -sSL -o $D/icd11/2026-01/mapping.zip https://icdcdn.who.int/static/releasefiles/2026-01/mapping.zip
unzip -o $D/icd11/2026-01/SimpleTabulation-ICD-11-MMS-en.zip -d $D/icd11/2026-01/simple_tabulation
unzip -o $D/icd11/2026-01/mapping.zip -d $D/icd11/2026-01/mapping
```
Bản ICD-11 mới hơn: đổi `2026-01` theo thư mục phát hành của WHO (`releasefiles/<YYYY-MM>/`).

DermLex: đăng nhập BioPortal, tải file OWL ở trang ontology (hoặc `https://data.bioontology.org/ontologies/DERMLEX/download?apikey=<key>`), đặt vào `input/dermlex/dermlex_v1_0.owl`.

## Script
`make build-derma-ontology` (= `knowledge_service/app/scripts/build_derma_ontology.py`; code ở knowledge_service vì `archive/core` đóng băng). Mặc định **dry-run**: đọc 4 nguồn + node bệnh PrimeKG (chỉ đọc), xuất vào `output/` (gitignore) `crosswalk.jsonl`, `derma_nodes.jsonl`, `report.md`. `ARGS=--apply`: gỡ `:Derma` cũ rồi gắn lại cho node bệnh PrimeKG (`derma_sources`, `derma_icd11`, `derma_dermo`, `derma_version`) — chỉ thêm label / thuộc tính.

Quy tắc: bằng chứng **mạnh** = ICD-11 (chương 14 + mục chương khác mà ánh xạ 11→10 rơi vào nhóm mã da: L, B00–B09, B35–B37, B85–B88, C43–C44, D22–D23, A30, A46, A50–A64) · DermO (trừ 2 term gốc; term **chỉ** thuộc nhánh "metabolic or systemic disease" hoặc "disorder caused by infections…" là trung bình) · hậu duệ MONDO "skin disease". **Trung bình** = DermLex nhánh bệnh (nối bằng tên) · DermO nhánh toàn thân / nhiễm trùng. Loại tay: `MANUAL_EXCLUDE` (leptospirosis). Chỉ dùng xref MONDO loại tương đương; qua ICD-10 thử cả mã con và mã nhóm; bỏ synonym MONDO loại ABBREVIATION ("face", "arms" khớp nhầm từ thường).

**Đã áp dụng vào Neo4j dev 2026-11-15: 1.701 node `:Derma`** / 17.080 (sau khi bỏ synonym viết tắt của MONDO). QA 18/18 (giữ psoriasis, PRP, PUPPP, atopic dermatitis, scabies, SJS, cutaneous lupus, BCC, melanoma, impetigo, herpes zoster, cellulitis; loại gout, urate nephropathy, hyperuricemia, tularemia, leptospirosis, chikungunya). 65 bệnh Bộ Y tế: tìm được node 52, `:Derma` 48 (không gắn: Raynaud, gonorrhea, genital herpes, một node atopic dermatitis gộp). Agent v3 (`rank_diseases(..., derma_only=True)`) chỉ lấy ứng viên `:Derma`; tab bác sĩ không đổi.

## Lưu ý
- MONDO bản hiện tại mới hơn MONDO mà PrimeKG dùng: id lỗi thời xử lý bằng `replaced_by`.
- Còn node lấn ranh qua DermO (vd "exercise-induced anaphylaxis", "cannabinoid hyperemesis syndrome") và hội chứng di truyền có biểu hiện da nhỏ qua cây MONDO; cần rà nếu dùng để lọc cứng.
- `:DermConcept` chưa nạp (chỉ có trong `crosswalk.jsonl`); chạy lại `--apply` sau mỗi lần cập nhật nguồn.

## Dùng sách làm ưu tiên khi xếp hạng (2026-11-15)
`make tag-chunk-diseases` giờ gắn bệnh cho chunk bằng tên node PrimeKG + tên và synonym EXACT của MONDO (bỏ dấu, bỏ "'s", bỏ synonym viết tắt, bỏ tên chung), rồi ghi `book_mentions` (số chunk nhắc tới) lên node bệnh trong Neo4j. Agent v3 gọi `rank_diseases(derma_only=True, book_prior=True)`: bệnh được nhắc < 3 đoạn bị ×0.5. Thứ tự khi cập nhật: `make build-derma-ontology ARGS=--apply` → `make tag-chunk-diseases`.
