import base64
import io
import unittest

from PIL import Image

from app.infra.mistral_ocr_client import build_page_blocks


def _jpeg_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buf, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


class BuildPageBlocksTest(unittest.TestCase):
    def test_maps_mistral_blocks_to_pipeline_labels(self) -> None:
        page = {
            "index": 0, "dimensions": {"width": 720, "height": 1000},
            "images": [{"id": "img-1.jpeg", "top_left_x": 72, "top_left_y": 100, "bottom_right_x": 144, "bottom_right_y": 200, "image_base64": _jpeg_b64()}],
            "blocks": [
                {"type": "header", "content": "Bệnh da liễu thường gặp"},
                {"type": "title", "content": "# **2.4. Vai trò của vi khuẩn**"},
                {"type": "list", "content": "- Mục một\n- Mục hai"},
                {"type": "image", "content": "![img-1.jpeg](img-1.jpeg)"},
                {"type": "caption", "content": "Hình 2-2. Viêm da cơ địa"},
                {"type": "footer", "content": "60"},
                {"type": "unknown", "content": "bỏ"},
            ],
        }
        blocks = build_page_blocks(page, 61, pdf_width=360.0)
        got = [(b["label"], b["text"]) for b in blocks]
        self.assertEqual(got, [
            ("page_header", "Bệnh da liễu thường gặp"), ("heading", "2.4. Vai trò của vi khuẩn"),
            ("list", "Mục một"), ("list", "Mục hai"), ("figure", "Hình 2-2. Viêm da cơ địa"),
            ("caption", "Hình 2-2. Viêm da cơ địa"), ("page_footer", "60"),
        ])
        fig = blocks[4]
        self.assertEqual(fig["page"], 61)
        self.assertEqual(fig["bbox"], [36.0, 50.0, 72.0, 100.0])  # pixel -> điểm PDF (360/720)
        self.assertTrue(fig["image_png"].startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
