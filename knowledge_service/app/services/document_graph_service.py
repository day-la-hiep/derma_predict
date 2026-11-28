"""Điều phối trích, duyệt thuật ngữ và nạp graph cho một tài liệu."""
import asyncio
import hashlib
import json
import logging
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from derma_shared.constants import DOCUMENT_INGEST_QUEUE
from derma_shared.disease_concepts import get_concept_table
from derma_shared.errors import ConflictError, InvalidError, NotFoundError
from derma_shared.rabbitmq_client import RabbitMQClient

from app.config.settings import settings
from app.infra.llm_client import LLMClient
from app.infra.neo4j_client import Neo4jClient
from app.pipeline.standard_graph.extract import TermIndex
from app.pipeline.standard_graph.reconcile import apply_suggestions, collect_unresolved, get_cluster_key, recheck_candidate
from app.pipeline.standard_graph.schema import Term, Vocabulary
from app.repositories.document_repository import DocumentRepository, now_iso
from app.scripts.build_graph_values import ILDS, ILDS_KINDS, build, check_table
from app.scripts.load_graph_vocabulary import load_values
from app.services.book_graph_extraction import extract_book, get_diseases
from app.services.book_graph_reconciliation import SEED, index_terms, read_catalog, suggest_terms
from app.services.standard_graph_service import build_release, candidate_id, publish_release

logger = logging.getLogger(__name__)
STATE_FILE = "graph/state.json"
VOCAB_FILE = "graph/vocabulary.json"
ACTIVE = ("queued", "running")


