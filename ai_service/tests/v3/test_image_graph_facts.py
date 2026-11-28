import unittest

from app.graph.v3.intake import attach_image_groups, find_pending_link, resolve_pending_link, to_graph_fact
from app.state.v3.facts import Fact


def text(slot: str, value: str, group: str = "m1:1") -> Fact:
    return Fact(slot=slot, text=value, source="text", source_ref="m1", presentation_id=group)


def image(slot: str, value: str, group: str = "image:k1:1") -> Fact:
    return Fact(slot=slot, text=value, source="image", source_ref="k1", presentation_id=group)


class ImageGraphFactsTest(unittest.TestCase):
    def test_image_lesion_joins_bare_text_group_and_text_site_wins(self) -> None:
        new = [text("location", "quanh miệng"), text("morphology", "vết"), image("morphology", "mụn mủ"), image("location", "trán")]
        out = attach_image_groups(new, new, "m1")
        self.assertEqual([(f.slot, f.presentation_id, f.source_ref) for f in out], [("morphology", "m1:1", "m1")])
        fact = to_graph_fact(out[0], new, "p1")
        self.assertEqual((fact["origin"], fact["lesion_id"], fact["source_message_id"]), ("image", "p1:m1:1", "m1"))

    def test_text_group_with_graph_morphology_keeps_image_separate(self) -> None:
        dat = text("morphology", "dát").model_copy(update={"graph_id": "Lesion:macule"})
        new = [dat, text("location", "tay"), image("morphology", "mụn mủ"), image("location", "trán")]
        out = attach_image_groups(new, new, "m1")
        self.assertEqual({f.presentation_id for f in out}, {"image:k1:1"})
        self.assertEqual(len(out), 2)

    def test_image_only_site_matching_old_lesion_waits_for_patient(self) -> None:
        palm = image("location", "lòng bàn tay").model_copy(update={"graph_id": "BodySite:palm"})
        lesions = [{"id": "p1:old", "site_text": "lòng bàn tay", "site_graph_id": "BodySite:palm",
                    "site_related_graph_ids": ["BodySite:palm", "BodySite:hand"]}]
        held = find_pending_link([image("morphology", "mụn mủ"), palm], lesions, ["k1"], "m2")
        assert held is not None
        self.assertEqual((held["presentation_id"], held["fact_group"], held["lesion_id"]), ("m2:image:1:1", "image:k1:1", "p1:old"))
        # vị trí do ảnh đoán không tự nối tổn thương cũ
        self.assertEqual(to_graph_fact(palm, [palm], "p1", lesions)["lesion_id"], "p1:image:k1:1")

    def test_patient_location_reply_links_held_image_group(self) -> None:
        known = [image("morphology", "mụn mủ"), image("location", "trán")]
        reply = Fact(slot="location", text="lòng bàn tay", graph_id="BodySite:palm", source="text", source_ref="m3")
        out = resolve_pending_link("image:k1:1", [reply], known)
        self.assertEqual([f.slot for f in out], ["morphology"])
        lesions = [{"id": "p1:old", "site_graph_id": "BodySite:palm", "site_related_graph_ids": ["BodySite:palm"]}]
        self.assertEqual(to_graph_fact(out[0], [*known, reply], "p1", lesions)["lesion_id"], "p1:old")


if __name__ == "__main__":
    unittest.main()
