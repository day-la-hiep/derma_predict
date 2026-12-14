# Chấm điểm vị trí khi gợi ý bệnh

Code: `knowledge_service/app/services/core_prediction_service.py`.

## Quy tắc

- Vị trí người bệnh kể được tra cả vị trí cha theo `PART_OF`, nhưng với mỗi bệnh chỉ tính **một lần**, ở node sát nhất mà bệnh có.
- Dữ kiện phủ định ("không bị ở lòng bàn tay") không leo lên vị trí cha.
- Trọng số IDF của vị trí cha đếm cả bệnh chỉ có vị trí con, nên cha không bao giờ nặng hơn con.

**Vì sao:** trước 11/12/2026 một lời "lòng bàn chân" được cộng cho cả bàn chân, chi dưới, các chi, và cha còn nặng hơn con.

## Dễ hiểu nhầm

- Cổng `MIN_SPECIFICITY = 2.0` được chọn tay khi vị trí cha còn nặng. Sau thay đổi, ca chỉ có ít dữ kiện chung có thể **không ra gợi ý nào** (75 ca PMC: 1 ca → 5 ca).
- Đây là sửa lỗi logic, không phải cải thiện độ chính xác. 75 ca PMC (chỉ đồ thị): top-1 34 → 37, top-3 49 → 48, top-10 59 → 58.
- Kết quả lần chạy sau: `experiments/evaluation/diagnosis/pmc_75/ket_qua_graph_vi_tri.json`.
