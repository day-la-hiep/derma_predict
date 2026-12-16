# Đánh giá bộ PMC v2

- Bộ hiện tại được chọn theo kết quả CNN và có thay ca đúng/sai theo yêu cầu. Không dùng tỷ lệ trên bộ này làm ước lượng độ chính xác độc lập hay khả năng tổng quát hóa.
- Script chọn ảnh PMC mới chấm TTA (ảnh nguyên, vùng giữa, ảnh lật) trên vùng ảnh trước nén, rồi lưu JPEG quality=92. Chấm lại JPEG có thể đổi hạng; phải ghi rõ ảnh đầu vào và cách gộp khi báo số.
- Lượt 13/12/2026: 74 ca; CNN một lượt trên ảnh đóng gói top-1 33, top-3 48; graph top-1 34, top-3 41. CNN nguồn trước nén/TTA là 38 và 49; TTA trên JPEG là 34 và 48.
- Graph dùng 46 ca có facts lưu sẵn và 28 ca có mô tả mới trích bằng LLM từ XML. Một số bài thiếu mô tả hoặc hình ở thời điểm điều trị. Chưa có người duyệt 28 bản trích; chỉ dùng như kết quả thử.
- Chi tiết và đầu vào cố định: `experiments/evaluation/diagnosis/pmc_75/ket_qua_test_bo_v2.md` (experiments không theo dõi git). Không sửa graph hoặc thuật ngữ theo các ca này để cải thiện số đánh giá.
- Kết quả AI chỉ là gợi ý hỗ trợ, không phải chẩn đoán y khoa.

## Kết hợp CNN và graph

- Cấu hình hệ thống gộp ảnh theo max mỗi lớp: CNN 32/49, graph 34/41, kết hợp 46/52 (top-1/top-3, n=74). Tỷ trọng graph 0,5; chỉ thêm bệnh ngoài graph từ 3 nhãn CNN đầu.
- Lượt CNN trước dùng mean qua ảnh: 33/48; kết hợp cùng mean là 47/50. Phải giữ cùng cách gộp khi so các cấu hình, không ghép số mean/max thành một bảng không chú thích.

## Đồ thị schema v3 (14/12/2026)

Cùng 74 ca, cùng facts, cùng ảnh, cùng cách gộp; chỉ đổi đồ thị. Kết quả: `ket_qua_graph_test_bo_v3b.json`, `ket_qua_cnn_graph_test_bo_v3b.json`.

| Đồ thị | Graph top-1/top-3 | CNN + Graph (max) | CNN + Graph (mean) |
|---|---|---|---|
| v2 (schema cũ, bộ 1.445 thuật ngữ) | 34 / 41 | 46 / 52 | 47 / 50 |
| v3 lượt 13/12 (synonym/compose tự áp) | 26 / 38 | 38 / 46 | 37 / 47 |
| v3 lượt 14/12 (new kèm cha, bỏ compose, khớp theo cây) | 36 / 45 | 48 / 59 | 50 / 59 |

- Lượt 13/12 tụt vì cả câu bị giữ khi một cụm chưa khớp, và vì đồng nghĩa / ghép sai nghĩa (xem `controlled-vocabulary.md`).
- Thứ tự sách ảnh hưởng kết quả: câu lỗi "thuật ngữ không có trong câu trích" (sách viết "Sần", LLM ghi "sẩn") chỉ hết lỗi khi bộ thuật ngữ đã có đồng nghĩa. Từ 14/12 `recheck_unresolved` đối chiếu lại cả câu lỗi; trước đó lichen phẳng mất các câu tả sẩn (top-3 0/10 → 4/10 sau khi sửa).
- Vẫn là bộ thử chọn theo CNN, không phải ước lượng độc lập. Không tinh chỉnh đồ thị theo các ca này.
- Các file `ket_qua_*.json` đi kèm bộ test là kết quả của **graph v2** (34/41; ghép 46/52 và 47/50). Chạy lại trên đồ thị v3 hiện tại ra 36/45 (ghép 48/59 max, 50/59 mean) — đúng bảng trên. Đừng coi file trong bộ test là "kết quả đúng" để đối chiếu khi đồ thị đã đổi, và đừng dùng `deploy/internal_data/neo4j-kb` trong repo: đó là schema v1, cho 0 ứng viên. Backup Neo4j đúng schema nằm ở `internal_data/`.
- Mục 5.5 và Phụ lục B của báo cáo dùng bộ 74 ca này (graph v3). Bảng ở phụ lục sinh từ `facts_test_bo_v2.json` cộng kết quả chạy lại, không chép tay; đổi đồ thị thì phải sinh lại phụ lục, nếu không hạng trong phụ lục sẽ lệch bảng 5.7/5.8.
- Hạt cơm thấp trên đồ thị không phải do thiếu bệnh mà do hồ sơ từ vựng mỏng: chỉ 3 tổn thương (`Sẩn`, `chấm đen`, `mô màu trắng`); các từ mô tả trong ca (`sùi`, `Dạng sùi`, `Tăng sừng`, `Sừng hoá`, `Cục`, `Mảng`, `Vảy da`) hoặc không có trong đồ thị, hoặc nối sang bệnh khác, không nối tới hạt cơm. 10 ca chỉ khớp qua vị trí/triệu chứng phổ thông (đặc hiệu 0,3–1,9) nên 7 ca bị cổng `MIN_SPECIFICITY = 2.0` loại, 1 ca đủ cổng (`Màu da` 2,2) nhưng điểm thấp bị `TOP_K = 10` cắt; chỉ 2 ca vào danh sách, 1 ca hạng 1. Xem `knowledge_service/app/services/core_prediction_service.py`.
