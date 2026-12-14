import asyncio
import difflib
import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any

from pydantic import ValidationError

from derma_shared.disease_concepts import exact_key, normalize_name

from app.infra.llm_client import LLMError
from app.pipeline.document_ingest.textutil import norm
from app.pipeline.standard_graph.extract import (
    PART_KINDS, TermIndex, build_graph_draft_from_llm_item, describe_validation_error, resolve_graph_candidate,
)
from app.pipeline.standard_graph.prompt import TERM_EN_PROMPT
from app.pipeline.standard_graph.schema import Chunk

logger = logging.getLogger(__name__)
# Ưu tiên đúng nghĩa: cụm cụ thể hơn thuật ngữ có sẵn thành thuật ngữ mới kèm cha, không ép vào thuật ngữ gần nghĩa
ACTIONS = ("synonym", "new", "reject", "insufficient")
# Loại có cây phân cấp: BodySite qua PART_OF, các loại còn lại qua IS_A
PARENT_KINDS = ("BodySite", "Lesion", "Descriptor", "Symptom")
ASPECTS = ("màu", "hình dạng", "phân bố", "bề mặt", "bờ", "mật độ", "độ sâu", "chứa", "khác")
NEW_TERM_SOURCE = "Tự thêm từ sách"


def get_cluster_key(kind: str, text: str, *, keep_accents: bool = True) -> str:
    """Tạo khóa để gom các cách gọi theo loại và chữ chuẩn hóa."""
    return f"{kind}|{exact_key(text) if keep_accents else normalize_name(text)}"


def collect_unresolved(candidates: list[dict], *, merge_translations: bool = True) -> list[dict]:
    """Gom các thuật ngữ chưa map được, cùng loại và trùng cách gọi hoặc tên Anh."""
    # union-find: cách gọi tiếng Việt và tên tiếng Anh của cùng một mục nối vào cùng một cụm
    parent: dict[str, str] = {}

    def find_root(key: str) -> str:
        while parent.setdefault(key, key) != key:
            key = parent[key]
        return key

    mentions: list[tuple[str, dict, dict]] = []
    for candidate in candidates:
        if candidate.get("status") != "unresolved" or candidate.get("decision") == "rejected":
            continue
        for item in candidate["unresolved"]:
            main_key = get_cluster_key(item["kind"], item["text"])
            if merge_translations and item.get("term_en") and normalize_name(item["term_en"]):
                english_key = get_cluster_key(item["kind"], item["term_en"])
                parent[find_root(english_key)] = find_root(main_key)
            mentions.append((main_key, item, candidate))

    clusters: dict[str, dict] = {}
    for key, item, candidate in mentions:
        root = find_root(key)
        cluster = clusters.setdefault(root, {"kind": item["kind"], "texts": [], "term_en": "", "count": 0, "examples": []})
        cluster["key"] = root
        cluster["count"] += 1
        if item["text"] not in cluster["texts"]:
            cluster["texts"].append(item["text"])
        cluster["term_en"] = cluster["term_en"] or item.get("term_en", "")
        already_example = any(example["candidate_id"] == candidate["id"] for example in cluster["examples"])
        if len(cluster["examples"]) < 3 and not already_example:
            cluster["examples"].append({"candidate_id": candidate["id"], "quote": candidate["quote"],
                                        "disease_id": candidate["source"]["disease_id"]})
    return sorted(clusters.values(), key=lambda cluster: (-cluster["count"], cluster["key"]))


