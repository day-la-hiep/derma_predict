import base64
from io import BytesIO
from pathlib import Path

import streamlit as st
from PIL import Image, ImageOps
from streamlit_cropper import st_cropper

from model import SkinCNNPredictor

MODEL_DIR = Path(__file__).resolve().parent.parent / "model" / "model_output"
SAMPLE_DIR = Path(__file__).resolve().parent.parent / "notebook" / "model" / "test_imgs"
DEFAULT_CHECKPOINT = "ResNet18_AMKC_best.pth"

# Bắt sự kiện paste thay vì navigator.clipboard.read(): không cần xin quyền clipboard của trình duyệt
PASTE_JS = """
export default function(component) {
    const { setStateValue, parentElement } = component;
    const onPaste = (event) => {
        const item = [...event.clipboardData.items].find((i) => i.type.startsWith("image/"));
        if (!item) return;
        event.preventDefault();
        const reader = new FileReader();
        reader.onload = () => setStateValue("image", reader.result);
        reader.readAsDataURL(item.getAsFile());
    };
    document.addEventListener("paste", onPaste);
    return () => document.removeEventListener("paste", onPaste);
}
"""
PASTE_HTML = '<div class="paste-box">📋 Copy ảnh rồi nhấn <b>Ctrl+V</b> ở bất kỳ đâu trên trang</div>'
PASTE_CSS = """
.paste-box { border: 2px dashed #9aa0a6; border-radius: 8px; padding: 18px; text-align: center; color: #5f6368; }
"""
paste_zone = st.components.v2.component("paste_zone", html=PASTE_HTML, css=PASTE_CSS, js=PASTE_JS)


@st.cache_resource(show_spinner="Đang nạp checkpoint...")
def load_predictor(checkpoint_name: str) -> SkinCNNPredictor:
    return SkinCNNPredictor(str(MODEL_DIR / checkpoint_name))


st.set_page_config(page_title="Test CNN da liễu", layout="wide")
st.title("Test xác suất dự đoán CNN")
st.caption("Kết quả chỉ để thử nghiệm model, không phải chẩn đoán y khoa.")

checkpoints = sorted(p.name for p in MODEL_DIR.glob("*.pth"))
if not checkpoints:
    st.error(f"Không tìm thấy checkpoint .pth trong {MODEL_DIR}")
    st.stop()

with st.sidebar:
    checkpoint_name = st.selectbox(
        "Model",
        checkpoints,
        index=checkpoints.index(DEFAULT_CHECKPOINT) if DEFAULT_CHECKPOINT in checkpoints else 0,
    )
    predictor = load_predictor(checkpoint_name)
    st.markdown(f"**{predictor.model_name}** · {predictor.num_classes} lớp · ảnh {predictor.image_size}px")
    if predictor.best_val_acc is not None:
        st.caption(f"best_val_acc (validation lúc train): {predictor.best_val_acc:.2%}")
    if predictor.config:
        st.json(predictor.config, expanded=False)

    top_k = st.slider("Số lớp hiển thị", 3, predictor.num_classes, 10)
    aspect_label = st.radio("Tỉ lệ khung cắt", ["Vuông 1:1", "Tự do"], horizontal=True)
    box_color = st.color_picker("Màu khung cắt", "#00FF88")

# Chọn nguồn tường minh vì widget dán giữ ảnh cũ, nếu ưu tiên ngầm thì tải ảnh mới lên sẽ không thay được
source_kind = st.radio("Nguồn ảnh", ["Dán từ clipboard", "Tải file", "Ảnh mẫu"], horizontal=True)
source: Image.Image | None = None

if source_kind == "Dán từ clipboard":
    pasted = paste_zone(key="paste_zone", on_image_change=lambda: None)
    if pasted.image:
        # data URL dạng "data:image/png;base64,<dữ liệu>"
        source = Image.open(BytesIO(base64.b64decode(pasted.image.split(",", 1)[1])))
    else:
        st.info("Chưa dán ảnh nào (chụp màn hình hoặc chuột phải → Copy image).")
elif source_kind == "Tải file":
    uploaded = st.file_uploader("Tải ảnh da", type=["png", "jpg", "jpeg", "webp", "bmp"])
    if uploaded is not None:
        source = Image.open(uploaded)
else:
    samples = sorted(p.name for p in SAMPLE_DIR.glob("*")) if SAMPLE_DIR.exists() else []
    if samples:
        source = Image.open(SAMPLE_DIR / st.selectbox("Ảnh mẫu", samples))
    else:
        st.warning(f"Không có ảnh mẫu trong {SAMPLE_DIR}")

if source is None:
    st.stop()

# exif_transpose để ảnh chụp điện thoại không bị xoay sai khi cắt
image = ImageOps.exif_transpose(source).convert("RGB")
# Ảnh rất lớn làm khung cắt chậm; thu nhỏ để hiển thị, model vẫn resize về 224 nên không mất thông tin đáng kể
image.thumbnail((1600, 1600))

col_crop, col_result = st.columns([3, 2])
with col_crop:
    st.subheader("1. Cắt vùng tổn thương")
    use_full = st.checkbox("Dùng cả ảnh, không cắt", value=False)
    if use_full:
        cropped = image
        st.image(image, width="stretch")
    else:
        cropped = st_cropper(
            image,
            realtime_update=True,
            box_color=box_color,
            aspect_ratio=(1, 1) if aspect_label == "Vuông 1:1" else None,
        )

with col_result:
    st.subheader("2. Ảnh đưa vào model")
    preview = cropped.resize((predictor.image_size, predictor.image_size))
    st.image(preview, caption=f"vùng cắt {cropped.width}×{cropped.height} → {predictor.image_size}×{predictor.image_size}")

    st.subheader("3. Xác suất dự đoán")
    ranked = predictor.predict(cropped)
    best_name, best_prob = ranked[0]
    st.metric("Lớp cao nhất", best_name, f"{best_prob:.2%}")
    for name, prob in ranked[:top_k]:
        st.progress(prob, text=f"{name} — {prob:.2%}")

    with st.expander("Toàn bộ lớp"):
        st.dataframe(
            [{"lớp": name, "xác suất": round(prob, 4)} for name, prob in ranked],
            width="stretch",
            hide_index=True,
        )
