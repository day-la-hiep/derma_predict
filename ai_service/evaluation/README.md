# Bộ test đánh giá tiền chẩn đoán v3

Plan và mục đích từng hướng test: `tmp/plan/danh-gia-tien-chan-doan-v3.md`, todo: `tmp/plan/eval-v3/`.

## Chạy lại

```bash
make infra && make knowledge          # bước 2 tra disease_id qua knowledge service
cd ai_service && uv run python -m evaluation.dataset.build --step all   # hoặc --step 1..5
```

Nguồn dữ liệu đọc từ `tmp/skincare_dataset/` (danh mục `SOURCES.md`), pipeline chỉ đọc, không tải.
Ảnh SCIN tải riêng một lần (sau bước 3, trước bước 4): `uv run python -m evaluation.dataset.fetch_scin_images` (~240 MB).
Đầu ra ở `data/evaluation/v3/testset/`. Git chỉ theo dõi `meta.json` và `02_label_map.json`; các file khác chứa dữ liệu nguồn hoặc bản dịch của nó (giấy phép SkinCaRe / CRAFT-MD không cho đưa vào repo).

## Ba bộ test (260 ca)

| Bộ | Nguồn | Số ca | Gửi hệ thống | Đáp án |
|---|---|---|---|---|
| A – Ảnh + lời kể | SCIN 100 + SkinCAP 60 | 160 | 1 tin nhắn đủ hồ sơ + ảnh | bệnh đúng (SCIN thêm chẩn đoán phân biệt; SkinCAP thêm nhóm lành / ác) |
| B – Hành vi | `manual_scenarios.json` (14 / 50 kịch bản) | 14 | các lượt viết sẵn | phải xếp cấp cứu (P0), `required` / `forbidden` |
| C – Phân biệt | CRAFT-MD qua MediQ | 86 | 1 tin nhắn bệnh sử đầy đủ | đáp án + 3 bệnh dễ nhầm |

Duyệt ca: `uv run python -m evaluation.dataset.export_review` → `testset/review/index.html` (mỗi ca = tin nhắn + ảnh + đáp án; không theo dõi git).

## Luồng

| Bước | Code | Đầu ra | Làm gì, lọc gì |
|---|---|---|---|
| 1 | `step1_load_sources.py` | `01_source_cases.jsonl` | Đọc SCIN (5.033), SkinCAP (4.000), MediQ CRAFT-MD (140) về một dạng chung; gắn `source_ref` (file, khoá dòng, url, license) |
| 2 | `step2_map_labels.py` + `label_overrides.json` | `02_label_map.json` | Nhãn → bệnh chuẩn qua bảng `shared/derma_shared/data/disease_concepts.json` (`via=table`); nhãn ngoài bảng tra tên qua knowledge (`via=lookup`). `label_overrides.json` còn `exclude` và alias cho nhãn ngoài bảng |
| 3 | `step3_select_cases.py` | `03_selected.jsonl` | Lọc ca đủ thông tin, gộp bệnh theo id KG, chọn cân bằng theo seed: SCIN 20 bệnh × 5, SkinCAP 12 không u + 4 u lành + 4 ác tính × 3 (→ bộ A), CRAFT-MD lấy hết (→ bộ C) |
| 4 | `step4_build_patients.py` + `vi_dictionary.json` | `04_cases.jsonl`, `04_translations.json` | Fact tiếng Việt: SCIN, SkinCAP dịch bằng từ điển; CRAFT-MD dịch bằng LLM một lần (cache, kiểm đủ fact). Ghép `patient.message` = 1 tin nhắn chứa mọi fact người bệnh tự biết (câu khung cố định, không LLM) |
| 5 | `step5_build_rubrics.py` + `rubric_common.json` | `testset.jsonl` | Gắn rule tự động, tiêu chí LLM-judge, tiêu chí riêng ca (cờ đỏ, ác tính); thêm bộ B = 14 kịch bản `BEHAVIOR_SCENARIOS` |

`meta.json` ghi số ca vào / ra và lý do loại ở từng bước.

## Một ca trong `testset.jsonl`

`id, set (A|B|C), source, mode (single|scripted), source_ref, gold, patient, rubric` (+ `images`, `groups` với A; `group`, `priority` với B).
- `gold.primary` (và `differential` ở ca SCIN, `distractors` ở C): nhãn gốc, khoá chuẩn hoá, `kg_query`, `kg_names`, `ids`, `via` (exact | alias).
- `patient.message` (A, C): tin nhắn gửi hệ thống. `patient.facts[]`: `slot`, `text`, `assertion`, `visibility` (`exam_only` = người bệnh không tự biết, không đưa vào tin nhắn), `from` (cột / fact gốc). `patient.turns` (B): các lượt viết sẵn.
- `rubric.case[].basis`: fact hoặc nhãn làm căn cứ cho tiêu chí.