class DocumentGraphService:
    def __init__(self, repo: DocumentRepository, rabbitmq: RabbitMQClient) -> None:
        self.repo = repo
        self.rabbitmq = rabbitmq

    def status(self, document_id: str) -> dict:
        """Lấy tiến độ, thống kê, lỗi và đề xuất sau lần chạy gần nhất.

        Args:
            document_id: ID tài liệu trong pipeline.

        Returns:
            Trạng thái job và bản ghi phục vụ màn hình duyệt graph.
        """
        if not self.repo.exists(document_id):
            raise NotFoundError(document_id)
        _, state = self._read(document_id)
        book = state.get("book") or {}
        candidates = book.get("candidates", [])
        published = set(state.get("published_ids", []))
        counts = Counter(item["status"] for item in candidates)
        return {
            "job": state.get("job"), "suggestion_id": state.get("suggestion_id"),
            "suggestions": state.get("suggestions", []),
            "disease_names": {f"disease:{ident}": concept.name_vi or concept.name_en
                              for ident, concept in get_concept_table().concepts.items()},
            "counts": {key: counts[key] for key in ("candidate", "unresolved", "invalid")} | {
                "published": sum(item["id"] in published for item in candidates),
                "reviewable": sum(item["status"] == "unresolved" and item.get("decision") != "rejected" for item in candidates),
            },
            "items": candidates, "publication_errors": state.get("publication_errors", {}),
            "failed_units": book.get("failed_units", []), "units": book.get("units"),
            "elapsed_seconds": book.get("elapsed_seconds"), "llm_stats": book.get("llm_stats"),
        }

    async def enqueue(self, document_id: str, action: str, options: dict) -> dict:
        """Đăng ký job và giao cho worker tài liệu.

        Args:
            document_id: ID tài liệu có chunk đã duyệt.
            action: Thao tác extract, suggest, apply hoặc publish.
            options: Tùy chọn trích hoặc quyết định duyệt của request.

        Returns:
            Job ở trạng thái queued để giao diện theo dõi.
        """
        job = await asyncio.to_thread(self._reserve, document_id, action, options)
        try:
            await self.rabbitmq.publish(DOCUMENT_INGEST_QUEUE, json.dumps({
                "document_id": document_id, "graph_job_id": job["id"], "options": options,
            }).encode())
        except Exception:
            await asyncio.to_thread(self._fail_queued, document_id, job["id"], "Không gửi được job tới worker.")
            raise ConflictError("Không gửi được job tới worker.") from None
        return job

    def execute(self, document_id: str, job_id: str, options: dict) -> None:
        """Chạy job đã nhận và lưu checkpoint để có thể thử nạp lại.

        Args:
            document_id: ID tài liệu được queue gửi.
            job_id: ID job dùng để bỏ qua message trùng.
            options: Tùy chọn đã gửi cùng job.
        """
        with self.repo.lock_document(document_id):
            files, state = self._read(document_id)
            job = state.get("job") or {}
            if job.get("id") != job_id or job["status"] != "queued":
                return
            job.update(status="running", started_at=now_iso())
            files.write_json(STATE_FILE, state)
        start = monotonic()

        def progress(done: int, total: int) -> None:
            elapsed = monotonic() - start
            job.update(done=done, total=total, elapsed_seconds=round(elapsed, 1),
                       eta_seconds=round(elapsed * (total - done) / done) if done >= 16 and elapsed >= 30 else None)
            files.write_json(STATE_FILE, state)

        try:
            self._require_chunks(document_id)
            runtime, values = self._vocabulary()
            action = job["action"]
            if action == "extract":
                llm = LLMClient(settings.AGENT_MODEL, cache=files.scoped("graph/llm/"))
                book = extract_book(self.repo, document_id, values, llm, workers=settings.GRAPH_LLM_CONCURRENCY,
                                    timeout_seconds=settings.GRAPH_LLM_TIMEOUT_SECONDS, on_progress=progress)
                self._check_source(document_id, book)
                book["reviewer"] = "auto"
                previous = state.get("book")
                if previous and previous["book"]["source_sha256"] == book["book"]["source_sha256"]:
                    # Lượt chạy lại bổ sung các lô bị lỗi và giữ kết quả đã nạp hoặc đã duyệt.
                    merged = {item["id"]: item for item in previous["candidates"] if
                              item["id"] in state.get("published_ids", []) or item.get("decision") == "rejected"}
                    old_mentions = {self._mention_id(item) for item in merged.values()}
                    merged.update({item["id"]: item for item in book["candidates"]
                                   if self._mention_id(item) not in old_mentions})
                    book["candidates"] = sorted(merged.values(), key=lambda item: item["source"]["original_page"])
                elif previous:
                    archive = state.setdefault("published_archive", {})
                    published = set(state.get("published_ids", []))
                    archive.update({item["id"]: item for item in previous["candidates"] if item["id"] in published})
                state.update(book=book, suggestions=[], suggestion_id=None, publication_errors={})
                files.write_json(STATE_FILE, state)
            elif action == "suggest":
                self._check_source(document_id, state["book"])
                catalog = read_catalog(optional=True)
                # Cập nhật value hiện dùng. Catalog đã index bằng CLI vẫn được dùng nếu có.
                index_terms(values, [])
                suggestions = suggest_terms(deepcopy(state["book"]), values, LLMClient(settings.AGENT_MODEL), catalog,
                                            merge_translations=False)
                self._check_source(document_id, state["book"])
                state.update(suggestions=suggestions, suggestion_id=job_id, suggestion_vocab=self._value_hash(values))
            elif action == "apply":
                self._check_source(document_id, state["book"])
                self._apply(state, runtime, values, options["choices"])
                files.write_json(STATE_FILE, state)
            if action in ("extract", "apply", "publish"):
                self._check_source(document_id, state["book"])
                _, values = self._vocabulary()
                self._publish(state, values)
            job["status"] = "completed"
        except (ConflictError, InvalidError, ValueError, FileNotFoundError) as exc:
            job.update(status="failed", error=str(exc))
            logger.warning("Job graph %s lỗi: %s", job_id, exc)
        except Exception:
            job.update(status="failed", error="Job graph gặp lỗi dịch vụ. Xem log worker rồi thử lại.")
            logger.exception("Job graph %s lỗi", job_id)
        finally:
            job.update(finished_at=now_iso(), elapsed_seconds=round(monotonic() - start, 1), eta_seconds=None)
            files.write_json(STATE_FILE, state)

    def fail_orphaned_jobs(self) -> None:
        """Đánh dấu job mất worker để giao diện có thể gửi lại."""
        for document_id in self.repo.list_ids():
            _, state = self._read(document_id)
            job = state.get("job") or {}
            if job.get("status") in ACTIVE:
                self._fail_queued(document_id, job["id"], "Worker đã khởi động lại. Hãy chạy lại bước này.")

    def published_books(self) -> list[dict]:
        """Đọc các candidate đã nạp qua API để dựng lại cùng dữ liệu seed."""
        books = []
        for document_id in self.repo.list_ids():
            _, state = self._read(document_id)
            if book := state.get("book"):
                ids = set(state.get("published_ids", []))
                items = {**state.get("published_archive", {}), **{
                    item["id"]: item for item in book["candidates"] if item["id"] in ids
                }}
                if items:
                    books.append({**book, "candidates": list(items.values())})
        return books

    def current_values(self) -> Vocabulary:
        """Trả bộ value đã cập nhật từ GUI hoặc seed khi chưa có cập nhật."""
        return self._vocabulary()[1]

    def _read(self, document_id: str):
        files = self.repo.files_for(document_id)
        return files, files.read_json(STATE_FILE, {})

    def _require_chunks(self, document_id: str) -> None:
        stage = self.repo.status(document_id)["stages"].get("chunks", {})
        if stage.get("state") != "approved":
            raise ConflictError("Cần xác nhận bước Chia đoạn trước.")

    def _reserve(self, document_id: str, action: str, options: dict) -> dict:
        with self.repo.lock_document(document_id):
            self._require_chunks(document_id)
            files, state = self._read(document_id)
            if (state.get("job") or {}).get("status") in ACTIVE:
                raise ConflictError("Tài liệu đang có job graph.")
            if action != "extract":
                if not state.get("book"):
                    raise ConflictError("Cần trích graph trước.")
                self._check_source(document_id, state["book"])
            if action == "apply":
                if options.get("suggestion_id") != state.get("suggestion_id"):
                    raise ConflictError("Đề xuất đã thay đổi. Hãy tải lại kết quả.")
                keys = {row["key"] for row in state.get("suggestions", [])}
                selected = [row["key"] for row in options["choices"]]
                if len(set(selected)) != len(selected) or not set(selected) <= keys:
                    raise InvalidError("Chọn một quyết định cho mỗi cụm trong danh sách hiện tại.")
            job = {"id": str(uuid4()), "action": action, "status": "queued", "queued_at": now_iso()}
            state["job"] = job
            files.write_json(STATE_FILE, state)
            return job

    def _fail_queued(self, document_id: str, job_id: str, error: str) -> None:
        with self.repo.lock_document(document_id):
            files, state = self._read(document_id)
            job = state.get("job") or {}
            if job.get("id") == job_id and job["status"] in ACTIVE:
                job.update(status="failed", error=error, finished_at=now_iso())
                files.write_json(STATE_FILE, state)

    def _check_source(self, document_id: str, book: dict) -> None:
        self._require_chunks(document_id)
        raw = self.repo.files_for(document_id).get_bytes("chunks.jsonl")
        if raw is None or hashlib.sha256(raw).hexdigest() != book["book"]["source_sha256"]:
            raise ConflictError("Chunk của tài liệu đã đổi. Hãy trích graph lại.")

    def _vocabulary(self) -> tuple[dict, Vocabulary]:
        runtime = self.repo.files.read_json(VOCAB_FILE)
        if runtime is None:
            runtime = {"table": json.loads((SEED / "vocabulary.json").read_bytes()),
                       "values": json.loads((SEED / "graph-values.json").read_bytes())}
        return runtime, Vocabulary.model_validate(runtime["values"])

    @staticmethod
    def _value_hash(values: Vocabulary) -> str:
        return hashlib.sha256(values.model_dump_json().encode()).hexdigest()

    @staticmethod
    def _mention_id(item: dict) -> tuple:
        return item["source"]["chunk_id"], item.get("quote"), item["source"].get("disease_id")

    def _apply(self, state: dict, runtime: dict, values: Vocabulary, choices: list[dict]) -> None:
        if state["suggestion_vocab"] != self._value_hash(values):
            raise ConflictError("Bộ value đã đổi. Hãy tạo đề xuất mới.")
        stored = {row["key"]: row for row in state["suggestions"]}
        index = TermIndex(values)
        selected, bindings, rejected = [], {}, set()
        for choice in choices:
            row = {**stored[choice["key"]], **choice, "accept": True}
            if row["action"] == "map":
                target = index.terms.get(row.get("target") or "")
                if not target or target.kind != row["kind"]:
                    raise InvalidError("Chọn value hiện có cùng loại với cụm.")
                bindings[row["key"]] = target.id
            elif row["action"] == "reject":
                rejected.add(row["key"])
            else:
                selected.append(row)
        before = json.dumps(runtime["table"], ensure_ascii=False, sort_keys=True)
        catalog = {row["id"]: row for row in read_catalog(optional=True)}
        compose, errors = apply_suggestions(runtime["table"]["terms"], selected, index, catalog, keep_accents=True)
        if errors:
            raise InvalidError("Đề xuất chưa hợp lệ. " + " | ".join(errors))
        changed = before != json.dumps(runtime["table"], ensure_ascii=False, sort_keys=True)
        if changed:
            values = self._build_values(runtime["table"], values)
            runtime["values"] = values.model_dump(mode="json")
        state.setdefault("bindings", {}).update(bindings)
        state.setdefault("compose", {}).update(compose)
        index, diseases = TermIndex(values), get_diseases(values)
        for pos, item in enumerate(state["book"]["candidates"]):
            if item["status"] != "unresolved" or item.get("decision") == "rejected":
                continue
            if any(get_cluster_key(term["kind"], term["text"], keep_accents=True) in rejected for term in item["unresolved"]):
                item["decision"] = "rejected"
                continue
            checked = recheck_candidate(item, diseases, index, state["compose"], keep_accents=True, bindings=state["bindings"])
            state["book"]["candidates"][pos] = {
                **checked, "id": candidate_id(checked), "decision": "approved" if checked["status"] == "candidate" else "pending",
            }
        remaining = {row["key"]: row for row in collect_unresolved(state["book"]["candidates"], merge_translations=False)}
        applied = {choice["key"] for choice in choices}
        suggestions = [{**row, **{key: remaining[row["key"]][key] for key in ("count", "examples")}}
                       for row in state["suggestions"] if row["key"] in remaining and row["key"] not in applied]
        state.update(suggestions=suggestions, suggestion_id=str(uuid4()) if suggestions else None,
                     suggestion_vocab=self._value_hash(values))
        if changed:
            self.repo.files.write_json(VOCAB_FILE, runtime)

    @staticmethod
    def _build_values(table: dict, current: Vocabulary) -> Vocabulary:
        # Chỉ value mới có mã chuẩn mới cần đọc snapshot ontology.
        old = {term.id: term for term in current.terms}
        old_by_name = {(term.kind, term.name_vi): term for term in current.terms}
        terms = []
        for row in table["terms"]:
            existing = old.get(row["id"]) if row.get("id") else old_by_name.get((row["kind"], row["name_vi"]))
            if existing:
                terms.append(existing.model_copy(update={"synonyms": row.get("synonyms", [])}))
            elif row.get("match"):
                break
            else:
                terms.append(Term.model_validate({**row, "source": row.get("source") or (
                    ILDS if row["kind"] in ILDS_KINDS else "Từ vựng nội bộ"
                )}))
        else:
            values = current.model_copy(update={"terms": terms})
            if errors := check_table(values):
                raise InvalidError("Bộ value chưa hợp lệ. " + " | ".join(errors))
            return values

        with TemporaryDirectory(prefix="derma-graph-") as tmp:
            draft, output = Path(tmp) / "vocabulary.json", Path(tmp) / "graph-values.json"
            draft.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
            try:
                build(draft, SEED / "scope-mvp-v1.json", SEED / "disease-icd10-manual.json", output)
            except SystemExit as exc:
                raise InvalidError(str(exc)) from exc
            return Vocabulary.model_validate_json(output.read_bytes())

    @staticmethod
    def _publish(state: dict, values: Vocabulary) -> None:
        book = state["book"]
        published = set(state.get("published_ids", []))
        pending = list({item["id"]: item for item in book["candidates"]
                        if item.get("decision") == "approved" and item["id"] not in published}.values())
        if not pending:
            return
        if not settings.NEO4J_URL:
            raise ConflictError("Chưa cấu hình Neo4j cho knowledge-worker.")

        async def publish() -> None:
            neo = Neo4jClient.from_settings()
            try:
                await load_values(neo, values)
                errors = state.setdefault("publication_errors", {})

                def write(items: list[dict]) -> None:
                    try:
                        publish_release(neo, build_release([{**book, "candidates": items}]))
                    except ValueError as exc:
                        if len(items) == 1:
                            errors[items[0]["id"]] = str(exc)
                            return
                        middle = len(items) // 2
                        write(items[:middle])
                        write(items[middle:])
                    else:
                        for item in items:
                            published.add(item["id"])
                            errors.pop(item["id"], None)

                write(pending)
            finally:
                state["published_ids"] = sorted(published)
                await neo.close()

        asyncio.run(publish())
