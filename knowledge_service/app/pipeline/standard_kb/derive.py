"""Sinh cạnh tra cứu từ các quan hệ gốc đã được duyệt."""
from collections import Counter, defaultdict, deque
from collections.abc import Iterable, Iterator
from itertools import permutations

from app.pipeline.document_ingest.textutil import sha
from app.pipeline.standard_kb.extract import canonical
from app.pipeline.standard_kb.schema import ACYCLIC_RELATIONS, DERIVED_PRESENTATION


def validate_acyclic(edges: Iterable[dict]) -> None:
    adjacency: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for edge in edges:
        if edge["relation"] in ACYCLIC_RELATIONS:
            adjacency[edge["relation"]][edge["source"]].add(edge["target"])
    for relation, links in adjacency.items():
        indegree: Counter[str] = Counter({source: 0 for source in links})
        for targets in links.values():
            indegree.update(targets)
        pending = deque(node for node, count in indegree.items() if count == 0)
        visited = 0
        while pending:
            source = pending.popleft()
            visited += 1
            for target in links.get(source, ()):
                indegree[target] -= 1
                if indegree[target] == 0:
                    pending.append(target)
        if visited != len(indegree):
            raise ValueError(f"Quan hệ {relation} tạo vòng")


def _shortcut(source: str, relation: str, target: str, via: str, origins: list[dict], **props: str) -> dict:
    edge = {"source": source, "relation": relation, "target": target, "properties": {"via": via, **props}}
    evidence_ids = sorted({ident for origin in origins for ident in origin["evidence_ids"]})
    return {**edge, "id": sha(canonical(edge)), "evidence_ids": evidence_ids, "derived": True}


def derive_shortcuts(nodes: dict[str, dict], edges: list[dict]) -> Iterator[dict]:
    outgoing: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for edge in edges:
        outgoing[edge["source"]][edge["relation"]].append(edge)
    for edge in edges:
        if edge["relation"] != "HAS_PRESENTATION":
            continue
        pattern = edge["target"]
        for relation, shortcut in DERIVED_PRESENTATION.items():
            for feature in outgoing[pattern][relation]:
                yield _shortcut(edge["source"], shortcut, feature["target"], pattern, [edge, feature],
                                polarity=edge["properties"]["polarity"])

    for ident, node in nodes.items():
        links = outgoing[ident]
        if node["kind"] == "KBTriggerPattern" and node.get("effect") == "triggers":
            for exposure in links["EXPOSURE"]:
                if nodes[exposure["target"]]["kind"] != "KBDrug":
                    continue
                for disease in links["CHARACTERIZES"]:
                    yield _shortcut(disease["target"], "INDUCED_BY", exposure["target"], ident, [exposure, disease])
        elif node["kind"] == "KBTestInterpretation":
            for test in links["OF_TEST"]:
                for indication in links["INDICATES"]:
                    if nodes[indication["target"]]["kind"] == "KBDisease":
                        yield _shortcut(indication["target"], "HAS_TEST", test["target"], ident, [test, indication],
                                        polarity=indication["properties"]["polarity"])
        elif node["kind"] == "KBCriteriaSet" and node.get("criteria_kind") == "red_flag":
            for condition in links["REQUIRES"] + links["COUNTS_TOWARD"]:
                yield _shortcut(ident, "TRIGGERED_BY", condition["target"], ident, [condition])
        elif node["kind"] == "KBContrast":
            for left, right in permutations(links["BETWEEN"], 2):
                yield _shortcut(left["target"], "DIFFERENTIAL", right["target"], ident, [left, right])
            features = [e for e in links["ON_FEATURE"] if nodes[e["target"]]["kind"] == "KBPresentation"]
            if len(features) == 2:
                for left, right in permutations(features, 2):
                    yield _shortcut(left["target"], "CONTRASTS_WITH", right["target"], ident, [left, right])
