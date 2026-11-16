import asyncio
import unittest
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

from app.state.v3.diagnosis import EvidenceLink, EvidenceRow, Hypothesis
from app.state.v3.facts import Fact
from app.tools.v3.annotate_guideline import AnnotationItem, get_stance, validate_annotations
from app.tools.v3.build_evidence_table import build_evidence_table, render_evidence_row
from app.tools.v3.red_flag_rules import check_red_flags, get_urgency
from app.tools.v3.select_discriminator import select_discriminator

NOW = datetime(2026, 11, 14, tzinfo=timezone.utc)
PSO = "disease:5083"
PROFILE = {PSO: {"name": "psoriasis", "positive": [
    {"id": "40189", "name": "Scaling skin", "weight": 1.0}, {"id": "500", "name": "Erythematous plaque", "weight": 0.8},
    {"id": "600", "name": "Nail pitting", "weight": 1.2}, {"id": "700", "name": "Family history", "weight": 0.3},
], "negative": [{"id": "1945", "name": "Fever", "weight": 0.5}]}}


def fact(text: str, node: str | None = None, slot: str = "symptom", assertion: str = "present", text_en: str = "", conflict: bool = False, name: str | None = None) -> Fact:
    return Fact.model_validate({"slot": slot, "text": text, "text_en": text_en, "node_id": node, "node_name": name, "assertion": assertion,
                                "source": "text", "time": NOW, "conflict": conflict})


def hyp(disease_id: str, score: float, name: str = "") -> Hypothesis:
    return Hypothesis(disease_id=disease_id, name=name or disease_id, score=score, signals={"kg": 0.71, "cnn": 0.58})


class EvidenceTableTest(unittest.TestCase):
    def test_psoriasis_example_from_doc(self):
        facts = [fact("vảy", "effect/phenotype:40189", "scale", name="Scaling skin"), fact("mảng đỏ", slot="morphology", text_en="erythematous plaque"),
                 fact("khuỷu tay", slot="location"), fact("ngứa dữ dội", "effect/phenotype:989", name="Severe pruritus")]
        row = build_evidence_table(facts, PROFILE, [hyp(PSO, 0.9, "Psoriasis")], [])[0]
        self.assertEqual(row.matched, ["effect/phenotype:40189"])
        self.assertEqual(row.related_matches, {"effect/phenotype:500": "text"})  # mảng đỏ chỉ khớp tên
        self.assertEqual(row.missing[0], "effect/phenotype:600")
        # vị trí không có node và chưa có sách nói tới: cũng là "chưa giải thích"
        self.assertEqual((row.contradicted, row.unexplained), ([], ["khuỷu tay", "Severe pruritus"]))
        self.assertEqual([(c.fact, c.kg, c.verdict) for c in row.cells],
                         [("Scaling skin", "match", "consistent"), ("mảng đỏ", "related", "consistent"),
                          ("khuỷu tay", "n/a", "unexplained"), ("Severe pruritus", "none", "unexplained")])
        text = render_evidence_row(row, hyp(PSO, 0.9, "Psoriasis"))
        self.assertIn("[Psoriasis | disease:5083]", text)
        self.assertNotIn("KG 0.71", text)
        self.assertIn("khớp: Scaling skin · KG khớp Scaling skin", text)
        self.assertIn("khớp: mảng đỏ · KG khớp gần Erythematous plaque", text)

    def test_book_support_explains_fact_kg_lacks_and_disagreement_is_kept(self):
        facts = [fact("ngứa dữ dội", "effect/phenotype:989", name="Severe pruritus"), fact("sốt", "effect/phenotype:1945")]
        links = [EvidenceLink(disease_id=PSO, fact_key="symptom:effect/phenotype:989", source_type="chunk", source_ref="c1", stance="support", quote="itchy"),
                 EvidenceLink(disease_id=PSO, fact_key="symptom:effect/phenotype:1945", source_type="chunk", source_ref="c1", stance="support", quote="fever")]
        row = build_evidence_table(facts, PROFILE, [hyp(PSO, 0.9)], [], links, {PSO: [{"chunk_id": "c1"}]})[0]
        self.assertEqual([(c.kg, c.book, c.verdict) for c in row.cells], [("none", "support", "consistent"), ("contradict", "support", "sources_disagree")])
        self.assertEqual(row.unexplained, [])
        self.assertEqual([n.chunk_id for n in row.guideline], ["c1", "c1"])
        self.assertEqual(row.coverage, {"kg_phenotypes": 4, "chunks": 1, "chunks_used": 1})

    def test_searched_cell_without_chunks_is_not_found(self):
        facts = [fact("ngứa", "effect/phenotype:989")]
        row = build_evidence_table(facts, PROFILE, [hyp(PSO, 0.9)], [], [], {PSO: []}, [f"{PSO}|symptom:effect/phenotype:989"])[0]
        self.assertEqual(row.cells[0].book, "not_found")
        self.assertEqual(build_evidence_table(facts, PROFILE, [hyp(PSO, 0.9)], [])[0].cells[0].book, "none")

    def test_family_drug_and_history_facts_are_not_rows(self):
        history = fact("vảy", "effect/phenotype:40189").model_copy(update={"source": "history"})
        facts = [fact("vảy nến", "disease:5083", slot="disease", assertion="family"), fact("methotrexate", slot="drug"), history]
        self.assertEqual(build_evidence_table(facts, PROFILE, [hyp(PSO, 0.9)], [])[0].cells, [])

    def test_contradictions_and_asked(self):
        facts = [fact("vảy", "effect/phenotype:40189", assertion="absent"), fact("sốt", "effect/phenotype:1945")]
        row = build_evidence_table(facts, PROFILE, [hyp(PSO, 0.5)], ["effect/phenotype:600"])[0]
        self.assertEqual(set(row.contradicted), {"effect/phenotype:40189", "effect/phenotype:1945"})
        self.assertNotIn("effect/phenotype:600", row.missing)


