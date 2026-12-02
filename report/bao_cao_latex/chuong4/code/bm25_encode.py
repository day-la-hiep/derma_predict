_K1 = 1.2
_B = 0.75
# ...
_AVG_DOC_LEN = 256
# ...
def encode_document(text: str, language: str = "mixed") -> SparseVector:
    """Phần TF của BM25 cho một chunk: tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))."""
    tokens, folds = tokenize_with_folds(text, language)
    if not tokens:
        return SparseVector(indices=[], values=[])
    norm = _K1 * (1 - _B + _B * len(tokens) / _AVG_DOC_LEN)  # độ dài tính theo token chính, token bỏ dấu không làm đoạn "dài" hơn
    weights: dict[int, float] = {}
    for token, tf in Counter([*tokens, *folds]).items():
        # cộng dồn khi hai từ va chạm cùng chỉ số, vì Qdrant yêu cầu chỉ số không trùng
        idx = get_token_id(token)
        weights[idx] = weights.get(idx, 0.0) + tf * (_K1 + 1) / (tf + norm)
    return SparseVector(indices=list(weights), values=list(weights.values()))
