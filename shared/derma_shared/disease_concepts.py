import json
import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

DATA_PATH = Path(__file__).resolve().parent / "data" / "disease_concepts.json"
PREFIX = "disease:"
_NON_WORD = re.compile(r"[^0-9a-z]+")
_SUFFIX = re.compile(r"\s*\((?:disease|disorder)\)$")


def normalize_name(text: str) -> str:
    """Khoá so tên: bỏ dấu (tên tiếng Việt), bỏ "(disease)", gộp mọi ký tự không phải chữ/số."""
    folded = "".join(ch for ch in unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D")) if not unicodedata.combining(ch))
    return " ".join(_NON_WORD.sub(" ", _SUFFIX.sub("", folded.strip().lower())).split())


def exact_key(text: str) -> str:
    """Khoá so giữ dấu: "mông" ≠ "móng" (normalize_name gộp hai từ này)."""
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


@dataclass(frozen=True)
class DiseaseConcept:
    concept_id: str
    slug: str
    kind: str
    parent: str | None
    name_en: str
    name_vi: str
    members: tuple[str, ...]
    synonyms_en: tuple[str, ...]
    synonyms_vi: tuple[str, ...]
    test_labels: tuple[str, ...]
    cnn_classes: tuple[str, ...]


class DiseaseConceptTable:
    """Bảng bệnh chuẩn: nhiều node PrimeKG trùng nghĩa → một concept (id = node đại diện); node ngoài bảng là concept của chính nó."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.concepts = {
            r["concept_id"]: DiseaseConcept(
                r["concept_id"], r["slug"], r["kind"], r.get("parent"), r["name_en"], r.get("name_vi") or "", tuple(r["members"]),
                tuple(r.get("synonyms_en") or ()), tuple(r.get("synonyms_vi") or ()), tuple(r.get("test_labels") or ()), tuple(r.get("cnn_classes") or ()),
            ) for r in rows
        }
        self._by_member = {m: c.concept_id for c in self.concepts.values() for m in c.members}
        self._by_cnn = {cls: c.concept_id for c in self.concepts.values() for cls in c.cnn_classes}
        self._children: dict[str, list[str]] = {}
        for c in self.concepts.values():
            if c.parent:
                self._children.setdefault(c.parent, []).append(c.concept_id)
        names: dict[str, set[str]] = {}
        for c in self.concepts.values():
            for name in (c.name_en, c.name_vi, *c.synonyms_en, *c.synonyms_vi):
                if name:
                    names.setdefault(normalize_name(name), set()).add(c.concept_id)
        # tên trùng giữa hai concept thì không dùng để tra (tránh gán nhầm); nhãn dataset tra riêng qua find_by_label
        self._by_name = {k: next(iter(v)) for k, v in names.items() if len(v) == 1}
        self._by_label: dict[str, list[str]] = {}
        for c in self.concepts.values():
            for label in c.test_labels:
                self._by_label.setdefault(normalize_name(label), []).append(c.concept_id)

    def resolve(self, node_id: str) -> str:
        """Node PrimeKG (có hay không tiền tố "disease:") → concept, giữ nguyên dạng tiền tố; node ngoài bảng trả lại chính nó."""
        raw = node_id.removeprefix(PREFIX)
        concept = self._by_member.get(raw, raw)
        return f"{PREFIX}{concept}" if node_id.startswith(PREFIX) else concept

    def get(self, concept_id: str) -> DiseaseConcept | None:
        return self.concepts.get(concept_id.removeprefix(PREFIX))

    def is_group(self, concept_id: str) -> bool:
        c = self.get(concept_id)
        return bool(c and c.kind == "group")

    def find_by_name(self, text: str) -> str | None:
        """Tên bệnh (tiếng Anh / Việt, synonym) → concept_id; nhãn dataset chỉ dùng khi trỏ đúng một concept."""
        key = normalize_name(text)
        if key in self._by_name:
            return self._by_name[key]
        labels = self._by_label.get(key, [])
        return labels[0] if len(labels) == 1 else None

    def find_by_label(self, label: str) -> list[str]:
        """Nhãn dataset → các concept (nhãn rộng như "neutrophilic dermatoses" có thể ứng với nhiều bệnh)."""
        key = normalize_name(label)
        if key in self._by_label:
            return list(self._by_label[key])
        found = self._by_name.get(key)
        return [found] if found else []

    def find_by_cnn(self, cnn_class: str) -> str | None:
        return self._by_cnn.get(cnn_class)

    def get_members(self, concept_id: str) -> list[str]:
        raw = concept_id.removeprefix(PREFIX)
        c = self.concepts.get(raw)
        return list(c.members) if c else [raw]

    def get_children(self, concept_id: str) -> list[str]:
        return list(self._children.get(concept_id.removeprefix(PREFIX), []))

    def get_descendants(self, concept_id: str) -> set[str]:
        out: set[str] = set()
        stack = self.get_children(concept_id)
        while stack:
            cid = stack.pop()
            if cid not in out:
                out.add(cid)
                stack += self.get_children(cid)
        return out

    def get_ancestors(self, concept_id: str) -> list[str]:
        out: list[str] = []
        c = self.get(concept_id)
        while c and c.parent and c.parent not in out:
            out.append(c.parent)
            c = self.get(c.parent)
        return out

    def get_family(self, concept_id: str) -> set[str]:
        raw = concept_id.removeprefix(PREFIX)
        return {raw, *self.get_ancestors(raw), *self.get_descendants(raw)}

    def get_search_ids(self, concept_id: str) -> list[str]:
        """Concept dùng khi lọc đoạn sách: bệnh + các thể con; thể con + bệnh cha; nhóm → các con (nhóm không gắn làm primary)."""
        raw = concept_id.removeprefix(PREFIX)
        c = self.concepts.get(raw)
        if c is None:
            return [raw]
        if c.kind == "group":
            return sorted(self.get_descendants(raw))
        parent = [c.parent] if c.kind == "variant" and c.parent else []
        return [raw, *parent, *sorted(self.get_descendants(raw))]


@cache
def get_concept_table(path: Path = DATA_PATH) -> DiseaseConceptTable:
    return DiseaseConceptTable(json.loads(path.read_text(encoding="utf-8"))["concepts"])
