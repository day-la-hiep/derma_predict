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
from app.pipeline.standard_graph.consolidate import build_release
from app.pipeline.standard_graph.schema import CORE_TYPES, PATTERNS, Vocabulary
from app.scripts.load_graph_vocabulary import load_values
from app.services.book_graph_extraction import extract_book
from app.services.standard_graph_service import disease_profile, publish_release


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


async def rebuild(neo: Neo4jClient) -> None:
    """Dựng lại graph tri thức sách từ các assertion đã nạp qua API."""
    from app.api.deps import get_document_graph_service

    graph = get_document_graph_service()
    assertions = graph.published_assertions()
    await load_values(neo, graph.current_values())
    # Chỉ xoá phần tri thức sách: node mẫu và cạnh graph–graph mang câu trích; node value, bệnh, cây vị trí, graph bệnh nhân giữ nguyên
    neo.run_sync("MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) DETACH DELETE n", labels=PATTERN_LABELS)
    neo.run_sync("MATCH (a)-[r]->(b) WHERE r.doan_trich IS NOT NULL AND any(l IN labels(a) WHERE l IN $labels) "
                 "AND any(l IN labels(b) WHERE l IN $labels) DELETE r", labels=sorted(CORE_TYPES))
    if assertions:
        print("tri thức sách", publish_release(neo, build_release({"assertions": assertions})))


# Quyết định tự nhận khi chạy thử: đề xuất hợp lệ của LLM; "insufficient" để lại chờ
_AUTO_ACTIONS = ("synonym", "new", "specialize", "compose", "reject")
_CHOICE_FIELDS = ("key", "action", "target", "name_vi", "name_en", "aspect", "organ", "compose")


def run_book(args: argparse.Namespace) -> None:
    """Chạy thử cả luồng cho một sách: trích → các vòng Reconciliation tự nhận đề xuất hợp lệ → Phase 2 → nạp graph."""
    from app.api.deps import get_document_graph_service
    from app.services.document_graph_service import ACTIVE, STATE_FILE

    graph = get_document_graph_service()
    files, state = graph.read_state(args.document_id)
    if (state.get("job") or {}).get("status") in ACTIVE:
        raise SystemExit("Tài liệu đang có job graph trên worker.")
    graph.require_chunks(args.document_id)
    if not state.get("book") or args.force_extract:
        graph.run_extract(args.document_id, state, lambda done, total: print(f"[{done}/{total}] lô", flush=True))
        files.write_json(STATE_FILE, state)
    print("sau trích:", dict(Counter(c["status"] for c in state["book"]["candidates"])))
    for number in range(1, args.rounds + 1):
        graph.run_suggest(args.document_id, state, f"cli-{number}")
        # mã chuẩn chỉ nhận qua tệp init-values; chạy thử dùng ID nội bộ
        choices = [{**{field: row.get(field, "") for field in _CHOICE_FIELDS}, "code": ""}
                   for row in state["suggestions"] if not row.get("error") and row["action"] in _AUTO_ACTIONS]
        print(f"vòng {number}: {len(state['suggestions'])} cụm, tự nhận {len(choices)}",
              dict(Counter(row["action"] for row in state["suggestions"])))
        files.write_json(STATE_FILE, state)
        if not choices:
            break
        for choice in choices:
            if not choice["compose"]:
                choice["compose"] = []
        with graph.repo.lock_vocabulary():
            graph.apply_choices(state, graph.current_values(), choices)
        files.write_json(STATE_FILE, state)
        print("  sau áp dụng:", dict(Counter(c["status"] for c in state["book"]["candidates"])))
    graph.publish_approved(state, graph.current_values())
    files.write_json(STATE_FILE, state)
    graph_state = state.get("graph", {})
    print(f"Phase 2 + nạp: {len(graph_state.get('assertions', {}))} assertion, {len(graph_state.get('rejected', {}))} bị loại")