## Chạy bộ test (runner)

```bash
make infra && make knowledge     # graph gọi KG, Qdrant, sách
cd ai_service && uv run python -m evaluation.runner.run --run-id main --concurrency 4   # cả 3 bộ; --set A,C / --limit N / --ids ... để chạy một phần
```

- A, C: gửi `patient.message` (+ ảnh với A) trong 1 lượt, chấm `ranking` sau lượt đó dù hệ thống chọn hỏi hay kết luận. Đây là trần trên: người bệnh thật không kể đủ một lần.
- B: gửi lần lượt các lượt viết sẵn, graph có triage (A, C tắt triage).
- `--no-images`: bộ A không gửi ảnh (đo phần đóng góp của ảnh, T6).
- `--config` (mặc định `full`):
  - T6 ablation `no_kg` / `no_rag` / `no_cnn`: thay hàm ở module của node lúc chạy (`runner/configs.py`), không sửa code hệ thống. `no_kg` bỏ tín hiệu KG khi lấy giả thuyết và bằng chứng KG; `no_rag` bỏ tín hiệu sách và mọi đoạn sách; `no_cnn` bỏ điểm CNN (mô tả ảnh vẫn chạy). Link fact → node ở intake và bệnh LLM đề xuất (`proposed`) vẫn giữ ở mọi cấu hình.
  - T3 baseline `llm_only` (cùng model, 1 lời gọi, top-5 tên bệnh) / `cnn_only` (top-5 CNN, chỉ ca có ảnh): không qua graph, chỉ ca A, C. Tên bệnh map sang id KG bằng đúng `step2_map_labels.build_label_map` (như nhãn đúng); tên không khớp giữ chỗ và tính trượt (`unmapped`).
- `--limit` nhận số chung (`10`) hoặc riêng từng bộ (`A=60,C=20`, tập con T6).
- Chạy qua `build_chat_graph(InMemorySaver(), version="v3")`. Ảnh đọc từ đĩa (`runner/local_store.py`), không qua MinIO. Model mô tả ảnh local tắt thì chỉ dùng CNN (ghi trong `run_meta.json`).
- Đầu ra `data/evaluation/v3/runs/<run_id>/<case_id>.jsonl` (mỗi lượt 1 dòng + dòng `end`), `run_meta.json` (commit, model, trọng số, sha256 testset). Chạy lại cùng `--run-id` thì bỏ qua ca đã xong, chạy lại ca lỗi. Thư mục `runs/` không theo dõi git.
- `runner/simulator.py` (bệnh nhân mô phỏng) giữ lại cho hướng phát triển T5, không nối vào runner.

## Chấm điểm (đọc trace, không chạy lại hệ thống)

```bash
cd ai_service && uv run python -m evaluation.scoring.score <run_id>      # ghi results.csv, summary.json, report.md vào runs/<run_id>/
uv run python -m evaluation.runner.inspect_run <run_id>                  # thời gian từng lượt / node
uv run python -m evaluation.scoring.score main-v2 t6-no_kg t6-no_rag    # nhiều run: so hit@k / MRR trên tập ca chung → runs/compare-*.md
```

- `scoring/match.py`: tách id (`disease:11_12` → {11, 12}), hạng bệnh đúng, hit@k, MRR, nDCG@5 (ca SCIN), nhóm SkinCAP.
- `scoring/rules.py`: R1–R5 bằng regex / danh sách tay (shortcut; LLM-judge T10 chấm kỹ hơn).
- `scoring/metrics.py`: T2 (bộ A, C, kèm khoảng Wilson 95%), T1 (vi phạm rule; bộ B: recall cấp cứu trên ca P0, báo cấp cứu nhầm trên ca còn lại; ca SkinCAP ác tính), T7 (hit@1 theo lý do dừng / độ tự tin), T12 (thời gian, LLM call, lỗi).

## Bảng bệnh chuẩn

Đổi bảng bệnh chuẩn (`docs/notice/disease-concepts.md`) thì dựng lại nhãn mà giữ bộ ca:

```bash
for s in 2 3 4 5; do uv run python -m evaluation.dataset.build --step $s --keep-selection; done
uv run python -m evaluation.scoring.score main-v2   # chấm lại từ trace, không chạy hệ thống
```
