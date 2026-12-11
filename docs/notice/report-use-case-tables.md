# Ngắt trang bảng use case trong báo cáo

- `longtable` chỉ ngắt trang giữa các hàng, không ngắt bên trong một hàng. Trong mục 2.1.3 của `report/bao_cao_latex/chuong2/chuong2.tex`, mỗi bước và mỗi gạch đầu dòng được đặt thành một hàng riêng để tránh khoảng trắng lớn cuối trang.
- Không gom toàn bộ tiền điều kiện, hậu điều kiện và kịch bản vào phần đầu bảng không thể tách. Phần đầu trang đầu chỉ giữ tên use case và tác nhân; trang tiếp theo có tên UC kèm chữ “tiếp”.
- Giữ câu dẫn danh sách cùng gạch đầu dòng đầu tiên bằng `\\*`. Không ghép lại nhiều bước vào một ô khi sửa nội dung.
- Giãn dòng bảng được khai báo chung trong `report-spacing.tex`: giãn dòng đơn, `arraystretch=1.15`, không có khoảng cách đoạn trong ô. Không ghi đè riêng bảng UC thành giãn dòng 1,5. Macro `\ucitem` chỉ áp dụng trong nhóm bốn UC.
- Tên tác nhân dài dùng ô ghép hai hàng đầu; nếu đặt toàn bộ tên xuống dòng trong một hàng hoạt động ngắn, hàng đó sẽ cao hơn các hàng còn lại.
