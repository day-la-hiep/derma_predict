import json
import re
from typing import Any

from app.infra.llm_client import LLMClient


BYT_DOCUMENT_ID = "742d810f-a1c1-4096-9029-0297d51745e1"
COMPARISON = re.compile(r"\b(unlike|whereas|compared|as in|rather than)\b|khác với|so với|không giống", re.IGNORECASE)

EXTRACTION_RULES = """
Quy tắc kiểm soát chủ thể, phủ định và so sánh (phiên bản BYT-v2):
- Mỗi chunk có role target hoặc context_only. Chỉ xuất quan hệ/evidence từ target; context_only chỉ giải đại từ/chủ thể.
- Xác định chủ thể của từng mệnh đề, không mặc định tên bệnh gần nhất hoặc tên trong mục lục là chủ thể mọi câu.
- Trong câu so sánh, tách bệnh đang mô tả khỏi bệnh dùng làm đối chiếu. Phủ định chỉ thuộc đúng mệnh đề/chủ thể.
- Ví dụ: đang mô tả lichen planus; 'The nails are not pitted as in psoriasis' KHÔNG tạo psoriasis–phenotype absent–Nail pits.
- 'A không có sốt, khác với B': chỉ có thể trích A–absent–Fever nếu ngữ cảnh nói rõ A; không tự suy B luôn có sốt.
- Không có thông tin khác với nói rõ không có. 'Có thể', 'đôi khi', thể bệnh hoặc điều kiện áp dụng không được đổi thành phủ định.
- Không chắc chủ thể/polarity hoặc thiếu ngữ cảnh: bỏ quan hệ, ghi unmapped kind=other với lý do.
- Không trích quan hệ từ danh mục tham khảo, index, mục lục hoặc chỉ từ tên bệnh trong danh sách chẩn đoán phân biệt.
- Câu trích phải đủ mệnh đề để kiểm chủ thể và polarity, không cắt chỉ còn 'không' hoặc tên dấu hiệu.
Ngoài slots/unmapped, trả chunk_diseases cho TỪNG target:
{"chunk_id":"...", "primary":[{"text":"tên bệnh trong sách", "en":"tên bệnh tiếng Anh chuẩn", "evidence":"câu trích"}],
 "mentioned":[{"text":"...", "en":"...", "evidence":"câu trích"}]}
Primary là bệnh nội dung chunk chủ yếu mô tả/hướng dẫn, không phải bệnh chỉ xuất hiện để so sánh. Một chunk có thể có nhiều
primary nếu thực sự mô tả nhiều bệnh. Context/heading chỉ hỗ trợ, không ghi đè nội dung. Không xác định được thì để [].
Mentioned là bệnh được nhắc trực tiếp trong target (kể cả so sánh); không lặp primary. Evidence nhãn phải nằm trong target.
Không lấy bệnh chỉ ở context_only làm nhãn của target. Text có thể là tiếng Việt; en dùng tên chuẩn để map MONDO.
"""

VERIFY_PROMPT = """Kiểm chứng quan hệ từ sách, chỉ dùng đoạn nguồn được cung cấp. Với từng candidate, kiểm chủ thể của mệnh đề,
phủ định, điều kiện áp dụng và đối tượng so sánh. Câu có thật không đồng nghĩa quan hệ đúng. Đặc biệt 'The nails are not pitted
as in psoriasis' khi nói về lichen planus không hỗ trợ psoriasis–absent–Nail pits. Không sửa hoặc sinh quan hệ mới.
Trả {"checks":[{"key":"...", "status":"supported|wrong_subject|wrong_polarity|insufficient_context", "reason":"..."}]}.
Chỉ supported khi nguồn thể hiện rõ quan hệ của đúng chủ thể, không suy từ kiến thức bên ngoài."""


def verify_risky_items(llm: LLMClient, payload: dict[str, Any], data: dict[str, Any]) -> list[dict[str, Any]]:
    slots = data.get("slots") or {}
    if not isinstance(slots, dict):
        return []
    risky = []
    for slot, items in slots.items():
        if not isinstance(items, list):
            continue
        for index, item in enumerate(items):
            if isinstance(item, dict) and (slot == "phenotypes_absent" or COMPARISON.search(str(item.get("evidence", "")))):
                risky.append({**item, "key": f"{slot}:{index}", "slot": slot})
    if not risky:
        return []
    result = llm.complete_json(VERIFY_PROMPT, "Dữ liệu (JSON):\n" + json.dumps({"source": payload, "candidates": risky}, ensure_ascii=False), name="graph_verify")
    checks = {str(check.get("key")): check for check in (result.get("checks") or []) if isinstance(check, dict)} if isinstance(result, dict) else {}
    rejected = []
    keep = {item["key"] for item in risky if checks.get(item["key"], {}).get("status") == "supported"}
    risk_keys = {item["key"] for item in risky}
    for slot, items in list(slots.items()):
        if not isinstance(items, list):
            continue
        filtered = []
        for index, item in enumerate(items):
            key = f"{slot}:{index}"
            if key in risk_keys and key not in keep:
                rejected.append({"slot": slot, "item": item, "check": checks.get(key, {"status": "insufficient_context"})})
            else:
                filtered.append(item)
        slots[slot] = filtered
    return rejected
