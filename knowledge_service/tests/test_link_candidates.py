import asyncio
import unittest
from typing import Any
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import internal_api
from app.api.deps import get_patient_fact_linker
from app.api.exception_handler import register_exception_handlers
from app.config.settings import settings
from app.services import patient_fact_linker as module
from app.services.patient_fact_linker import PatientFactLinker, merge_candidates

HEADERS = {"X-Internal-Key": settings.INTERNAL_API_KEY}


class FakeNeo4j:
    def __init__(self, exact: dict[str, dict[str, str]], loose: list[dict[str, str]], xrefs: list[str] | None = None,
                 phenotypes: dict[str, str] | None = None, parents: dict[str, dict[str, str]] | None = None) -> None:
        self.exact, self.loose, self.xrefs, self.phenotypes, self.parents = exact, loose, xrefs or [], phenotypes or {}, parents or {}
        self.calls: list[dict[str, Any]] = []

    async def run(self, query: str, **params: Any) -> list[dict[str, Any]]:
        if query in (module._PHENOTYPE_PARENTS, module._DERMO_PARENTS):
            return [{"id": i, "parent": self.parents[i]} for i in params["ids"] if i in self.parents]
        self.calls.append(params)
        if "xrefs" in query:
            return [{"xrefs": self.xrefs}]
        if "ids" in params:
            return [{"id": i, "name": self.phenotypes[i]} for i in params["ids"] if i in self.phenotypes][:1]
        if "names" in params:
            return [self.exact[n] for n in params["names"] if n in self.exact][:1]
        return self.loose[: params["limit"]]


def linker(exact: dict[str, dict[str, str]] | None = None, loose: list[dict[str, str]] | None = None, terms: Any = None, **kw: Any) -> tuple[PatientFactLinker, FakeNeo4j]:
    neo = FakeNeo4j(exact or {}, loose or [], **kw)
    return PatientFactLinker(neo, terms=terms), neo  # type: ignore[arg-type]


class FindLinkCandidatesTest(unittest.TestCase):
    def test_exact_by_english_name_skips_loose(self):
        lk, neo = linker(exact={"pruritus": {"id": "1", "name": "Pruritus"}})
        out = asyncio.run(lk.find_link_candidates("ngứa", "pruritus", "effect/phenotype"))
        self.assertEqual(out["exact"], {"type": "effect/phenotype", "id": "1", "name": "Pruritus", "score": 1.0})
        self.assertIsNone(out["xref"])
        self.assertEqual(len(neo.calls), 1)

    def test_exact_by_original_text_when_english_misses(self):
        lk, _ = linker(exact={"eczema": {"id": "2", "name": "eczema"}})
        out = asyncio.run(lk.find_link_candidates("eczema", "atopic thing", "disease"))
        self.assertEqual(out["exact"]["id"], "2")

    def test_loose_candidates_when_no_exact(self):
        lk, neo = linker(loose=[{"id": "4", "name": "Vesicular rash of the palms"}, {"id": "3", "name": "Vesicle"}])
        out = asyncio.run(lk.find_link_candidates("mụn nước", "vesicle", "effect/phenotype"))
        self.assertIsNone(out["exact"])
        self.assertEqual([c["id"] for c in out["candidates"]], ["3", "4"])  # giống tên hơn xếp trước
        self.assertTrue(all(c["score"] <= 0.6 for c in out["candidates"]))
        self.assertEqual(neo.calls[-1]["name"], "vesicle")

    def test_dermo_exact_maps_to_primekg_phenotype_via_hpo_xref(self):
        lk, _ = linker(exact={"plaque": {"id": "DERMO:9", "name": "plaque"}}, xrefs=['SNOMEDCT:1 "x"', 'HP:0011138 "Plaque"'], phenotypes={"11138": "Plaque"})
        out = asyncio.run(lk.find_link_candidates("mảng", "plaque", "dermo"))
        self.assertEqual(out["xref"], {"type": "effect/phenotype", "id": "11138", "name": "Plaque"})


class ModifierTest(unittest.TestCase):
    def test_exact_after_stripping_modifier(self):
        lk, _ = linker(exact={"fever": {"id": "1945", "name": "Fever"}})
        out = asyncio.run(lk.find_link_candidates("sốt cao", "high fever", "effect/phenotype"))
        self.assertEqual(out["exact"]["id"], "1945")
        self.assertEqual(asyncio.run(lk.find_link_candidates("không sốt", "no fever", "effect/phenotype"))["exact"]["id"], "1945")


