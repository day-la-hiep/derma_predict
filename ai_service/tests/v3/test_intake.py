import asyncio
import unittest
from datetime import date, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage, HumanMessage

from app.context.agent_context import AgentContext
from app.graph.v3 import intake as module
from app.state.v3.facts import Fact
from app.tools.v3.extract_slots import Slot, TextSlots, extract_slots
from app.tools.v3.image_analysis import merge_cnn_predictions, parse_image_slots
from app.tools.v3.load_history import load_history

CTX_IMG = AgentContext(user_id="u", conversation_id="c", image_keys=["k1"])


class FakeRuntime:
    def __init__(self, ctx: AgentContext) -> None:
        self.context = ctx


def run_intake(state: dict[str, Any], ctx: AgentContext, slots: list[Slot], *, image: Any = ([], None),
               cnn: Any = None, history: Any = None, lesions: Any = None, concepts: Any = None,
               questions: list[str] | None = None) -> tuple[dict[str, Any], dict[str, AsyncMock]]:
    mocks = {
        "extract_slots": AsyncMock(return_value=TextSlots(items=[s for s in slots if s.source == "text"], questions=questions or [])),
        "describe_image": AsyncMock(side_effect=image) if isinstance(image, Exception) else AsyncMock(return_value=image),
        "classify_images": AsyncMock(side_effect=cnn) if isinstance(cnn, Exception) else AsyncMock(return_value=cnn or []),
        "load_patient_record": AsyncMock(return_value={"facts": history or [], "lesions": lesions or []}),
        "resolve_graph_values": AsyncMock(side_effect=concepts),
        "emit_tool_step": AsyncMock(),
    }
    with patch.multiple(module, **mocks):
        return asyncio.run(module.intake(state, FakeRuntime(ctx))), mocks  # type: ignore[arg-type]


