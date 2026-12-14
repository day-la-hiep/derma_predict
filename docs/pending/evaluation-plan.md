# [Pending] Làm lại từ chuẩn hoá thuật ngữ đến đánh giá

Lập ngày 11/12/2026. Phạm vi: **8 bệnh** (vảy nến, viêm da cơ địa, trứng cá, ghẻ, lichen phẳng, bạch biến, nấm Candida, hạt cơm) và **3 sách**. Không đổi schema đồ thị (giữ `Presentation`).

## Nguyên tắc

- 75 ca PMC đã được dùng để tìm lỗi, nên từ nay là **bộ phát triển**. Số cuối lấy từ **bộ ca mới**, chạy một lần sau khi đóng băng.
- Thuật ngữ và luật trích chỉ sửa theo **ba sách**, không theo ca test.
- Dựng đồ thị mới trên Neo4j riêng; đồ thị đang dùng giữ tới khi bản mới đạt.

## Các bước

| # | Việc | Đầu ra / xong khi | Ai | Mức |
|---|---|---|---|---|
| 0 | Sao lưu Neo4j, bản trích; commit code hiện tại; chốt phạm vi | Khôi phục thử được | Claude, bạn duyệt commit | Bắt buộc |
| 1 | Thu **bộ ca mới** cho 8 bệnh (khoảng 5 ca/bệnh), niêm phong, chưa chạy | File ca kèm nguồn | Bạn, Claude hỗ trợ tìm | Bắt buộc |
| 2 | Sửa dấu OCR (`experiments/ocr_fix`) cho sách Bộ Y tế và Huế | Chữ đã sửa, soi mẫu 50 chỗ đổi | Claude | Bắt buộc |
| 3 | Chuẩn hoá thuật ngữ cho 8 bệnh: gộp trùng, tách cụm ghép, thêm thuật ngữ sách có mà bộ thiếu (vd đa giác, tím hoa cà, mạng lưới Wickham) | Bảng thay đổi được duyệt; không còn cách gọi thuộc hai thuật ngữ | Claude lập, bạn / bác sĩ duyệt | Bắt buộc |
| 4 | Thêm luật chặn mục chẩn đoán phân biệt ở bước kiểm | Test qua | Claude | Bắt buộc |
| 5 | Trích lại các đoạn của 8 bệnh bằng LLM (**tốn tiền, xin phép trước khi chạy**) | Bản trích mới | Claude chạy | Nên |
| 6 | Kiểm, khớp thuật ngữ, nạp Neo4j mới | Đồ thị mới | Claude | Bắt buộc |
| 7 | Đánh giá cơ sở tri thức (xem dưới) | 3 bảng | Bạn chấm, Claude tổng hợp | Bắt buộc |
| 8 | Mã hoá lại 75 ca theo bộ thuật ngữ mới; chỉnh cách chấm trên bộ này | Luật chấm được chốt | Claude | Bắt buộc |
| 9 | Đóng băng, mã hoá bộ ca mới, chạy **một lần** | Số cuối | Claude | Bắt buộc |
| 10 | So CNN / đồ thị / kết hợp trên các ca có ảnh | Bảng ba cột | Claude | Nếu kịp |
| 11 | Viết mục đánh giá chương 4, 5; sửa Mở đầu | Biên dịch được | Claude, bạn duyệt | Bắt buộc |

## Đánh giá cơ sở tri thức (bước 7)

1. **Trích xuất:** số câu qua kiểm / chờ khớp / bị loại, theo bệnh và sách.
2. **Độ đúng:** lấy ngẫu nhiên 100 assertion, chấm: đúng / sai bệnh / sai đặc điểm / thiếu ý.
3. **Độ đủ:** với mỗi bệnh, liệt kê đặc điểm điển hình từ sách **trước khi xem đồ thị**, rồi đếm số đặc điểm có trên đồ thị.

## Đánh giá gợi ý bệnh (bước 8–10)

- Top-1, top-3, top-10, số ca không ra gợi ý; kèm khoảng tin cậy và mốc đoán ngẫu nhiên.
- Tách theo bệnh có 3 sách và bệnh có 1 sách.
- Bước 10 chỉ kết luận "kết hợp tốt hơn" khi cả ba cột chạy trên cùng bộ ca.

## Nếu thiếu thời gian

Bỏ theo thứ tự: bước 10, bước 5 (chỉ kiểm lại bản trích cũ, ghi rõ), phần độ đủ của bước 7. Giữ bước 1 và phần độ đúng của bước 7.

## Chưa biết

