import asyncio
import json
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import ValidationError

from derma_shared.disease_concepts import exact_key, get_concept_table, normalize_name

from app.pipeline.document_ingest.textutil import sha
from app.pipeline.standard_graph.schema import (
    ATOM_TYPES, EDGE_FIELDS, LLM_RELATIONS, NODE_FIELDS, PATTERNS, RELATIONS, SAME_TYPE_RELATIONS, SCHEMA_VERSION,
    Chunk, Draft, Edge, Node, PresentationDraft, Scope, Vocabulary,
)
from app.pipeline.standard_graph.prompt import build_payload, build_system_prompt, build_vocabulary

LLMJsonCall = Callable[[str, str], Any]

logger = logging.getLogger(__name__)

# Thành phần của biểu hiện theo thứ tự đọc của nhãn tiếng Việt.
_PRESENTATION_PARTS = ("LESION", "DESCRIPTOR", "SITE", "WITH_SYMPTOM")
# Quan hệ một bệnh khác (ngoài chủ thể mục TOC) được phép tham gia.
_OTHER_DISEASE_RELATIONS = {"BETWEEN", "COMPLICATION_OF", "ASSOCIATED_WITH", "PRECURSOR_OF", "FROM"}
# Cạnh dẫn nguồn và liên kết giữa các pattern không đổi định danh của biểu hiện.
_IDENTITY_EXCLUSIONS = {"FROM", "IS_A", "PART_OF", "EVOLVES_TO", "ALTERNATIVE_TO"}
_CRITERIA_RULE = re.compile(r"(required_all)(?: \+ min_of\(([1-9]\d*), optional\))?|min_of\(([1-9]\d*), optional\)")


