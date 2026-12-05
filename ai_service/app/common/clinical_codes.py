from app.common.constant import BodySite, DiagnosisCode

# mô tả cho LLM; phần trong ngoặc chỉ để giải thích, giá trị phải là mã đứng trước
BODY_SITE_CHOICES = (
    "dau_mat (mặt, má, trán, mũi, cằm, môi, miệng, tai, mí mắt) | da_dau_toc (da đầu, tóc) | co | than_truoc (ngực, bụng) | "
    "lung | tay (vai, cánh tay, khuỷu, cẳng tay, cổ tay, nách) | ban_tay (lòng / mu bàn tay, ngón tay) | "
    "chan (mông, háng, đùi, đầu gối, cẳng chân, mắt cá) | ban_chan (lòng / mu bàn chân, ngón chân, kẽ chân) | "
    "sinh_duc | mong (móng tay, móng chân) | nhieu_vung (cùng một bệnh ở từ 2 vùng KHÁC NHAU trong danh sách này)"
)

# shortcut: bảng tên tay cho 22 lớp của CNN (tiếng Anh + tiếng Việt thường gặp), lớp mới thì thêm vào đây; tên ngoài bảng chỉ so khớp theo chuỗi.
ALIASES: dict[str, tuple[str, ...]] = {
    "Acne": ("acne", "mụn trứng cá"),
    "Actinic_Keratosis": ("actinic keratosis", "dày sừng quang hoá", "dày sừng quang hóa", "dày sừng ánh nắng"),
    "Benign_tumors": ("benign", "u lành", "u nang", "lipoma"),
    "Bullous": ("bullous", "pemphig", "bóng nước", "bọng nước"),
    "Candidiasis": ("candida", "nấm men"),
    "DrugEruption": ("drug eruption", "phát ban do thuốc", "dị ứng thuốc", "ban đỏ do thuốc"),
    "Eczema": ("eczema", "atopic", "viêm da cơ địa", "chàm", "contact dermatitis", "viêm da tiếp xúc"),
    "Infestations_Bites": ("scabies", "ghẻ", "côn trùng", "bite", "chấy", "rận"),
    "Lichen": ("lichen", "liken"),
    "Lupus": ("lupus",),
    "Moles": ("nốt ruồi", "mole", "nevus"),
    "Psoriasis": ("psoriasis", "vảy nến"),
    "Rosacea": ("rosacea", "trứng cá đỏ"),
    "Seborrh_Keratoses": ("seborrheic keratosis", "dày sừng tiết bã", "dày sừng bã"),
    "SkinCancer": ("ung thư da", "carcinoma", "melanoma", "skin cancer"),
    "Sun_Sunlight_Damage": ("sun damage", "tổn thương do nắng", "cháy nắng", "sunlight"),
    "Tinea": ("tinea", "nấm da", "hắc lào", "lang ben"),
    "Vascular_Tumors": ("hemangioma", "u mạch", "u máu"),
    "Vasculitis": ("vasculitis", "viêm mạch"),
    "Vitiligo": ("vitiligo", "bạch biến"),
    "Warts": ("wart", "mụn cóc"),
}


def canon(name: str) -> str:
    """Tên bệnh về mã lớp CNN nếu khớp bảng tên (Việt hoặc Anh), không thì chuỗi chữ thường."""
    lowered = name.lower().replace("_", " ")
    for cnn_class, aliases in ALIASES.items():
        if cnn_class.lower().replace("_", " ") in lowered:
            return cnn_class
        if any(alias in lowered for alias in aliases):
            return cnn_class
    return lowered.strip()


def normalize_code(code: str, disease: str) -> DiagnosisCode:
    """Mã LLM ghi nếu hợp lệ; không thì suy từ tên bệnh qua bảng tên; không khớp lớp nào thì OTHER."""
    llm_code = (code or "").strip()
    for diagnosis_code in DiagnosisCode:
        if llm_code.lower() == diagnosis_code.value.lower():
            return diagnosis_code
    guessed = canon(disease or llm_code)
    if guessed in DiagnosisCode._value2member_map_:
        return DiagnosisCode(guessed)
    return DiagnosisCode.OTHER


def normalize_body_site(value: str) -> BodySite | None:
    site_code = (value or "").strip().lower()
    if site_code in BodySite._value2member_map_:
        return BodySite(site_code)
    return None


def build_site_keywords() -> list[tuple[str, str]]:
    keyword_pairs: list[tuple[str, str]] = []
    for choice in BODY_SITE_CHOICES.split(" | "):
        code, _, explanation = choice.partition(" (")
        code = code.strip()
        keywords = [code.replace("_", " ")]
        for phrase in explanation.rstrip(")").split(","):
            phrase = phrase.strip()
            if phrase:
                keywords += expand_alternatives(phrase)
        for keyword in keywords:
            keyword_pairs.append((keyword.lower(), code))
    # Từ khoá dài trước: "lòng bàn tay" phải thắng "tay".
    return sorted(keyword_pairs, key=lambda pair: -len(pair[0]))


def expand_alternatives(phrase: str) -> list[str]:
    """"lòng / mu bàn tay" → "lòng bàn tay", "mu bàn tay" (không để "lòng" đứng riêng)."""
    options = phrase.split(" / ")
    heads, last = options[:-1], options[-1]
    tail = ""
    if heads and " " in last:
        tail = last.split(" ", 1)[1]
    return [f"{head} {tail}" for head in heads] + [last]


_SITE_KEYWORDS = build_site_keywords()


def guess_body_site(text: str) -> BodySite | None:
    """Chữ vị trí người bệnh kể (vd "lòng bàn tay") → mã vùng clinical theo từ khoá của `BODY_SITE_CHOICES`."""
    lowered = (text or "").strip().lower()
    exact_site = normalize_body_site(lowered)
    if exact_site:
        return exact_site
    for keyword, code in _SITE_KEYWORDS:
        if keyword in lowered:
            return BodySite(code)
    return None
