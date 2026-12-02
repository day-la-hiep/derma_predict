"""Test luồng mục lục: outline cây mục (upload) -> neo vào dòng tiêu đề -> chunk theo từng mục.

Sách tổng hợp (không cần PDF/mạng). Chạy từ `knowledge_service/`:
    uv run python -m unittest tests.pipeline.document_ingest.test_document_pipeline -v"""

import hashlib
import re
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

from qdrant_client import QdrantClient

from app.infra.qdrant_client import QdrantVectorClient
from app.services.document_chunk_index import DocumentChunkIndex
from app.services.document_service import DocumentService
from derma_shared.errors import PipelineError
from app.models.document_stage import get_blocking_deps
from app.services.document_chunk_index import DocumentChunkIndex
from app.services.document_service import get_temp_root
from app.repositories.document_repository import DocumentRepository
from app.services.file_store_service import FileStoreService
from app.services.document_ingest_pipeline_service import DocumentIngestPipelineService

from app.models.document_profile import Profile
from app.pipeline.document_ingest.stages import StageError
from app.pipeline.document_ingest import mapping
from app.pipeline.document_ingest.stages.step2_toc import parse_outline
from app.pipeline.document_ingest.types import TocAuto, TocEntry
from app.pipeline.document_ingest.stages.step3_chunks import est_tokens
from tests.pipeline.document_ingest.memory_infra import MemoryMinio
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.models.base import Base as BaseModel
from app.models.document import Document, DocumentOverride, DocumentStage
from app.models.file import File

# Mục lục in trong sách (trang PDF 2-3): chỉ còn dùng cho test mục lục cũ do LLM đọc
TOC_ROWS = [
    "| PART I GENERAL DERMATOLOGY | |",
    "| SECTION 1 ECZEMA | 1 |",
    "| Contact Dermatitis | 1 |",
    "| Atopic Dermatitis | 3 |",
    "| SECTION 2 PSORIASIS | 5 |",
    "| Psoriasis Vulgaris | 5 |",
    "| Pustular Psoriasis | 2 |",  # OCR sai chữ số (đúng là 7): trang lùi so với mục trước nên bị đánh dấu nghi ngờ
]
BODY = {  # trang PDF -> dòng đầu; độ lệch thật = 3 (trang in 1 = PDF 4)
    4: ["SECTION 1 ECZEMA", "Contact Dermatitis"],
    6: ["Atopic Dermatitis"],
    8: ["SECTION 2 PSORIASIS", "Psoriasis Vulgaris"],
    10: ["Pustular Psoriasis"],
}
OUTLINE = """<!-- sách thử: số # = cấp, pN = trang PDF chứa tiêu đề -->
# SECTION 1 ECZEMA  p4
## Contact Dermatitis  p4
## Atopic Dermatitis  p6
# SECTION 2 PSORIASIS  p8
## Psoriasis Vulgaris  p8
## Pustular Psoriasis  p10  [skip]
"""


def _pages() -> list[dict]:
    rows = [
        {"page": 1, "text": "TITLE PAGE OF THE BOOK"},
        {"page": 2, "text": "CONTENTS\n" + "\n".join(TOC_ROWS[:4])},
        {"page": 3, "text": "\n".join(TOC_ROWS[4:])},
    ]
    for n in range(4, 12):
        head = BODY.get(n, [])
        rows.append(
            {
                "page": n,
                "text": "\n".join(
                    [
                        *head,
                        f"Body paragraph of page {n} with enough words to count as running text.",
                    ]
                ),
            }
        )
    return [
        {
            **r,
            "page_printed": r["page"] - 3,  # số trang in đọc từ chân trang
            "header": "",
            "noise": False,
            "noise_reason": None,
            "noise_score": 0.0,
        }
        for r in rows
    ]


def legacy_toc_auto() -> TocAuto:
    """`toc.auto.json` của mục lục cũ do LLM đọc (sách nạp trước khi có outline) — vẫn phải dựng được `toc.json`."""
    entries = []
    for number, row in enumerate(TOC_ROWS, 1):
        match = re.match(r"\|\s*(.+?)\s*\|\s*(\d+)?\s*\|", row)
        assert match is not None
        title = match[1]
        level = 0 if title.startswith("PART") else 1 if title.startswith("SECTION") else 2
        entries.append(TocEntry(id=f"t{number:04d}", level=level, kind=mapping.KINDS[level], title=title,
                                printed_page=int(match[2]) if match[2] else None))
    return TocAuto(toc_pages=[2, 3], pages_source="user", entries=entries)