class IntakeTest(unittest.TestCase):
    def test_uncertain_finding_is_not_forwarded_as_a_fact(self):
        response = TextSlots(items=[
            Slot(slot="symptom", text="ngứa", assertion="absent", uncertain=True, ref=1),
            Slot(slot="symptom", text="đau", assertion="present", ref=2),
            Slot(slot="symptom", text="sốt", assertion="absent", ref=3),
        ], questions=["  ", "Viêm da cơ địa có lây không?"])
        with (
            patch("app.tools.v3.extract_slots.get_graph_vocabulary", new=AsyncMock(return_value={})),
            patch("app.tools.v3.extract_slots.invoke_structured_with_retry", new=AsyncMock(return_value=response)),
        ):
            result = asyncio.run(extract_slots(CTX_IMG, ["Hầu như không ngứa", "Hơi đau", "Không sốt"], []))
        self.assertEqual([(slot.text, slot.assertion, slot.ref) for slot in result.items], [
            ("đau", "present", 2),
            ("sốt", "absent", 3),
        ])
        self.assertEqual(result.questions, ["Viêm da cơ địa có lây không?"])

    def test_question_only_turn_keeps_question_without_facts(self):
        state = {"messages": [HumanMessage(content="viêm da cơ địa có lây không?", id="m1")]}
        out, _ = run_intake(state, AgentContext(user_id="u", conversation_id="c"), [], questions=["Viêm da cơ địa có lây không?"])
        self.assertEqual(out["questions"], ["Viêm da cơ địa có lây không?"])
        self.assertEqual(out["facts"], [])

    def test_reads_only_new_messages_and_keeps_absent(self):
        state = {"messages": [HumanMessage(content="cũ", id="m1"), AIMessage(content="hỏi", id="a1"), HumanMessage(content="không sốt", id="m2")], "facts_upto": 2}
        out, mocks = run_intake(state, AgentContext(user_id="u", conversation_id="c"),
                                [Slot(slot="symptom", text="sốt", text_en="fever", assertion="absent")])
        self.assertEqual(mocks["extract_slots"].call_args.args[1], ["không sốt"])
        fact = Fact.model_validate(out["facts"][0])
        self.assertEqual((fact.assertion, fact.text_en, fact.source_ref), ("absent", "fever", "m2"))
        self.assertEqual(out["facts_upto"], 3)
        mocks["load_patient_record"].assert_not_called()  # không phải lượt đầu
        self.assertNotIn("patient_presentations", out)

    def test_answer_extracted_with_last_question_only_after_ask(self):
        q = {"node_id": "effect/phenotype:1945", "text": "Bé có bị sốt không?", "topic": "Fever", "kind": "discriminate"}
        msgs = [HumanMessage(content="ngứa", id="m1"), AIMessage(content="Bé có bị sốt không?", id="a1"), HumanMessage(content="Không có.", id="m2")]
        ctx = AgentContext(user_id="u", conversation_id="c")
        _, mocks = run_intake({"messages": msgs, "facts_upto": 2, "question": q, "decision": "ask"}, ctx, [])
        self.assertEqual(mocks["extract_slots"].call_args.args[3], "Bé có bị sốt không?")
        _, mocks = run_intake({"messages": msgs, "facts_upto": 2, "question": q, "decision": "finalize"}, ctx, [])
        self.assertEqual(mocks["extract_slots"].call_args.args[3], "")  # kết luận không gửi câu hỏi

    def test_core_reply_updates_only_the_presentation_in_the_question(self):
        first = HumanMessage(content="Tôi có một dát ở tay.", id="first")
        sent = AIMessage(content="Dát ở tay đó có màu gì?", id="ask")
        reply = HumanMessage(content="Đỏ. Ngoài ra chân có mụn nước tím.", id="reply")
        original = Fact(slot="morphology", text="dát", source="text", source_ref="first", presentation_id="first:1")
        question = {"presentation_id": "first:1", "slot": "color", "text": sent.content}
        state = {"messages": [first, sent, reply], "facts_upto": 2, "facts": [original.model_dump(mode="json")],
                 "question": question, "decision": "ask"}
        slots = [
            Slot(slot="color", text="đỏ", answers_question=True),
            Slot(slot="morphology", text="mụn nước", presentation_key=1),
            Slot(slot="color", text="tím", presentation_key=1),
        ]
        ctx = AgentContext(user_id="u", conversation_id="")
        out, _ = run_intake(state, ctx, slots)
        unknown, _ = run_intake(state, ctx, [])
        groups = {
            p["presentation_id"]: [(f["text"], f["source_ref"]) for f in p["components"]]
            for p in out["presentations"]
        }
        self.assertEqual(groups, {"first:1": [("dát", "first"), ("đỏ", "reply")],
                                  "reply:1": [("mụn nước", "reply"), ("tím", "reply")]})
        # Người bệnh trả lời không rõ: tổn thương đã kể ở lượt trước vẫn được giữ để đối chiếu.
        self.assertEqual([p["presentation_id"] for p in unknown["presentations"]], ["first:1"])

    def test_reply_describing_evolved_state_stays_in_new_group(self):
        first = HumanMessage(content="Quanh miệng nổi mụn nước.", id="first")
        reply = HumanMessage(content="Mấy nốt đó vỡ ra đóng vảy vàng mật ong.", id="reply")
        original = Fact(slot="morphology", text="mụn nước", source="text", source_ref="first", presentation_id="first:1")
        state = {"messages": [first, AIMessage(content="Mụn nước màu gì?", id="ask"), reply], "facts_upto": 2,
                 "facts": [original.model_dump(mode="json")], "decision": "ask",
                 "question": {"presentation_id": "first:1", "slot": "color", "text": "Mụn nước màu gì?"}}
        # màu trả lời đúng câu hỏi về N1 nhưng là màu của vảy; model chỉ ghi evolves_from trên vảy tiết
        slots = [Slot(slot="morphology", text="vảy tiết", presentation_key=1, evolves_from=1),
                 Slot(slot="color", text="vàng mật ong", presentation_key=1, answers_question=True)]
        out, _ = run_intake(state, AgentContext(user_id="u", conversation_id=""), slots)
        groups = {p["presentation_id"]: [f["text"] for f in p["components"]] for p in out["presentations"]}
        self.assertEqual(groups, {"reply:1": ["vảy tiết", "vàng mật ong", "mụn nước"]})

    def test_loose_symptom_in_reply_joins_asked_presentation(self):
        first = HumanMessage(content="Tôi có một dát ở tay.", id="first")
        reply = HumanMessage(content="Không rõ, nhưng ngứa lắm.", id="reply")
        original = Fact(slot="morphology", text="dát", source="text", source_ref="first", presentation_id="first:1")
        state = {"messages": [first, AIMessage(content="Dát có màu gì?", id="ask"), reply], "facts_upto": 2,
                 "facts": [original.model_dump(mode="json")], "decision": "ask",
                 "question": {"presentation_id": "first:1", "slot": "color", "text": "Dát có màu gì?"}}
        slots = [Slot(slot="symptom", text="ngứa", text_en="itching")]
        ctx = AgentContext(user_id="u", conversation_id="")
        out, _ = run_intake(state, ctx, slots)
        groups = {p["presentation_id"]: [f["text"] for f in p["components"]] for p in out["presentations"]}
        self.assertEqual(groups, {"first:1": ["dát", "ngứa"]})
        self.assertEqual([(f["role"], f["label"], f["lesion_id"]) for f in ctx.turn_facts], [("WITH_SYMPTOM", "ngứa", ":first:1")])

    def test_follow_up_updates_known_lesion_by_existing_group(self):
        face = Fact(slot="morphology", text="mụn nhọt", source="text", source_ref="m1", presentation_id="m1:1")
        white = Fact(slot="color", text="trắng", source="text", source_ref="m1", presentation_id="m1:1")
        leg = Fact(slot="symptom", text="ngứa", source="text", source_ref="m2", presentation_id="m2:1")
        msgs = [HumanMessage(content="mụn nhọt trắng", id="m1"), HumanMessage(content="chân ngứa", id="m2"),
                AIMessage(content="Chân có mẩn đỏ không?", id="a1"), HumanMessage(content="hết ngứa rồi, mụn kia đổi vàng", id="m3")]
        state = {"messages": msgs, "facts_upto": 3, "facts": [f.model_dump(mode="json") for f in (face, white, leg)],
                 "decision": "ask", "question": {"presentation_id": "m2:1", "slot": "morphology", "text": "Chân có mẩn đỏ không?"}}
        slots = [Slot(slot="symptom", text="ngứa", assertion="absent", existing_group=2),
                 Slot(slot="color", text="vàng", existing_group=1)]
        ctx = AgentContext(user_id="u", conversation_id="")
        out, mocks = run_intake(state, ctx, slots)
        self.assertEqual(mocks["extract_slots"].call_args.args[2], ["[N1] morphology: mụn nhọt, color: trắng", "[N2] symptom: ngứa"])
        self.assertEqual(mocks["extract_slots"].call_args.args[3], "Chân có mẩn đỏ không? (về tổn thương [N2])")
        facts = [Fact.model_validate(x) for x in out["facts"]]
        self.assertEqual(sorted((f.text, f.assertion) for f in facts if f.presentation_id == "m1:1"), [("mụn nhọt", "present"), ("vàng", "present")])
        self.assertEqual([(f.text, f.assertion) for f in facts if f.presentation_id == "m2:1"], [("ngứa", "absent")])
        self.assertEqual([(f["label"], f["present"], f["lesion_id"]) for f in ctx.turn_facts],
                         [("ngứa", False, ":m2:1"), ("vàng", True, ":m1:1")])

    def test_follow_up_updates_profile_lesion_from_previous_consultation(self):
        lesions = [{"id": "p:old:1", "site_text": "mặt", "site_graph_id": "BodySite:face"}]
        history = [
            {"id": "f1", "lesion_id": "p:old:1", "role": "LESION", "label": "mụn nhọt", "present": True, "status": "current",
             "last_confirmed_at": f"{date.today() - timedelta(days=3)}T08:00:00+00:00"},
            {"id": "f2", "lesion_id": "p:old:1", "role": "SITE", "label": "mặt", "present": True, "status": "current", "last_confirmed_at": "2026-11-10T08:00:00+00:00"},
        ]
        ctx = AgentContext(user_id="u", conversation_id="", patient_profile_id="p")
        out, mocks = run_intake({"messages": [HumanMessage(content="cái mụn hôm trước đổi vàng", id="m1")]}, ctx,
                                [Slot(slot="color", text="vàng", existing_group=1)], history=history, lesions=lesions)
        self.assertEqual(mocks["extract_slots"].call_args.args[2], ["[N1] (hồ sơ, 3 ngày trước) mụn nhọt · mặt"])
        self.assertEqual([(f["label"], f["lesion_id"]) for f in ctx.turn_facts], [("vàng", "p:old:1")])
        self.assertEqual(out["patient_presentations"][0]["summary"], "mụn nhọt · mặt")

    def test_out_of_range_existing_group_keeps_slots_together_as_new_lesion(self):
        slots = [Slot(slot="morphology", text="dát", existing_group=1), Slot(slot="location", text="tay", existing_group=1)]
        out, _ = run_intake({"messages": [HumanMessage(content="tay nổi dát", id="m1")]}, AgentContext(user_id="u", conversation_id=""), slots)
        self.assertEqual({Fact.model_validate(x).presentation_id for x in out["facts"]}, {"m1:new1"})

    def test_profile_lesion_label_depends_on_age(self):
        today = date(2026, 11, 26)
        lesions = [{"id": age, "summary": f"dát {age}", "last_confirmed": f"{today - timedelta(days=int(age))}T08:00:00+00:00"}
                   for age in ("3", "30", "120")] + [{"id": "x", "summary": "không ngày"}]
        lines, groups = module.render_known_groups([], lesions, today)
        self.assertEqual(lines, ["[N1] (hồ sơ, 3 ngày trước) dát 3", "[N2] (hồ sơ, đợt cũ, 30 ngày trước) dát 30", "[N3] (hồ sơ) không ngày"])
        self.assertEqual(groups, ["lesion:3", "lesion:30", "lesion:x"])

    def test_site_shortcut_only_for_same_episode(self):
        today = date(2026, 11, 26)
        site = Fact(slot="location", text="chi trên", source="text", graph_id="BodySite:upper-limb", presentation_id="m1:1")

        def lesion(days: int) -> dict[str, object]:
            return {"id": "old", "site_graph_id": "BodySite:upper-limb", "site_related_graph_ids": ["BodySite:upper-limb"],
                    "last_confirmed": f"{today - timedelta(days=days)}T08:00:00+00:00"}
        self.assertEqual(module.get_lesion_id(site, [site], "p1", [lesion(5)], today), "old")
        self.assertEqual(module.get_lesion_id(site, [site], "p1", [lesion(30)], today), "p1:m1:1")
        chosen = site.model_copy(update={"presentation_id": "lesion:old"})  # người bệnh nói rõ (existing_group) thì vẫn nối
        self.assertEqual(module.get_lesion_id(chosen, [chosen], "p1", [lesion(30)], today), "old")

    def test_history_of_symptom_is_not_written_as_present(self):
        fact = Fact(slot="symptom", text="ngứa", source="text", assertion="history")
        self.assertFalse(module.to_graph_fact(fact, [fact], "p")["present"])
        disease = Fact(slot="disease", text="chàm", source="text", assertion="history")
        self.assertTrue(module.to_graph_fact(disease, [disease], "p")["present"])

    def test_graph_fact_carries_graph_concept_and_reuses_known_lesion(self):
        def concepts(facts: list[Fact]) -> None:
            for f in facts:
                f.graph_id = {"dát": "Lesion:macule", "tay": "BodySite:hand"}.get(f.text)
        slots = [Slot(slot="morphology", text="dát", presentation_key=1), Slot(slot="location", text="tay", presentation_key=1)]
        ctx = AgentContext(user_id="u", conversation_id="c", patient_profile_id="p1")
        lesions = [{"id": "old-lesion", "site_text": "tay", "scope": "skin", "site_graph_id": "BodySite:hand"}]
        out, _ = run_intake({"messages": [HumanMessage(content="dát ở tay", id="m1")]}, ctx, slots, lesions=lesions, concepts=concepts)
        lesion, site = ctx.turn_facts
        self.assertEqual((lesion["role"], lesion["graph_id"], lesion["lesion_id"], lesion["scope"], lesion["source_message_id"]),
                         ("LESION", "Lesion:macule", "old-lesion", "skin", "m1"))
        self.assertEqual((site["role"], site["graph_id"]), ("SITE", "BodySite:hand"))
        self.assertNotIn("kg_node_id", lesion)  # graph theo dõi không còn liên kết KG cũ
        self.assertEqual([{k: les[k] for k in lesions[0]} for les in out["patient_presentations"]], lesions)
        self.assertEqual(out["presentations"][0]["components"][0]["graph_id"], "Lesion:macule")

    def test_evolution_creates_new_lesion_linked_to_profile_lesion(self):
        def concepts(facts: list[Fact]) -> None:
            for f in facts:
                f.graph_id = {"vảy tiết": "Lesion:crust", "quanh miệng": "BodySite:perioral"}.get(f.text)
        slots = [Slot(slot="scale", text="vảy tiết", presentation_key=1, evolves_from=1),
                 Slot(slot="location", text="quanh miệng", presentation_key=1, evolves_from=1)]
        ctx = AgentContext(user_id="u", conversation_id="c", patient_profile_id="p1")
        lesions = [{"id": "old-lesion", "site_text": "quanh miệng", "scope": "skin", "site_graph_id": "BodySite:perioral"}]
        run_intake({"messages": [HumanMessage(content="mấy nốt đó vỡ ra đóng vảy", id="m1")]}, ctx, slots, lesions=lesions, concepts=concepts)
        # cùng vị trí, trong 14 ngày nhưng là trạng thái mới: không bị khớp vị trí kéo về node cũ
        self.assertEqual({(f["role"], f["lesion_id"], f["evolves_from"]) for f in ctx.turn_facts},
                         {("LESION", "p1:m1:1", "old-lesion"), ("SITE", "p1:m1:1", "old-lesion")})

    def test_evolves_from_wins_over_existing_group_written_together(self):
        first = HumanMessage(content="Quanh miệng nổi mụn nước.", id="first")
        reply = HumanMessage(content="Từ tối qua mấy nốt đó vỡ ra đóng vảy.", id="reply")
        original = Fact(slot="morphology", text="mụn nước", source="text", source_ref="first", presentation_id="first:1")
        state = {"messages": [first, AIMessage(content="Còn gì nữa không?", id="ask"), reply], "facts_upto": 2,
                 "facts": [original.model_dump(mode="json")]}
        slots = [Slot(slot="morphology", text="vảy tiết", existing_group=1, presentation_key=1, evolves_from=1)]
        out, _ = run_intake(state, AgentContext(user_id="u", conversation_id=""), slots)
        groups = {p["presentation_id"]: [f["text"] for f in p["components"]] for p in out["presentations"]}
        self.assertEqual(groups, {"reply:1": ["vảy tiết", "mụn nước"]})

    def test_loose_duration_onset_goes_to_the_single_new_lesion(self):
        from app.state.v3.facts import Onset
        slots = [Slot(slot="morphology", text="vảy tiết", presentation_key=1),
                 Slot(slot="duration", text="từ tối qua", onset=Onset(phrase="từ tối qua", ago=1))]
        ctx = AgentContext(user_id="u", conversation_id="c", patient_profile_id="p1")
        run_intake({"messages": [HumanMessage(content="từ tối qua đóng vảy", id="m1")]}, ctx, slots)
        crust = next(f for f in ctx.turn_facts if f["label"] == "vảy tiết")
        self.assertEqual((crust["onset"]["phrase"], crust["onset"]["part"]), ("từ tối qua", "evening"))

    def test_onset_travels_with_its_own_fact_to_graph(self):
        from app.state.v3.facts import Onset
        slots = [Slot(slot="morphology", text="mụn nước", presentation_key=1, onset=Onset(phrase="3 ngày nay", ago=3)),
                 Slot(slot="symptom", text="rát", presentation_key=1, onset=Onset(phrase="từ sáng", ago=0))]
        ctx = AgentContext(user_id="u", conversation_id="c", patient_profile_id="p1")
        run_intake({"messages": [HumanMessage(content="nổi mụn nước 3 ngày nay, rát từ sáng", id="m1")]}, ctx, slots)
        self.assertEqual({f["label"]: f["onset"] for f in ctx.turn_facts},
                         {"mụn nước": {"ago": 3, "unit": "day", "part": None, "phrase": "3 ngày nay"},
                          "rát": {"ago": 0, "unit": "day", "part": "morning", "phrase": "từ sáng"}})

    def test_lesion_linked_by_part_of_site_but_not_sibling(self):
        facts = [Fact(slot="location", text="lòng bàn tay", source="text", graph_id="BodySite:palm", presentation_id="m1:1"),
                 Fact(slot="morphology", text="dát", source="text", presentation_id="m1:1")]
        hand = {"id": "old", "site_graph_id": "BodySite:hand",
                "site_related_graph_ids": ["BodySite:hand", "BodySite:upper-limb", "BodySite:palm", "BodySite:finger"]}
        self.assertEqual(module.get_lesion_id(facts[1], facts, "p1", [hand]), "old")
        finger = {"id": "old", "site_graph_id": "BodySite:finger", "site_related_graph_ids": ["BodySite:finger", "BodySite:hand"]}
        self.assertEqual(module.get_lesion_id(facts[1], facts, "p1", [finger]), "p1:m1:1")

    def test_same_site_different_morphology_is_new_lesion(self):
        leg = {"id": "old", "site_graph_id": "BodySite:lower-limb", "site_related_graph_ids": ["BodySite:lower-limb"],
               "lesion_graph_ids": ["Lesion:plaque"]}
        site = Fact(slot="location", text="chi dưới", source="text", graph_id="BodySite:lower-limb", presentation_id="m1:1")
        scratch = Fact(slot="morphology", text="vết xước", source="text", graph_id="Lesion:excoriation", presentation_id="m1:1")
        self.assertEqual(module.get_lesion_id(scratch, [site, scratch], "p1", [leg]), "p1:m1:1")
        plaque = scratch.model_copy(update={"text": "mảng", "graph_id": "Lesion:plaque"})
        self.assertEqual(module.get_lesion_id(plaque, [site, plaque], "p1", [leg]), "old")
        itch = Fact(slot="symptom", text="ngứa", source="text", presentation_id="m1:1")
        self.assertEqual(module.get_lesion_id(itch, [site, itch], "p1", [leg]), "old")  # chưa kể hình thái thì vẫn nối theo vùng

    def test_history_loaded_on_first_turn(self):
        history = [{"id": "f1", "role": "DRUG", "label": "methotrexate", "present": True, "kind": "taking"}]
        out, mocks = run_intake({"messages": [HumanMessage(content="chào", id="m1")]}, AgentContext(user_id="u", conversation_id="c", patient_profile_id="p1"),
                                [], history=history)
        mocks["load_patient_record"].assert_awaited_once_with("p1")
        drug = next(Fact.model_validate(f) for f in out["facts"] if f["text"] == "methotrexate")
        self.assertEqual((drug.slot, drug.source), ("drug", "history"))

    def test_image_slots_linked_together_with_text(self):
        img = Slot(slot="scale", text="vảy", source="image", ref=1)
        out, mocks = run_intake({"messages": [HumanMessage(content="ngứa", id="m1")]}, CTX_IMG,
                                [Slot(slot="symptom", text="ngứa"), img], image=([img], None))
        self.assertEqual(len(mocks["resolve_graph_values"].call_args.args[0]), 2)  # chuẩn hoá cả fact lời kể lẫn fact ảnh
        image_fact = next(Fact.model_validate(f) for f in out["facts"] if f["source"] == "image")
        self.assertEqual((image_fact.source_ref, image_fact.presentation_id), ("k1", "image:k1:0"))

    def test_vision_and_cnn_errors_do_not_block_text(self):
        out, _ = run_intake({"messages": [HumanMessage(content="ngứa", id="m1")]}, CTX_IMG,
                            [Slot(slot="symptom", text="ngứa")], image=RuntimeError("vlm down"), cnn=RuntimeError("no ckpt"))
        self.assertEqual(len(out["facts"]), 1)
        self.assertEqual(out["cnn_scores"], [])

    def test_cnn_per_image_goes_to_clinical(self):
        ctx = AgentContext(user_id="u", conversation_id="c", image_keys=["k1", "k2"])
        cnn = [{"image_index": 2, "rank": 1, "label": "Eczema", "prob": 0.8, "disease_id": None}]
        run_intake({"messages": [HumanMessage(content="ngứa", id="m1")]}, ctx, [], cnn=cnn)
        # model CNN đã phân loại ảnh (mặc định khi hội thoại chưa chọn) đi cùng kết quả để clinical lưu theo ảnh
        self.assertEqual(ctx.turn_images, [{"storage_key": "k2", "model": "efficientnet-b0", "top_k": [{"label": "Eczema", "score": 0.8}]}])

    def test_poor_image_reported(self):
        _, mocks = run_intake({"messages": [HumanMessage(content="ngứa", id="m1")]}, CTX_IMG, [], image=([], "model ảnh báo ảnh không nhận định được"))
        self.assertIn("ảnh 1: model ảnh báo ảnh không nhận định được", mocks["emit_tool_step"].call_args.args[3])

    def test_image_kept_separate_from_text_with_opposite_assertion(self):
        slots = [Slot(slot="scale", text="vảy", assertion="absent"), Slot(slot="scale", text="vảy", source="image", ref=1)]
        out, _ = run_intake({"messages": [HumanMessage(content="không có vảy", id="m1")]}, CTX_IMG, slots, image=([slots[1]], None))
        facts = [Fact.model_validate(x) for x in out["facts"]]
        self.assertEqual([(f.source, f.assertion) for f in facts], [("text", "absent"), ("image", "present")])