class RelevanceFilterTest(unittest.TestCase):
    def test_low_relevance_becomes_not_mentioned_and_reranker_down_keeps_all(self):
        from app.tools.v3 import annotate_guideline as ag
        links = [EvidenceLink(disease_id=PSO, fact_key="k", source_type="chunk", source_ref=c, stance="support", quote=q)
                 for c, q in (("c1", "psoriasis plaques itch"), ("c2", "COL7A1 causes epidermolysis bullosa"))]
        with patch.object(ag, "rerank", AsyncMock(return_value=[0.8, 0.05])):
            out = asyncio.run(ag.filter_by_relevance("psoriasis", links, {"k": "Pruritus"}))
        self.assertEqual([(l.source_ref, l.stance) for l in out], [("c1", "support"), ("c2", "not_mentioned")])
        with patch.object(ag, "rerank", AsyncMock(return_value=None)), self.assertLogs("app.tools.v3.annotate_guideline", level="WARNING"):
            self.assertEqual([l.stance for l in asyncio.run(ag.filter_by_relevance("psoriasis", links, {}))], ["support", "support"])


class RelativeMatchTest(unittest.TestCase):
    def test_parent_or_child_matches_at_half_weight_and_missing_only_askable(self):
        profile = {PSO: {"name": "psoriasis", "positive": [
            {"id": "40190", "name": "White scaling skin", "weight": 1.0, "parents": ["40189"], "children": []},
            {"id": "4322", "name": "Short stature", "weight": 2.0, "askable": False, "parents": [], "children": []},
            {"id": "600", "name": "Nail pitting", "weight": 1.2, "askable": True, "parents": [], "children": ["601"]},
        ], "negative": []}}
        facts = [fact("vảy", "effect/phenotype:40189"), fact("chấm lõm móng kiểu A", "effect/phenotype:601")]
        row = build_evidence_table(facts, profile, [hyp(PSO, 0.9)], [])[0]
        self.assertEqual(row.matched, [])
        self.assertEqual(row.related_matches, {"effect/phenotype:40190": "parent_child", "effect/phenotype:600": "parent_child"})
        self.assertNotIn("effect/phenotype:4322", row.missing)  # không hỏi được


