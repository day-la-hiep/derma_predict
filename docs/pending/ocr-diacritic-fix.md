# [Pending] Sửa dấu chữ OCR theo lớp chữ PDF

Đã thử ngày 11/12/2026, **chưa đưa vào pipeline**. Code: `experiments/ocr_fix/` (`sua_dau.py`, `kiem_lai.py`).

## Vấn đề

Mistral OCR đọc sai dấu ("sẩn" → "sản", "nhẵn" → "nhẫn"), bước kiểm không thấy thuật ngữ trong câu trích nên loại cả câu.

## Cách làm đã thử

So từng từ OCR với từ cùng vị trí trong lớp chữ PDF, chỉ đổi khi hai từ giống nhau trừ dấu. Câu sửa xong lại không qua kiểm thì giữ bản cũ.

- Sách Bộ Y tế: lớp chữ ghi "ư" bằng ký tự `ƣ` (U+01A3), phải quy đổi trước.
- Sách ĐH Y Dược TP.HCM là bản scan, không áp dụng được.
- Lớp chữ cũng có lỗi gõ của chính sách ("PHÕNG BỆNH", "dỏ").

## Kết quả

- Cứu được 39 assertion (Bộ Y tế 27, Huế 12).
- 75 ca PMC trên Neo4j demo: top-1 37 → 36, top-3 51 → 50, top-10 59 → 59. **Không cải thiện.**
- Hai câu tả điển hình của lichen phẳng đã đúng chữ nhưng vẫn chưa vào đồ thị: bộ thuật ngữ không có "đa giác", "đỏ tím" / "tím hoa cà", "mạng lưới Wickham".

## Phụ thuộc

Bổ sung bộ thuật ngữ (xem `disease-lesion-schema.md`). Dữ kiện của 75 ca được mã hoá theo bộ cũ, thêm thuật ngữ thì phải mã hoá lại các ca liên quan mới đo được.
