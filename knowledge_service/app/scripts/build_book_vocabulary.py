import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from derma_shared.disease_concepts import get_concept_table

from app.pipeline.standard_graph.extract import exact_key
from app.pipeline.standard_graph.schema import DiseaseValue, Vocabulary

SEED = Path(__file__).resolve().parents[2] / "graph_seed"
OUTPUT = SEED / "book-vocabulary.json"
# Ba giáo trình tiếng Việt đã trích đồ thị; tên ghi vào `source` của thuật ngữ
BOOKS = {
    "742d810f-a1c1-4096-9029-0297d51745e1": "Bộ Y tế 2015",
    "4ceeae89-f0d5-47cc-a269-2b4048f39af9": "ĐH Y Dược TP.HCM 2020",
    "9d4b27ee-0830-4760-a635-316bc21d8016": "ĐH Y Dược Huế 2024",
}
# Bài riêng của bệnh trong sách nhưng bệnh chưa có trong danh sách: lấy tên theo tiêu đề bài.
# ID có sẵn trong bảng bệnh chuẩn dùng chung; "disease:book_*" là bệnh bảng đó không có.
BOOK_DISEASES = {
    "disease:21948": "lao da", "disease:1628": "nấm móng", "disease:1209": "hạt cơm", "disease:8364": "hội chứng Raynaud",
    "disease:21739": "sẩn ngứa", "disease:4497_6718_5976_2897_2896": "giang mai", "disease:4277": "lậu",
    "disease:5701": "nhiễm Chlamydia trachomatis sinh dục – tiết niệu", "disease:2191": "u ống tuyến mồ hôi",
    "disease:10962_7758_14622_19272_6588_18865_17667_17673_17672_44663": "dày sừng lòng bàn tay, bàn chân di truyền",
    "disease:19289": "sạm da", "disease:9902": "bệnh porphyrin da",
    "disease:book_nhot": "nhọt", "disease:book_nam_toc": "nấm tóc", "disease:book_viem_am_dao_trung_roi": "viêm âm đạo do trùng roi",
    "disease:book_ram_ma": "rám má", "disease:book_aphthose": "bệnh Aphthose", "disease:book_da_nghe_nghiep": "bệnh da nghề nghiệp",
}
# Tiêu đề bài trong sách khác tên trong danh sách: thêm làm đồng nghĩa để bước khớp tiêu đề nhận ra bài
TITLE_SYNONYMS = {
    "disease:5982": ["bệnh da do nấm sợi"],
    "disease:2026": ["bệnh da và niêm mạc do Candida"],
    "disease:6014": ["viêm âm hộ - âm đạo do nấm Candida"],
    "disease:15614_6565": ["bệnh viêm da dạng herpes của Duhring-Brocq"],
    "disease:5105_5012": ["ung thư tế bào hắc tố"],
    "disease:7417": ["dị sừng nang lông"],
}
# LLM trích đôi khi ghi luôn ID vào chỗ cách gọi ("descriptor:black")
ID_LIKE = re.compile(r"^[a-z]+:[a-z0-9_]+$", re.IGNORECASE)
# chữ Latin không dấu: tên/đồng nghĩa tiếng Anh của bảng bệnh dùng chung, không có trong sách tiếng Việt
LATIN_ONLY = re.compile(r"^[\x00-\x7f]+$")


def count_book_forms(states: list[dict]) -> tuple[dict[str, Counter], dict[str, set[str]]]:
    """Đếm cách gọi trong sách của từng thuật ngữ, kể cả cách gọi gán riêng từng sách (bindings); cụm ghép (compose) chỉ ghi sách."""
    forms: dict[str, Counter] = defaultdict(Counter)
    books: dict[str, set[str]] = defaultdict(set)
    for state in states:
        document_id = state["book"]["book"]["document_id"]
        composed = {key.split("|", 1)[1] for key in state.get("compose") or {}}
        for key, value_id in (state.get("bindings") or {}).items():
            forms[value_id][key.split("|", 1)[1]] += 1
            books[value_id].add(document_id)
        for part_ids in (state.get("compose") or {}).values():
            for value_id in part_ids:
                books[value_id].add(document_id)
        for candidate in state["book"]["candidates"]:
            for mention in candidate.get("mentions") or []:
                value_id, text = mention.get("value_id"), mention["text"].strip()
                if not value_id:
                    continue
                books[value_id].add(document_id)
                if text and not ID_LIKE.match(text) and text.lower() not in composed:
                    forms[value_id][text] += 1
    return forms, books


