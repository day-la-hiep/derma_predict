def clean_text(text: str) -> str:
    """Làm sạch nhiễu OCR/PDF; dùng chung cho dense và BM25 nên không stemming/bỏ stopword ở đây."""
    text = unicodedata.normalize("NFC", text)
    text = _INVISIBLE.sub("", _CONTROL.sub("", text)).translate(_PUNCT).translate(_GREEK)
    text = _HYPHEN_BREAK.sub(_join_break, text)
    return _BLANK_LINES.sub("\n\n", _SPACES.sub(" ", text)).strip()

# ...

_stemmer = SnowballStemmer("english")


@lru_cache(maxsize=200_000)
def stem_token(token: str) -> str:
    return _stemmer.stem(token)


def split_segments(text: str, language: str) -> list[str]:
    if language == "en":
        return text.split()
    from underthesea import word_tokenize  # nạp chậm: sách tiếng Anh không cần model tách từ

    tokens = word_tokenize(text)
    assert isinstance(tokens, list)  # format mặc định trả list
    return tokens


def tokenize_segment(segment: str) -> list[str]:
    seg = segment.lower()
    if " " in seg and not seg.isascii():
        # từ ghép tiếng Việt: giữ cả từ ghép lẫn âm tiết, vì ngữ cảnh khác nhau (câu hỏi ngắn / đoạn dài) có thể được tách khác nhau
        words: list[str] = _WORD_RE.findall(seg)
        if len(words) > 1:
            return ["_".join(words), *words]
        return words
    # ...

# ...

def tokenize_with_folds(text: str, language: str = "mixed", *, all_tokens: bool = False) -> tuple[list[str], list[str]]:
    # ...
    stopwords = get_stopwords(language)
    stem = language != "vi"
    tokens: list[str] = []
    folds: list[str] = []
    for segment in split_segments(clean_text(text), language):
        for token in tokenize_segment(segment):
            if token in stopwords:
                continue
            tokens.append(stem_token(token) if stem and token.isascii() and token.isalpha() else token)
            if all_tokens or not token.isascii():
                folds.append(fold_accents(token))
    return tokens, folds
