# [Lưu ý] Năm mô hình CNN trong `ai_service` và mô hình mặc định

`ai_service` đóng gói **cả năm** checkpoint CNN, không chọn sẵn một cái. Mặc định là
`efficientnet-b0`, nhưng giá trị này nằm ở **ba chỗ phải khớp nhau**:

| Nơi khai báo | Nội dung |
|---|---|
| `ai_service/app/config/settings.py` | `SKIN_CNN_MODELS` (id → tên tệp `.pth`), `SKIN_CNN_DEFAULT_MODEL = "efficientnet-b0"`, `SKIN_CNN_MODEL_DIR = ml/model/model_output` |
| `conversation_service/src/main/resources/application.yml` | `image-models: resnet18-baseline,resnet18-amkc,resnet50,efficientnet-b0,densenet121`; `default-image-model: efficientnet-b0` |
| `conversation_service/.../db/migration/V3__image_model.sql` | `conversations.image_model VARCHAR(64) NOT NULL DEFAULT 'efficientnet-b0'` |
| `fe/features/chat/constants.ts` | `IMAGE_MODEL_OPTIONS` (nhãn hiển thị trong dropdown) |

- **Chọn theo hội thoại, không theo tiến trình**: cột `conversations.image_model` đổi qua
  `PATCH /conversations/{id}/image-model`; `ConversationService.checkImageModel` từ chối id không nằm
  trong `image-models` của `application.yml`. Giá trị đi tiếp vào `AgentContext.image_model`
  (`turn_context_builder`) rồi xuống `get_predictor(ctx.image_model)`.
- **Nạp lười + cache theo tiến trình**: `get_predictor` chỉ nạp ở lần dự đoán đầu, giữ trong
  `_predictors` và bảo vệ bằng `threading.Lock`; đổi model giữa các lượt không cần restart.
- **Suy luận trên CPU**: checkpoint nạp với `map_location="cpu"`, tensor đẩy lên `torch.device("cpu")`.
  Vì vậy số đo latency GPU (Kaggle) **không dùng được** để chọn model cho môi trường chạy: trên GPU
  ResNet-18 nhanh nhất, trên CPU EfficientNet-B0 nhanh nhất (Bảng 3.9 và 3.10 trong báo cáo).
- **Số `best_val_acc` trong checkpoint** là validation của SkinDisease (22 lớp), không phải test set
  của các bảng kết quả. Đừng trích nó như độ chính xác cuối cùng.
- **Phạm vi nhãn khi triển khai:** năm checkpoint phục vụ cùng hệ nhãn SkinDisease (22 lớp). Kết quả thực nghiệm trên bốn bộ dữ liệu đến từ các lần huấn luyện riêng, không có nghĩa một checkpoint phân loại được cả bốn hệ nhãn.

Thêm model mới: một dòng trong `SKIN_CNN_MODELS`, một nhánh trong `build_model`, một tệp `.pth`,
một id trong `image-models`, một mục trong `IMAGE_MODEL_OPTIONS`.

## Biểu đồ tổng hợp trong chương 3

- Radar A và biểu đồ CPU/GPU C được sinh từ `scripts/plot_chapter3_extended_dashboard.py`; bản PDF dùng trong báo cáo nằm ở `report/bao_cao_latex/chuong3/hinh/`. Khi sửa số liệu bảng, cần cập nhật script và sinh lại hình. Biểu đồ chấm B cũ không còn được chèn vào báo cáo.
- B được thay bằng bốn ảnh người dùng cung cấp: `HAM10000_checkpoint.png`, `ISIC_2019_checkpoint.png`, `SkinDisease_checkpoint.png`, `PAD-UFES-20_checkpoint.png`. Chúng biểu diễn Validation Accuracy theo epoch và checkpoint, không phải Accuracy/Macro-F1/Macro-Recall trên tập test. Không dựng các đường này bằng cách nội suy bảng kết quả cuối.
- Script dùng bề rộng khoảng 6,3 inch, gần vùng in A4: A là radar 2×2 theo dataset, C xếp CPU/GPU trên–dưới. Theo bố cục người dùng chọn, bốn ảnh checkpoint được ghép bằng LaTeX thành một hình 2×2: HAM10000/SkinDisease ở hàng trên, ISIC 2019/PAD-UFES-20 ở hàng dưới; phần nhận xét ngay sau hình. Không ép mỗi hình sang trang bằng `clearpage`; để LaTeX ngắt trang theo phần chỗ còn lại, giữ hình gần đoạn giải thích. Không quay lại bố cục rộng 20–27 inch rồi thu nhỏ vì chữ sẽ không đọc được khi in. Tăng DPI chỉ tăng độ nét, không tăng cỡ chữ thực trên giấy.
- Radar A (`A_four_metric_radar.pdf`) dùng Accuracy/F1/Recall theo %, ROC-AUC nhân 100. Cả bốn ô cùng thang bán kính 50–100 (tâm là 50), không chuẩn hóa min-max riêng từng dataset; diện tích đa giác không phải điểm chất lượng tổng hợp. Giá trị chính xác vẫn nằm trong bảng kết quả. Heatmap A cũ không còn được chèn vào báo cáo.
- Biểu đồ CPU dùng Macro-Recall trung bình ngang trọng số bốn bộ dữ liệu; biểu đồ GPU giữ riêng 20 tổ hợp model–dataset. Không gộp hai giao thức đo hoặc lấy tỷ số latency để kết luận mức tăng tốc phần cứng.