def canonical(value: Any) -> str:
    """JSON ổn định (khoá sắp xếp, giữ Unicode) để so sánh hoặc băm nội dung."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class TermIndex:
    def __init__(self, vocabulary: Vocabulary) -> None:
        self.terms = {term.id: term for term in vocabulary.terms}
        has_duplicate_ids = len(self.terms) != len(vocabulary.terms)
        has_bad_term = any(
            term.kind not in ATOM_TYPES - {"Disease"} or term.id.startswith(("disease:", "pattern:"))
            for term in vocabulary.terms
        )
        if has_duplicate_ids or has_bad_term:
            raise ValueError("Vocabulary có ID trùng, dùng tiền tố dành riêng hoặc sai loại")
        self.names: dict[tuple[str, str], set[str]] = defaultdict(set)
        self.exact: dict[tuple[str, str], set[str]] = defaultdict(set)
        for term in vocabulary.terms:
            for name in (term.name_vi, term.name_en, *term.synonyms):
                self.names[term.kind, normalize_name(name)].add(term.id)
                self.exact[term.kind, exact_key(name)].add(term.id)

    def lookup(self, kind: str, alias: str) -> set[str]:
        """ID value theo loại: ID trực tiếp, rồi tên nguyên dấu."""
        term = self.terms.get(alias)
        if term is not None:
            return {term.id} if term.kind == kind else set()
        # v2 không tra tên bỏ dấu: "nóng" bỏ dấu trùng "nông", "lan" trùng "lần"…
        return self.exact.get((kind, exact_key(alias)), set())

    def node(self, ident: str) -> dict:
        # match/parent là dữ liệu của bảng value, không phải thuộc tính node trong candidate
        return self.terms[ident].model_dump(exclude={"match", "parent"})


def validate_scope(scope: Scope) -> dict[str, dict]:
    """Đối chiếu ID bệnh trong scope với bảng khái niệm dùng chung; trả node Disease theo ID."""
    table = get_concept_table()
    nodes: dict[str, dict] = {}
    for disease_id in scope.disease_ids:
        concept = table.get(disease_id)
        if concept is None or disease_id != f"disease:{concept.concept_id}":
            raise ValueError(f"Scope cần disease ID chuẩn: {disease_id}")
        nodes[disease_id] = {"id": disease_id, "kind": "Disease", "disease_kind": concept.kind,
                             "name_vi": concept.name_vi, "name_en": concept.name_en}
    if len(nodes) != len(scope.disease_ids):
        raise ValueError("Scope có disease ID trùng")
    return nodes


# --- Kiểm schema ---

PRESENTATION_ANCHOR_ERROR = ("Biểu hiện (Presentation) thiếu tổn thương chính (LESION) hoặc triệu chứng (WITH_SYMPTOM): chỉ có màu, vị trí, hình dạng thì chưa đủ thành một biểu hiện")


def describe_validation_error(exc: ValidationError) -> str:
    """Lỗi pydantic (tiếng Anh, kèm dump JSON) -> câu tiếng Việt người duyệt đọc được."""
    messages: list[str] = []
    for error in exc.errors():
        field = ".".join(str(part) for part in error["loc"]) or "mục"
        given = error.get("input")
        context = error.get("ctx") or {}
        if error["type"] == "missing":
            message = f"Thiếu trường `{field}`"
            if field.endswith("quote"):
                message += ": mỗi mục phải kèm câu trích nguyên văn từ sách làm bằng chứng"
        elif error["type"] == "string_too_short":
            message = f"`{field}` quá ngắn ('{given}'), cần ít nhất {context.get('min_length')} ký tự"
            if field.endswith("quote"):
                message += ": câu trích phải là câu mô tả, không chỉ là một từ hay tên cơ quan"
        elif error["type"] == "too_short":
            message = f"`{field}` cần ít nhất {context.get('min_length')} phần tử"
        elif error["type"] == "extra_forbidden":
            message = f"Trường `{field}` không có trong schema"
        elif error["type"] in ("literal_error", "enum"):
            message = f"`{field}` = '{given}' không hợp lệ, chỉ nhận: {context.get('expected')}"
        else:
            message = f"`{field}`: {error['msg']}"
        messages.append(message)
    return "; ".join(messages)

def check_pattern_node(kind: str, properties: dict, outgoing: Counter[str], child_criteria: int = 0) -> None:
    if kind == "Presentation" and not (outgoing["LESION"] or outgoing["WITH_SYMPTOM"]):
        raise ValueError(PRESENTATION_ANCHOR_ERROR)
    if kind == "Context" and not (properties or outgoing["DEFINED_BY"]):
        raise ValueError("Context cần ít nhất một điều kiện")
    if kind == "Contrast" and outgoing["BETWEEN"] != 2:
        raise ValueError(f"So sánh (Contrast) phải nêu đúng hai bệnh được so sánh, mục này có {outgoing['BETWEEN']}")
    if kind == "TestInterpretation" and (outgoing["OF_TEST"] != 1 or not outgoing["INDICATES"] or not properties.get("result")):
        raise ValueError("TestInterpretation cần một xét nghiệm, `result` và kết luận")

    if kind == "TriggerPattern":
        if outgoing["EXPOSURE"] != 1 or not (outgoing["RESULTS_IN"] or outgoing["CHARACTERIZES"]):
            raise ValueError("Mẫu khởi phát (TriggerPattern) thiếu yếu tố phơi nhiễm (EXPOSURE) hoặc biểu hiện do nó gây ra (RESULTS_IN)")
        if outgoing["ACTS_ON"] > 1:
            raise ValueError("TriggerPattern chỉ tác động lên một biểu hiện")
        if properties.get("effect") not in ("triggers", "aggravates", "relieves"):
            raise ValueError(f"TriggerPattern.effect = '{properties.get('effect')}' không hợp lệ, chỉ nhận triggers / aggravates / relieves")
        low, high = properties.get("latency_min"), properties.get("latency_max")
        if low is not None or high is not None:
            bad_bound = any(bound is not None and (type(bound) not in (int, float) or bound < 0) for bound in (low, high))
            reversed_range = low is not None and high is not None and low > high
            if not properties.get("unit") or bad_bound or reversed_range:
                raise ValueError("Khoảng độ trễ không hợp lệ")

    if kind == "CriteriaSet":
        if properties.get("kind") not in ("diagnostic", "red_flag", "referral", "advice") or not properties.get("name"):
            raise ValueError("CriteriaSet cần kind và name")
        rule_match = _CRITERIA_RULE.fullmatch(str(properties.get("rule", "")))
        if rule_match is None:
            raise ValueError("CriteriaSet.rule cần required_all, min_of(N, optional) hoặc kết hợp cả hai")
        # rule phải khớp số điều kiện thật: có required_all thì phải có điều kiện bắt buộc; min_of(N) cần ít nhất N điều kiện tuỳ chọn
        required_count = outgoing["REQUIRES"] + child_criteria
        optional_count = outgoing["COUNTS_TOWARD"]
        has_required_all = bool(rule_match[1])
        threshold = int(rule_match[2] or rule_match[3] or "0")
        if has_required_all != bool(required_count) or threshold > optional_count or bool(threshold) != bool(optional_count):
            raise ValueError("Rule của CriteriaSet không khớp số điều kiện")
        if not (outgoing["APPLIES_TO"] or outgoing["IMPLIES"] or outgoing["PART_OF"]):
            raise ValueError("CriteriaSet cần đích áp dụng, hệ quả hoặc bộ tiêu chí cha")


def check_edge(edge: Edge, types: dict[str, str]) -> None:
    endpoints = RELATIONS.get(edge.relation)
    if not endpoints or types.get(edge.source) not in endpoints[0] or types.get(edge.target) not in endpoints[1]:
        raise ValueError(f"Cạnh {edge.relation} không nối {types.get(edge.source)} → {types.get(edge.target)} được theo schema")
    if edge.relation in SAME_TYPE_RELATIONS and types[edge.source] != types[edge.target]:
        raise ValueError(f"{edge.relation} cần hai node cùng loại")
    if edge.source == edge.target:
        raise ValueError("Cạnh nối vào chính nó")
    if edge.properties.keys() - EDGE_FIELDS.get(edge.relation, set()):
        raise ValueError(f"Thuộc tính cạnh không hợp lệ: {edge.relation}")
    polarity = edge.properties.get("polarity")
    if edge.relation == "INDICATES" and polarity not in ("supports", "rules_out"):
        raise ValueError("INDICATES cần polarity supports hoặc rules_out")
    if edge.relation in ("HAS_PRESENTATION", "HAS_CLINICAL_SIGN", "HAS_SYSTEMIC_FINDING", "HAS_SITE") and polarity not in ("present", "absent"):
        raise ValueError(f"Cạnh {edge.relation} cần `polarity` = present (có) hoặc absent (không có), mục ghi '{polarity}'")
    if edge.relation == "MORE_COMMON_IN" and edge.properties.get("aspect") not in ("onset", "prevalence"):
        raise ValueError("MORE_COMMON_IN cần aspect onset hoặc prevalence")


# --- Draft → candidate ---

def index_edges(draft: Draft, types: dict[str, str]) -> tuple[
    dict[str, set[str]], dict[str, Counter[str]], dict[str, list[Edge]], dict[str, list[str]],
]:
    """Kiểm từng cạnh rồi trả: node kề, số cạnh ra theo quan hệ, cạnh ra, CriteriaSet con (PART_OF) theo CriteriaSet cha."""
    connected: dict[str, set[str]] = defaultdict(set)
    relation_counts: dict[str, Counter[str]] = defaultdict(Counter)
    outgoing: dict[str, list[Edge]] = defaultdict(list)
    child_criteria: dict[str, list[str]] = defaultdict(list)
    seen_edges: set[tuple[str, str, str]] = set()
    for edge in draft.edges:
        check_edge(edge, types)
        if edge.relation == "IS_A":
            raise ValueError("IS_A lấy từ bảng bệnh chuẩn, không trích từ sách")
        endpoints = LLM_RELATIONS.get(edge.relation)
        if not endpoints or types[edge.source] not in endpoints[0] or types[edge.target] not in endpoints[1]:
            raise ValueError(f"Cạnh nằm ngoài schema core: {edge.relation}")
        key = (edge.source, edge.relation, edge.target)
        if key in seen_edges:
            raise ValueError("Cạnh bị trùng trong một candidate")
        seen_edges.add(key)
        connected[edge.source].add(edge.target)
        connected[edge.target].add(edge.source)
        outgoing[edge.source].append(edge)
        relation_counts[edge.source][edge.relation] += 1
        if edge.relation == "PART_OF" and types[edge.source] == "CriteriaSet":
            child_criteria[edge.target].append(edge.source)
    return connected, relation_counts, outgoing, child_criteria


def resolve_nodes(
    draft: Draft, chunk: Chunk, diseases: dict[str, dict], index: TermIndex, types: dict[str, str],
    relation_counts: dict[str, Counter[str]], outgoing: dict[str, list[Edge]], child_criteria: dict[str, list[str]],
) -> tuple[dict[str, dict], list[dict]]:
    """Kiểm từng node; node bệnh và thuật ngữ khớp duy nhất được gán dữ liệu node, thuật ngữ chưa khớp vào `unresolved`."""
    resolved: dict[str, dict] = {}
    unresolved: list[dict] = []
    for node in draft.nodes:
        if node.kind in PATTERNS:
            if node.properties.keys() - NODE_FIELDS[node.kind] or node.term:
                raise ValueError(f"Thuộc tính pattern không hợp lệ: {node.kind}")
            check_pattern_node(node.kind, node.properties, relation_counts[node.ref], len(child_criteria[node.ref]))
            if node.kind == "Contrast" and relation_counts[node.ref]["ON_FEATURE"]:
                compared_values = {edge.properties.get("value") for edge in outgoing[node.ref] if edge.relation == "BETWEEN"}
                if None in compared_values or len(compared_values) != 2:
                    raise ValueError("Contrast có đặc điểm so sánh cần hai value khác nhau")
                for edge in outgoing[node.ref]:
                    if edge.relation != "ON_FEATURE" or types[edge.target] != "Presentation":
                        continue
                    part_count = sum(relation_counts[edge.target][relation] for relation in _PRESENTATION_PARTS)
                    if part_count < 2:
                        raise ValueError("Presentation trong Contrast cần ít nhất hai thành phần")
        elif node.properties:
            raise ValueError("Thực thể nguyên tử dùng dữ liệu từ vocabulary")
        elif node.kind == "Disease":
            if node.term not in diseases:
                raise ValueError(f"Bệnh {node.term} không có trong bảng bệnh của bộ trích")
            relations = {edge.relation for edge in draft.edges if node.ref in (edge.source, edge.target)}
            if diseases[node.term]["disease_kind"] == "group" and relations - {"IS_A", "FROM"}:
                raise ValueError("Node nhóm chỉ dùng cấu trúc phân cấp hoặc nguồn")
            if node.term != chunk.disease_id and any(relation not in _OTHER_DISEASE_RELATIONS for relation in relations):
                raise ValueError("Bệnh khác mục TOC chỉ xuất hiện trong quan hệ bệnh–bệnh hoặc Contrast")
            resolved[node.ref] = diseases[node.term]
        elif node.kind in ATOM_TYPES and node.term:
            matches = index.lookup(node.kind, node.term)
            if len(matches) == 1:
                resolved[node.ref] = index.node(next(iter(matches)))
            else:
                unresolved.append({"ref": node.ref, "kind": node.kind, "text": node.term, "term_en": node.term_en,
                                   "matches": sorted(matches)})
        else:
            raise ValueError(f"Loại hoặc tên thực thể không hợp lệ: {node.kind}")
    return resolved, unresolved


# từ quá chung, khớp được với hầu hết câu trích nên không tính là bằng chứng của thuật ngữ
_QUOTE_STOPWORDS = {"da", "bệnh", "tổn", "thương", "vùng", "có", "là", "và", "của", "ở", "thể", "các", "những", "một"}


def get_quote_words(text: str) -> set[str]:
    """Từ giữ dấu, bỏ từ quá chung."""
    # v2 bỏ so khớp bỏ dấu: "nông" lọt qua câu có "nóng"
    return {word for word in re.findall(r"\w+", exact_key(text)) if word not in _QUOTE_STOPWORDS}


def check_terms_in_quote(draft: Draft, resolved: dict[str, dict], quote: str) -> None:
    """Mỗi thuật ngữ phải có ít nhất một từ (của tên LLM ghi, tên chuẩn hoặc đồng nghĩa) trong câu trích: chặn thuật ngữ bịa."""
    quote_words = get_quote_words(quote)
    for node in draft.nodes:
        if node.kind in PATTERNS or node.kind == "Disease":
            continue
        known = resolved.get(node.ref, {})
        if node.term and node.term == known.get("id"):
            continue  # người duyệt đã gắn thẳng ID (bindings) cho cách gọi trong sách: không đòi tên chuẩn có trong câu
        names = [node.term, known.get("name_vi") or "", known.get("name_en") or "", *(known.get("synonyms") or [])]
        if not any(get_quote_words(name) & quote_words for name in names if name):
            raise ValueError(f"Thuật ngữ '{node.term}' ({node.kind}) không có trong câu trích: câu trích là bằng chứng nên phải chứa "
                             "chính thuật ngữ đó hoặc tên chuẩn / đồng nghĩa của nó; thường do LLM lấy từ câu khác hoặc ghi tên chung chung")


# Chữ đi kèm tên thể bệnh ("vảy nến thể mủ", "bệnh lichen phẳng") sau khi bỏ dấu
_NAME_FILLERS = {"the", "benh", "dang", "loai"}


def is_name_only_quote(quote: str, disease: dict) -> bool:
    """Câu trích là tên bệnh / tên thể (tiêu đề mục): bỏ tên bệnh đi chỉ còn tối đa hai từ."""
    text = f" {normalize_name(quote)} "
    named = False
    for name in sorted((disease["name_vi"], disease["name_en"], *disease.get("synonyms", [])), key=len, reverse=True):
        key = normalize_name(name or "")
        if key and f" {key} " in text:
            text = text.replace(f" {key} ", " ")
            named = True
    leftover = [word for word in text.split() if word not in _NAME_FILLERS]
    return named and len(leftover) <= 2


def check_connected(draft: Draft, chunk: Chunk, resolved: dict[str, dict], connected: dict[str, set[str]],
                               types: dict[str, str]) -> None:
    anchors = [ref for ref, node in resolved.items() if node["id"] == chunk.disease_id]
    if not anchors and "Disease" in types.values():
        raise ValueError("Quan hệ có bệnh phải nối với chủ thể của mục TOC")
    reached: set[str] = set()
    frontier = anchors[:] or [draft.nodes[0].ref]
    while frontier:
        ref = frontier.pop()
        if ref not in reached:
            reached.add(ref)
            frontier.extend(connected[ref] - reached)
    if reached != types.keys():
        raise ValueError("Candidate có thực thể tách khỏi bệnh của mục TOC")
    refs_by_id: dict[str, list[str]] = defaultdict(list)
    for ref, node in resolved.items():
        refs_by_id[node["id"]].append(ref)
    duplicated = {node_id: refs for node_id, refs in refs_by_id.items() if len(refs) > 1}
    if duplicated:
        terms = {node.ref: node.term for node in draft.nodes}
        detail = "; ".join(f"{node_id} ← {', '.join(repr(terms.get(ref, ref)) for ref in refs)}" for node_id, refs in duplicated.items())
        raise ValueError(f"Nhiều cách gọi trong mục cùng khớp một value ({detail}): cần gộp thành một thực thể")


def assign_pattern_ids(draft: Draft, resolved: dict[str, dict], outgoing: dict[str, list[Edge]],
                       child_criteria: dict[str, list[str]]) -> None:
    """ID pattern băm theo cấu trúc (các node nó trỏ tới), nên phải gán từ pattern lá lên; gán vào `resolved`."""
    pending = {node.ref: node for node in draft.nodes if node.kind in PATTERNS}
    identity_edges: dict[str, list[Edge]] = {}
    for ref in pending:
        identity_edges[ref] = [edge for edge in outgoing[ref] if edge.relation not in _IDENTITY_EXCLUSIONS]

    while pending:
        ready: list[str] = []
        for ref in pending:
            targets_ready = all(edge.target in resolved for edge in identity_edges[ref])
            children_ready = all(child in resolved for child in child_criteria[ref])
            if targets_ready and children_ready:
                ready.append(ref)
        if not ready:
            raise ValueError("Pattern tham chiếu vòng")

        for ref in ready:
            node = pending.pop(ref)
            components = [canonical([edge.relation, resolved[edge.target]["id"], edge.properties]) for edge in identity_edges[ref]]
            components += [canonical(["CHILD_CRITERIA", resolved[child]["id"]]) for child in child_criteria[ref]]
            pattern_hash = sha(SCHEMA_VERSION, node.kind, canonical(node.properties), *sorted(components))
            payload = {("criteria_kind" if key == "kind" else key): value for key, value in node.properties.items()}
            if node.kind == "Presentation":
                # Caption mô tả các phần đã map. ID vẫn dựa trên cấu trúc.
                payload["label_vi"] = build_presentation_label(identity_edges[ref], resolved)  # bỏ EVOLVES_TO: giai đoạn sau có thể chưa có ID
            if node.kind == "TestInterpretation":
                tests = [resolved[edge.target].get("name_vi", "") for edge in identity_edges[ref] if edge.relation == "OF_TEST"]
                payload["label_vi"] = f"{', '.join(tests)}: {node.properties.get('result', '')}"
            resolved[ref] = {"id": f"pattern:{pattern_hash}", "kind": node.kind, **payload}


def build_presentation_label(outgoing: list[Edge], resolved: dict[str, dict]) -> str:
    edges_by_target_id = sorted(outgoing, key=lambda edge: resolved[edge.target]["id"])
    labels: list[str] = []
    for relation in _PRESENTATION_PARTS:
        for edge in edges_by_target_id:
            if edge.relation != relation:
                continue
            target = resolved[edge.target]
            label = target.get("name_vi") or target["name_en"]
            if label not in labels:
                labels.append(label)
    return " · ".join(labels)


def resolve_graph_candidate(draft: Draft, chunk: Chunk, diseases: dict[str, dict], index: TermIndex) -> dict:
    """Kiểm câu trích và schema rồi đổi ref tạm thành ID node; còn thuật ngữ chưa khớp duy nhất thì trả `unresolved` kèm draft."""
    quote = " ".join(draft.quote.split())
    if quote not in chunk.text:
        raise ValueError(f"Câu trích không khớp nguyên văn với đoạn sách {chunk.id}: LLM chép sai chữ hoặc diễn đạt lại, nên không truy được nguồn")
    types = {node.ref: node.kind for node in draft.nodes}
    if len(types) != len(draft.nodes):
        raise ValueError("Ref thực thể bị trùng")

    connected, relation_counts, outgoing, child_criteria = index_edges(draft, types)
    resolved, unresolved = resolve_nodes(draft, chunk, diseases, index, types, relation_counts, outgoing, child_criteria)
    check_terms_in_quote(draft, resolved, quote)
    check_connected(draft, chunk, resolved, connected, types)
    disease = diseases.get(chunk.disease_id)
    has_presentation = any(edge.relation == "HAS_PRESENTATION" for edge in draft.edges)
    if has_presentation and disease and is_name_only_quote(quote, disease):
        raise ValueError("Câu trích chỉ là tên bệnh / tên thể, không tả biểu hiện")
    # Lưu chữ gốc của mọi term (kể cả đã khớp) để re-grounding khi vocabulary đổi, không phải gọi lại LLM
    mentions = [{"ref": node.ref, "kind": node.kind, "text": node.term, "term_en": node.term_en,
                 "value_id": resolved[node.ref]["id"] if node.ref in resolved else None}
                for node in draft.nodes if node.kind in ATOM_TYPES - {"Disease"}]
    base = {"quote": quote, "mentions": mentions, "draft": draft.model_dump()}
    if unresolved:
        return {**base, "unresolved": unresolved}

    assign_pattern_ids(draft, resolved, outgoing, child_criteria)
    nodes = sorted(resolved.values(), key=lambda node: node["id"])
    if len({node["id"] for node in nodes}) != len(nodes):
        raise ValueError("Các pattern cùng cấu trúc và ngữ cảnh cần gộp")
    candidate_edges: list[dict] = []
    for edge in draft.edges:
        candidate_edges.append({"source": resolved[edge.source]["id"], "relation": edge.relation,
                                "target": resolved[edge.target]["id"], "properties": edge.properties})
    return {**base, "nodes": nodes, "edges": sorted(candidate_edges, key=canonical)}


PART_KINDS = {relation: next(iter(RELATIONS[relation][1])) for relation in _PRESENTATION_PARTS}
DISEASE_FINDINGS = {"SystemicFinding": "HAS_SYSTEMIC_FINDING", "ClinicalSign": "HAS_CLINICAL_SIGN"}


def get_vocab_kind(index: TermIndex, kind: str, term: str) -> str | None:
    """Loại LLM đề xuất nếu tra được; không thì loại thay thế duy nhất khớp đúng một value; còn lại None."""
    if index.lookup(kind, term):
        return kind
    alternative_kinds: list[str] = []
    for candidate_kind in (*PART_KINDS.values(), *DISEASE_FINDINGS):
        if len(index.lookup(candidate_kind, term)) == 1:
            alternative_kinds.append(candidate_kind)
    if len(alternative_kinds) == 1:
        return alternative_kinds[0]
    return None


def build_graph_draft_from_llm_item(body: dict, disease_id: str, index: TermIndex) -> Draft:
    """Một mục LLM (dạng `parts`, `stages`, `exposure` hoặc `nodes/edges`, đã tách disease_id/chunk_id) → Draft; dạng nodes/edges bị pop polarity/properties tại chỗ."""
    if "stages" in body:
        return build_stages_draft(body, disease_id, index)
    if "exposure" in body:
        return build_trigger_draft(body, disease_id, index)
    if "parts" not in body:
        return build_draft_from_graph_item(body)

    presentation = PresentationDraft.model_validate(body)
    parts = []
    findings: list[tuple[str, str, str, str]] = []
    for part in presentation.parts:
        kind = get_vocab_kind(index, PART_KINDS[part.relation], part.term)
        if kind in DISEASE_FINDINGS:
            # thuật ngữ thật ra là dấu hiệu toàn thân / dấu hiệu lâm sàng: gắn thẳng vào bệnh, không vào biểu hiện
            findings.append((DISEASE_FINDINGS[kind], kind, part.term, part.term_en))
            continue
        relation = part.relation
        for part_relation, part_kind in PART_KINDS.items():
            if part_kind == kind:
                relation = part_relation
                break
        properties = part.properties if relation == "SITE" else {}
        parts.append(part.model_copy(update={"relation": relation, "properties": properties}))

    has_anchor = any(part.relation in ("LESION", "WITH_SYMPTOM") for part in parts)
    if not has_anchor and not findings:
        raise ValueError(PRESENTATION_ANCHOR_ERROR)
    if has_anchor:
        draft = presentation.model_copy(update={"parts": parts}).as_graph(disease_id)
    else:
        disease_node = Node(ref="disease", kind="Disease", term=disease_id)
        draft = Draft.model_construct(quote=presentation.quote, nodes=[disease_node], edges=[])
    for number, (relation, kind, term, term_en) in enumerate(findings):
        finding_ref = f"finding-{number}"
        draft.nodes.append(Node(ref=finding_ref, kind=kind, term=term, term_en=term_en))
        draft.edges.append(Edge(source="disease", relation=relation, target=finding_ref, properties={"polarity": presentation.polarity}))
    return Draft.model_validate(draft.model_dump())


def add_presentation(nodes: list[Node], edges: list[Edge], shared: dict[tuple[str, str], str],
                     parts: object, prefix: str, quote: str, disease_id: str, index: TermIndex, freq: object = "") -> str:
    """Dựng một biểu hiện (cùng luật `parts`) vào nodes/edges của mục nhiều biểu hiện; trả ref của Presentation."""
    body = {"quote": quote, "polarity": "present", "parts": parts, "freq": freq if isinstance(freq, str) else ""}
    draft = build_graph_draft_from_llm_item(body, disease_id, index)
    if not any(node.ref == "presentation" for node in draft.nodes):
        raise ValueError(PRESENTATION_ANCHOR_ERROR)
    refs = {"disease": "disease"}
    for node in draft.nodes:
        if node.ref == "disease":
            continue
        key = (node.kind, " ".join(node.term.lower().split()))
        if node.kind not in PATTERNS and key in shared:  # cùng thuật ngữ ở nhiều biểu hiện (vd "bọng nước") dùng chung một node
            refs[node.ref] = shared[key]
            continue
        refs[node.ref] = prefix + node.ref
        if node.kind not in PATTERNS:
            shared[key] = refs[node.ref]
        nodes.append(node.model_copy(update={"ref": refs[node.ref]}))
    edges += [edge.model_copy(update={"source": refs[edge.source], "target": refs[edge.target]}) for edge in draft.edges]
    return prefix + "presentation"


def build_stages_draft(body: dict, disease_id: str, index: TermIndex) -> Draft:
    """Mục tiến triển tự nhiên: mỗi giai đoạn là một biểu hiện, nối liền nhau bằng EVOLVES_TO."""
    stages = body.get("stages")
    if not isinstance(stages, list) or len(stages) < 2:
        raise ValueError("Mục tả tiến triển (`stages`) cần ít nhất hai giai đoạn")
    quote = body.get("quote", "")
    nodes = [Node(ref="disease", kind="Disease", term=disease_id)]
    edges: list[Edge] = []
    shared: dict[tuple[str, str], str] = {}
    previous = ""
    for number, stage in enumerate(stages):
        if not isinstance(stage, dict):
            raise ValueError("Mỗi giai đoạn cần là object có `parts`")
        current = add_presentation(nodes, edges, shared, stage.get("parts", []), f"stage-{number}-", quote, disease_id, index,
                                   stage.get("seen_freq", ""))
        if previous:
            properties = {key: stage[key] for key in ("interval", "freq") if isinstance(stage.get(key), str) and stage[key]}
            edges.append(Edge(source=previous, relation="EVOLVES_TO", target=current, properties=properties))
        previous = current
    # Giai đoạn chỉ có tổn thương phủ định ("không để lại sẹo") là điểm cuối của chuỗi, không phải biểu hiện của bệnh
    for node in nodes:
        lesions = [e for e in edges if e.source == node.ref and e.relation == "LESION"]
        if lesions and all(e.properties.get("polarity") == "absent" for e in lesions):
            edges = [e for e in edges if not (e.relation == "HAS_PRESENTATION" and e.target == node.ref)]
    return Draft(quote=quote, nodes=nodes, edges=edges)


def build_trigger_draft(body: dict, disease_id: str, index: TermIndex) -> Draft:
    """Mục tác động: TriggerPattern nối tác động (EXPOSURE), tổn thương bị tác động (ACTS_ON, tuỳ chọn) và kết quả (RESULTS_IN)."""
    exposure = body.get("exposure")
    result = body.get("result")
    if not isinstance(exposure, dict) or not isinstance(result, dict):
        raise ValueError("Mục tác động cần `exposure` và `result`")
    if exposure.get("kind") not in ("Exposure", "Drug", "Allergen") or not exposure.get("term"):
        raise ValueError("exposure cần kind Exposure / Drug / Allergen và term")
    quote = body.get("quote", "")
    nodes = [Node(ref="disease", kind="Disease", term=disease_id),
             Node(ref="trigger", kind="TriggerPattern", properties={"effect": body.get("effect") or "triggers"}),
             Node(ref="exposure", kind=exposure["kind"], term=exposure["term"], term_en=exposure.get("term_en") or "")]
    edges = [Edge(source="trigger", relation="EXPOSURE", target="exposure"),
             Edge(source="trigger", relation="CHARACTERIZES", target="disease")]
    shared: dict[tuple[str, str], str] = {}
    acts_on = body.get("acts_on")
    if isinstance(acts_on, dict):
        before = add_presentation(nodes, edges, shared, acts_on.get("parts", []), "before-", quote, disease_id, index)
        edges.append(Edge(source="trigger", relation="ACTS_ON", target=before))
    after = add_presentation(nodes, edges, shared, result.get("parts", []), "after-", quote, disease_id, index)
    edges.append(Edge(source="trigger", relation="RESULTS_IN", target=after))
    return Draft(quote=quote, nodes=nodes, edges=edges)


def build_draft_from_graph_item(body: dict) -> Draft:
    polarity = body.pop("polarity", None)
    body.pop("properties", None)  # LLM hay chép `properties` của định dạng biểu hiện; Draft không có trường này
    draft = Draft.model_validate(body)
    if polarity is None:
        return draft
    for edge in draft.edges:
        if edge.relation in ("HAS_PRESENTATION", "HAS_SITE", *DISEASE_FINDINGS.values()) and "polarity" not in edge.properties:
            edge.properties["polarity"] = polarity
    return draft


# --- Gọi LLM trên một lô chunk ---

def extract_unit(
    chunks: list[Chunk], diseases: dict[str, dict], index: TermIndex, call_llm_json: LLMJsonCall, *, subject: str | None = None,
) -> list[dict]:
    """Bản đồng bộ của `extract_unit_async`."""
    async def call(system: str, payload: str) -> Any:
        return call_llm_json(system, payload)

    return asyncio.run(extract_unit_async(chunks, diseases, index, call, subject=subject))


async def extract_unit_async(
    chunks: list[Chunk], diseases: dict[str, dict], index: TermIndex, call_llm_json: Callable[[str, str], Awaitable[Any]],
    *, subject: str | None = None,
) -> list[dict]:
    """Trích và kiểm dữ kiện từ một lô chunk (có thể nhiều mục); mục lỗi được gửi LLM sửa một lượt. Lô không nhắc bệnh nào thì trả []."""
    allowed = {disease_id: disease for disease_id, disease in diseases.items() if disease["disease_kind"] != "group"}
    # LLM chép nhầm ID khi danh sách dài: chỉ đưa vào prompt bệnh được nêu tên trong mục lục hoặc trong lô
    named = filter_named_diseases(allowed, chunks)
    if subject:
        others = [disease for disease_id, disease in named.items() if disease_id != subject]  # cho Contrast, bệnh → bệnh
        allowed = {subject: allowed[subject]}
    else:
        if not named:
            return []  # lô không nhắc bệnh nào trong phạm vi (phần tổng quát, mục lục): không gọi LLM
        allowed, others = named, list(named.values())

    system = build_system_prompt()
    subject_info = allowed[subject] if subject else None
    vocabulary = build_vocabulary(list(index.terms.values()))
    payload = build_payload(subject_info, build_sections(chunks), others, vocabulary)
    chunk_by_id = {chunk.id: chunk for chunk in chunks}

    def validate(llm_output: object, scope: dict[str, Chunk]) -> list[dict]:
        return validate_llm_items(get_llm_items(llm_output), scope, allowed, subject, diseases, index)

    results = validate(await call_llm_json(system, canonical(payload)), chunk_by_id)
    invalid = [row for row in results if "error" in row]
    if not invalid:
        return results
    kept = [row for row in results if "error" not in row]

    # Lượt sửa chỉ thấy chunk chứa mục lỗi và các mục đã nhận của chunk đó: gửi cả lô thì LLM trích lại mục đã đúng thành bản trùng
    bad_chunk_ids = {row.get("chunk_id") for row in invalid}
    repair_chunks = chunks if None in bad_chunk_ids else [chunk for chunk in chunks if chunk.id in bad_chunk_ids]
    repair_scope = {chunk.id: chunk for chunk in repair_chunks}
    repair_payload = {
        **build_payload(subject_info, build_sections(repair_chunks), others, vocabulary),
        "accepted": [{"chunk_id": row["chunk_id"], "quote": row["quote"], "facts": describe_row(row)}
                     for row in kept if row["chunk_id"] in repair_scope],
        "invalid": invalid,
        "instruction": REPAIR_INSTRUCTION,
    }
    repaired = validate(await call_llm_json(system, canonical(repair_payload)), repair_scope)
    accepted_quotes = {" ".join(row["quote"].split()) for row in kept}
    fixed: list[dict] = []
    for row in repaired:
        quote = get_row_quote(row)
        if row.get("chunk_id") not in repair_scope or quote in accepted_quotes:
            logger.warning("Bỏ mục lượt sửa trả thêm (ngoài chunk lỗi hoặc trùng mục đã nhận): %s", quote[:80])
            continue
        fixed.append(row)
    fixed_quotes = {get_row_quote(row) for row in fixed}
    still_invalid = [row for row in invalid if get_row_quote(row) not in fixed_quotes]
    return kept + still_invalid + fixed


REPAIR_INSTRUCTION = ("Chỉ trả lại các mục trong `invalid` đã sửa theo đúng quy tắc, giữ câu trích nguyên văn; bỏ mục không có bằng chứng. "
                      "Các câu trong `accepted` đã được nhận: không trả lại, không lặp lại dữ kiện của chúng.")


def build_sections(chunks: list[Chunk]) -> list[dict]:
    """Chunk liền nhau cùng mục gộp vào một section, giữ thứ tự đọc."""
    sections: list[dict] = []
    for chunk in chunks:
        if not sections or sections[-1]["context"] != chunk.title:
            sections.append({"context": chunk.title, "chunks": []})
        sections[-1]["chunks"].append({"chunk_id": chunk.id, "text": chunk.text})
    return sections


def get_row_quote(row: dict) -> str:
    draft = row.get("draft")
    quote = row.get("quote") or (draft.get("quote") if isinstance(draft, dict) else "") or ""
    return " ".join(str(quote).split())


def describe_row(row: dict) -> str:
    """Tên các giá trị của một mục đã nhận, để lượt sửa biết dữ kiện nào đã có."""
    if "nodes" in row:
        names = [node.get("name_vi") or node["id"] for node in row["nodes"] if not node["id"].startswith(("disease:", "pattern:"))]
    else:
        names = [node.get("term", "") for node in row.get("draft", {}).get("nodes", []) if node.get("kind") != "Disease"]
    return ", ".join(name for name in names if name)


def get_signature(row: dict) -> frozenset[tuple[str, str, str]]:
    # node mẫu đổi thành "P" để hai biểu hiện cùng thành phần so được với nhau dù ID băm khác (vd thêm thuộc tính)
    def name(ident: str) -> str:
        return "P" if ident.startswith("pattern:") else ident
    def relation(edge: dict) -> str:
        return edge["relation"] + ("!" if edge["properties"].get("polarity") == "absent" else "")
    return frozenset((name(edge["source"]), relation(edge), name(edge["target"])) for edge in row["edges"])


def drop_duplicate_candidates(candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    """Bỏ candidate nằm gọn trong candidate khác cùng chunk: câu trích chứa trong câu kia và dữ kiện là tập con."""
    kept: list[dict] = []
    dropped: list[dict] = []
    # mục nhiều dữ kiện xét trước để mục nhỏ hơn rơi vào; cùng cỡ thì giữ mục đến trước (lượt đầu)
    for row in sorted(candidates, key=lambda row: -len(row["edges"])):
        quote, signature = get_row_quote(row), get_signature(row)
        twin = next((other for other in kept if other["source"]["chunk_id"] == row["source"]["chunk_id"]
                     and quote in get_row_quote(other) and signature <= get_signature(other)), None)
        if twin is None:
            kept.append(row)
        else:
            dropped.append({"id": row["id"], "duplicate_of": twin["id"], "quote": quote})
    return kept, dropped


def filter_named_diseases(diseases: dict[str, dict], chunks: list[Chunk]) -> dict[str, dict]:
    grounding = f" {normalize_name(' '.join([*(chunk.title for chunk in chunks), *(chunk.text for chunk in chunks)]))} "
    named: dict[str, dict] = {}
    for disease_id, disease in diseases.items():
        for name in (disease["name_vi"], disease["name_en"], *disease.get("synonyms", [])):
            normalized = normalize_name(name)
            if normalized and f" {normalized} " in grounding:
                named[disease_id] = disease
                break
    return named


# số thứ tự đầu tiêu đề: "3.", "3.1.2.", "a)", "B.", "IV."
_HEADING_NUMBER = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?|[a-zđ]\)|[A-Z]\.|[IVXL]+\.)\s+")


def get_title_keys(title: str) -> list[str]:
    """Các khoá so tên của một tiêu đề hoặc tên bệnh: bỏ số thứ tự, bỏ/lấy riêng phần trong ngoặc, bỏ tiền tố "bệnh"/"hội chứng"."""
    title = _HEADING_NUMBER.sub("", title)
    forms = [title, re.sub(r"\(.*?\)", " ", title), *re.findall(r"\((.*?)\)", title)]
    keys: list[str] = []
    for form in forms:
        key = normalize_name(form)
        keys += [key, re.sub(r"^(benh|hoi chung) ", "", key)]
    return [key for key in dict.fromkeys(keys) if key]


# Mục là bài của một bệnh ngoài phạm vi (sẩn ngứa, giang mai…): không trích, để LLM khỏi gán dữ kiện sang bệnh được nhắc trong bài
OTHER_DISEASE = "other"


def build_disease_name_index(diseases: dict[str, dict]) -> dict[str, set[str]]:
    """Khoá tên → disease id theo bảng bệnh chuẩn đầy đủ (cả bệnh ngoài phạm vi, nhóm) và đồng nghĩa trong bộ value."""
    names: dict[str, set[str]] = defaultdict(set)
    for concept in get_concept_table().concepts.values():
        for name in (concept.name_vi, concept.name_en, *concept.synonyms_vi, *concept.synonyms_en):
            for key in get_title_keys(name or ""):
                names[key].add(f"disease:{concept.concept_id}")
    for disease_id, disease in diseases.items():
        for name in (disease["name_vi"], disease["name_en"], *disease.get("synonyms", [])):
            for key in get_title_keys(name or ""):
                names[key].add(disease_id)
    return names


def match_title(title: str, names: dict[str, set[str]]) -> set[str]:
    """Bệnh tiêu đề nêu: khớp đúng tên trước; không có thì tiêu đề bắt đầu bằng tên (từ hai từ, vd "ly thượng bì bọng nước bẩm sinh"), lấy tên dài nhất."""
    keys = get_title_keys(title)
    exact = {disease_id for key in keys for disease_id in names.get(key, ())}
    if exact:
        return exact
    # chỉ khớp đầu tiêu đề: "chẩn đoán phân biệt với viêm da cơ địa" không phải bài viêm da cơ địa
    prefixes: set[str] = set()
    for key in keys:
        for name in names:
            if len(name.split()) >= 2 and key.startswith(name + " "):
                prefixes.add(name)
    if not prefixes:
        return set()
    longest = max(prefixes, key=len)
    ids = set(names[longest])
    # "á vảy nến và vảy phấn dạng lichen": phần còn lại nêu thêm bệnh khác thì là bài chung của nhiều bệnh
    for key in keys:
        rest = key.removeprefix(longest)
        for name in names:
            if len(name.split()) >= 2 and f" {name} " in f" {rest} ":
                ids |= names[name]
    return ids


def to_scope_subject(disease_id: str, diseases: dict[str, dict]) -> str | None:
    """Bệnh của tiêu đề → bệnh chủ thể trong phạm vi: thể ngoài phạm vi về bệnh cha; nhóm hoặc bệnh cha của bệnh trong phạm vi thì chưa rõ (None); còn lại OTHER_DISEASE."""
    table = get_concept_table()
    in_scope = disease_id in diseases and diseases[disease_id]["disease_kind"] != "group"
    if not in_scope and any(has_ancestor(table, scope_id, disease_id) for scope_id in diseases):
        return None  # "bệnh vảy cá" là cha của "vảy cá thông thường": bài có thể tả bệnh con, để LLM chọn theo chữ
    concept = table.get(disease_id)
    while concept is not None:
        concept_id = f"disease:{concept.concept_id}"
        if concept.kind == "group":
            return None
        if concept_id in diseases and diseases[concept_id]["disease_kind"] != "group":
            return concept_id
        concept = table.get(concept.parent) if concept.parent else None
    return OTHER_DISEASE


def has_ancestor(table: Any, disease_id: str, ancestor_id: str) -> bool:
    concept = table.get(disease_id)
    while concept is not None and concept.parent:
        if f"disease:{concept.parent}" == ancestor_id:
            return True
        concept = table.get(concept.parent)
    return False


def find_subject(path: list[str], names: dict[str, set[str]], diseases: dict[str, dict]) -> str | None:
    """Bệnh chủ thể = mục gần nhất (từ mục của chunk đi ngược lên gốc) có tiêu đề nêu đúng một bệnh."""
    for title in reversed(path):
        ids = match_title(title, names)
        if not ids:
            continue
        if len(ids) == 1:
            return to_scope_subject(next(iter(ids)), diseases)
        logger.warning("Tiêu đề %r khớp nhiều bệnh %s: không chọn bệnh chủ thể", title, sorted(ids))
        return None
    return None


def get_llm_items(llm_output: object) -> object:
    if isinstance(llm_output, dict):
        return llm_output.get("items")
    return llm_output


def normalize_llm_item(body: dict) -> dict:
    """Sửa các lệch tên khoá hay gặp của model (nội dung đúng, sai khung) trước khi kiểm, để không mất mục vì định dạng."""
    if "parts" not in body and "nodes" not in body and isinstance(body.get("has_presentation"), list):
        body["parts"] = body.pop("has_presentation")
    if isinstance(body.get("nodes_extra"), list):
        body["nodes"] = [*(body.get("nodes") or []), *body.pop("nodes_extra")]
    return body


def check_criterion(value: object, body: dict) -> dict | None:
    """Mục là một tiêu chí của bộ tiêu chuẩn (vd ARA): kiểm khung; CriteriaSet được dựng sau khi gộp, vì danh sách tiêu chí trải nhiều chunk."""
    if value in (None, {}, ""):
        return None
    if not isinstance(value, dict):
        raise ValueError("criterion cần là object")
    criterion = {key: " ".join(str(value.get(key) or "").split()) for key in ("set", "kind", "rule", "item")}
    if not criterion["set"] or not criterion["item"]:
        raise ValueError("criterion cần `set` (tên bộ tiêu chuẩn) và `item` (tên / số tiêu chí)")
    if criterion["kind"] not in ("diagnostic", "red_flag", "referral", "advice"):
        raise ValueError("criterion.kind cần diagnostic / red_flag / referral / advice")
    if not _CRITERIA_RULE.fullmatch(criterion["rule"]):
        raise ValueError("criterion.rule cần required_all, min_of(N, optional) hoặc kết hợp cả hai")
    if "stages" in body or "exposure" in body:
        raise ValueError("criterion chỉ dùng cho mục biểu hiện hoặc mục quan hệ khác")
    return criterion


def validate_llm_items(items: object, chunk_by_id: dict[str, Chunk], allowed: dict[str, dict], subject: str | None,
                       diseases: dict[str, dict], index: TermIndex) -> list[dict]:
    """Mỗi mục LLM → candidate đã kiểm, hoặc `{error, draft}` để gửi lại sửa."""
    if not isinstance(items, list):
        return []
    results: list[dict] = []
    for data in items:
        chunk: Chunk | None = None
        disease_id = None
        try:
            if not isinstance(data, dict):
                raise ValueError("Mục cần là object JSON")
            disease_id = data.get("disease_id")
            chunk = chunk_by_id.get(str(data.get("chunk_id")))
            if chunk is None:
                raise ValueError("chunk_id không thuộc lô")
            if not isinstance(disease_id, str) or disease_id not in allowed or (subject and disease_id != subject):
                raise ValueError(f"disease_id {disease_id} ngoài danh sách `diseases` của lô")
            body = normalize_llm_item({key: value for key, value in data.items() if key not in ("disease_id", "chunk_id", "criterion")})
            criterion = check_criterion(data.get("criterion"), body)
            # Bệnh chủ thể do LLM chọn trở thành chủ thể của chunk khi kiểm (neo, bệnh khác chỉ trong quan hệ bệnh–bệnh)
            anchored_chunk = chunk.model_copy(update={"disease_id": disease_id})
            draft = build_graph_draft_from_llm_item(body, disease_id, index)
            candidate = resolve_graph_candidate(draft, anchored_chunk, diseases, index)
            item = {**candidate, "chunk_id": chunk.id, "disease_id": disease_id, **({"criterion": criterion} if criterion else {})}
        except ValueError as exc:
            message = describe_validation_error(exc) if isinstance(exc, ValidationError) else str(exc)
            item = {"error": message, "draft": data}
            if chunk is not None:
                item["chunk_id"] = chunk.id
            if isinstance(disease_id, str) and disease_id in allowed:
                item["disease_id"] = disease_id
        results.append(item)
    return results
