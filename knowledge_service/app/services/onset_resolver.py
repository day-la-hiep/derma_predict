import re
import unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

# Số chữ → số; "năm" vừa là số 5 vừa là đơn vị "năm" nên quy tắc dưới tách theo vị trí
_NUMBER_WORDS = {
    "một": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9, "mười": 10,
}
_UNIT_DAYS = {"ngày": 1, "tuần": 7, "tháng": 30, "năm": 365}
_NUMBER = "|".join(["\\d+", *_NUMBER_WORDS])
_RELATIVE = re.compile(rf"(?<![\w])({_NUMBER})\s*(ngày|tuần|tháng|năm)\b")
_MONTH = re.compile(r"tháng\s*(\d{1,2})\b")
_FIXED_OFFSETS = (
    ("hôm kia", 2), ("hôm qua", 1), ("tối qua", 1), ("đêm qua", 1), ("chiều qua", 1), ("trưa qua", 1), ("sáng qua", 1),
    ("hôm nay", 0), ("sáng nay", 0), ("trưa nay", 0), ("chiều nay", 0), ("tối nay", 0), ("vừa mới", 0), ("mới bị", 0),
    ("tuần trước", 7), ("tuần rồi", 7), ("tháng trước", 30), ("tháng rồi", 30), ("năm ngoái", 365),
    ("nửa tháng", 15),
)
# Không suy ra được ngày: trả rỗng thay vì đoán
_UNRESOLVABLE = ("từ nhỏ", "từ bé", "bẩm sinh", "từ lâu", "lâu rồi", "không rõ", "không nhớ")


def parse_count(token: str) -> int | None:
    return int(token) if token.isdigit() else _NUMBER_WORDS.get(token)


def resolve_onset(text: str, reference: date) -> date | None:
    """Đổi cụm khởi phát người dùng nói thành ngày ước lượng, tính từ ngày của tin nguồn."""
    low = unicodedata.normalize("NFC", text).lower().strip()
    if not low or any(p in low for p in _UNRESOLVABLE):
        return None
    for phrase, days in _FIXED_OFFSETS:
        if phrase in low:
            return reference - timedelta(days=days)
    relative = _RELATIVE.search(low)
    if relative:
        count = parse_count(relative.group(1))
        if count is not None:
            return reference - timedelta(days=count * _UNIT_DAYS[relative.group(2)])
    month = _MONTH.search(low)
    if month and 1 <= int(month.group(1)) <= 12:
        candidate = date(reference.year, int(month.group(1)), 1)
        return candidate if candidate <= reference else date(reference.year - 1, int(month.group(1)), 1)
    return None


# Buổi trong ngày tính theo giờ Việt Nam (người bệnh nói "từ sáng" theo giờ địa phương), mốc là đầu buổi
_LOCAL = ZoneInfo("Asia/Ho_Chi_Minh")
_PART_HOUR = {"morning": 6, "noon": 11, "afternoon": 13, "evening": 18, "night": 21}


_HOURS = re.compile(rf"(?<![\w])({_NUMBER})\s*(tiếng|giờ)\b")


def resolve_structured_onset(ago: int, unit: str, part: str | None, reference: datetime, phrase: str = "") -> tuple[str, str]:
    """Khởi phát đã chuẩn hoá (vd 0 ngày + buổi sáng) -> (thời điểm ISO, độ chính xác hour | part | day), tính từ lúc ghi nhận.

    Cụm nguyên văn đọc được bằng quy tắc thì thắng `ago`/`unit` của model (model hay tính sai số, chép cụm thì đúng)."""
    local = reference.astimezone(_LOCAL)
    low = unicodedata.normalize("NFC", phrase).lower()
    hours_match = _HOURS.search(low)
    hour_count = parse_count(hours_match.group(1)) if hours_match else None
    if hour_count is not None:
        ago, unit = hour_count, "hour"
    else:
        fixed_day = resolve_onset(phrase, local.date())
        if fixed_day is not None:
            ago, unit = (local.date() - fixed_day).days, "day"
    if unit == "hour":
        return (local - timedelta(hours=ago)).isoformat(timespec="minutes"), "hour"
    day = local - timedelta(days=ago * _UNIT_DAYS[{"day": "ngày", "week": "tuần", "month": "tháng", "year": "năm"}[unit]])
    if part is None:
        return day.date().isoformat(), "day"
    at = day.replace(hour=_PART_HOUR[part], minute=0, second=0, microsecond=0)
    if at > local:
        # "từ tối" nói lúc sáng là tối hôm trước
        at -= timedelta(days=1)
    return at.isoformat(timespec="minutes"), "part"
