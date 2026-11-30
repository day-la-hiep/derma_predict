import asyncio
import hashlib
import json
import logging
from collections import Counter
from copy import deepcopy
from time import monotonic
from typing import Any
from uuid import uuid4

from derma_shared.constants import DOCUMENT_INGEST_QUEUE
from derma_shared.disease_concepts import get_concept_table
from derma_shared.errors import ConflictError, InvalidError, NotFoundError
from derma_shared.rabbitmq_client import RabbitMQClient
from pydantic import ValidationError

from app.config.settings import settings
from app.infra.llm_client import LLMClient
from app.infra.neo4j_client import Neo4jClient
from app.pipeline.standard_graph.extract import TermIndex
from app.pipeline.standard_graph.reconcile import apply_suggestions, collect_unresolved, get_cluster_key, recheck_candidate
from app.pipeline.standard_graph.schema import Vocabulary
from app.repositories.document_repository import DocumentRepository, now_iso
from app.scripts.build_graph_values import ILDS, ILDS_KINDS, check_table
from app.scripts.load_graph_vocabulary import load_values
from app.services.book_graph_extraction import extract_book, get_diseases
from app.services.book_graph_reconciliation import SEED, index_terms, suggest_terms
from app.services.standard_graph_service import build_release, candidate_id, publish_release

logger = logging.getLogger(__name__)
STATE_FILE = "graph/state.json"
VOCAB_FILE = "graph/vocabulary.json"
ACTIVE = ("queued", "running")
# ETA chỉ đáng tin sau khi đã chạy đủ lâu và đủ nhiều lô.
_ETA_MIN_DONE = 16
_ETA_MIN_SECONDS = 30