def pick_name(current: str, forms: Counter) -> str:
    """Tên chính là cách gọi gặp nhiều nhất trong sách; tên cũ cũng là cách gọi trong sách thì giữ khi hoà."""
    by_key: Counter = Counter()
    for text, count in forms.items():
        by_key[exact_key(text)] += count
    if not by_key:
        return current
    top = max(by_key.values())
    if by_key.get(exact_key(current), 0) == top:
        return current
    key = next(k for k, count in by_key.most_common() if count == top)
    text = max((t for t in forms if exact_key(t) == key), key=lambda t: forms[t])
    return text[0].upper() + text[1:] if text[0].islower() else text


def build(values: Vocabulary, states: list[dict], keep_ids: set[str], keep_all_diseases: bool = False) -> tuple[Vocabulary, dict]:
    forms, books = count_book_forms(states)
    disease_books: dict[str, set[str]] = defaultdict(set)
    for state in states:
        for candidate in state["book"]["candidates"]:
            disease_books[candidate["source"]["disease_id"]].add(state["book"]["book"]["document_id"])
    terms = {term.id: term for term in values.terms}
    kept = {ident for ident in forms.keys() | books.keys() | keep_ids if ident in terms}

    renamed, dropped_synonyms = [], []
    owners: dict[tuple[str, str], str] = {}
    result = []
    for ident in sorted(kept):
        term = terms[ident].model_copy(deep=True)
        # chỉ giữ thông tin từ ba giáo trình tiếng Việt: bỏ tên tiếng Anh, mã chuẩn, evidence, định nghĩa tiếng Anh, cây vị trí
        if books.get(ident):
            term.source = "Giáo trình: " + ", ".join(BOOKS[d] for d in BOOKS if d in books[ident])
        term.name_en, term.standard_ids, term.match, term.evidence = "", [], {}, []
        term.definition_en, term.parent = None, None
        term.definitions = [item for item in term.definitions if item.document_id in BOOKS]
        book_forms = forms.get(ident, Counter())
        name = pick_name(term.name_vi, book_forms)
        if name != term.name_vi:
            renamed.append({"id": ident, "old": term.name_vi, "new": name})
        term.name_vi = name
        # thuật ngữ chỉ có trong sách dưới dạng thành phần của cụm ghép thì không có cách gọi riêng: giữ tên, không đồng nghĩa
        term.synonyms = list(dict.fromkeys(text.strip() for text in book_forms))
        result.append(term)
        owners.setdefault((term.kind, exact_key(name)), ident)

    # đồng nghĩa trùng tên của thuật ngữ khác cùng loại thì bỏ, để mỗi cách gọi trỏ đúng một thuật ngữ
    for term in result:
        synonyms = []
        for text in term.synonyms:
            key = (term.kind, exact_key(text))
            if key == (term.kind, exact_key(term.name_vi)):
                continue
            owner = owners.setdefault(key, term.id)
            if owner != term.id:
                dropped_synonyms.append({"id": term.id, "synonym": text, "owner": owner})
                continue
            synonyms.append(text)
        term.synonyms = synonyms

    removed = sorted(set(terms) - kept)
    review = {
        "kept": len(result),
        "removed": [{"id": i, "kind": terms[i].kind, "name_vi": terms[i].name_vi} for i in removed],
        "renamed": renamed,
        "dropped_synonyms": dropped_synonyms,
        "single_mention": sorted(i for i in kept if sum(forms.get(i, Counter()).values()) == 1),
        "books": {i: len(books.get(i, ())) for i in sorted(kept)},
    }
    # chỉ giữ bệnh có tri thức trích từ sách; nhóm cha bị bỏ thì bệnh con không còn cha
    known = {disease.id for disease in values.diseases}
    all_diseases = [d.model_copy(update={"synonyms": [*d.synonyms, *TITLE_SYNONYMS.get(d.id, [])]}) for d in values.diseases]
    concepts = get_concept_table()
    for disease_id, name in BOOK_DISEASES.items():
        if disease_id not in known:
            concept = concepts.get(disease_id)
            all_diseases.append(DiseaseValue(id=disease_id, name_vi=name, disease_kind=concept.kind if concept else "disease"))
    kept_diseases = {d.id for d in all_diseases if keep_all_diseases or disease_books.get(d.id)}
    review["removed_diseases"] = [{"id": d.id, "name_vi": d.name_vi} for d in all_diseases if d.id not in kept_diseases]
    diseases = []
    for disease in all_diseases:
        if disease.id not in kept_diseases:
            continue
        source = "Giáo trình: " + ", ".join(BOOKS[d] for d in BOOKS if d in disease_books[disease.id]) if disease_books.get(disease.id) else ""
        synonyms = [name for name in disease.synonyms if not LATIN_ONLY.match(name)]
        parent = disease.parent if disease.parent in kept_diseases else None
        diseases.append(disease.model_copy(update={"name_en": "", "source": source, "synonyms": synonyms, "standard_ids": [],
                                                   "icd10_source": None, "icd10_match": None, "parent": parent}))
    sources = {name: {"document_id": document_id} for document_id, name in BOOKS.items()}
    data = {**values.model_dump(mode="json"), "version": f"book-vocabulary-{datetime.now():%Y-%m-%d}", "sources": sources,
            "terms": [t.model_dump(mode="json") for t in result], "diseases": [d.model_dump(mode="json") for d in diseases]}
    return Vocabulary.model_validate(data), review


