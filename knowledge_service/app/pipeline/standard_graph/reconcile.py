import asyncio
import difflib
import json
import logging
import re
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from derma_shared.disease_concepts import exact_key, normalize_name

from app.infra.llm_client import LLMClient, LLMError
from app.pipeline.standard_graph.extract import PART_KINDS, TermIndex, resolve_graph_candidate
from app.pipeline.standard_graph.prompt import TERM_EN_PROMPT
from app.pipeline.standard_graph.schema import Chunk, Draft, Edge, Node

logger = logging.getLogger(__name__)
ACTIONS = ("synonym", "new", "specialize", "compose", "reject")
PART_RELATIONS = {kind: rel for rel, kind in PART_KINDS.items()}


def get_cluster_key(kind: str, text: str, *, keep_accents: bool = False) -> str:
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
            main_key = get_cluster_key(item["kind"], item["text"], keep_accents=not merge_translations)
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


def fill_term_en(candidates: list[dict], llm: LLMClient, batch: int = 50) -> int:
    """Điền tên tiếng Anh để hỗ trợ gom cụm và tra tên chuẩn."""
    async def call(system: str, payload: str) -> Any:
        return llm.complete_json(system, payload)

    return asyncio.run(fill_term_en_async(candidates, call, batch=batch, concurrency=1))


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
    offered = {c["id"] for c in item.get("candidates", [])}
    if action not in ACTIONS:
        return f"action phải là một trong {ACTIONS}"
    if action == "synonym" and (item.get("target") not in index.terms or index.terms[item["target"]].kind != kind):
        return "synonym cần target là value đang có cùng loại"
    if action in ("new", "specialize"):
        if not str(item.get("name_vi", "")).strip() or not str(item.get("name_en", "")).strip():
            return "value mới cần name_vi và name_en"
        if item.get("code") and item["code"] not in offered:
            return "code phải lấy từ danh sách candidates"
        if item.get("code") and item["code"] in index.terms:
            return f"code đã là value {index.terms[item['code']].kind} đang có, dùng synonym hoặc sửa kind"
        code = None
        for offered_code in item.get("candidates", []):
            if offered_code["id"] == item.get("code"):
                code = offered_code
                break
        # LLM hay gắn mã của khái niệm gần nghĩa (Papule kèm mã Skin plaque); tên phải khớp mã thì build mới tra đúng
        if code:
            code_names = {normalize_name(name) for name in (code["name"], *code.get("synonyms", []))}
            if normalize_name(item["name_en"]) not in code_names:
                return f"name_en lệch với code ({code['name']})"
    if action == "specialize" and (kind != "BodySite" or index.terms.get(item.get("target", "")) is None
                                   or index.terms[item["target"]].kind != "BodySite"):
        return "specialize chỉ dùng cho BodySite, target là vị trí cha đang có"
    if action == "compose":
        parts = item.get("compose") or []
        all_parts_known = all(len(index.lookup(part.get("kind", ""), part.get("term", ""))) == 1 for part in parts)
        if len(parts) < 2 or not all_parts_known:
            return "compose cần ít nhất hai {kind, term} khớp đúng một value đang có"
        if any(p["kind"] not in PART_RELATIONS for p in parts):
            return "compose chỉ ghép các thành phần của biểu hiện (tổn thương, màu, vị trí...)"
    return ""