class DocumentGraphService:
    def __init__(self, repo: DocumentRepository, rabbitmq: RabbitMQClient) -> None:
        self.repo = repo
        self.rabbitmq = rabbitmq

    # --- API ---

    def status(self, document_id: str) -> dict:
        """Tiến độ job, thống kê và đề xuất của lần chạy gần nhất cho màn hình duyệt graph."""
        if not self.repo.exists(document_id):
            raise NotFoundError(document_id)
        _, state = self.read_state(document_id)
        book = state.get("book") or {}
        candidates = book.get("candidates", [])

        disease_names: dict[str, str] = {}
        for concept_id, concept in get_concept_table().concepts.items():
            disease_names[f"disease:{concept_id}"] = concept.name_vi or concept.name_en

        return {
            "job": state.get("job"),
            "suggestion_id": state.get("suggestion_id"),
            "suggestions": state.get("suggestions", []),
            "disease_names": disease_names,
            "counts": count_candidates(candidates, set(state.get("published_ids", []))),
            "items": candidates,
            "publication_errors": state.get("publication_errors", {}),
            "failed_units": book.get("failed_units", []),
            "units": book.get("units"),
            "elapsed_seconds": book.get("elapsed_seconds"),
            "llm_stats": book.get("llm_stats"),
        }

    async def enqueue(self, document_id: str, action: str, options: dict) -> dict:
        """Đăng ký job (extract, suggest, apply, publish) rồi giao cho worker tài liệu."""
        job = await asyncio.to_thread(self.reserve_job, document_id, action, options)
        message = {"document_id": document_id, "graph_job_id": job["id"], "options": options}
        try:
            await self.rabbitmq.publish(DOCUMENT_INGEST_QUEUE, json.dumps(message).encode())
        except Exception:
            await asyncio.to_thread(self.fail_job, document_id, job["id"], "Không gửi được job tới worker.")
            raise ConflictError("Không gửi được job tới worker.") from None
        return job

    # --- Worker ---

    def execute(self, document_id: str, job_id: str, options: dict) -> None:
        """Chạy job worker nhận được; lưu state sau mỗi bước để có thể thử nạp lại."""
        with self.repo.lock_document(document_id):
            files, state = self.read_state(document_id)
            job = state.get("job") or {}
            # message trùng hoặc job đã bị thay: bỏ qua
            if job.get("id") != job_id or job["status"] != "queued":
                return
            job.update(status="running", started_at=now_iso())
            files.write_json(STATE_FILE, state)
        started_at = monotonic()

        def report_progress(done: int, total: int) -> None:
            elapsed = monotonic() - started_at
            eta = None
            if done >= _ETA_MIN_DONE and elapsed >= _ETA_MIN_SECONDS:
                eta = round(elapsed * (total - done) / done)
            job.update(done=done, total=total, elapsed_seconds=round(elapsed, 1), eta_seconds=eta)
            files.write_json(STATE_FILE, state)

        try:
            self.require_approved_chunks(document_id)
            action = job["action"]
            if action == "extract":
                self.run_extract(document_id, state, report_progress)
                files.write_json(STATE_FILE, state)
            elif action == "suggest":
                self.run_suggest(document_id, state, job_id)
            elif action == "apply":
                self.check_chunks_unchanged(document_id, state["book"])
                with self.repo.lock_vocabulary():
                    self.apply_choices(state, self.current_values(), options["choices"])
                files.write_json(STATE_FILE, state)
            if action in ("extract", "apply", "publish"):
                self.check_chunks_unchanged(document_id, state["book"])
                self.publish_approved(state, self.current_values())
            job["status"] = "completed"
        except (ConflictError, InvalidError, ValueError, FileNotFoundError) as exc:
            job.update(status="failed", error=str(exc))
            logger.warning("Job graph %s lỗi: %s", job_id, exc)
        except Exception:
            job.update(status="failed", error="Job graph gặp lỗi dịch vụ. Xem log worker rồi thử lại.")
            logger.exception("Job graph %s lỗi", job_id)
        finally:
            job.update(finished_at=now_iso(), elapsed_seconds=round(monotonic() - started_at, 1), eta_seconds=None)
            files.write_json(STATE_FILE, state)

    def run_extract(self, document_id: str, state: dict, report_progress: Any) -> None:
        values = self.current_values()
        files = self.repo.files_for(document_id)
        llm = LLMClient(settings.AGENT_MODEL, cache=files.scoped("graph/llm/"))
        book = extract_book(self.repo, document_id, values, llm, workers=settings.GRAPH_LLM_CONCURRENCY,
                            timeout_seconds=settings.GRAPH_LLM_TIMEOUT_SECONDS, on_progress=report_progress)
        self.check_chunks_unchanged(document_id, book)
        book["reviewer"] = "auto"

        previous = state.get("book")
        if previous and previous["book"]["source_sha256"] == book["book"]["source_sha256"]:
            # Lượt chạy lại bổ sung các lô bị lỗi và giữ kết quả đã nạp hoặc đã duyệt.
            book["candidates"] = merge_rerun_candidates(previous["candidates"], book["candidates"], set(state.get("published_ids", [])))
        elif previous:
            # Chunk đã đổi: kết quả cũ không dùng tiếp, nhưng giữ bản đã nạp để dựng lại seed.
            published = set(state.get("published_ids", []))
            archive = state.setdefault("published_archive", {})
            for item in previous["candidates"]:
                if item["id"] in published:
                    archive[item["id"]] = item
        state.update(book=book, suggestions=[], suggestion_id=None, publication_errors={})

    def run_suggest(self, document_id: str, state: dict, job_id: str) -> None:
        self.check_chunks_unchanged(document_id, state["book"])
        with self.repo.lock_vocabulary():
            values = self.current_values()
            index_terms(values, [])
        suggestions = suggest_terms(deepcopy(state["book"]), values, LLMClient(settings.AGENT_MODEL), [], merge_translations=False)
        self.check_chunks_unchanged(document_id, state["book"])
        state.update(suggestions=suggestions, suggestion_id=job_id, suggestion_vocab=hash_vocabulary(values))

    def fail_orphaned_jobs(self) -> None:
        """Đánh dấu job mất worker để giao diện có thể gửi lại."""
        for document_id in self.repo.list_ids():
            _, state = self.read_state(document_id)
            job = state.get("job") or {}
            if job.get("status") in ACTIVE:
                self.fail_job(document_id, job["id"], "Worker đã khởi động lại. Hãy chạy lại bước này.")

    def published_books(self) -> list[dict]:
        """Đọc các candidate đã nạp qua API để dựng lại cùng dữ liệu seed."""
        books: list[dict] = []
        for document_id in self.repo.list_ids():
            _, state = self.read_state(document_id)
            book = state.get("book")
            if not book:
                continue
            published = set(state.get("published_ids", []))
            items_by_id = dict(state.get("published_archive", {}))
            for item in book["candidates"]:
                if item["id"] in published:
                    items_by_id[item["id"]] = item
            if items_by_id:
                books.append({**book, "candidates": list(items_by_id.values())})
        return books

    # --- Bộ thuật ngữ ---

    def current_values(self) -> Vocabulary:
        """Đọc bộ thuật ngữ đang dùng và chuyển định dạng lưu cũ khi cần."""
        saved = self.repo.files.read_json(VOCAB_FILE)
        if saved is not None and "values" not in saved:
            return Vocabulary.model_validate(saved)
        seed = json.loads((SEED / "graph-values.json").read_bytes())
        if saved is not None:
            # Các bản cũ chỉ sửa thuật ngữ, còn danh sách bệnh lấy từ seed hiện tại.
            seed = {**saved["values"], "diseases": seed["diseases"]}
        return Vocabulary.model_validate(seed)

    def import_values(self, content: bytes) -> dict[str, int]:
        """Nạp JSON đã có ID và mã chuẩn, giữ các mục hiện có ngoài tệp."""
        try:
            incoming = Vocabulary.model_validate_json(content)
        except ValidationError as exc:
            details = exc.errors(include_input=False, include_url=False)[:3]
            messages = [".".join(map(str, error["loc"])) + " " + error["msg"] for error in details]
            raise InvalidError("Tệp bộ thuật ngữ không hợp lệ. " + " | ".join(messages)) from None

        with self.repo.lock_vocabulary():
            values = merge_vocabulary(self.current_values(), incoming)
            validate_vocabulary(values)
            index_terms(values, [])
            self.repo.files.write_json(VOCAB_FILE, values.model_dump(mode="json"))
        return {"terms": len(values.terms), "diseases": len(values.diseases)}

    # --- State và kiểm tra ---

    def read_state(self, document_id: str):
        files = self.repo.files_for(document_id)
        return files, files.read_json(STATE_FILE, {})

    def require_approved_chunks(self, document_id: str) -> None:
        stage = self.repo.status(document_id)["stages"].get("chunks", {})
        if stage.get("state") != "approved":
            raise ConflictError("Cần xác nhận bước Chia đoạn trước.")

    def reserve_job(self, document_id: str, action: str, options: dict) -> dict:
        with self.repo.lock_document(document_id):
            self.require_approved_chunks(document_id)
            files, state = self.read_state(document_id)
            if (state.get("job") or {}).get("status") in ACTIVE:
                raise ConflictError("Tài liệu đang có job graph.")
            if action != "extract":
                if not state.get("book"):
                    raise ConflictError("Cần trích graph trước.")
                self.check_chunks_unchanged(document_id, state["book"])
            if action == "apply":
                check_choices(options, state)
            job = {"id": str(uuid4()), "action": action, "status": "queued", "queued_at": now_iso()}
            state["job"] = job
            files.write_json(STATE_FILE, state)
            return job

    def fail_job(self, document_id: str, job_id: str, error: str) -> None:
        with self.repo.lock_document(document_id):
            files, state = self.read_state(document_id)
            job = state.get("job") or {}
            if job.get("id") == job_id and job["status"] in ACTIVE:
                job.update(status="failed", error=error, finished_at=now_iso())
                files.write_json(STATE_FILE, state)

    def check_chunks_unchanged(self, document_id: str, book: dict) -> None:
        self.require_approved_chunks(document_id)
        chunks_bytes = self.repo.files_for(document_id).get_bytes("chunks.jsonl")
        if chunks_bytes is None or hashlib.sha256(chunks_bytes).hexdigest() != book["book"]["source_sha256"]:
            raise ConflictError("Chunk của tài liệu đã đổi. Hãy trích graph lại.")

    # --- Áp quyết định duyệt ---

    def apply_choices(self, state: dict, values: Vocabulary, choices: list[dict]) -> None:
        if state["suggestion_vocab"] != hash_vocabulary(values):
            raise ConflictError("Bộ value đã đổi. Hãy tạo đề xuất mới.")
        index = TermIndex(values)
        new_term_rows, bindings, rejected_keys = sort_choices(choices, state["suggestions"], index)

        terms_before = [term.model_dump(mode="json") for term in values.terms]
        terms = deepcopy(terms_before)
        compose, errors = apply_suggestions(terms, new_term_rows, index, {}, keep_accents=True)
        if errors:
            raise InvalidError("Đề xuất chưa hợp lệ. " + " | ".join(errors))
        vocabulary_changed = terms != terms_before
        if vocabulary_changed:
            for term in terms:
                term.setdefault("source", ILDS if term["kind"] in ILDS_KINDS else "Từ vựng nội bộ")
            values = Vocabulary.model_validate({**values.model_dump(mode="json"), "terms": terms})
            validate_vocabulary(values)

        state.setdefault("bindings", {}).update(bindings)
        state.setdefault("compose", {}).update(compose)
        recheck_unresolved(state, values, rejected_keys)

        applied_keys = {choice["key"] for choice in choices}
        suggestions = get_remaining_suggestions(state, applied_keys)
        state.update(suggestions=suggestions, suggestion_id=str(uuid4()) if suggestions else None,
                     suggestion_vocab=hash_vocabulary(values))
        if vocabulary_changed:
            self.repo.files.write_json(VOCAB_FILE, values.model_dump(mode="json"))

    # --- Nạp Neo4j ---

    @staticmethod
    def publish_approved(state: dict, values: Vocabulary) -> None:
        book = state["book"]
        published = set(state.get("published_ids", []))
        pending_by_id: dict[str, dict] = {}
        for item in book["candidates"]:
            if item.get("decision") == "approved" and item["id"] not in published:
                pending_by_id[item["id"]] = item
        pending = list(pending_by_id.values())
        if not pending:
            return
        if not settings.NEO4J_URL:
            raise ConflictError("Chưa cấu hình Neo4j cho knowledge-worker.")

        async def publish() -> None:
            neo = Neo4jClient.from_settings()
            try:
                await load_values(neo, values)
                errors = state.setdefault("publication_errors", {})

                def write_batch(items: list[dict]) -> None:
                    # Lô lỗi thì chia đôi tới khi còn một mục, để một candidate hỏng không chặn cả lô.
                    try:
                        publish_release(neo, build_release([{**book, "candidates": items}]))
                    except ValueError as exc:
                        if len(items) == 1:
                            errors[items[0]["id"]] = str(exc)
                            return
                        middle = len(items) // 2
                        write_batch(items[:middle])
                        write_batch(items[middle:])
                    else:
                        for item in items:
                            published.add(item["id"])
                            errors.pop(item["id"], None)

                write_batch(pending)
            finally:
                state["published_ids"] = sorted(published)
                await neo.close()

        asyncio.run(publish())


