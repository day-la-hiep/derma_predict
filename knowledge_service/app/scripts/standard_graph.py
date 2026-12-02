import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

from derma_shared.errors import InvalidError

from app.config.settings import settings
from app.infra.llm_client import LLMClient
from app.infra.neo4j_client import Neo4jClient
from app.pipeline.standard_graph.extract import TermIndex
from app.pipeline.standard_graph.reconcile import apply_suggestions, recheck_candidate
from app.pipeline.standard_graph.schema import CORE_TYPES, PATTERNS, Vocabulary
from app.scripts.load_graph_vocabulary import load_values
from app.services.book_graph_extraction import extract_book, get_diseases
from app.services.book_graph_reconciliation import SEED, index_terms, read_catalog, suggest_terms
from app.services.standard_graph_service import build_release, candidate_id, disease_profile, publish_release


PATTERN_LABELS = sorted(PATTERNS)


def write_new_json(out: Path, data: dict) -> None:
    # Chỉ công bố file sau khi đã ghi xong và chưa có tiến trình khác tạo cùng đường dẫn.
    out.parent.mkdir(parents=True, exist_ok=True)
    output = NamedTemporaryFile(mode="w", encoding="utf-8", dir=out.parent, delete=False)
    temp = Path(output.name)
    try:
        with output:
            json.dump(data, output, ensure_ascii=False, indent=2)
        out.hardlink_to(temp)
    finally:
        temp.unlink()


def extract(args: argparse.Namespace) -> None:
    from app.api.deps import get_document_graph_service, get_document_repository

    values = (Vocabulary.model_validate_json(args.values.read_bytes())
              if args.values else get_document_graph_service().current_values())
    result = extract_book(
        get_document_repository(), args.document_id, values,
        LLMClient(args.model or settings.GRAPH_LLM_MODEL or settings.AGENT_MODEL), unit_tokens=args.unit_tokens,
        limit_calls=args.limit_calls, workers=args.workers,
        on_progress=lambda done, total: print(f"[{done}/{total}] lô", flush=True),
    )
    write_new_json(args.out, result)
    print(f"{args.out}: {result['units']} lô ({len(result['failed_units'])} lỗi LLM), "
          f"{dict(Counter(c['status'] for c in result['candidates']))}")


def write_json(out: Path, data: dict) -> None:
    # Ghi đè file đã có (books, vocabulary) qua file tạm để lỗi giữa chừng không làm hỏng bản cũ
    temp = out.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(out)


def suggest(args: argparse.Namespace) -> None:
    values = Vocabulary.model_validate_json(args.values.read_bytes())
    book = json.loads(args.book.read_text(encoding="utf-8"))
    suggestions = suggest_terms(book, values, LLMClient(args.model or settings.GRAPH_LLM_MODEL or settings.AGENT_MODEL), read_catalog())
    if not suggestions:
        print("Không có term chưa khớp")
        return
    write_new_json(args.out, {"book": str(args.book), "values_version": values.version, "suggestions": suggestions})
    print(f"{args.out}: {len(suggestions)} cụm", dict(Counter(s["action"] for s in suggestions)))