- Hạn nộp, và có bác sĩ duyệt thuật ngữ / chấm assertion hay không.
- Bao nhiêu ca PMC có ảnh dùng được cho bước 10.
- Chi phí trích lại bằng LLM.

## Đã chạy thử: ảnh cho 75 ca (2026-12-11)

Script `5_tai_anh.py` → `6_bang_anh.py` → `7_cat_anh.py` (quy tắc chọn ghi ở đầu file) → `8_chay_cnn.py`
trong `experiments/evaluation/diagnosis/pmc_75/` (thư mục này không theo dõi git).

- 52/75 ca có ảnh lâm sàng dùng được (12 bài không truy cập mở, còn lại không có ảnh phù hợp); 114 ảnh cắt.
- efficientnet-b0, ảnh gốc → ảnh cắt: top1 11 → 13, top3 19 → 20, top5 22 → 32.
- Đồ thị trên cùng 52 ca: top1 27, top3 32, top5 36.
- CNN đúng top3 0/9 ca vảy nến và 0/6 ca viêm da cơ địa, recall theo lớp 66% và 55% trên tập test SkinDisease là của ResNet-18+AMKC, không phải EfficientNet-B0, nên không so trực tiếp được.
  Thứ tự lớp đã đối chiếu khớp; nguyên nhân chưa rõ (chưa kiểm khác biệt phân bố ảnh).
- Khung cắt chọn tay bởi một người, không sửa theo kết quả CNN. Bộ ca này là bộ phát triển, không phải bộ niêm phong.
- Ảnh nhiều bài là CC BY-NC / ND: chỉ dùng đánh giá nội bộ, đưa hình vào báo cáo phải kiểm giấy phép từng bài.
- Đối chứng trên ảnh atlas (Fitzpatrick17k, `tmp/eval/skincon`), efficientnet-b0, top1/top3: vảy nến 36/58% (n=69),
  ghẻ 30/60% (n=40), lichen phẳng 30/60% (n=40), trứng cá 79/88% (n=66), bạch biến 50/75% (n=12). Không có ảnh viêm da cơ địa.
  Vậy nhãn lớp và tiền xử lý không lỗi; mô hình giảm mạnh khi đổi nguồn ảnh. Ảnh atlas có thể trùng dữ liệu huấn luyện (chưa kiểm).

### Cập nhật: bổ sung ảnh tải tay (70/75 ca, 147 ảnh cắt) — thay cho số 52 ca ở trên

- Thiếu C005 (bài không có hình), C032 (7 hình của bài đều là bệnh khác, không có hình ca Candida), C054/C072/C073 (chỉ soi da/kính hiển vi).
- efficientnet-b0, ảnh cắt: top1 17, top3 32, top5 45 (ảnh gốc: 16, 28, 32). Đồ thị cùng 70 ca: top1 36, top3 46, top5 53.
- Vảy nến 0/9 và viêm da cơ địa 0/10 trong top3. Lichen có thêm ảnh niêm mạc miệng (vẫn tính là ảnh lâm sàng).
- Hình tải tay thuộc bài không truy cập mở: chỉ đánh giá nội bộ, không đưa vào báo cáo.

### Ghép CNN + đồ thị trên 70 ca (`9_graph_day_du.py` → `10_ghep.py`, dùng đúng hàm của `ai_service`, không có bước LLM)

- efficientnet-b0, ảnh cắt, tỉ lệ 0,5/0,5: top1 40, top3 56, top5 59 (đồ thị: 36, 46, 53). Ảnh gốc: 39, 53, 58.
- top3 được thêm 10 ca, mất 0; top1 thêm 7, mất 3. Chênh lệch top1 chưa đủ để kết luận.
- Tỉ lệ đồ thị 0,3 / 0,7: top3 52 / 53. Chỉ để xem độ nhạy, không dùng bộ này để chọn tỉ lệ hay chọn mô hình.
- Ứng viên do CNN thêm vào mang cả họ bệnh của lớp: C068 được tính đúng dù tên hiển thị là nhóm ký sinh trùng/côn trùng.

### Đầu vào đồ thị của 75 ca (`2_extract.py`: LLM chọn thuật ngữ từ mô tả)

- LLM gán "Ngứa"/"Đau" dù mô tả ghi unknown: 20 dữ kiện ở 11 ca. Bỏ đi thì số đo không đổi (`facts.json` giữ nguyên).
- 55/75 mô tả chưa đối chiếu bài báo; chưa ai rà tay các thuật ngữ LLM chọn. Cần làm trước khi đưa số vào báo cáo.
- Đặc điểm không có thuật ngữ bị bỏ im lặng (ví dụ "vảy bạc" chỉ còn "Vảy da").