def count_candidates(candidates: list[dict], published_ids: set[str]) -> dict[str, int]:
    status_counts = Counter(item["status"] for item in candidates)
    counts = {status: status_counts[status] for status in ("candidate", "unresolved", "invalid")}
    counts["published"] = 0
    counts["reviewable"] = 0
    for item in candidates:
        if item["id"] in published_ids:
            counts["published"] += 1
        if item["status"] == "unresolved" and item.get("decision") != "rejected":
            counts["reviewable"] += 1
    return counts


def get_mention_key(item: dict) -> tuple:
    return item["source"]["chunk_id"], item.get("quote"), item["source"].get("disease_id")


def merge_rerun_candidates(previous: list[dict], fresh: list[dict], published_ids: set[str]) -> list[dict]:
    kept_by_id: dict[str, dict] = {}
    for item in previous:
        if item["id"] in published_ids or item.get("decision") == "rejected":
            kept_by_id[item["id"]] = item
    kept_mentions = {get_mention_key(item) for item in kept_by_id.values()}
    for item in fresh:
        if get_mention_key(item) not in kept_mentions:
            kept_by_id[item["id"]] = item
    return sorted(kept_by_id.values(), key=lambda item: item["source"]["original_page"])


def check_choices(options: dict, state: dict) -> None:
    if options.get("suggestion_id") != state.get("suggestion_id"):
        raise ConflictError("Đề xuất đã thay đổi. Hãy tải lại kết quả.")
    known_keys = {row["key"] for row in state.get("suggestions", [])}
    selected_keys = [row["key"] for row in options["choices"]]
    if len(set(selected_keys)) != len(selected_keys) or not set(selected_keys) <= known_keys:
        raise InvalidError("Chọn một quyết định cho mỗi cụm trong danh sách hiện tại.")