DIM = 8


class FakeEmbedding:
    """Thay `EmbeddingClient` thật: vector giả, ổn định theo nội dung."""

    def embed(self, texts: list[str]) -> tuple[list[list[float]], int, str]:
        out = []
        for text in texts:
            h = hashlib.sha256(text.encode()).digest()
            v = [b / 255 + 0.01 for b in h[:DIM]]
            n = sum(x * x for x in v) ** 0.5
            out.append([x / n for x in v])
        return out, DIM, "fake-embed"

    dim, model = DIM, "fake-embed"

    async def aembed(self, texts: list[str]) -> list[list[float]]:
        return self.embed(texts)[0]


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        # mọi phụ thuộc được dựng bằng constructor: MinIO giả (bộ nhớ), Qdrant in-memory, embedding giả
        self.minio = MemoryMinio()
        self.qdrant = QdrantVectorClient("http://unused", sync_client=QdrantClient(":memory:"))
        # Postgres thay bằng SQLite file tạm (chỉ các bảng sách; thread nền của test API cũng dùng được)
        engine = create_engine(f"sqlite:///{root / 'documents.db'}")
        # PK do DB sinh (`server_default gen_random_uuid()`): Postgres có sẵn, SQLite cần đăng ký hàm tương đương
        event.listen(engine, "connect", lambda conn, _: conn.create_function("gen_random_uuid", 0, lambda: str(uuid.uuid4())))
        BaseModel.metadata.create_all(engine, tables=[File.__table__, Document.__table__, DocumentStage.__table__, DocumentOverride.__table__])  # type: ignore[list-item]
        self.addCleanup(engine.dispose)
        self.repo = DocumentRepository(FileStoreService(self.minio, "books-test"), sessionmaker(bind=engine, expire_on_commit=False))  # type: ignore[arg-type]
        self.vectors = DocumentService(self.repo, DocumentChunkIndex(self.qdrant, "document_chunks_test"))  # type: ignore[arg-type]
        self.runner = DocumentIngestPipelineService(self.vectors, embedding=FakeEmbedding())  # type: ignore[arg-type]
        self.addCleanup(lambda: shutil.rmtree(get_temp_root() / "tbook", ignore_errors=True))
        self.document_id = "tbook"
        self.files = self.repo.files_for("tbook")
        self.repo.create("Test", {}, Profile(document_id="tbook"), {}, document_id="tbook")
        self.files.write_jsonl("pages.jsonl", _pages())
        self.files.put_text("outline.md", OUTLINE)

    def run_toc(self) -> dict:
        return self.runner.run_stage("tbook", "toc", {}, force=True)

    def load_legacy_toc(self) -> dict:
        self.files.write_json("toc.auto.json", legacy_toc_auto().model_dump())
        self.repo.update_stage("tbook", "toc", state="pending_review")
        self.runner.reapply("tbook", "toc")
        return self.repo.status("tbook")["stages"]["toc"]["summary"]

    def entry(self, title: str) -> dict:
        return next(x for x in self.files.read_json("toc.json")["entries"] if x["title"] == title)

    def fix_pustular(self) -> None:
        self.repo.overrides.update("tbook", "toc", {self.entry("Pustular Psoriasis")["id"]: {"printed_page": 7}})
        self.runner.reapply("tbook", "toc")