def slugify(text: str) -> str:
    """Chuẩn hóa tên tiếng Anh để tạo phần tên của ID nội bộ."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def apply_suggestions(terms: list[dict], suggestions: list[dict], index: TermIndex,
                      catalog: dict[str, dict], *, keep_accents: bool = False) -> tuple[dict[str, list[str]], list[str]]:
    """Áp dụng các đề xuất đã được duyệt."""
    term_by_id = {term["id"]: term for term in terms if "id" in term}
    added_terms: dict[tuple[str, str], dict] = {}
    compose: dict[str, list[str]] = {}
    errors: list[str] = []
    name_key = exact_key if keep_accents else normalize_name
    for item in suggestions:
        if not item.get("accept"):
            continue
        error = check_suggestion(item, index)
        if error:
            errors.append(f"{item['key']}: {error}")
            continue
        names: list[str] = list(dict.fromkeys(item["texts"]))
        if not keep_accents and item.get("term_en") and item["term_en"] not in names:
            names.append(item["term_en"])

        if item["action"] == "synonym":
            add_synonyms(term_by_id[item["target"]], names, name_key)
        elif item["action"] in ("new", "specialize"):
            code = catalog.get(item.get("code") or "")
            # Hai cụm cùng mã chuẩn hoặc cùng tên tiếng Anh là một value: gộp đồng nghĩa thay vì tạo trùng
            identity_keys = [(item["kind"], normalize_name(item["name_en"]))]
            if code:
                identity_keys.append((item["kind"], code["id"]))
            term = None
            for key in identity_keys:
                if key in added_terms:
                    term = added_terms[key]
                    break
            if term is None:
                term = build_new_term(item, code)
                terms.append(term)
            for key in identity_keys:
                added_terms[key] = term
            add_synonyms(term, names, name_key)
        elif item["action"] == "compose":
            part_ids = [next(iter(index.lookup(part["kind"], part["term"]))) for part in item["compose"]]
            for text in item["texts"]:
                compose[get_cluster_key(item["kind"], text, keep_accents=keep_accents)] = part_ids
    return compose, errors


def add_synonyms(term: dict, names: list[str], name_key: Callable[[str], str]) -> None:
    known = {name_key(name) for name in (term["name_vi"], term["name_en"], *term.get("synonyms", []))}
    new_names = [name for name in names if name_key(name) not in known]
    term["synonyms"] = [*term.get("synonyms", []), *new_names]


def build_new_term(item: dict, code: dict | None) -> dict:
    term: dict = {"kind": item["kind"], "name_vi": item["name_vi"].strip(), "name_en": item["name_en"].strip(), "synonyms": []}
    if code:
        term["match"] = {code["source"]: code["name"]}
    # triệu chứng khớp HPO thì build lấy mã HPO làm ID
    uses_hpo_id = bool(code) and code["source"] == "HPO" and item["kind"] in ("Symptom", "ClinicalSign", "SystemicFinding")
    if not uses_hpo_id:
        term["id"] = f"{item['kind']}:{slugify(term['name_en'])}"
    if item["action"] == "specialize":
        term["parent"] = item["target"]
    return term


def split_composed(draft: Draft, compose: dict[str, list[str]], index: TermIndex, *, keep_accents: bool = False) -> Draft:
    """Thay thành phần biểu hiện ghép nhiều khái niệm bằng các node value riêng."""
    nodes, edges = list(draft.nodes), list(draft.edges)
    for node in draft.nodes:
        part_ids = compose.get(get_cluster_key(node.kind, node.term, keep_accents=keep_accents))
        if not part_ids:
            continue
        part_edge = None
        for edge in draft.edges:
            if edge.target == node.ref and edge.relation in PART_KINDS:
                part_edge = edge
                break
        if part_edge is None:
            continue
        nodes.remove(node)
        edges.remove(part_edge)
        for number, part_id in enumerate(part_ids):
            kind = index.terms[part_id].kind
            part_ref = f"{node.ref}-{number}"
            relation = PART_RELATIONS[kind]
            nodes.append(Node(ref=part_ref, kind=kind, term=part_id))
            edges.append(Edge(source=part_edge.source, relation=relation, target=part_ref,
                              properties=part_edge.properties if relation == "SITE" else {}))
    return Draft(quote=draft.quote, nodes=nodes, edges=edges)


def recheck_candidate(
    cand: dict, diseases: dict[str, dict], index: TermIndex, compose: dict[str, list[str]], *, keep_accents: bool = False,
    bindings: dict[str, str] | None = None,
) -> dict:
    """Đối chiếu lại bản nháp đã lưu sau khi cập nhật bộ value."""
    source = cand["source"]
    chunk = Chunk(id=source["chunk_id"], section_id="", title=source.get("section_title", ""), disease_id=source["disease_id"],
                  page=source["original_page"], original_page=source["original_page"], text=cand["quote"])
    result_keys = ("status", "unresolved", "draft", "nodes", "edges", "error", "id", "decision")
    base = {key: value for key, value in cand.items() if key not in result_keys}
    try:
        draft = Draft.model_validate(cand["draft"])
        for node in draft.nodes:
            # người duyệt đã chọn value cho cách gọi này: thay tên bằng ID value
            bound_id = bindings.get(get_cluster_key(node.kind, node.term, keep_accents=keep_accents)) if bindings else None
            if bound_id:
                node.term = bound_id
        draft = split_composed(draft, compose, index, keep_accents=keep_accents)
        item = resolve_graph_candidate(draft, chunk, diseases, index)
    except ValueError as exc:
        logger.warning("Candidate %s không còn hợp lệ khi đối chiếu lại: %s", cand["id"], exc)
        return {**base, "status": "invalid", "error": str(exc), "draft": cand["draft"]}
    if "unresolved" in item:
        return {**base, "status": "unresolved", "unresolved": item["unresolved"], "draft": item["draft"]}
    return {**base, "status": "candidate", "nodes": item["nodes"], "edges": item["edges"]}