def sort_choices(choices: list[dict], suggestions: list[dict], index: TermIndex) -> tuple[list[dict], dict[str, str], set[str]]:
    """Tách quyết định duyệt thành: cụm tạo/sửa thuật ngữ, cụm gắn vào thuật ngữ có sẵn, cụm bị loại."""
    suggestion_by_key = {row["key"]: row for row in suggestions}
    new_term_rows: list[dict] = []
    bindings: dict[str, str] = {}
    rejected_keys: set[str] = set()
    for choice in choices:
        row = {**suggestion_by_key[choice["key"]], **choice, "accept": True}
        if row["action"] == "map":
            target = index.terms.get(row.get("target") or "")
            if not target or target.kind != row["kind"]:
                raise InvalidError("Chọn value hiện có cùng loại với cụm.")
            bindings[row["key"]] = target.id
        elif row["action"] == "reject":
            rejected_keys.add(row["key"])
        else:
            if row.get("code") and row["action"] in ("new", "specialize"):
                raise InvalidError("Nạp thuật ngữ có mã chuẩn từ tệp JSON hoặc chọn thuật ngữ đã có.")
            new_term_rows.append(row)
    return new_term_rows, bindings, rejected_keys


def recheck_unresolved(state: dict, values: Vocabulary, rejected_keys: set[str]) -> None:
    index = TermIndex(values)
    diseases = get_diseases(values)
    candidates = state["book"]["candidates"]
    for position, item in enumerate(candidates):
        if item["status"] != "unresolved" or item.get("decision") == "rejected":
            continue
        cluster_keys = [get_cluster_key(term["kind"], term["text"], keep_accents=True) for term in item["unresolved"]]
        if any(key in rejected_keys for key in cluster_keys):
            item["decision"] = "rejected"
            continue
        checked = recheck_candidate(item, diseases, index, state["compose"], keep_accents=True, bindings=state["bindings"])
        decision = "approved" if checked["status"] == "candidate" else "pending"
        candidates[position] = {**checked, "id": candidate_id(checked), "decision": decision}