class TocStageTest(Base):
    def test_outline_builds_tree_and_anchors_every_heading(self) -> None:
        out = self.run_toc()
        self.assertEqual((out["pages_source"], out["entries"], out["anchored"], out["offset"]), ("outline", 6, 6, 3))
        atopic = self.entry("Atopic Dermatitis")
        self.assertEqual(atopic["path"], ["SECTION 1 ECZEMA", "Atopic Dermatitis"])
        self.assertEqual((atopic["pdf_page"], atopic["anchor_line"], atopic["printed_page"]), (6, 0, 3))
        self.assertEqual(self.entry("Psoriasis Vulgaris")["parent_id"], self.entry("SECTION 2 PSORIASIS")["id"])
        self.assertEqual((self.entry("SECTION 2 PSORIASIS")["anchor_line"], self.entry("Psoriasis Vulgaris")["anchor_line"]), (0, 1))

    def test_heading_glued_to_following_text_is_anchored_by_line_start(self) -> None:
        pages = _pages()
        pages[9]["text"] = "PUSTULAR PSORIASIS ICD-10: L40.1 • A rare and severe form of psoriasis.\nbody"
        self.files.write_jsonl("pages.jsonl", pages)
        self.run_toc()
        self.assertEqual((self.entry("Pustular Psoriasis")["pdf_page"], self.entry("Pustular Psoriasis")["anchor_line"]), (10, 0))

    def test_heading_pushed_to_next_page_is_still_found(self) -> None:
        self.files.put_text("outline.md", OUTLINE.replace("Pustular Psoriasis  p10", "Pustular Psoriasis  p9"))
        self.run_toc()
        self.assertEqual((self.entry("Pustular Psoriasis")["pdf_page"], self.entry("Pustular Psoriasis")["anchored"]), (10, True))

    def test_same_title_twice_is_anchored_in_reading_order(self) -> None:
        pages = _pages()
        pages[4]["text"] = "Contact Dermatitis\nClinical features\ntext a\nAtopic Dermatitis\nClinical features\ntext b"
        self.files.write_jsonl("pages.jsonl", pages)
        self.files.put_text("outline.md", "# SECTION 1 ECZEMA  p4\n## Contact Dermatitis  p5\n### Clinical features  p5\n"
                                          "## Atopic Dermatitis  p5\n### Clinical features  p5\n")
        self.run_toc()
        lines = [e["anchor_line"] for e in self.files.read_json("toc.json")["entries"] if e["title"] == "Clinical features"]
        self.assertEqual(lines, [1, 4])

    def test_unanchored_heading_is_reported_not_guessed(self) -> None:
        self.files.put_text("outline.md", OUTLINE.replace("## Atopic Dermatitis  p6", "## Seborrheic Dermatitis  p6"))
        out = self.run_toc()
        self.assertEqual(out["anchored"], 5)
        self.assertEqual(out["unanchored"], ["Seborrheic Dermatitis (p6)"])
        self.assertTrue(any("chưa neo" in w for w in out["warnings"]))

    def test_bad_outline_is_rejected_with_line_number(self) -> None:
        with self.assertRaisesRegex(StageError, "dòng 3"):
            parse_outline("<!-- chú thích\nhai dòng -->\n## Thiếu số trang\n")
        self.files.put_text("outline.md", OUTLINE + "## Ngoài sách  p99\n")
        with self.assertRaisesRegex(StageError, "ngoài 1–11"):
            self.run_toc()

    def test_missing_outline_stops_with_a_clear_error(self) -> None:
        self.files.delete("outline.md")
        with self.assertRaisesRegex(StageError, "Chưa upload outline"):
            self.run_toc()

    def test_legacy_toc_still_gets_offset_anchor_and_reviewer_fix(self) -> None:
        out = self.load_legacy_toc()
        self.assertEqual(out["offset"], 3)  # bỏ phiếu từ thân sách
        bad = self.entry("Pustular Psoriasis")
        self.assertTrue(bad["suspect"])
        self.repo.overrides.update(self.document_id, "toc", {bad["id"]: {"printed_page": 7}})
        self.runner.reapply("tbook", "toc")
        fixed = self.entry("Pustular Psoriasis")
        self.assertEqual((fixed["printed_page"], fixed["pdf_page"], fixed["anchored"]), (7, 10, True))
        self.assertEqual((self.entry("SECTION 2 PSORIASIS")["pdf_page"], self.entry("SECTION 2 PSORIASIS")["anchor_line"]), (8, 0))


