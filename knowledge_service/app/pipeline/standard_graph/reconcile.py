import asyncio
import difflib
import json
import logging
import re
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import ValidationError

from derma_shared.disease_concepts import exact_key, normalize_name

from app.infra.llm_client import LLMError
from app.pipeline.standard_graph.extract import (
    PART_KINDS, TermIndex, describe_validation_error, get_vocab_kind, resolve_graph_candidate,
)
from app.pipeline.standard_graph.prompt import TERM_EN_PROMPT
from app.pipeline.standard_graph.schema import EDGE_FIELDS, Chunk, Draft, Edge, Node

logger = logging.getLogger(__name__)
ORGANS = ("toàn thân", "cơ xương khớp", "thận", "tim mạch", "phổi", "thần kinh", "tâm thần", "tiêu hoá", "gan", "huyết học",
          "hạch bạch huyết", "mắt", "khác")
ASPECTS = ("màu", "hình dạng", "phân bố", "bề mặt", "bờ", "độ sâu", "mật độ", "chứa", "độ bền", "nền", "khác")
ACTIONS = ("synonym", "new", "specialize", "compose", "reject", "insufficient")
PART_RELATIONS = {kind: rel for rel, kind in PART_KINDS.items()}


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
        if code and code.get("ambiguous"):
            return f"mã {code['id']} mơ hồ (cùng tên với mã khác trong {code['source']}), bỏ code hoặc chọn mã khác"
        # LLM hay gắn mã của khái niệm gần nghĩa (Papule kèm mã Skin plaque); tên phải khớp mã để không gắn nhầm
        if code:
            code_names = {normalize_name(name) for name in (code["name"], *code.get("synonyms", []))}
            if normalize_name(item["name_en"]) not in code_names:
                return f"name_en lệch với code ({code['name']})"
    if action in ("new", "specialize") and kind == "Descriptor" and item.get("aspect") not in ASPECTS:
        return f"Descriptor cần aspect một trong {ASPECTS}"
    if action == "new" and kind == "SystemicFinding" and item.get("organ") not in ORGANS:
        return f"SystemicFinding cần organ một trong {ORGANS}"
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
                      *, keep_accents: bool = True) -> tuple[dict[str, list[str]], list[str]]:
    """Áp dụng các đề xuất đã được duyệt."""
    term_by_id = {term["id"]: term for term in terms if "id" in term}
    added_terms: dict[tuple[str, str], dict] = {}
    compose: dict[str, list[str]] = {}
    errors: list[str] = []
    name_key = exact_key if keep_accents else normalize_name
    # mỗi tên (theo loại) chỉ thuộc một value: tên trùng làm lookup trả nhiều value và không khớp được nữa
    owners: dict[tuple[str, str], dict] = {}
    for term in terms:
        for name in (term["name_vi"], term["name_en"], *term.get("synonyms", [])):
            owners.setdefault((term["kind"], name_key(name)), term)
    for item in suggestions:
        if not item.get("accept"):
            continue
        error = check_suggestion(item, index)
        if error:
            errors.append(f"{item['key']}: {error}")
            continue
        names: list[str] = list(dict.fromkeys(item["texts"]))
        if item.get("term_en") and item["term_en"] not in names:
            names.append(item["term_en"])

        if item["action"] == "synonym":
            add_synonyms(term_by_id[item["target"]], names, name_key, owners)
        elif item["action"] in ("new", "specialize"):
            # Hai cụm cùng mã chuẩn hoặc cùng tên tiếng Anh là một value: gộp đồng nghĩa thay vì tạo trùng
            identity_keys = [(item["kind"], normalize_name(item["name_en"]))]
            if item.get("code"):
                identity_keys.append((item["kind"], item["code"]))
            term = None
            for key in identity_keys:
                if key in added_terms:
                    term = added_terms[key]
                    break
            if term is None:
                # tên mới (kể cả mục con khi specialize) trùng tên một value cùng loại đã có: là đồng nghĩa của value đó, không tạo value thứ hai
                for name in (item["name_vi"], item["name_en"]):
                    term = owners.get((item["kind"], name_key(name)))
                    if term is not None:
                        break
            if term is None:
                term = build_new_term(item)
                if term["id"] in term_by_id:
                    # ID sinh từ tên tiếng Anh đã thuộc value khác (khác hoa/thường, dấu câu): dùng lại value đó
                    term = term_by_id[term["id"]]
                else:
                    terms.append(term)
                    term_by_id[term["id"]] = term
                    for name in (term["name_vi"], term["name_en"]):
                        owners.setdefault((term["kind"], name_key(name)), term)
            for key in identity_keys:
                added_terms[key] = term
            add_synonyms(term, names, name_key, owners)
        elif item["action"] == "compose":
            part_ids = [next(iter(index.lookup(part["kind"], part["term"]))) for part in item["compose"]]
            for text in item["texts"]:
                compose[get_cluster_key(item["kind"], text, keep_accents=keep_accents)] = part_ids
    return compose, errors


def add_synonyms(term: dict, names: list[str], name_key: Callable[[str], str], owners: dict[tuple[str, str], dict]) -> None:
    known = {name_key(name) for name in (term["name_vi"], term["name_en"], *term.get("synonyms", []))}
    for name in names:
        key = name_key(name)
        if key in known:
            continue
        owner = owners.setdefault((term["kind"], key), term)
        if owner is not term:
            # thường là tên tiếng Anh chung ("nodule", "hand") của nhiều cụm: giữ ở value đầu tiên
            logger.warning("Bỏ đồng nghĩa '%s' của %s: đã là tên của %s", name, term.get("id", term["name_en"]), owner.get("id", owner["name_en"]))
            continue
        term["synonyms"] = [*term.get("synonyms", []), name]
        known.add(key)