def get_remaining_suggestions(state: dict, applied_keys: set[str]) -> list[dict]:
    remaining_by_key = {row["key"]: row for row in collect_unresolved(state["book"]["candidates"], merge_translations=False)}
    suggestions: list[dict] = []
    for row in state["suggestions"]:
        if row["key"] not in remaining_by_key or row["key"] in applied_keys:
            continue
        remaining = remaining_by_key[row["key"]]
        suggestions.append({**row, "count": remaining["count"], "examples": remaining["examples"]})
    return suggestions


def hash_vocabulary(values: Vocabulary) -> str:
    return hashlib.sha256(values.model_dump_json().encode()).hexdigest()


def merge_vocabulary(current: Vocabulary, incoming: Vocabulary) -> Vocabulary:
    if len({term.id for term in incoming.terms}) != len(incoming.terms):
        raise InvalidError("Tệp có ID thuật ngữ trùng.")
    if len({disease.id for disease in incoming.diseases}) != len(incoming.diseases):
        raise InvalidError("Tệp có ID bệnh trùng.")

    terms = {term.id: term for term in current.terms}
    for term in incoming.terms:
        if not all(value.strip() for value in (term.id, term.name_vi, term.name_en, term.source)):
            raise InvalidError(f"Thuật ngữ cần ID, tên và nguồn: {term.id}")
        if term.id in terms and terms[term.id].kind != term.kind:
            raise InvalidError(f"Loại thuật ngữ không khớp với ID đã có: {term.id}")
        terms[term.id] = term

    diseases = {disease.id: disease for disease in current.diseases}
    concepts = get_concept_table()
    for disease in incoming.diseases:
        concept = concepts.get(disease.id)
        if concept is None or disease.id != f"disease:{concept.concept_id}" or disease.disease_kind != concept.kind:
            raise InvalidError(f"ID hoặc loại bệnh không hợp lệ: {disease.id}")
        if not disease.name_vi.strip() or not disease.name_en.strip():
            raise InvalidError(f"Bệnh cần tên tiếng Việt và tiếng Anh: {disease.id}")
        diseases[disease.id] = disease

    # Cha phải tồn tại và không tạo vòng.
    for disease in incoming.diseases:
        parent = disease.parent
        seen = {disease.id}
        while parent:
            if parent not in diseases or parent in seen:
                raise InvalidError(f"Phân cấp bệnh không hợp lệ: {disease.id}")
            seen.add(parent)
            parent = diseases[parent].parent

    return incoming.model_copy(update={
        "terms": list(terms.values()), "diseases": list(diseases.values()),
        "sources": {**current.sources, **incoming.sources},
    })


def validate_vocabulary(values: Vocabulary) -> None:
    try:
        errors = check_table(values)
    except ValueError as exc:
        raise InvalidError(str(exc)) from exc
    if errors:
        raise InvalidError("Bộ thuật ngữ không hợp lệ. " + " | ".join(errors))
