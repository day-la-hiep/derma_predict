import asyncio
from io import BytesIO
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI
from PIL import Image

from app.controller.diagnosis_controller import require_doctor, router
from app.dto.diagnosis_image import DiagnosisImage
from app.flows.images import classify_diagnosis_images


class DiagnosisImagesTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[require_doctor] = lambda: None
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        buffer = BytesIO()
        Image.new("RGB", (16, 16)).save(buffer, format="PNG")
        self.data = buffer.getvalue()

    async def asyncTearDown(self):
        await self.http.aclose()

    async def test_upload_passes_validated_bytes_to_cnn_without_graph(self):
        result = [{"name": "skin.png", "top": [{"disease": "label", "confidence": 0.7}], "warning": None}]
        with patch("app.controller.diagnosis_controller.classify_diagnosis_images", AsyncMock(return_value=result)) as cnn, patch("app.controller.diagnosis_controller.run_diagnosis") as graph:
            response = await self.http.post("/api/v1/doctor/diagnosis/classify-images", files={"images": ("skin.png", self.data, "image/png")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"], result)
        self.assertEqual(cnn.call_args.args[0][0].data, self.data)
        graph.assert_not_called()

    async def test_rejects_corrupt_images_and_more_than_three(self):
        with patch("app.controller.diagnosis_controller.classify_diagnosis_images") as cnn:
            response = await self.http.post("/api/v1/doctor/diagnosis/classify-images", files={"images": ("bad.png", b"bad", "image/png")})
            self.assertEqual(response.status_code, 422)
            response = await self.http.post("/api/v1/doctor/diagnosis/classify-images", files=[("images", ("skin.png", self.data, "image/png"))] * 4)
            self.assertEqual(response.status_code, 422)
            cnn.assert_not_called()

    async def test_image_limit_is_checked_before_inference(self):
        response = await self.http.post("/api/v1/doctor/diagnosis/classify-images", files={"images": ("large.jpg", b"x" * (10 * 1024 * 1024 + 1), "image/jpeg")})
        self.assertEqual(response.status_code, 413)

    async def test_cnn_returns_ranked_labels_and_handles_failure_per_image(self):
        with patch("app.tools.skin_image.classifier.get_predictor") as predictor:
            predictor.return_value.predict.side_effect = [[{"disease": "label", "confidence": 0.7}], ValueError("bad")]
            result = await classify_diagnosis_images([DiagnosisImage(name="a", data=self.data), DiagnosisImage(name="b", data=self.data)])
        self.assertEqual(result[0]["top"][0]["confidence"], 0.7)
        self.assertEqual(result[1]["top"], [])
        self.assertIsNotNone(result[1]["warning"])
