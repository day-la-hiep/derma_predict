# [Lưu ý] Năm mô hình CNN trong `ai_service` và mô hình mặc định

`ai_service` đóng gói **cả năm** checkpoint CNN, không chọn sẵn một cái. Mặc định là
`efficientnet-b0`, nhưng giá trị này nằm ở **ba chỗ phải khớp nhau**:

| Nơi khai báo | Nội dung |
|---|---|
| `ai_service/app/config/settings.py` | `SKIN_CNN_MODELS` (id → tên tệp `.pth`), `SKIN_CNN_DEFAULT_MODEL = "efficientnet-b0"`, `SKIN_CNN_MODEL_DIR = ml/model/model_output` |
| `consultation_service/src/main/resources/application.yml` | `image-models: resnet18-baseline,resnet18-amkc,resnet50,efficientnet-b0,densenet121`; `default-image-model: efficientnet-b0` |
| `consultation_service/.../db/migration/V3__image_model.sql` | `conversations.image_model VARCHAR(64) NOT NULL DEFAULT 'efficientnet-b0'` |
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

Thêm model mới: một dòng trong `SKIN_CNN_MODELS`, một nhánh trong `build_model`, một tệp `.pth`,
một id trong `image-models`, một mục trong `IMAGE_MODEL_OPTIONS`.