class AnnotateTest(unittest.TestCase):
    def test_validation_drops_bad_items_and_records_not_mentioned(self):
        facts = [fact("vảy", name="Scaling skin")]
        chunks = [{"chunk_id": "c1", "text": "Psoriasis presents with   silvery scaling plaques."}]
        items = [
            AnnotationItem(fact_index=1, chunk_id="c1", quote="silvery scaling plaques", frequency="typical"),
            AnnotationItem(fact_index=1, chunk_id="c9", quote="silvery"),
            AnnotationItem(fact_index=2, chunk_id="c1", quote="silvery"),
            AnnotationItem(fact_index=1, chunk_id="c1", quote="never scaly"),
        ]
        links = validate_annotations(items, facts, chunks, PSO)
        self.assertEqual([(l.fact_key, l.source_ref, l.stance, l.quote) for l in links],
                         [("symptom:vảy", "c1", "support", "silvery scaling plaques")])
        self.assertEqual(links[0].detail["frequency"], "typical")
        empty = validate_annotations([], facts, chunks, PSO)
        self.assertEqual([(l.source_ref, l.stance) for l in empty], [("c1", "not_mentioned")])

    def test_quote_match_ignores_ocr_char_and_punctuation_but_not_wording(self):
        facts = [fact("đau khớp", name="Arthralgia")]
        chunks = [{"chunk_id": "c1", "text": "Toàn thân:\n- Đau khớp | ngƣời bệnh mệt mỏi."}]
        items = [AnnotationItem(fact_index=1, chunk_id="c1", quote="Đau khớp. Người bệnh mệt mỏi"),
                 AnnotationItem(fact_index=1, chunk_id="c1", quote="đau khớp dữ dội")]
        with self.assertLogs("app.tools.v3.annotate_guideline", level="WARNING"):
            links = validate_annotations(items, facts, chunks, PSO)
        self.assertEqual([(l.stance, l.quote) for l in links], [("support", "Đau khớp. Người bệnh mệt mỏi")])

    def test_cell_scope_only_checks_its_fact_row_scope_checks_all(self):
        facts = [fact("vảy", name="Scaling skin"), fact("ngứa", name="Pruritus")]
        cell = {"chunk_id": "c1", "text": "itchy scaly", "scope": "cell", "fact_keys": ["symptom:ngứa"]}
        row = {"chunk_id": "c2", "text": "itchy scaly", "scope": "row"}
        items = [AnnotationItem(fact_index=1, chunk_id="c1", quote="scaly"), AnnotationItem(fact_index=2, chunk_id="c1", quote="itchy")]
        with self.assertLogs("app.tools.v3.annotate_guideline", level="WARNING"):  # vảy ngoài phạm vi của đoạn tra cho ngứa
            links = validate_annotations(items, facts, [cell, row], PSO)
        self.assertEqual(sorted((l.source_ref, l.fact_key, l.stance) for l in links),
                         [("c1", "symptom:ngứa", "support"), ("c2", "symptom:ngứa", "not_mentioned"), ("c2", "symptom:vảy", "not_mentioned")])

    def test_stance_is_computed_from_aspects(self):
        def item(**kw: Any) -> AnnotationItem:
            return AnnotationItem(fact_index=1, chunk_id="c", quote="q", **kw)
        self.assertEqual(get_stance(item(), "present"), "support")
        self.assertEqual(get_stance(item(polarity="lacks"), "present"), "refute")
        self.assertIsNone(get_stance(item(subject="comparison"), "present"))  # "khác hẳn bệnh vảy nến"
        self.assertIsNone(get_stance(item(concept="different"), "present"))
        self.assertIsNone(get_stance(item(concept="unknown"), "present"))
        self.assertIsNone(get_stance(item(polarity="unknown"), "absent"))
        self.assertEqual(get_stance(item(frequency="typical"), "absent"), "refute")  # thiếu dấu hiệu điển hình
        self.assertIsNone(get_stance(item(frequency="rare"), "absent"))
        self.assertEqual(get_stance(item(polarity="lacks"), "absent"), "support")


