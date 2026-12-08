import unittest

from app.main import app


class ApiSurfaceTest(unittest.TestCase):
    def test_only_active_business_endpoints_are_exposed(self):
        self.assertEqual(set(app.openapi()["paths"]), {
            "/internal/turns",
            "/internal/turns/{message_id}/cancel",
            "/internal/extract-facts-from-description",
            "/api/v1/doctor/diagnosis/predict",
            "/api/v1/doctor/diagnosis/report",
            "/api/v1/doctor/diagnosis/classify-images",
        })
