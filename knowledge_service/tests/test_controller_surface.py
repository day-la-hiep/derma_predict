import unittest

from app.main import app


class ApiSurfaceTests(unittest.TestCase):
    def test_removed_routes_are_not_exposed(self):
        paths = app.openapi()["paths"]
        for path in (
            "/api/v1/reference/search",
            "/api/v1/vocabulary/common/search",
            "/api/v1/vocabulary/terms/{term_id}/definitions",
            "/internal/graph/vocabulary",
            "/internal/search/filtered",
            "/internal/cases",
            "/internal/cases/reindex",
            "/internal/patient-facts/apply",
            "/internal/patient-facts/{patient_id}",
            "/internal/patients/{patient_id}/journey-graph",
            "/internal/patients/{patient_id}/history-hints",
            "/internal/graph/diseases-by-names",
        ):
            with self.subTest(path=path):
                self.assertNotIn(path, paths)
        outline = paths["/api/v1/admin/documents/documents/{document_id}/outline"]
        self.assertNotIn("get", outline)
        self.assertIn("put", outline)

    def test_runtime_and_maintenance_routes_remain(self):
        paths = app.openapi()["paths"]
        for path, method in (
            ("/api/v1/vocabulary/terms", "get"),
            ("/internal/search/semantic", "post"),
            ("/internal/search/bm25", "post"),
            ("/internal/search/graph", "post"),
            ("/internal/graph/match-presentations", "post"),
            ("/internal/graph/expand-diseases", "post"),
            ("/internal/graph/resolve-values", "post"),
        ):
            with self.subTest(path=path):
                self.assertIn(method, paths[path])
