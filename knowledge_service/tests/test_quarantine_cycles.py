import unittest


class QuarantineCyclesTests(unittest.TestCase):
    def test_cycle_conflict_does_not_block_other_assertions(self):
        from app.services.document_graph_service import quarantine_cycles
        def assertion(a,b):
            return {'edges':[{'source':a,'target':b,'relation':'IS_A'}],'evidence':[]}
        graph={'assertions':{'one':assertion('p1','p2'),'two':assertion('p2','p1'),'three':assertion('p3','p4')}}
        quarantine_cycles(graph)
        self.assertEqual(set(graph['assertions']),{'one','three'})
        self.assertEqual(set(graph['conflicts']),{'two'})