async def fill_term_en_async(
    candidates: list[dict], call_llm_json: Callable[[str, str], Awaitable[Any]], *, batch: int = 50, concurrency: int = 4,
) -> int:
    """Điền tên tiếng Anh cho nhiều lô thuật ngữ song song."""
    items_missing_english: dict[tuple[str, str], list[dict]] = defaultdict(list)
    example_quotes: dict[tuple[str, str], str] = {}
    for candidate in candidates:
        if candidate.get("status") != "unresolved":
            continue
        for item in candidate.get("unresolved", []):
            if str(item.get("term_en", "")).strip():
                continue
            key = (item["kind"], item["text"])
            items_missing_english[key].append(item)
            example_quotes.setdefault(key, candidate["quote"])

    keys = list(items_missing_english)
    gate = asyncio.Semaphore(concurrency)

    async def translate_batch(start: int) -> Any:
        terms = [{"kind": kind, "text": text, "example": example_quotes[(kind, text)]} for kind, text in keys[start:start + batch]]
        try:
            async with gate:
                return await call_llm_json(TERM_EN_PROMPT, json.dumps({"terms": terms}, ensure_ascii=False))
        except LLMError as exc:
            logger.warning("Lô dịch term_en %d lỗi LLM, tra bằng chữ tiếng Việt: %s", start // batch + 1, exc)
            return None

    batch_results = await asyncio.gather(*(translate_batch(start) for start in range(0, len(keys), batch)))
    filled = 0
    for batch_result in batch_results:
        if not isinstance(batch_result, dict):
            continue
        for row in batch_result.get("items", []):
            if not isinstance(row, dict):
                continue
            term_en = str(row.get("term_en", "")).strip()
            if not term_en:
                continue
            for item in items_missing_english.get((row.get("kind", ""), row.get("text", "")), []):
                item["term_en"] = term_en
                filled += 1
    return filled


def build_name_index(rows: list[dict]) -> dict[str, dict[str, set[str]]]:
    """Lập chỉ mục tên để tìm ứng viên theo chữ."""
    keys_by_kind_and_name: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for row in rows:
        for kind in row["kinds"]:
            for name in (row["name"], *row["synonyms"]):
                normalized = normalize_name(name)
                if normalized:
                    keys_by_kind_and_name[kind][normalized].add(row["key"])
    return keys_by_kind_and_name


def rank_lexical(queries: list[str], names: dict[str, set[str]], limit: int = 5) -> list[str]:
    """Xếp hạng ứng viên theo tên, ưu tiên khớp chính xác trước fuzzy trong mỗi truy vấn."""
    ranked: list[str] = []
    for query in queries:
        normalized = normalize_name(query)
        if not normalized:
            continue
        ranked += sorted(names.get(normalized, ()))
        for close_name in difflib.get_close_matches(normalized, names.keys(), n=limit, cutoff=0.75):
            ranked += sorted(names[close_name])
    unique_ranked = list(dict.fromkeys(ranked))
    return unique_ranked[:limit]


def rrf(rankings: list[list[str]], k: int = 60) -> list[str]:
    """Gộp nhiều bảng xếp hạng bằng Reciprocal Rank Fusion."""
    scores: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for rank, key in enumerate(ranking):
            scores[key] += 1 / (k + rank + 1)
    return sorted(scores, key=lambda key: (-scores[key], key))


def check_suggestion(item: dict, index: TermIndex) -> str:
    """Kiểm điều kiện của một đề xuất trước khi áp dụng."""
    action, kind = item.get("action"), item["kind"]
    if action not in ACTIONS:
        return f"action phải là một trong {ACTIONS}"
    if action == "synonym" and (item.get("target") not in index.terms or index.terms[item["target"]].kind != kind):
        return "synonym cần target là value đang có cùng loại"
    if action == "new":
        name = str(item.get("name_vi") or "").strip()
        if exact_key(name) not in {exact_key(text) for text in item.get("texts", [])}:
            return "new cần name_vi là một cách gọi trong texts"
        if index.lookup(kind, name):
            return "tên đã thuộc thuật ngữ cùng loại, dùng synonym"
        if kind == "Descriptor" and item.get("aspect") not in ASPECTS:
            return f"Descriptor mới cần aspect một trong {ASPECTS}"
        parent = item.get("parent") or ""
        if parent and (kind not in PARENT_KINDS or parent not in index.terms or index.terms[parent].kind != kind):
            return f"parent phải là id thuật ngữ đang có cùng loại, chỉ cho loại {PARENT_KINDS}"
    if action in ("synonym", "new"):
        # cách gọi thêm vào bộ phải là chữ của sách, không phải chữ LLM diễn đạt lại
        quotes = [exact_key(example["quote"]) for example in item.get("examples", [])]
        if not any(exact_key(text) in quote for text in item.get("texts", []) for quote in quotes):
            return "cụm gốc không nằm trong câu trích ví dụ"
    return ""


def apply_suggestions(terms: list[dict], suggestions: list[dict], index: TermIndex, *, keep_accents: bool = True) -> list[str]:
    """Áp dụng các đề xuất đã được duyệt."""
    term_by_id = {term["id"]: term for term in terms}
    errors: list[str] = []
    name_key = exact_key if keep_accents else normalize_name
    # mỗi tên (theo loại) chỉ thuộc một value: tên trùng làm lookup trả nhiều value và không khớp được nữa
    owners: dict[tuple[str, str], dict] = {}
    for term in terms:
        for name in filter(None, (term["name_vi"], term.get("name_en"), *term.get("synonyms", []))):
            owners.setdefault((term["kind"], name_key(name)), term)
    for item in suggestions:
        if not item.get("accept"):
            continue
        error = check_suggestion(item, index)
        if error:
            errors.append(f"{item['key']}: {error}")
            continue
        # chỉ thêm cách gọi trong sách; term_en do LLM dịch, không đưa vào bộ thuật ngữ
        names: list[str] = list(dict.fromkeys(item["texts"]))

        if item["action"] == "synonym":
            add_synonyms(term_by_id[item["target"]], names, name_key, owners)
        elif item["action"] == "new":
            name = item["name_vi"].strip()
            # hai cụm trong cùng lượt đề xuất cùng một tên mới: là một thuật ngữ, cụm sau thành đồng nghĩa
            term = owners.get((item["kind"], name_key(name)))
            if term is None:
                term = {"id": get_new_term_id(item["kind"], name, term_by_id), "kind": item["kind"], "name_vi": name,
                        "synonyms": [], "source": NEW_TERM_SOURCE}
                if item["kind"] == "Descriptor":
                    term["aspect"] = item["aspect"]
                if item.get("parent"):
                    term["parent"] = item["parent"]
                terms.append(term)
                term_by_id[term["id"]] = term
                owners[(item["kind"], name_key(name))] = term
            add_synonyms(term, names, name_key, owners)
    return errors


def get_new_term_id(kind: str, name: str, term_by_id: dict[str, dict]) -> str:
    base = f"{kind}:{norm(name).replace(' ', '_')}"
    term_id, number = base, 2
    while term_id in term_by_id:
        term_id, number = f"{base}_{number}", number + 1
    return term_id


def add_synonyms(term: dict, names: list[str], name_key: Callable[[str], str], owners: dict[tuple[str, str], dict]) -> None:
    known = {name_key(name) for name in filter(None, (term["name_vi"], term.get("name_en"), *term.get("synonyms", [])))}
    for name in names:
        key = name_key(name)
        if key in known:
            continue
        owner = owners.setdefault((term["kind"], key), term)
        if owner is not term:
            # thường là tên tiếng Anh chung ("nodule", "hand") của nhiều cụm: giữ ở value đầu tiên
            logger.warning("Bỏ đồng nghĩa '%s' của %s: đã là tên của %s", name, term["id"], owner["id"])
            continue
        term["synonyms"] = [*term.get("synonyms", []), name]
        known.add(key)


def bind_terms(body: dict, bindings: dict[str, str], *, keep_accents: bool = True) -> None:
    """Thay chữ sách bằng ID value người duyệt đã chọn cho cách gọi đó (sửa `body` tại chỗ)."""
    def bind(kind: str, holder: dict) -> None:
        bound_id = bindings.get(get_cluster_key(kind, str(holder.get("term", "")), keep_accents=keep_accents))
        if bound_id:
            holder["term"] = bound_id
    for part in [*body.get("parts", []), *(body.get("result") or {}).get("parts", [])]:
        bind(PART_KINDS.get(part.get("relation", ""), ""), part)
    for node in body.get("nodes", []):
        bind(node.get("kind", ""), node)
    if isinstance(body.get("exposure"), dict):
        bind(body["exposure"].get("kind", ""), body["exposure"])


def drop_rejected_parts(body: dict, rejected: set[str], *, keep_accents: bool = True) -> None:
    """Bỏ part có cách gọi đã bị loại (sửa `body` tại chỗ): phần còn lại của câu vẫn được nạp."""
    def keep(part: dict) -> bool:
        kind = PART_KINDS.get(part.get("relation", ""), "")
        return get_cluster_key(kind, str(part.get("term", "")), keep_accents=keep_accents) not in rejected
    if body.get("parts"):
        body["parts"] = [part for part in body["parts"] if keep(part)]
    if (body.get("result") or {}).get("parts"):
        body["result"]["parts"] = [part for part in body["result"]["parts"] if keep(part)]


def recheck_candidate(
    cand: dict, diseases: dict[str, dict], index: TermIndex, *, keep_accents: bool = True,
    bindings: dict[str, str] | None = None, rejected: set[str] | None = None,
) -> dict:
    """Đối chiếu lại bản nháp đã lưu sau khi cập nhật bộ value."""
    source = cand["source"]
    chunk = Chunk(id=source["chunk_id"], section_id="", title=source.get("section_title", ""), disease_id=source["disease_id"],
                  page=source["original_page"], original_page=source["original_page"], text=cand["quote"])
    result_keys = ("status", "unresolved", "draft", "mentions", "nodes", "edges", "error", "id", "decision")
    base = {key: value for key, value in cand.items() if key not in result_keys}
    try:
        body = deepcopy(cand["draft"])
        bind_terms(body, bindings or {}, keep_accents=keep_accents)
        drop_rejected_parts(body, rejected or set(), keep_accents=keep_accents)
        draft = build_graph_draft_from_llm_item(body, source["disease_id"], index)
        item = resolve_graph_candidate(draft, chunk, diseases, index, [row["quote"] for row in cand.get("more_quotes", [])])
    except ValueError as exc:
        message = describe_validation_error(exc) if isinstance(exc, ValidationError) else str(exc)
        logger.warning("Candidate %s không còn hợp lệ khi đối chiếu lại: %s", cand["id"], message)
        return {**base, "status": "invalid", "error": message, "draft": cand["draft"]}
    # draft giữ bản gốc (chữ trong sách), không lưu bản đã thay ID: lần re-grounding sau vẫn đi từ chữ gốc
    common = {"draft": cand["draft"], "mentions": item["mentions"]}
    if "unresolved" in item:
        return {**base, **common, "status": "unresolved", "unresolved": item["unresolved"]}
    return {**base, **common, "status": "candidate", "nodes": item["nodes"], "edges": item["edges"]}