def apply(args: argparse.Namespace) -> None:
    """Đề xuất đã accept → vocabulary.json → graph-values.json → Qdrant → đối chiếu lại candidate của sách."""
    from app.scripts.build_graph_values import build

    values = Vocabulary.model_validate_json(args.values.read_bytes())
    index = TermIndex(values)
    suggestions = json.loads(args.suggestions.read_text(encoding="utf-8"))["suggestions"]
    table = json.loads(args.vocabulary.read_text(encoding="utf-8"))
    compose, errors = apply_suggestions(table["terms"], suggestions, index, {r["id"]: r for r in read_catalog()})
    if errors:
        raise SystemExit("Đề xuất chưa hợp lệ, không ghi gì:\n- " + "\n- ".join(errors))
    # Build kiểm trên bản nháp; chỉ khi đạt mới thay vocabulary.json
    draft = args.vocabulary.with_suffix(".draft.json")
    draft.write_text(json.dumps(table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        build(draft, args.scope, args.values)
    except SystemExit:
        draft.unlink()
        raise
    write_vocabulary(args.vocabulary, table)
    draft.unlink()
    values = Vocabulary.model_validate_json(args.values.read_bytes())
    if not args.skip_index:
        index_terms(values, read_catalog())
    book = json.loads(args.book.read_text(encoding="utf-8"))
    index, diseases = TermIndex(values), get_diseases(values)
    candidates = []
    for cand in book["candidates"]:
        if cand["status"] == "unresolved":
            cand = recheck_candidate(cand, diseases, index, compose)
            ident = candidate_id(cand)
            cand = {**cand, "id": ident, "decision": "approved" if cand["status"] == "candidate" else "pending"}
        candidates.append(cand)
    before = Counter(c["status"] for c in book["candidates"])
    write_json(args.book, {**book, "values_version": values.version, "candidates": candidates})
    print(f"{args.book}: {dict(before)} → {dict(Counter(c['status'] for c in candidates))}. Chạy `standard_graph rebuild` để nạp graph.")


def write_vocabulary(path: Path, table: dict) -> None:
    # Giữ định dạng của người soạn: mỗi value một dòng để duyệt bằng diff
    head = json.dumps({k: v for k, v in table.items() if k != "terms"}, ensure_ascii=False, indent=2)[:-2]
    rows = ",\n".join("    " + json.dumps(t, ensure_ascii=False) for t in table["terms"])
    path.write_text(head + ',\n  "terms": [\n' + rows + "\n  ]\n}\n", encoding="utf-8")


async def rebuild(neo: Neo4jClient) -> None:
    """Dựng lại graph từ file seed và các candidate đã nạp qua API."""
    from app.api.deps import get_document_graph_service

    graph = get_document_graph_service()
    books = sorted((SEED / "books").glob("*.json"))
    staging = [json.loads(path.read_text(encoding="utf-8")) for path in books] + graph.published_books()
    has_approved = any(row.get("decision") == "approved" for book in staging for row in book["candidates"])
    release = build_release(staging) if has_approved else None
    await load_values(neo, graph.current_values())
    # Chỉ xoá phần tri thức sách: node mẫu và cạnh graph–graph mang câu trích; node value, bệnh, cây vị trí, graph bệnh nhân giữ nguyên
    neo.run_sync("MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) DETACH DELETE n", labels=PATTERN_LABELS)
    neo.run_sync("MATCH (a)-[r]->(b) WHERE r.doan_trich IS NOT NULL AND any(l IN labels(a) WHERE l IN $labels) "
                 "AND any(l IN labels(b) WHERE l IN $labels) DELETE r", labels=sorted(CORE_TYPES))
    print("sách:", [p.name for p in books])
    if release:
        print("tri thức sách", publish_release(neo, release))


async def read_patient(args: argparse.Namespace, neo: Neo4jClient) -> None:
    from app.infra.postgres_client import PostgresClient
    from app.repositories.unmapped_term_repository import UnmappedTermRepository
    from app.services.patient_fact_graph_service import PatientFactGraphService

    postgres = PostgresClient.from_settings()
    try:
        result = await PatientFactGraphService(neo, UnmappedTermRepository(postgres)).get_current_facts(args.patient_id, include_history=args.include_history)
    finally:
        await postgres.close()
    print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init-values", help="Nạp bộ thuật ngữ đã điền trong tệp JSON và lập chỉ mục Qdrant")
    init.add_argument("--file", type=Path, default=SEED / "graph-values.json")
    book = commands.add_parser("extract", help="Trích graph schema core từ chunks.jsonl của một sách trong pipeline tài liệu")
    book.add_argument("--document-id", required=True)
    book.add_argument("--out", type=Path, required=True)
    book.add_argument("--values", type=Path, help="Tệp bộ thuật ngữ khác; mặc định dùng bộ đang hoạt động")
    book.add_argument("--unit-tokens", type=int, default=3000)
    book.add_argument("--limit-calls", type=int, default=0, help="Chạy thử: số lô lấy rải đều khắp sách")
    book.add_argument("--workers", type=int, default=4)
    book.add_argument("--model", default="")
    commands.add_parser("rebuild", help="Dựng lại graph từ graph_seed/graph-values.json và graph_seed/books/*.json")
    commands.add_parser("index-terms", help="Embed value đang có + catalog HPO/UBERON vào Qdrant (cần build_graph_values catalog)")
    sug = commands.add_parser("suggest", help="Term chưa khớp của một sách → file đề xuất value cho người duyệt")
    sug.add_argument("--book", type=Path, required=True)
    sug.add_argument("--out", type=Path, required=True)
    sug.add_argument("--model", default="")
    app_ = commands.add_parser("apply", help="Áp đề xuất đã accept vào vocabulary.json, build bộ value, đối chiếu lại sách")
    app_.add_argument("--book", type=Path, required=True)
    app_.add_argument("--suggestions", type=Path, required=True)
    app_.add_argument("--vocabulary", type=Path, default=SEED / "vocabulary.json")
    app_.add_argument("--scope", type=Path, default=SEED / "scope-mvp-v1.json")
    app_.add_argument("--skip-index", action="store_true", help="Không cập nhật Qdrant (chưa chạy index-terms lần nào)")
    for sub in (sug, app_):
        sub.add_argument("--values", type=Path, default=SEED / "graph-values.json")
    evidence = commands.add_parser("profile", help="Đọc quan hệ và bằng chứng của một bệnh trong graph")
    evidence.add_argument("--disease-id", required=True)
    patient = commands.add_parser("sync-patient", help="Đọc fact của một hồ sơ cùng ID đã đối chiếu")
    patient.add_argument("--patient-id", required=True)
    patient.add_argument("--include-history", action="store_true")
    args = parser.parse_args()
    if args.command == "init-values":
        from app.api.deps import get_document_graph_service

        try:
            result = get_document_graph_service().import_values(args.file.read_bytes())
        except (InvalidError, OSError) as exc:
            raise SystemExit(str(exc)) from None
        print(f"Đã nạp {result['terms']} thuật ngữ và {result['diseases']} bệnh và nhóm bệnh.")
        return
    if args.command in ("index-terms", "suggest", "apply"):
        if args.command == "suggest" and args.out.exists():
            parser.error(f"File đầu ra đã tồn tại: {args.out}")
        {"index-terms": lambda: index_terms(Vocabulary.model_validate_json((SEED / "graph-values.json").read_bytes()), read_catalog()),
         "suggest": lambda: suggest(args), "apply": lambda: apply(args)}[args.command]()
        return
    if args.command == "extract":
        if args.out.exists():
            parser.error(f"File đầu ra đã tồn tại: {args.out}")
        extract(args)
        return
    # Mọi lệnh còn lại đọc/ghi graph business (NEO4J_URL), chung DB với graph bệnh nhân
    neo = Neo4jClient.from_settings()

    async def run() -> None:
        try:
            if args.command == "rebuild":
                await rebuild(neo)
            elif args.command == "sync-patient":
                await read_patient(args, neo)
            else:
                print(json.dumps(disease_profile(neo, args.disease_id), ensure_ascii=False, indent=2))
        finally:
            await neo.close()  # driver async gắn với event loop này, đóng ngay trong nó

    asyncio.run(run())

if __name__ == "__main__":
    main()
