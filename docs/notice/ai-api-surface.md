# [Lưu ý] Phạm vi API và logic đang dùng của AI service

Controller HTTP nằm trong `app/controller/internal_controller.py` (nội bộ) và `app/controller/diagnosis_controller.py` (chẩn đoán bác sĩ); `app/main.py` đăng ký router.

Rà soát ngày 08/12/2026 từ router đã đăng ký trong `app/main.py`, DTO, hàm xử lý và consumer trong frontend, conversation, clinical, script. Không tính OpenAPI/docs là nghiệp vụ. AI hiện có 6 endpoint; cả 6 đều còn consumer.

| API | Nơi gọi | Request → hàm xử lý | Kết quả đang dùng |
|---|---|---|---|
| `POST /internal/turns` | conversation `AiClient.startTurn` | `TurnRequest` + `TurnAttachment` → `start_turn` → `run_turn` → `handle_turn` → context + chat graph | HTTP 202; nội dung/bước xử lý qua Redis Stream và callback conversation |
| `POST /internal/turns/{message_id}/cancel` | conversation `AiClient` khi dừng trả lời | path message ID → `cancel_turn` | `cancelled`; giữ nội dung đã stream khi huỷ |
| `POST /internal/extract-facts-from-description` | clinical lúc đặt lịch/chốt báo cáo | `DescriptionFactsRequest` + `KnownFact` → `extract_facts_from_description` → LLM `DescribedFacts`/`DescribedFact` → lọc dữ kiện mới | loại, nhãn, chi tiết, vị trí, khởi phát; lỗi trích lúc chốt phải báo lỗi |
| `POST /api/v1/doctor/diagnosis/predict` | FE `features/diagnosis/api.ts`, script kiểm flow | `DiagnosisInput` và schema form con → `run_diagnosis` → chuyển input graph, chuẩn hoá trường tự do (`ExtraFacts`), match/expand graph, tra sách, đối chiếu (`CandidateReviews`) | ứng viên, điểm, khớp/lệch/thiếu, giải thích, câu hỏi bổ sung, nguồn, bước chạy, cảnh báo, miễn trừ |
| `POST /api/v1/doctor/diagnosis/report` | FE sau khi chọn bệnh | `DiagnosisReportInput` → `generate_diagnosis_report` → lấy lại bệnh từ graph, tra sách, LLM `MedicalRecord`, lọc citation | bệnh đã chọn, các phần báo cáo, nguồn và miễn trừ |
| `POST /api/v1/doctor/diagnosis/classify-images` | FE khi có ảnh khám | multipart ảnh → kiểm định dạng/kích thước → `DiagnosisImage` → `classify_diagnosis_images` → CNN predictor | tên ảnh, top nhãn và confidence, cảnh báo từng ảnh |

`ExtraFact`, `ExtraFacts`, `CandidateReview`, `CandidateReviews`, `MedicalRecord`, `ExtractedEntity`, `ExtractedEntities`, `DescribedFact`, `DescribedFacts` là schema LLM thực sự gọi qua `with_structured_output`, không phải DTO thừa dù không xuất hiện trực tiếp trong OpenAPI. Các trường form còn được đưa vào prompt sinh báo cáo; không xoá chỉ vì không tham gia tính điểm graph.

## Phần đã dọn

- Bỏ `Corpus`/`DOCUMENT_CORPUS` và module `hybrid_retrieval/corpus.py`: hiện chỉ tra sách, không còn nhánh ca tham khảo.
- Bỏ schema nội bộ `HybridResult` và các field không ai đọc: query BM25, notes, kết quả từng nhánh, candidates trước rerank, cờ reranked. `run_hybrid` trả danh sách chunk đã xếp hạng mà chat thực sự dùng.
- Bỏ các callback tuỳ chọn semantic/BM25/entities/graph không có consumer; pipeline gọi thẳng client và hàm trích thực thể.
- Bỏ `_id`/`via_graph` trong kết quả nội bộ vì chat không đọc; giữ `_passage` để rerank.
- Bỏ `fallback_top` và hằng dành chỗ cho KG cũ: graph hiện trả chunk sách, hàm này không có nơi gọi.
- Bỏ tham số `corpus`, `eq` không dùng trong client tìm kiếm của AI; vẫn gửi đúng corpus `document` và filter rỗng sang knowledge.
- Bỏ `AGENT_DEFAULT_MODEL_ID` không có consumer và tham số model tuỳ chọn không ai truyền của hàm trích mô tả.

Khi một nhánh retrieval hoặc bước trích thực thể lỗi, vẫn ghi log và dùng các nhánh còn lại. Khi rerank không dùng được, giữ thứ tự RRF. Không thay đổi dữ liệu, cơ chế checkpoint, citation hoặc miễn trừ y khoa.

## Tổ chức các luồng AI

Các luồng nằm chung trong `ai_service/app/flows/`:

- `chat.py`: chat LangGraph, giữ streaming và checkpoint; hàm vào `build_chat_graph`, node `answer_question`.
- `prediction.py`: dự đoán theo thông số khám; hàm vào `run_diagnosis`.
- `report.py`: sinh báo cáo theo bệnh bác sĩ chọn; hàm vào `generate_diagnosis_report`.
- `images.py`: phân loại ảnh khám; `description_facts.py`: trích dữ kiện từ mô tả.

Trong ba file chính, import và hằng số ở đầu, hàm điều phối trước, hàm phụ trợ phía dưới. Format bằng Ruff với `line-length = 120` trong `ai_service/pyproject.toml`.

Prompt ba luồng chính nằm trong `app/prompt/{chat,prediction,report}_prompt.py`. Schema LLM dự đoán/báo cáo nằm trong `app/dto/{normalized_facts,candidate_reviews,medical_record}.py`. `app/common/evidence.py` giữ việc lọc citation và đánh số nguồn dùng chung; prediction và report không import chat graph. Thư mục `graph/`, `reasoning/` cũ không còn được dùng.

Chat vẫn là LangGraph có checkpoint; prediction/report là các lần gọi độc lập. Gom thư mục không đổi chúng thành graph, không thêm checkpoint cho dự đoán/báo cáo.
