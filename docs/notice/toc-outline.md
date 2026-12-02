# Mục lục từ file outline

Từ 2026-12-01 bước `toc` không dùng LLM. Cây mục của mỗi sách được soạn ngoài hệ thống thành `outline.md` rồi upload; máy chỉ neo outline vào chữ (`pages.jsonl`).

- **Định dạng:** mỗi mục một dòng `### 3. CHẨN ĐOÁN  p9`: số `#` là cấp (tối đa 9), tiêu đề chép theo chữ OCR, `pN` là trang PDF chứa tiêu đề. Dòng không bắt đầu bằng `#` và chú thích `<!-- -->` bị bỏ qua; nhãn `[..]` cuối dòng cũng bỏ qua. Dòng sai định dạng hoặc trang ngoài sách → upload bị từ chối kèm số dòng.
- **Neo:** so bằng `norm()` (bỏ dấu, chữ thường, bỏ ký hiệu) và **khớp đầu dòng**, vì tiêu đề hay dính nội dung ("a) Chẩn đoán xác định: …"). Chỉ xét trang p và p+1, sau mục đã neo trước đó. Một câu văn bắt đầu bằng đúng tên mục cũng khớp nếu đứng trước dòng tiêu đề thật trong cùng trang: trang nên ghi đúng.
- **Không neo được:** mục vẫn có trong cây, bắt đầu từ đầu trang (chunk có cờ `boundary`); summary liệt kê ở `unanchored`. Trang nhiễu (`noise_pages`) không được neo, nên đừng đưa mục nằm trên trang nhiễu vào outline.
- **Sửa:** sửa file rồi upload lại và chạy lại bước. PATCH `/toc` (sửa từng dòng) bị chặn với sách dùng outline; vẫn dùng được cho sách nạp trước đó bằng mục lục LLM (`pages_source` = `llm`/`user`, giữ đường cũ trong `mapping.build_toc`).
- **Chunk:** mỗi mục là một vùng riêng; `boundary_level` đã bỏ (profile cũ còn key này vẫn đọc được).
- Outline BYT: `tmp/structure/byt.md` (788 mục, neo 788/788). Script sinh nháp và kiểm thứ tự số chưa đưa vào repo.