def trim_diseases(values: Vocabulary, states: list[dict]) -> Vocabulary:
    """Chốt bộ đang dùng: giữ nguyên thuật ngữ, chỉ bỏ bệnh không có câu trích nào trong ba sách."""
    disease_books: dict[str, set[str]] = defaultdict(set)
    for state in states:
        for candidate in state["book"]["candidates"]:
            disease_books[candidate["source"]["disease_id"]].add(state["book"]["book"]["document_id"])
    kept = {d.id for d in values.diseases if disease_books.get(d.id)}
    diseases = []
    for disease in values.diseases:
        if disease.id in kept:
            source = "Giáo trình: " + ", ".join(BOOKS[d] for d in BOOKS if d in disease_books[disease.id])
            diseases.append(disease.model_copy(update={"source": source, "parent": disease.parent if disease.parent in kept else None}))
    print("Bỏ bệnh không có câu trích:", ", ".join(d.name_vi for d in values.diseases if d.id not in kept))
    return values.model_copy(update={"diseases": diseases, "version": f"book-vocabulary-{datetime.now():%Y-%m-%d}"})


def main() -> None:
    parser = argparse.ArgumentParser(description="Lập bộ thuật ngữ từ ba giáo trình tiếng Việt")
    parser.add_argument("--activate", action="store_true", help="sao lưu bộ đang dùng rồi thay bằng book-vocabulary.json")
    parser.add_argument("--all-diseases", action="store_true", help="giữ mọi bệnh (trước khi trích lại đồ thị); mặc định chỉ giữ bệnh có tri thức trích")
    parser.add_argument("--trim-diseases", action="store_true", help="giữ nguyên thuật ngữ đang dùng, chỉ bỏ bệnh không có câu trích")
    parser.add_argument("--review", type=Path, help="ghi danh sách thay đổi để rà soát")
    args = parser.parse_args()

    from app.controller.deps import get_document_graph_service
    from app.services.book_graph_reconciliation import index_terms
    from app.services.document_graph_service import VOCAB_FILE, validate_vocabulary

    graph = get_document_graph_service()
    if args.activate:
        values = Vocabulary.model_validate_json(OUTPUT.read_bytes())
        validate_vocabulary(values)
        with graph.repo.lock_vocabulary():
            backup = f"graph/controlled-vocabulary.backup-{datetime.now():%Y%m%d-%H%M%S}.json"
            graph.repo.files.write_json(backup, graph.current_values().model_dump(mode="json"))
            index_terms(values)
            graph.repo.files.write_json(VOCAB_FILE, values.model_dump(mode="json", exclude_defaults=True))
        print(f"Đã thay bộ đang dùng ({len(values.terms)} thuật ngữ), bản cũ ở {backup}")
        return

    states = [graph.read_state(document_id)[1] for document_id in BOOKS]
    if args.trim_diseases:
        values = trim_diseases(graph.current_values(), states)
        validate_vocabulary(values)
        OUTPUT.write_text(json.dumps(values.model_dump(mode="json", exclude_defaults=True), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{len(values.terms)} thuật ngữ, {len(values.diseases)} bệnh → {OUTPUT.name}")
        return
    # khung khám bệnh da liễu: nghiệm pháp và kết quả xét nghiệm sách chỉ mô tả rải rác, màn chẩn đoán cần đủ
    exam_ids = {term["id"] for term in json.loads((SEED / "exam-baseline.json").read_bytes())["terms"]}
    values, review = build(graph.current_values(), states, exam_ids, args.all_diseases)
    validate_vocabulary(values)
    OUTPUT.write_text(json.dumps(values.model_dump(mode="json", exclude_defaults=True), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Giữ {review['kept']}, bỏ {len(review['removed'])}, đổi tên {len(review['renamed'])}, "
          f"bỏ đồng nghĩa trùng {len(review['dropped_synonyms'])} → {OUTPUT.name}")
    if args.review:
        args.review.write_text(json.dumps(review, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