# Nhãn value của schema v1 đã gộp thành Descriptor ở v2
# value cũ: node không phải bệnh, mẫu sách hay graph bệnh nhân và không thuộc bộ thuật ngữ v2
_OLD_VALUES = ("MATCH (n) WHERE NOT n.id IN $keep AND NOT n:Disease "
               "AND NOT any(l IN labels(n) WHERE l IN $patterns OR l STARTS WITH 'Pt' OR l = 'Patient') ")
_PATIENT_USED = "EXISTS { MATCH (p)-->(n) WHERE p:Patient OR any(l IN labels(p) WHERE l STARTS WITH 'Pt') }"


async def migrate_v2(neo: Neo4jClient, apply: bool) -> None:
    """Chuyển graph business sang v2: chỉ giữ value của bộ thuật ngữ v2 rồi dựng lại tri thức sách."""
    from app.api.deps import get_document_graph_service

    params = {"keep": [term.id for term in get_document_graph_service().current_values().terms], "patterns": PATTERN_LABELS}
    rows = neo.run_sync(_OLD_VALUES + f"RETURN labels(n)[0] AS label, {_PATIENT_USED} AS used, count(n) AS n", **params)
    patterns = neo.run_sync("MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) RETURN count(n) AS n", labels=PATTERN_LABELS)[0]["n"]
    for row in sorted(rows, key=lambda row: -row["n"]):
        print(f"value cũ {row['label']:18} {row['n']:4} {'-> deprecated (bệnh nhân còn trỏ tới)' if row['used'] else '-> xoá'}")
    print(f"node mẫu tri thức sách sẽ xoá và dựng lại từ assertion v2: {patterns}")
    if not apply:
        print("Chạy thử: chưa ghi gì. Thêm --apply để chuyển.")
        return
    # dữ kiện bệnh nhân đã ghi phải giữ nguyên nên value cũ còn được trỏ tới chỉ ngừng dùng; deprecated thì lời kể mới không khớp vào nữa
    neo.run_sync(_OLD_VALUES + f"AND {_PATIENT_USED} SET n.status = 'deprecated'", **params)
    neo.run_sync(_OLD_VALUES + f"AND NOT {_PATIENT_USED} DETACH DELETE n", **params)
    await rebuild(neo)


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
    init.add_argument("--file", type=Path, required=True)
    book = commands.add_parser("extract", help="Trích graph schema core từ chunks.jsonl của một sách trong pipeline tài liệu")
    book.add_argument("--document-id", required=True)
    book.add_argument("--out", type=Path, required=True)
    book.add_argument("--values", type=Path, help="Tệp bộ thuật ngữ khác; mặc định dùng bộ đang hoạt động")
    book.add_argument("--unit-tokens", type=int, default=3000)
    book.add_argument("--limit-calls", type=int, default=0, help="Chạy thử: số lô lấy rải đều khắp sách")
    book.add_argument("--workers", type=int, default=4)
    book.add_argument("--model", default="")
    commands.add_parser("rebuild", help="Dựng lại graph tri thức sách từ các assertion đã nạp")
    book_run = commands.add_parser("run-book", help="Chạy thử cả luồng v2 cho một sách, tự nhận đề xuất hợp lệ (ghi Neo4j)")
    book_run.add_argument("--document-id", required=True)
    book_run.add_argument("--rounds", type=int, default=2)
    book_run.add_argument("--force-extract", action="store_true", help="Trích lại dù đã có kết quả trích")
    migrate = commands.add_parser("migrate-v2", help="Chuyển graph business sang schema v2 (mặc định chỉ đếm, không ghi)")
    migrate.add_argument("--apply", action="store_true")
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
    if args.command == "run-book":
        run_book(args)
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
            elif args.command == "migrate-v2":
                await migrate_v2(neo, args.apply)
            elif args.command == "sync-patient":
                await read_patient(args, neo)
            else:
                print(json.dumps(disease_profile(neo, args.disease_id), ensure_ascii=False, indent=2))
        finally:
            await neo.close()  # driver async gắn với event loop này, đóng ngay trong nó

    asyncio.run(run())

if __name__ == "__main__":
    main()
