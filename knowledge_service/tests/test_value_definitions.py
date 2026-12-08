import unittest


from app.pipeline.standard_graph.prompt import build_vocabulary
from app.pipeline.standard_graph.schema import Term, ValueDefinition, Vocabulary
from app.services.document_graph_service import merge_vocabulary


class ValueDefinitionTests(unittest.TestCase):
    def setUp(self):
        self.definition = ValueDefinition(text='Sẩn là tổn thương gờ cao.', document_id='book', chunk_id='chunk', page=19,
                                          quote='Sẩn là tổn thương gờ cao.')
        self.term = Term(id='Lesion:papule', kind='Lesion', name_vi='Sẩn', name_en='Papule', source='book')
        self.values = Vocabulary(version='test', terms=[self.term])

    def test_import_old_payload_preserves_definitions(self):
        self.term.definitions.append(self.definition)
        old = self.term.model_copy(update={'definitions':[]})
        merged = merge_vocabulary(self.values, Vocabulary(version='old', terms=[old]))
        self.assertEqual(merged.terms[0].definitions, [self.definition])

    def test_saved_definitions_are_kept_in_prompt(self):
        self.term.definitions.append(self.definition)
        self.assertIn(self.definition.text, build_vocabulary([self.term])['Lesion'][0])