def build_new_term(item: dict) -> dict:
    term: dict = {"kind": item["kind"], "name_vi": item["name_vi"].strip(), "name_en": item["name_en"].strip(), "synonyms": [],
                  "id": f"{item['kind']}:{slugify(item['name_en'].strip())}"}
    reference = item.get("reference")
    if reference:
        term["standard_ids"] = [reference["id"]]
        term["source"] = reference["source"]
    term["evidence"] = build_evidence(term, reference)
    if reference and reference.get("definition_en"):
        term["definition_en"] = reference["definition_en"]
    if item["action"] == "specialize":
        term["parent"] = item["target"]
    if item["kind"] == "Descriptor":
        term["aspect"] = item["aspect"]
    if item["kind"] == "SystemicFinding":
        term["organ"] = item["organ"]
    return term


def build_evidence(term: dict, reference: dict | None) -> list[dict]:
    """Trường nào khớp nguồn chuẩn thì ghi nguồn đó; còn lại là người duyệt tự quyết (expert_review)."""
    expert = {"source": "expert_review"}
    if reference is None:
        return [{"field": field, **expert} for field in ("label_vi", "label_en", "alignment")]
    cited = {"source": reference["source"], "ref": reference["id"]}
    vi_from_source = bool(reference.get("label_vi")) and normalize_name(reference["label_vi"]) == normalize_name(term["name_vi"])
    evidence = [
        {"field": "label_en", **cited},
        {"field": "label_vi", **(cited if vi_from_source else expert)},
        # tương đương Anh–Việt chỉ có căn cứ khi nguồn có cả hai tên (SNOMED VN) và tên Việt dùng đúng tên nguồn
        {"field": "alignment", **(cited if vi_from_source and "alignment" in reference.get("supports", []) else expert)},
    ]
    if reference.get("definition_en"):
        evidence.append({"field": "definition_en", **cited})
    elif reference["source"] == "ILDS":
        # định nghĩa ILDS không chép (bản quyền): chỉ trỏ bảng và trang
        evidence.append({"field": "definition_en", **cited, "locator": reference.get("locator", {})})
    return evidence


def split_composed(draft: Draft, compose: dict[str, list[str]], index: TermIndex, *, keep_accents: bool = True) -> Draft:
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


def retype_parts(draft: Draft, index: TermIndex) -> Draft:
    """Part LLM ghi sai loại mà bộ value có đúng một value ở loại part khác: đổi loại node và quan hệ part theo bộ value."""
    # bước trích đã tra chéo loại, nhưng value phần lớn sinh ra sau đó ở Reconciliation nên re-grounding phải tra lại
    incoming: dict[str, set[str]] = defaultdict(set)
    for edge in draft.edges:
        incoming[edge.target].add(edge.relation)
    new_kinds: dict[str, str] = {}
    for node in draft.nodes:
        # node còn quan hệ khác ngoài part thì đổi loại sẽ sai schema của quan hệ đó
        if node.kind not in PART_RELATIONS or not incoming[node.ref] or incoming[node.ref] - PART_KINDS.keys():
            continue
        kind = get_vocab_kind(index, node.kind, node.term)
        if kind and kind != node.kind and kind in PART_RELATIONS:
            new_kinds[node.ref] = kind
    if not new_kinds:
        return draft
    nodes = [node.model_copy(update={"kind": new_kinds[node.ref]}) if node.ref in new_kinds else node for node in draft.nodes]
    edges: list[Edge] = []
    for edge in draft.edges:
        kind = new_kinds.get(edge.target)
        if kind:
            relation = PART_RELATIONS[kind]
            properties = {key: value for key, value in edge.properties.items() if key in EDGE_FIELDS[relation]}
            edge = edge.model_copy(update={"relation": relation, "properties": properties})
        edges.append(edge)
    return Draft(quote=draft.quote, nodes=nodes, edges=edges)


def recheck_candidate(
    cand: dict, diseases: dict[str, dict], index: TermIndex, compose: dict[str, list[str]], *, keep_accents: bool = True,
    bindings: dict[str, str] | None = None,
) -> dict:
    """Đối chiếu lại bản nháp đã lưu sau khi cập nhật bộ value."""
    source = cand["source"]
    chunk = Chunk(id=source["chunk_id"], section_id="", title=source.get("section_title", ""), disease_id=source["disease_id"],
                  page=source["original_page"], original_page=source["original_page"], text=cand["quote"])
    result_keys = ("status", "unresolved", "draft", "mentions", "nodes", "edges", "error", "id", "decision")
    base = {key: value for key, value in cand.items() if key not in result_keys}
    try:
        draft = Draft.model_validate(cand["draft"])
        for node in draft.nodes:
            # người duyệt đã chọn value cho cách gọi này: thay tên bằng ID value
            bound_id = bindings.get(get_cluster_key(node.kind, node.term, keep_accents=keep_accents)) if bindings else None
            if bound_id:
                node.term = bound_id
        draft = retype_parts(draft, index)
        draft = split_composed(draft, compose, index, keep_accents=keep_accents)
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
