# CNN demo

Giao diện Streamlit độc lập để đưa ảnh vào (dán Ctrl+V, tải file hoặc ảnh mẫu), cắt vùng tổn thương và xem xác suất của từng lớp.
Dán ảnh dùng sự kiện `paste` của trang (component `st.components.v2`), không cần cấp quyền clipboard.
Đọc checkpoint ở `ml/model/model_output/*.pth` (mặc định `ResNet18_AMKC_best.pth`), không phụ thuộc `ai_service`.

```bash
cd ml/cnn_demo
uv sync
uv run streamlit run app.py
```

Kiến trúc trong `model.py` chép từ `ai_service/app/tools/skin_image/classifier.py`; đổi kiến trúc ở đó thì sửa cả ở đây.
Kết quả chỉ để thử nghiệm model, không phải chẩn đoán y khoa.