class SemanticLinkTest(unittest.TestCase):
    def test_merge_keeps_best_score_per_node(self):
        out = merge_candidates([{"type": "effect/phenotype", "id": "1", "name": "Skin vesicle", "score": 0.3}],
                               [{"type": "effect/phenotype", "id": "1", "name": "vesicle", "score": 0.82}, {"type": "dermo", "id": "D1", "name": "bulla", "score": 0.7}])
        self.assertEqual([(c["id"], c["score"]) for c in out], [("1", 0.82), ("D1", 0.7)])

    def test_semantic_candidates_merged_with_parents_when_no_exact(self):
        calls: list[Any] = []

        async def terms(queries: list[str], types: list[list[str]], limit: int) -> list[list[dict[str, Any]]]:
            calls.append((queries, types))
            return [[{"type": "effect/phenotype", "id": "40190", "name": "White scaling skin", "score": 0.81}]]

        lk, _ = linker(terms=terms, parents={"40190": {"id": "40189", "name": "Scaling skin"}})
        out = asyncio.run(lk.find_link_candidates_batch([{"text": "vảy trắng bạc", "text_en": "silvery scale", "object_type": "effect/phenotype"}]))[0]
        self.assertEqual(calls, [(["vảy trắng bạc / silvery scale"], [["effect/phenotype"]])])
        self.assertEqual(out["candidates"][0]["id"], "40190")
        self.assertEqual(out["candidates"][0]["parent"], {"type": "effect/phenotype", "id": "40189", "name": "Scaling skin"})

    def test_exact_match_skips_semantic_and_drug_not_searched(self):
        terms = AsyncMock(return_value=[])
        lk, _ = linker(exact={"pruritus": {"id": "1", "name": "Pruritus"}}, terms=terms)
        asyncio.run(lk.find_link_candidates_batch([{"text": "ngứa", "text_en": "pruritus", "object_type": "effect/phenotype"},
                                                   {"text": "thuốc lạ", "text_en": "", "object_type": "drug"}]))
        terms.assert_not_awaited()

    def test_parent_failure_keeps_candidates(self):
        class ParentFails(FakeNeo4j):
            async def run(self, query: str, **params: Any) -> list[dict[str, Any]]:
                if query is module._PHENOTYPE_PARENTS:
                    raise RuntimeError("shortestPath")
                return await super().run(query, **params)

        lk = PatientFactLinker(ParentFails({}, [{"id": "3", "name": "Vesicle"}]))  # type: ignore[arg-type]
        with self.assertLogs("app.services.patient_fact_linker", level="WARNING"):
            out = asyncio.run(lk.find_link_candidates("mụn nước", "vesicle", "effect/phenotype"))
        self.assertEqual(([c["id"] for c in out["candidates"]], out["candidates"][0].get("parent")), (["3"], None))

    def test_semantic_failure_falls_back_to_string(self):
        lk, _ = linker(loose=[{"id": "3", "name": "Vesicle"}], terms=AsyncMock(side_effect=RuntimeError("no collection")))
        with self.assertLogs("app.services.patient_fact_linker", level="WARNING"):
            out = asyncio.run(lk.find_link_candidates("mụn nước", "vesicle", "effect/phenotype"))
        self.assertEqual([c["id"] for c in out["candidates"]], ["3"])


class LinkCandidatesApiTest(unittest.TestCase):
    def setUp(self) -> None:
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(internal_api.router)
        lk, _ = linker(exact={"fever": {"id": "9", "name": "Fever"}})
        app.dependency_overrides[get_patient_fact_linker] = lambda: lk
        self.client = TestClient(app)

    def test_returns_one_result_per_mention(self):
        body = {"mentions": [{"text": "sốt", "text_en": "fever", "object_type": "effect/phenotype"}, {"text": "lạ", "object_type": "drug"}]}
        res = self.client.post("/internal/kg/link-candidates", json=body, headers=HEADERS)
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertEqual(data[0]["exact"]["id"], "9")
        self.assertEqual(data[1], {"exact": None, "candidates": [], "xref": None})

    def test_rejects_unknown_type(self):
        res = self.client.post("/internal/kg/link-candidates", json={"mentions": [{"text": "x", "object_type": "gene"}]}, headers=HEADERS)
        self.assertEqual(res.status_code, 422)


if __name__ == "__main__":
    unittest.main()
