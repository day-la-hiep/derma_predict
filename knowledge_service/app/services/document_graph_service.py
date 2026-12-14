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
from app.pipeline.standard_graph.extract import PART_KINDS, TermIndex
from app.pipeline.standard_graph.reconcile import (
    apply_suggestions, collect_unresolved, get_cluster_key, recheck_candidate,
)
from app.pipeline.standard_graph.schema import Vocabulary
from app.pipeline.standard_graph.vocabulary_policy import get_ilds_ids
from app.repositories.document_repository import DocumentRepository, now_iso
from app.pipeline.standard_graph.consolidate import build_assertions, build_release
from app.scripts.build_graph_values import check_table
from app.scripts.load_graph_vocabulary import load_values
from app.services.book_graph_extraction import extract_book, get_diseases
from app.services.book_graph_reconciliation import SEED, index_terms, suggest_terms
from app.services.standard_graph_service import publish_release, validate_acyclic

logger = logging.getLogger(__name__)
# v2 đổi schema (Descriptor, HAS_SITE…) và bỏ bộ value cũ: dùng file mới, file v1 giữ nguyên để đối chiếu
STATE_FILE = "graph/state-v2.json"
# Controlled Vocabulary: chỉ chứa value người duyệt đã chấp nhận; graph, input màn chẩn đoán và bộ test cùng dùng ID ở đây.
# Bản cũ graph/vocabulary-v2.json để nguyên trên MinIO, không đọc nữa.
VOCAB_FILE = "graph/controlled-vocabulary.json"
ACTIVE = ("queued", "running")
# ETA chỉ đáng tin sau khi đã chạy đủ lâu và đủ nhiều lô.
_ETA_MIN_DONE = 16
_ETA_MIN_SECONDS = 30
# Hai vòng: vòng 2 gắn được cụm còn lại vào value vừa tạo ở vòng 1
_SUGGEST_ROUNDS = 2
_AUTO_ACTIONS = ("synonym", "new", "reject")
_CHOICE_FIELDS = ("key", "action", "target")
# Nhật ký thay đổi bộ thuật ngữ, nối thêm qua các lần chạy; mỗi dòng ghi version bộ thuật ngữ lúc áp dụng
CHANGES_FILE = "graph/vocabulary-changes.json"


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

        suggestions = deepcopy(state.get("suggestions", []))

        full_ids = {e["candidate_id"] for a in state.get("graph", {}).get("assertions", {}).values() for e in a.get("evidence", [])}
        conflict_ids = {e["candidate_id"] for a in state.get("graph", {}).get("conflicts", {}).values() for e in a.get("evidence", [])}
        labels = {term.id: term.name_vi for term in self.current_values().terms}
        ilds_labels = {term.id.split(":", 1)[1]: term.name_vi for term in self.current_values().terms if term.id in get_ilds_ids()}
        for suggestion in suggestions:
            for candidate in suggestion.get("candidates", []):
                identifier = candidate.get("id", "")
                if identifier in labels:
                    candidate["name"] = labels[identifier]
                elif candidate.get("source") == "ILDS":
                    candidate["name"] = ilds_labels.get(identifier.split(":", 1)[-1], "Chưa có tên tiếng Việt")
        displayed = []
        for item in candidates:
            item = deepcopy(item)
            for node in item.get("nodes", []):
                if node["id"] in labels:
                    node["name_vi"] = labels[node["id"]]
                elif node["kind"] == "DiseaseLesion":
                    # tên tổn thương có thể đã đổi trong bộ thuật ngữ sau lần trích
                    lesions = [labels[e["target"]] for e in item.get("edges", []) if e["source"] == node["id"] and e["relation"] == "OF_TYPE" and e["target"] in labels]
                    if lesions:
                        node["label_vi"] = f"{disease_names.get(item.get('source', {}).get('disease_id', ''), '')} · {lesions[0]}"
            publication = "conflict" if item["id"] in conflict_ids else "full" if item["id"] in full_ids and item.get("decision") != "rejected" else "none"
            displayed.append({**item, "publication_status": publication})

        return {
            "job": state.get("job"),
            "suggestion_id": state.get("suggestion_id"),
            "suggestions": suggestions,
            "disease_names": disease_names,
            "counts": count_candidates(candidates, set(state.get("published_ids", []))),
            "items": displayed,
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
            self.require_chunks(document_id)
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
            if action in ("extract", "suggest", "apply", "publish"):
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
        llm = LLMClient(settings.GRAPH_LLM_MODEL or settings.AGENT_MODEL, cache=files.scoped("graph/llm/"))
        book = extract_book(self.repo, document_id, values, llm, workers=settings.GRAPH_LLM_CONCURRENCY,
                            timeout_seconds=settings.GRAPH_LLM_TIMEOUT_SECONDS, on_progress=report_progress)
        self.check_chunks_unchanged(document_id, book)
        book["reviewer"] = "auto"

        previous = state.get("book")
        if previous and previous["book"]["source_sha256"] == book["book"]["source_sha256"]:
            # Lượt chạy lại bổ sung các lô bị lỗi và giữ kết quả đã nạp hoặc đã duyệt.
            book["candidates"] = merge_rerun(previous["candidates"], book["candidates"], set(state.get("published_ids", [])))
        elif previous:
            # Chunk đã đổi: kết quả cũ không dùng tiếp, nhưng giữ bản đã nạp để dựng lại seed.
            published = set(state.get("published_ids", []))
            archive = state.setdefault("published_archive", {})
            for item in previous["candidates"]:
                if item["id"] in published:
                    archive[item["id"]] = item
        state.update(book=book, suggestions=[], suggestion_id=None, publication_errors={})

    def run_suggest(self, document_id: str, state: dict, job_id: str) -> None:
        """LLM đề xuất rồi tự áp dụng mọi đề xuất hợp lệ; vòng sau tìm lại trên bộ value vừa thêm."""
        for number in range(1, _SUGGEST_ROUNDS + 1):
            self.check_chunks_unchanged(document_id, state["book"])
            with self.repo.lock_vocabulary():
                values = self.current_values()
                index_terms(values)
            suggestions = suggest_terms(deepcopy(state["book"]), values, LLMClient(settings.GRAPH_LLM_MODEL or settings.AGENT_MODEL), merge_translations=False)
            self.check_chunks_unchanged(document_id, state["book"])
            state.update(suggestions=suggestions, suggestion_id=f"{job_id}-{number}", suggestion_vocab=hash_vocabulary(values))
            choices = automatic_term_choices(suggestions)
            logger.info("Vòng đề xuất %d: %d cụm, tự áp dụng %d %s", number, len(suggestions), len(choices),
                        dict(Counter(row["action"] for row in suggestions)))
            if not choices:
                return
            with self.repo.lock_vocabulary():
                self.apply_choices(state, self.current_values(), choices)

    def fail_orphaned_jobs(self) -> None:
        """Chỉ job đã chạy mới bị bỏ dở; job queued vẫn còn trong RabbitMQ để worker nhận."""
        for document_id in self.repo.list_ids():
            _, state = self.read_state(document_id)
            job = state.get("job") or {}
            if job.get("status") == "running":
                self.fail_job(document_id, job["id"], "Worker đã khởi động lại. Hãy chạy lại bước này.")

    def published_assertions(self) -> dict[str, dict]:
        """Assertion đã nạp của mọi sách, để dựng lại graph tri thức sách."""
        assertions: dict[str, dict] = {}
        for document_id in self.repo.list_ids():
            _, state = self.read_state(document_id)
            assertions.update((state.get("graph") or {}).get("assertions", {}))
        return assertions

    # --- Bộ thuật ngữ ---

    def current_values(self) -> Vocabulary:
        """Bộ đang dùng; lần đầu lấy bộ khởi tạo ILDS 2016 + vùng cơ thể ICD-11."""
        saved = self.repo.files.read_json(VOCAB_FILE)
        if saved is not None:
            return Vocabulary.model_validate(saved)
        return Vocabulary.model_validate_json((SEED / "initial-vocabulary.json").read_bytes())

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
            index_terms(values)
            self.repo.files.write_json(VOCAB_FILE, values.model_dump(mode="json", exclude_defaults=True))
        return {"terms": len(values.terms), "diseases": len(values.diseases)}


    # --- State và kiểm tra ---

    def read_state(self, document_id: str):
        files = self.repo.files_for(document_id)
        return files, files.read_json(STATE_FILE, {})

    def require_chunks(self, document_id: str) -> None:
        stage = self.repo.status(document_id)["stages"].get("chunks", {})
        if stage.get("state") != "approved":
            raise ConflictError("Cần xác nhận bước Chia đoạn trước.")

    def reserve_job(self, document_id: str, action: str, options: dict) -> dict:
        with self.repo.lock_document(document_id):
            self.require_chunks(document_id)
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
        self.require_chunks(document_id)
        chunks_bytes = self.repo.files_for(document_id).get_bytes("chunks.jsonl")
        if chunks_bytes is None or hashlib.sha256(chunks_bytes).hexdigest() != book["book"]["source_sha256"]:
            raise ConflictError("Chunk của tài liệu đã đổi. Hãy trích graph lại.")

    # --- Áp quyết định duyệt ---

    def apply_choices(self, state: dict, values: Vocabulary, choices: list[dict]) -> None:
        if state["suggestion_vocab"] != hash_vocabulary(values):
            raise ConflictError("Bộ value đã đổi. Hãy tạo đề xuất mới.")
        index = TermIndex(values)
        decided_suggestions = state["suggestions"]
        new_term_rows, bindings, rejected_keys = sort_choices(choices, state["suggestions"], index)

        terms_before = [term.model_dump(mode="json") for term in values.terms]
        terms = deepcopy(terms_before)
        errors = apply_suggestions(terms, new_term_rows, index, keep_accents=True)
        if errors:
            raise InvalidError("Đề xuất chưa hợp lệ. " + " | ".join(errors))
        vocabulary_changed = terms != terms_before
        if vocabulary_changed:
            for term in terms:
                term.setdefault("source", "Reconciliation từ sách")
            values = Vocabulary.model_validate({**values.model_dump(mode="json"), "terms": terms})
            validate_vocabulary(values)

        state.setdefault("bindings", {}).update(bindings)
        state["rejected"] = sorted({*state.get("rejected", []), *rejected_keys})
        recheck_unresolved(state, values)

        applied_keys = {choice["key"] for choice in choices}
        suggestions = get_open_suggestions(state, applied_keys)
        state.update(suggestions=suggestions, suggestion_id=str(uuid4()) if suggestions else None,
                     suggestion_vocab=hash_vocabulary(values))
        if vocabulary_changed:
            self.repo.files.write_json(VOCAB_FILE, values.model_dump(mode="json", exclude_defaults=True))
        self.log_choices(state["book"]["book"]["document_id"], values.version, decided_suggestions, choices)

    def log_choices(self, document_id: str, version: str, suggestions: list[dict], choices: list[dict]) -> None:
        row_by_key = {row["key"]: row for row in suggestions}
        entries = []
        for choice in choices:
            row = {**row_by_key.get(choice["key"], {}), **choice}
            if row["action"] == "insufficient":
                continue
            examples = row.get("examples") or [{}]
            entries.append({"at": now_iso(), "version": version, "document_id": document_id,
                            "kind": row.get("kind", ""), "texts": row.get("texts", []), "action": row["action"],
                            "target": row.get("target") or "", "parent": row.get("parent") or "", "name_vi": row.get("name_vi") or "",
                            "reason": row.get("reason", ""), "quote": examples[0].get("quote", "")})
        if entries:
            self.repo.files.write_json(CHANGES_FILE, [*self.repo.files.read_json(CHANGES_FILE, []), *entries])

    # --- Nạp Neo4j ---

    def publish_approved(self, state: dict, values: Vocabulary) -> None:
        """Candidate đã duyệt chưa nạp → mỗi câu một assertion → nạp graph."""
        book = state["book"]
        published = set(state.get("published_ids", []))
        pending = [item for item in book["candidates"] if item.get("decision") == "approved" and item["id"] not in published]
        if not pending:
            return
        if not settings.NEO4J_URL:
            raise ConflictError("Chưa cấu hình Neo4j cho knowledge-worker.")
        graph = state.setdefault("graph", {"assertions": {}})
        graph["assertions"].update(build_assertions(pending))
        quarantine_cycles(graph)
        conflict_reasons = {e["candidate_id"]: a["reason"] for a in graph.get("conflicts", {}).values() for e in a["evidence"]}
        for item in book["candidates"]:
            if item["id"] in conflict_reasons:
                item.update(decision="pending", review={"reason": conflict_reasons[item["id"]]})

        async def publish() -> None:
            neo = Neo4jClient.from_settings()
            try:
                await load_values(neo, values)
                # nạp lại toàn bộ assertion của sách: MERGE theo id nên lặp lại không sinh trùng, câu trích chỉ nối thêm
                publish_release(neo, build_release(graph))
            finally:
                await neo.close()

        try:
            asyncio.run(publish())
        except ValueError as exc:
            state["publication_errors"] = {"graph": str(exc)}
            raise
        state["publication_errors"] = {}
        state["published_ids"] = sorted(published | {item["id"] for item in pending})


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


def merge_rerun(previous: list[dict], fresh: list[dict], published_ids: set[str]) -> list[dict]:
    kept_by_id: dict[str, dict] = {}
    for item in previous:
        if item["id"] in published_ids or item.get("decision") == "rejected":
            kept_by_id[item["id"]] = item
    kept_mentions = {get_mention_key(item) for item in kept_by_id.values()}
    for item in fresh:
        if get_mention_key(item) not in kept_mentions:
            kept_by_id[item["id"]] = item
    return sorted(kept_by_id.values(), key=lambda item: item["source"]["original_page"])


def quarantine_cycles(graph: dict) -> None:
    edges = []
    polarity_by_edge = {}
    for key, assertion in list(graph["assertions"].items()):
        try:
            for edge in assertion["edges"]:
                identity = (edge["source"], edge["relation"], edge["target"])
                polarity = edge.get("properties", {}).get("polarity", "present")
                if identity in polarity_by_edge and polarity_by_edge[identity] != polarity:
                    raise ValueError("Cùng quan hệ nhưng trái polarity; cần kiểm tra.")
            validate_acyclic([*edges, *assertion["edges"]])
        except ValueError as exc:
            graph.setdefault("conflicts", {})[key] = {**assertion, "status": "conflict", "reason": str(exc)}
            del graph["assertions"][key]
        else:
            edges.extend(assertion["edges"])
            for edge in assertion["edges"]:
                polarity_by_edge[(edge["source"], edge["relation"], edge["target"])] = edge.get("properties", {}).get("polarity", "present")


def automatic_term_choices(suggestions: list[dict]) -> list[dict]:
    """Nhận mọi đề xuất hợp lệ của LLM; `insufficient` để chờ."""
    choices = []
    for row in suggestions:
        if row.get("error") or row["action"] not in _AUTO_ACTIONS:
            continue
        choice = {field: row.get(field) or "" for field in _CHOICE_FIELDS}
        choices.append(choice)
    return choices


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
        elif row["action"] == "insufficient":
            continue  # chưa đủ căn cứ: cụm vẫn chờ, lần đề xuất sau xem lại
        else:
            new_term_rows.append(row)
    return new_term_rows, bindings, rejected_keys


def recheck_unresolved(state: dict, values: Vocabulary) -> None:
    index = TermIndex(values)
    diseases = get_diseases(values)
    rejected = set(state.get("rejected", []))
    candidates = state["book"]["candidates"]
    for position, item in enumerate(candidates):
        # câu lỗi vì thuật ngữ không có trong câu trích ("Sần" so với "sẩn") có thể hết lỗi khi bộ thuật ngữ thêm đồng nghĩa
        recheckable = item["status"] == "unresolved" or (item["status"] == "invalid" and "quote" in item and item.get("draft"))
        if not recheckable or item.get("decision") == "rejected":
            continue
        parts = item["draft"].get("parts") or []
        if parts:
            # câu tả biểu hiện chỉ bỏ part bị loại; mọi part đều bị loại thì cả câu bị loại
            part_keys = [get_cluster_key(PART_KINDS.get(part.get("relation", ""), ""), str(part.get("term", "")), keep_accents=True)
                         for part in parts]
            if all(key in rejected for key in part_keys):
                item["decision"] = "rejected"
                continue
        else:
            # câu dạng khác (thuốc, xét nghiệm…) thiếu một node thì không dựng được
            cluster_keys = [get_cluster_key(term["kind"], term["text"], keep_accents=True) for term in item.get("unresolved", [])]
            if any(key in rejected for key in cluster_keys):
                item["decision"] = "rejected"
                continue
        checked = recheck_candidate(item, diseases, index, keep_accents=True, bindings=state["bindings"], rejected=rejected)
        decision = "approved" if checked["status"] == "candidate" else "pending"
        candidates[position] = {**checked, "id": item["id"], "decision": decision}


def get_open_suggestions(state: dict, applied_keys: set[str]) -> list[dict]:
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
        if not all(value.strip() for value in (term.id, term.name_vi, term.source)):
            raise InvalidError(f"Thuật ngữ cần ID, tên và nguồn: {term.id}")
        if term.id in terms and terms[term.id].kind != term.kind:
            raise InvalidError(f"Loại thuật ngữ không khớp với ID đã có: {term.id}")
        if term.id in terms:
            retained = terms[term.id].definitions
            term = term.model_copy(update={"definitions": retained + [d for d in term.definitions if d not in retained]})
        terms[term.id] = term

    diseases = {disease.id: disease for disease in current.diseases}
    concepts = get_concept_table()
    for disease in incoming.diseases:
        concept = concepts.get(disease.id)
        from_book = disease.id.startswith("disease:book_")  # lập từ tiêu đề bài sách, bảng bệnh chuẩn không có
        if not from_book and (concept is None or disease.id != f"disease:{concept.concept_id}" or disease.disease_kind != concept.kind):
            raise InvalidError(f"ID hoặc loại bệnh không hợp lệ: {disease.id}")
        if not disease.name_vi.strip():
            raise InvalidError(f"Bệnh cần tên tiếng Việt: {disease.id}")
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
