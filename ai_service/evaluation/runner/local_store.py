import asyncio
import logging
from pathlib import Path

from evaluation.dataset.paths import REPO_ROOT

logger = logging.getLogger(__name__)

# key ảnh trong lượt chạy test = đường dẫn tương đối repo (vd tmp/skincare_dataset/SkinCAP/skincap/1.png)
EVAL_KEY_PREFIX = "eval/"


class LocalAttachmentStore:
    """Thay AttachmentStore (MinIO) khi chạy test: đọc ảnh từ đĩa, không phải đẩy ảnh SkinCaRe lên MinIO."""

    async def get_object_bytes(self, key: str) -> bytes | None:
        path = (REPO_ROOT / key.removeprefix(EVAL_KEY_PREFIX)).resolve()
        # chỉ cho đọc trong repo: key đến từ testset nhưng vẫn chặn ../ cho chắc
        if not path.is_relative_to(REPO_ROOT) or not path.is_file():
            logger.warning("ảnh test không tồn tại hoặc ngoài repo: %s", key)
            return None
        return await asyncio.to_thread(Path.read_bytes, path)

    def presigned_url(self, key: str) -> str:
        return key


def install_local_store() -> None:
    # các module import thẳng tên hàm từ app.deps nên phải thay tại từng nơi dùng
    from app.tools.skin_image import analysis
    from app.tools.v3 import image_analysis

    store = LocalAttachmentStore()
    analysis.get_attachment_store = lambda: store  # pyright: ignore[reportAttributeAccessIssue]
    image_analysis.get_attachment_store = lambda: store  # pyright: ignore[reportAttributeAccessIssue]