class RedFlagTest(unittest.TestCase):
    def test_urgent_disease_in_top3(self):
        flags = check_red_flags([], [hyp("disease:1", 0.9), hyp("disease:18229", 0.5)], [])
        self.assertEqual((flags[0]["urgency"], get_urgency(flags)), ("urgent", "urgent"))

    def test_combo_needs_all_parts(self):
        facts = [fact("sốt", "effect/phenotype:1945"), fact("loét miệng", slot="morphology")]
        self.assertEqual(check_red_flags(facts, [], []), [])
        flags = check_red_flags(facts, [], [{"drug_id": "drug:DB1", "name": "allopurinol"}])
        self.assertIn("SJS/TEN", flags[0]["name"])
        self.assertEqual(get_urgency([]), "routine")

    def test_absent_symptom_does_not_trigger(self):
        facts = [fact("sốt", "effect/phenotype:1945", assertion="absent"), fact("lan nhanh", slot="distribution")]
        self.assertEqual(check_red_flags(facts, [], []), [])


class DiscriminatorTest(unittest.TestCase):
    def run_select(self, facts: list[Fact], ambiguous: list[dict[str, Any]], asked: list[str], questions: list[dict[str, Any]] | None = None) -> Any:
        kc = AsyncMock()
        kc.get_discriminating_questions_by_ids.return_value = {"questions": questions or []}
        rows = [EvidenceRow(disease_id="disease:a", missing=["effect/phenotype:600"], names={"effect/phenotype:600": "Nail pitting"})]
        with patch("app.tools.v3.select_discriminator.get_knowledge_client", return_value=kc):
            return asyncio.run(select_discriminator(facts, ambiguous, [hyp("disease:a", 0.6), hyp("disease:b", 0.5)], rows, asked)), kc

    def test_priority_conflict_then_graph_then_missing_never_ambiguous(self):
        conflict = fact("đỏ", "effect/phenotype:1", slot="color", conflict=True)
        amb = [{"slot": "morphology", "text": "bọng", "node_id": "effect/phenotype:3", "node_name": "Bulla"}]
        q = [{"primekg_id": "1945", "phenotype": "Fever", "present_in": ["a"], "absent_in": ["b"]}]
        self.assertEqual(self.run_select([conflict], amb, [], q)[0]["kind"], "conflict")
        # link chưa chắc không thành câu hỏi cho người bệnh → sang câu hỏi phân biệt
        self.assertEqual(self.run_select([conflict], amb, ["conflict:color:effect/phenotype:1"], q)[0]["kind"], "discriminate")
        out, kc = self.run_select([fact("ngứa", "effect/phenotype:989")], [], [], q)
        self.assertEqual((out["kind"], out["node_id"], out["present_in"]), ("discriminate", "effect/phenotype:1945", ["disease:a"]))
        self.assertEqual(kc.get_discriminating_questions_by_ids.call_args.args, (["a", "b"], ["989"]))
        self.assertEqual(self.run_select([], [], ["effect/phenotype:1945"], q)[0]["kind"], "missing")
        self.assertIsNone(self.run_select([], [], ["effect/phenotype:600"])[0])

    def test_not_askable_phenotypes_skipped(self):
        q = [{"primekg_id": "7", "phenotype": "Autosomal recessive inheritance", "present_in": ["a"], "absent_in": ["b"]},
             {"primekg_id": "1945", "phenotype": "Fever", "present_in": ["a"], "absent_in": ["b"]}]
        self.assertEqual(self.run_select([], [], [], q)[0]["node_id"], "effect/phenotype:1945")


if __name__ == "__main__":
    unittest.main()