class ResolveValuesTest(unittest.TestCase):
    def test_only_graph_role_slots_are_resolved(self):
        from derma_shared.core_prediction import ResolvedValues
        facts = [Fact(slot="color", text="đỏ", source="text"), Fact(slot="duration", text="mạn tính", source="text"),
                 Fact(slot="other", text="hay thức khuya", source="text")]
        client = AsyncMock()
        client.resolve_values.return_value = ResolvedValues.model_validate({"items": [
            {"role": "COLOR", "text": "đỏ", "graph_id": "Descriptor:red"}, {"role": "COURSE", "text": "mạn tính", "graph_id": None}]})
        with patch.object(module, "get_knowledge_client", return_value=client):
            asyncio.run(module.resolve_graph_values(facts))
        self.assertEqual([q.role for q in client.resolve_values.call_args.args[0].items], ["COLOR", "COURSE"])
        self.assertEqual([f.graph_id for f in facts], ["Descriptor:red", None, None])

    def test_unresolved_morphology_retries_as_descriptor(self):
        from derma_shared.core_prediction import ResolvedValues
        facts = [Fact(slot="morphology", text="bề mặt nhẵn", source="text")]
        client = AsyncMock()
        client.resolve_values.side_effect = [
            ResolvedValues.model_validate({"items": [{"role": "LESION", "text": "bề mặt nhẵn", "graph_id": None}]}),
            ResolvedValues.model_validate({"items": [{"role": "FEATURE", "text": "bề mặt nhẵn", "graph_id": "Descriptor:smooth"}]}),
        ]
        with patch.object(module, "get_knowledge_client", return_value=client):
            asyncio.run(module.resolve_graph_values(facts))
        self.assertEqual(client.resolve_values.call_args.args[0].items[0].role, "FEATURE")
        self.assertEqual(facts[0].graph_id, "Descriptor:smooth")


