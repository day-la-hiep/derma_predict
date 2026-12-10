import argparse
import asyncio

from app.controller.deps import get_document_graph_service
from app.infra.neo4j_client import Neo4jClient
from app.pipeline.standard_graph.consolidate import get_cited_text


async def backfill(neo: Neo4jClient, apply: bool) -> None:
    """Điền chunk_id cho cạnh nạp trước đây, lấy từ chính các assertion đã nạp; chỉ thêm thuộc tính, không xoá gì."""
    assertions = get_document_graph_service().published_assertions()
    chunk_of = {(item["title"], item["original_page"], get_cited_text(item)): item["chunk_id"]
                for assertion in assertions.values() for item in assertion["evidence"]}
    edges = await neo.run("MATCH ()-[r]->() WHERE r.doan_trich IS NOT NULL "
                          "RETURN elementId(r) AS id, r.sach AS books, r.trang_goc AS pages, r.doan_trich AS quotes, r.chunk_id AS chunk_ids")
    rows = []
    total = missing = 0
    for edge in edges:
        keys = list(zip(edge["books"], edge["pages"], edge["quotes"], strict=True))
        old = edge["chunk_ids"] or [""] * len(keys)
        new = [current or chunk_of.get(key, "") for current, key in zip(old, keys, strict=True)]
        total += len(new)
        missing += new.count("")
        if new != edge["chunk_ids"]:
            rows.append({"id": edge["id"], "chunk_ids": new})
    print(f"{len(assertions)} assertion | {len(edges)} cạnh, {total} câu trích, {missing} câu không tìm được chunk | {len(rows)} cạnh cần ghi")
    if apply and rows:
        written = await neo.run("UNWIND $rows AS row MATCH ()-[r]->() WHERE elementId(r) = row.id "
                                "SET r.chunk_id = row.chunk_ids RETURN count(r) AS n", rows=rows)
        print("đã ghi", written[0]["n"], "cạnh")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Điền chunk_id lên cạnh tri thức sách")
    parser.add_argument("--apply", action="store_true", help="Ghi vào Neo4j; không có thì chỉ đếm")
    args = parser.parse_args()
    neo = Neo4jClient.from_settings()
    try:
        await backfill(neo, args.apply)
    finally:
        await neo.close()


if __name__ == "__main__":
    asyncio.run(main())
