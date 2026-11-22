import unittest

from app.scripts.tag_chunk_diseases import to_concept_tags, build_tags, clean_heading, find_names, get_triple_diseases, match_heading

NAMES = {
    "psoriasis": ["disease:5083"], "contact dermatitis": ["disease:1"], "dermatitis": ["disease:2"],
    "lichen planus": ["disease:3a", "disease:3b"], "atopic dermatitis": ["disease:4"],
}


class TagChunkDiseasesTest(unittest.TestCase):
    def test_concept_tags_merge_synonyms_and_demote_group(self):
        # 11292 obsolete = 4980 (cùng bệnh chuẩn); 6570 nhóm lichen không làm primary
        tags = to_concept_tags(["disease:11292", "disease:6570"], ["disease:4980", "disease:999"])
        self.assertEqual(tags, {"primary_disease_ids": ["disease:4980"], "mentioned_disease_ids": ["disease:6570", "disease:999"]})

    def test_clean_heading_strips_numbering(self):
        self.assertEqual(clean_heading("29 Epidermal Nevi"), "epidermal nevi")
        self.assertEqual(clean_heading("CHƯƠNG 6. Bệnh vảy nến"), "bệnh vảy nến")
        self.assertEqual(clean_heading("14.2 Psoriasis"), "psoriasis")

    def test_longest_match_and_generic_removed(self):
        found = find_names("Allergic contact dermatitis differs from psoriasis and dermatitis.", NAMES)
        self.assertEqual(found, {"contact dermatitis", "psoriasis"})  # "dermatitis" đứng riêng là tên nhóm → bỏ

    def test_heading_leaf_first_and_plural(self):
        self.assertEqual(match_heading(["8 Papulosquamous", "Lichen Planus"], NAMES), ["disease:3a", "disease:3b"])
        self.assertEqual(match_heading(["10 Psoriasiss"], NAMES), ["disease:5083"])
        self.assertEqual(match_heading(["5 Dermatitis"], NAMES), [])

    def test_build_tags_excludes_primary_from_mentioned(self):
        chunks = [{"chunk_id": "c1", "toc_path": ["Psoriasis"], "text": "psoriasis vs atopic dermatitis"}]
        self.assertEqual(build_tags(chunks, NAMES)["c1"], {"primary_disease_ids": ["disease:5083"], "mentioned_disease_ids": ["disease:4"]})

    def test_triple_subject_is_primary_when_heading_has_no_disease(self):
        triples = [
            {"subject": {"kg": "primekg", "type": "disease", "node_id": "5083"}, "object": {"kg": "primekg", "type": "effect/phenotype", "node_id": "9"}, "chunk_ids": ["c1"]},
            {"subject": {"kg": "dermo", "type": "dermo", "node_id": "DERMO:1", "en": "Atopic dermatitis"},
             "object": {"kg": "dermo", "type": "dermo", "en": "Contact dermatitis"}, "chunk_ids": ["c1", "c2"]},
        ]
        chunks = [{"chunk_id": "c1", "toc_path": ["8 Papulosquamous Eruptions"], "text": ""},
                  {"chunk_id": "c2", "toc_path": ["Psoriasis"], "text": ""}]
        tags = build_tags(chunks, NAMES, get_triple_diseases(triples, NAMES))
        self.assertEqual(tags["c1"], {"primary_disease_ids": ["disease:4", "disease:5083"], "mentioned_disease_ids": ["disease:1"]})
        # tiêu đề trùng tên bệnh vẫn ưu tiên mục lục; chủ thể triple khác thành mentioned
        self.assertEqual(tags["c2"], {"primary_disease_ids": ["disease:5083"], "mentioned_disease_ids": ["disease:1", "disease:4"]})


if __name__ == "__main__":
    unittest.main()