class ChunksTest(Base):
    def chunks(self) -> list[dict]:
        self.run_toc()
        out = self.runner.run_stage("tbook", "chunks", {}, force=True)
        self.assertEqual(out["offset"], 3)
        return self.files.read_jsonl("chunks.jsonl")

    def test_chunks_carry_full_path_and_pages(self) -> None:
        chunks = self.chunks()
        atopic = next(c for c in chunks if c["toc_path"][-1] == "Atopic Dermatitis")
        self.assertEqual(atopic["toc_path"], ["SECTION 1 ECZEMA", "Atopic Dermatitis"])
        self.assertEqual((atopic["page_start"], atopic["page_end"]), (6, 7))  # tới trước mục kế (Section 2 ở PDF 8)
        self.assertEqual((atopic["page_printed_start"], atopic["boundary"]), (3, False))
        pust = next(c for c in chunks if c["toc_path"][-1] == "Pustular Psoriasis")
        self.assertEqual(pust["toc_path"][0], "SECTION 2 PSORIASIS")
        self.assertIn("running text", pust["text"])

    def test_no_chunk_crosses_a_heading(self) -> None:
        chunks = self.chunks()
        for c in chunks:
            self.assertEqual(len(c["toc_node_ids"]), 1)
        text = {c["toc_path"][-1]: c["text"] for c in chunks}
        self.assertNotIn("Body paragraph of page 8", text["Atopic Dermatitis"])  # trang 8 thuộc Section 2
        self.assertNotIn("Atopic", text["Contact Dermatitis"])

    def test_parent_own_text_is_a_separate_chunk_and_never_holds_child_text(self) -> None:
        pages = _pages()
        pages[3]["text"] = "SECTION 1 ECZEMA\nEczema is an umbrella term for itchy dermatitis.\nContact Dermatitis\ncontact text"
        self.files.write_jsonl("pages.jsonl", pages)
        chunks = self.chunks()
        section = [c for c in chunks if c["toc_path"] == ["SECTION 1 ECZEMA"]]
        self.assertEqual(len(section), 1)
        self.assertIn("umbrella term", section[0]["text"])
        self.assertNotIn("contact text", section[0]["text"])
        self.assertFalse(any(c["toc_path"] == ["SECTION 2 PSORIASIS"] for c in chunks))  # cha không có chữ riêng: không có chunk

    def test_text_before_first_entry_is_reported_not_silently_dropped(self) -> None:
        self.run_toc()
        out = self.runner.run_stage("tbook", "chunks", {}, force=True)
        self.assertEqual(out["outside_toc_lines"], 9)  # trang bìa + 8 dòng mục lục in (trang 2-3) đứng trước mục đầu tiên
        self.assertTrue(any("trước mục đầu tiên" in w for w in out["warnings"]))

    def test_unanchored_entry_is_marked_boundary_and_queued_for_review(self) -> None:
        self.files.put_text("outline.md", OUTLINE.replace("Pustular Psoriasis  p10", "Pustular Form  p10"))
        self.run_toc()
        out = self.runner.run_stage("tbook", "chunks", {}, force=True)
        self.assertGreaterEqual(out["boundary_chunks"], 1)
        self.assertTrue(any("vị trí bắt đầu" in r["reason"] for r in self.files.read_json("review/chunks.json")))

    def test_max_tokens_splits_inside_an_entry_only(self) -> None:
        prof = Profile(document_id="tbook")
        prof.chunking.max_tokens = 50
        self.repo.update_meta(self.document_id, profile=prof.model_dump(mode="json"))
        long = [{**r, "text": r["text"] + "\n" + " ".join(f"word{i}" for i in range(60)) + "."} for r in _pages()]
        self.files.write_jsonl("pages.jsonl", long)
        chunks = self.chunks()
        self.assertTrue(all(c["tokens"] <= 60 for c in chunks))
        pust = [c for c in chunks if c["toc_path"][-1] == "Pustular Psoriasis"]
        self.assertGreater(len(pust), 1)
        self.assertEqual({tuple(c["toc_path"]) for c in pust}, {("SECTION 2 PSORIASIS", "Pustular Psoriasis")})

    def test_old_profile_with_boundary_level_still_loads(self) -> None:
        self.assertEqual(Profile.model_validate({"document_id": "x", "chunking": {"boundary_level": 1}}).chunking.max_tokens, 400)

    def test_est_tokens_is_monotonic(self) -> None:
        self.assertLess(est_tokens("a b c"), est_tokens("a b c d e f g h"))


class RunnerGateTest(Base):
    def test_chunks_blocked_until_ingest_and_toc_approved(self) -> None:
        with self.assertRaises(PipelineError):
            self.runner.run_stage("tbook", "chunks", {})
        self.assertEqual(
            get_blocking_deps("chunks", self.repo.status(self.document_id)["stages"]), ["ingest", "toc"]
        )
        self.assertEqual(get_blocking_deps("toc", self.repo.status(self.document_id)["stages"]), ["ingest"])  # mục lục đọc pages.jsonl

    def test_rerunning_toc_makes_chunks_stale(self) -> None:
        self.run_toc()
        self.runner.approve("tbook", "toc")
        self.runner.run_stage("tbook", "chunks", {}, force=True)
        self.run_toc()
        self.assertEqual(
            self.repo.status(self.document_id)["stages"]["chunks"]["state"], "stale"
        )


if __name__ == "__main__":
    unittest.main()
