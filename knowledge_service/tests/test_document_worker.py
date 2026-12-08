import json
import unittest
from contextlib import asynccontextmanager
from unittest.mock import MagicMock, patch

from app.workers.document_ingest_worker import handle_message


class Message:
    body = json.dumps({"document_id": "doc", "stage_id": "chunks"}).encode()

    @asynccontextmanager
    async def process(self):
        yield


class DocumentWorkerTest(unittest.IsolatedAsyncioTestCase):
    async def test_old_stage_message_does_not_rerun_failed_or_approved_stage(self):
        for state in ("failed", "approved"):
            with self.subTest(state=state):
                repo = MagicMock()
                repo.status.return_value = {"stages": {"chunks": {"state": state}}}
                with patch("app.workers.document_ingest_worker.get_document_repository", return_value=repo), patch(
                    "app.workers.document_ingest_worker.get_document_ingest_pipeline_service"
                ) as pipeline:
                    await handle_message(Message())  # type: ignore[arg-type]
                    pipeline.assert_not_called()
