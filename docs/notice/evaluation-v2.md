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