class HelpersTest(unittest.TestCase):
    def test_merge_cnn_takes_max_and_maps(self):
        out = merge_cnn_predictions([{"top": [{"disease": "Psoriasis", "confidence": 0.4}]},
                                     {"top": [{"disease": "Psoriasis", "confidence": 0.7}, {"disease": "Vitiligo", "confidence": 0.2}]}, None])
        self.assertEqual(out[0], {"label": "Psoriasis", "prob": 0.7, "disease_id": "disease:5083"})
        self.assertEqual(out[1]["disease_id"], "disease:8661")
        self.assertIsNone(merge_cnn_predictions([{"top": [{"disease": "Unknown_Normal", "confidence": 0.9}]}])[0]["disease_id"])

    def test_parse_image_slots_from_text_with_noise(self):
        text = 'Đây: ```json\n{"items": [{"slot": "scale", "text": "vảy trắng", "text_en": "scaling", "assertion": "present"},' \
               ' {"slot": "symptom", "text": "ngứa", "assertion": "present"}], "quality": "ok"}\n```'
        slots, quality = parse_image_slots(text)
        self.assertEqual(([s.slot for s in slots], quality), (["scale"], "ok"))  # symptom không nhìn thấy được trên ảnh → bỏ
        with self.assertRaises(ValueError):
            parse_image_slots("không có json")

    def test_load_history_from_graph_facts(self):
        known = [
            {"id": "f1", "role": "HISTORY", "label": "vảy nến", "present": True, "of": "self", "observed_at": "2025-11-14T00:00:00"},
            {"role": "DRUG", "label": "methotrexate", "present": True, "kind": "taking"},
            {"role": "DRUG", "label": "penicillin", "present": True, "kind": "allergy"},
            {"role": "WITH_SYMPTOM", "label": "ngứa", "present": False, "graph_id": "HP:0000989"},
            {"role": "COLOR", "label": "đỏ", "present": True, "graph_id": "Color:red"},
        ]
        facts = load_history(known)
        self.assertEqual((facts[0].slot, facts[0].assertion, facts[0].source_ref), ("disease", "history", "f1"))
        self.assertEqual([f.text for f in facts if f.slot == "drug"], ["methotrexate"])
        self.assertEqual((facts[2].slot, facts[2].text), ("other", "dị ứng penicillin"))
        self.assertEqual((facts[3].slot, facts[3].assertion, facts[3].graph_id), ("symptom", "absent", "HP:0000989"))
        # Slot theo vai trò graph, giữ concept để gộp với lời kể mới.
        self.assertEqual((facts[4].slot, facts[4].graph_id), ("color", "Color:red"))


if __name__ == "__main__":
    unittest.main()
