# [Pending] Chạy nhiều seed và ablation cho 5 mô hình CNN

Chưa làm, không phải cam kết. Đây là hai việc cần làm để các kết luận ở Chương 3 (mục 3.6, 3.7)
vững hơn.

## Vấn đề

- Chỉ HAM10000 chạy **3 seed**; ISIC 2019, SkinDisease, PAD-UFES-20 chạy **1 seed** (42). Với một seed
  thì không có độ lệch chuẩn, không kiểm định được, nên mọi chênh lệch dưới ~1 điểm % (kể cả
  `+0,16` Accuracy của AMKC trên HAM10000) chỉ là "chênh lệch quan sát được".
- Chưa có **ablation từng thành phần** của AMKC: hai nhánh kernel `3×3` / `5×5`, cổng `tanh(g)` so với
  cộng trực tiếp, `λ`, và vị trí đặt khối (trước stem / sau stem / trong residual stage). Hiện chỉ so
  AMKC bật và tắt, nên không biết thành phần nào tạo ra kết quả hiện tại.
- Chưa **kiểm thử chéo bộ dữ liệu** (train HAM10000 → test ISIC 2019…), nên chưa nói được gì về khả
  năng khái quát sang da sáng/tối, thiết bị chụp khác.

## Luồng đề xuất

1. Chạy 5 seed (`42, 43, 44, 45, 46`) × 5 model × 4 dataset, cùng giao thức hiện tại; lưu mỗi seed
   một checkpoint và một dòng kết quả (Accuracy, Macro-F1, Recall_mel).
2. Báo cáo trung bình ± độ lệch chuẩn; so AMKC với baseline bằng kiểm định cặp (Wilcoxon hoặc t-test
   phụ thuộc) trên 5 seed.
3. Ablation AMKC trên HAM10000 + ISIC 2019 trước (2 bộ có Recall_mel): (a) chỉ `3×3`, (b) chỉ `5×5`,
   (c) bỏ cổng, (d) `λ ∈ {0, 0.05, 0.10, 0.20}`, (e) đặt khối sau stem.
4. Chỉ khi có kết quả mới sửa lại phần nhận định ở 3.6.5 và mục Hạn chế 3.7.

## Câu hỏi cần chốt

- Chọn checkpoint theo `best_val_acc` như hiện tại hay theo trung bình 3 epoch cuối? Cách chọn ảnh
  hưởng trực tiếp tới phương sai giữa các seed.
- Có giữ nguyên 40 epoch cho mọi seed (nhanh, rẻ) hay tăng để giảm phương sai?
- Kiểm định trên Accuracy hay Macro-F1 là chính? Hai chỉ số này xếp hạng model khác nhau ở PAD-UFES-20.

## Chi phí / phụ thuộc

- 5 seed × 5 model × 4 dataset ≈ 100 lần huấn luyện; mỗi lần từ vài chục phút đến vài giờ tùy dataset
  → phải chia nhiều phiên Kaggle.
- Phụ thuộc `ml/notebook/adaptive-cnn-skindisease-models.ipynb`: notebook hiện chạy tay theo từng
  dataset, chưa có script tham số hoá dataset/seed.
