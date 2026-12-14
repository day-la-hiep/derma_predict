import argparse
import asyncio
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from derma_shared.errors import InvalidError

from app.infra.neo4j_client import Neo4jClient
from app.pipeline.standard_graph.consolidate import build_release
from app.pipeline.standard_graph.schema import CORE_ATOM_TYPES, CORE_TYPES, PATTERNS
from app.scripts.load_graph_vocabulary import load_values
from app.services.standard_graph_service import disease_profile, publish_release


PATTERN_LABELS = sorted(PATTERNS)


async def rebuild(neo: Neo4jClient) -> None:
    """Dựng lại graph tri thức sách từ các assertion đã nạp qua API."""
    from app.controller.deps import get_document_graph_service

    graph = get_document_graph_service()
    assertions = graph.published_assertions()
    await load_values(neo, graph.current_values())
    # Chỉ xoá phần tri thức sách: node mẫu và cạnh graph–graph mang câu trích; node value, bệnh, cây vị trí, graph bệnh nhân giữ nguyên
    neo.run_sync("MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) DETACH DELETE n", labels=PATTERN_LABELS)
    # bản lưu câu chưa map đủ của luồng nạp một phần cũ (đã bỏ 08/12/2026)
    neo.run_sync("MATCH (n:TextAssertion) DETACH DELETE n")
    neo.run_sync("DROP CONSTRAINT text_assertion_id IF EXISTS")
    neo.run_sync("MATCH (a)-[r]->(b) WHERE r.doan_trich IS NOT NULL AND any(l IN labels(a) WHERE l IN $labels) "
                 "AND any(l IN labels(b) WHERE l IN $labels) DELETE r", labels=sorted(CORE_TYPES))
    if assertions:
        print("tri thức sách", publish_release(neo, build_release({"assertions": assertions})))


def run_book(args: argparse.Namespace) -> None:
    """Chạy cả luồng cho một sách giống worker: trích → LLM tự chọn thuật ngữ → nạp graph."""
    from app.controller.deps import get_document_graph_service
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
    graph.run_suggest(args.document_id, state, "cli")
    files.write_json(STATE_FILE, state)
    print("sau chọn thuật ngữ:", dict(Counter(c["status"] for c in state["book"]["candidates"])))
    graph.publish_approved(state, graph.current_values())
    files.write_json(STATE_FILE, state)
    print(f"Nạp: {len(state.get('graph', {}).get('assertions', {}))} assertion")


def run_books(args: argparse.Namespace) -> None:
    """Một lần chạy các sách là một version bộ thuật ngữ: lưu bản trước, chạy lần lượt, lưu bản sau."""
    from app.controller.deps import get_document_graph_service
    from app.services.document_graph_service import CHANGES_FILE, VOCAB_FILE

    graph = get_document_graph_service()
    files = graph.repo.files
    version = f"run-{datetime.now():%Y%m%d-%H%M%S}"
    with graph.repo.lock_vocabulary():
        values = graph.current_values()
        files.write_json(f"graph/vocabulary-versions/{values.version}.json", values.model_dump(mode="json", exclude_defaults=True))
        values = values.model_copy(update={"version": version})
        files.write_json(VOCAB_FILE, values.model_dump(mode="json", exclude_defaults=True))
    print(f"Version bộ thuật ngữ: {version} (bản trước lưu ở graph/vocabulary-versions/)")
    for document_id in args.document_ids:
        print(f"=== {document_id}")
        run_book(argparse.Namespace(document_id=document_id, force_extract=args.force_extract))
    values = graph.current_values()
    files.write_json(f"graph/vocabulary-versions/{version}.json", values.model_dump(mode="json", exclude_defaults=True))
    changes = [row for row in files.read_json(CHANGES_FILE, []) if row["version"] == version]
    print(f"Xong {version}: {len(values.terms)} thuật ngữ, {len(changes)} thay đổi", dict(Counter(row["action"] for row in changes)))


def find_unknown_ids(data: object, known: set[str], prefixes: set[str]) -> list[str]:
    """Mọi chuỗi có dạng `<Loại>:...` / `disease:...` trong tệp phải là ID của Controlled Vocabulary."""
    unknown: list[str] = []
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, str) and node.split(":", 1)[0] in prefixes and ":" in node and node not in known:
            unknown.append(node)
    return sorted(set(unknown))


def check_ids(path: Path) -> None:
    from app.controller.deps import get_document_graph_service

    values = get_document_graph_service().current_values()
    known = {term.id for term in values.terms} | {disease.id for disease in values.diseases}
    text = path.read_text(encoding="utf-8")
    # chấp nhận cả .json và .jsonl (mỗi dòng một ca)
    data = json.loads(text) if path.suffix == ".json" else [json.loads(line) for line in text.splitlines() if line.strip()]
    unknown = find_unknown_ids(data, known, {*CORE_ATOM_TYPES, "disease"})
    if unknown:
        raise SystemExit(f"{len(unknown)} ID không có trong Controlled Vocabulary: " + ", ".join(unknown[:50]))
    print(f"{path}: mọi ID đều có trong Controlled Vocabulary ({len(known)} value và bệnh)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init-values", help="Nạp bộ thuật ngữ đã điền trong tệp JSON và lập chỉ mục Qdrant")
    init.add_argument("--file", type=Path, required=True)
    commands.add_parser("rebuild", help="Dựng lại graph tri thức sách từ các assertion đã nạp")
    book_run = commands.add_parser("run-book", help="Chạy cả luồng cho một sách: trích, LLM tự chọn thuật ngữ, nạp Neo4j")
    book_run.add_argument("--document-id", required=True)
    book_run.add_argument("--force-extract", action="store_true", help="Trích lại dù đã có kết quả trích")
    books_run = commands.add_parser("run-books", help="Chạy lần lượt nhiều sách thành một version bộ thuật ngữ")
    books_run.add_argument("--document-ids", nargs="+", required=True, help="theo thứ tự chạy")
    books_run.add_argument("--force-extract", action="store_true", help="Trích lại dù đã có kết quả trích")
    evidence = commands.add_parser("profile", help="Đọc quan hệ và bằng chứng của một bệnh trong graph")
    evidence.add_argument("--disease-id", required=True)
    check = commands.add_parser("check-ids", help="Kiểm tệp test/input (.json/.jsonl) chỉ dùng ID của Controlled Vocabulary")
    check.add_argument("--file", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "check-ids":
        check_ids(args.file)
        return
    if args.command == "init-values":
        from app.controller.deps import get_document_graph_service

        try:
            result = get_document_graph_service().import_values(args.file.read_bytes())
        except (InvalidError, OSError) as exc:
            raise SystemExit(str(exc)) from None
        print(f"Đã nạp {result['terms']} thuật ngữ và {result['diseases']} bệnh và nhóm bệnh.")
        return
    if args.command == "run-book":
        run_book(args)
        return
    if args.command == "run-books":
        run_books(args)
        return
    # Mọi lệnh còn lại đọc/ghi graph business (NEO4J_URL), chung DB với graph bệnh nhân
    neo = Neo4jClient.from_settings()

    async def run() -> None:
        try:
            if args.command == "rebuild":
                await rebuild(neo)
            else:
                print(json.dumps(disease_profile(neo, args.disease_id), ensure_ascii=False, indent=2))
        finally:
            await neo.close()  # driver async gắn với event loop này, đóng ngay trong nó

    asyncio.run(run())

if __name__ == "__main__":
    main()
