import argparse
import asyncio
import csv
import logging
import re
from pathlib import Path
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    PayloadSchemaType,
    PointStruct,
    ScalarQuantization,
    ScalarQuantizationConfig,
    ScalarType,
    VectorParams,
)

from app.config.settings import settings
from app.infra.embedding_client import EmbeddingClient
from app.infra.neo4j_client import Neo4jClient
from app.infra.qdrant_client import get_point_id

logger = logging.getLogger("build_kg_terms")

BATCH = 64
_HPO_XREF = re.compile(r"^HP:(\d+)")
_DEFAULT_DERMA_CSV = Path(__file__).resolve().parents[3] / "archive" / "core" / "data_ingest" / "primekg" / "output" / "derma_nodes.csv"
# Chỉ phenotype nối với bệnh da liễu (cả cạnh trích từ sách) để collection nhỏ và không kéo thuật ngữ ngoài da
_PHENOTYPES = """
MATCH (d:Entity {type: 'disease'})-[:DISEASE_PHENOTYPE_POSITIVE|DISEASE_PHENOTYPE_NEGATIVE]-(p:Entity {type: 'effect/phenotype'})
WHERE d.id IN $ids
RETURN DISTINCT p.id AS id, p.name AS name
"""
_DISEASES = "MATCH (d:Entity {type: 'disease'}) WHERE d.id IN $ids RETURN d.id AS id, d.name AS name"
_DERMO = "MATCH (t:DermoTerm) WHERE NOT coalesce(t.is_obsolete, false) RETURN t.id AS id, t.name AS name, t.synonyms AS synonyms, t.xrefs AS xrefs"
_ALL_PHENOTYPES = "MATCH (p:Entity {type: 'effect/phenotype'}) WHERE p.id IN $ids RETURN p.id AS id, p.name AS name"


def build_terms(phenotypes: list[dict[str, Any]], diseases: list[dict[str, Any]], dermo: list[dict[str, Any]],
                hpo_names: dict[str, str]) -> list[dict[str, str]]:
    """Mỗi tên (tên chính hoặc synonym) một mục; term DermO có xref HPO mà PrimeKG có node thì gắn vào node phenotype đó (synonym DermO thành synonym của phenotype)."""
    terms: dict[tuple[str, str, str], dict[str, str]] = {}

    def add(kind: str, node_id: str, text: str, node_name: str) -> None:
        text = " ".join(str(text or "").split())
        if len(text) >= 3:
            terms.setdefault((kind, node_id, text.lower()), {"type": kind, "id": node_id, "name": text, "node_name": node_name})

    for p in phenotypes:
        add("effect/phenotype", p["id"], p["name"], p["name"])
    for d in diseases:
        add("disease", d["id"], d["name"], d["name"])
    for t in dermo:
        hpo = next((str(int(m.group(1))) for x in t.get("xrefs") or [] if (m := _HPO_XREF.match(str(x))) and str(int(m.group(1))) in hpo_names), None)
        kind, node_id, node_name = ("effect/phenotype", hpo, hpo_names[hpo]) if hpo else ("dermo", t["id"], t["name"])
        for text in [t["name"], *(t.get("synonyms") or [])]:
            add(kind, node_id, text, node_name)
    return list(terms.values())


async def load_graph(derma_ids: list[str]) -> list[dict[str, str]]:
    neo4j = Neo4jClient.from_settings()
    try:
        phenotypes = await neo4j.run(_PHENOTYPES, ids=derma_ids)
        diseases = await neo4j.run(_DISEASES, ids=derma_ids)
        dermo = await neo4j.run(_DERMO)
        hpo_ids = sorted({str(int(m.group(1))) for t in dermo for x in t.get("xrefs") or [] if (m := _HPO_XREF.match(str(x)))})
        hpo_names = {r["id"]: r["name"] for r in await neo4j.run(_ALL_PHENOTYPES, ids=hpo_ids)}
    finally:
        await neo4j.close()
    logger.info("phenotype da liễu %d, bệnh da liễu %d, term DermO %d (%d có xref HPO trong PrimeKG)", len(phenotypes), len(diseases), len(dermo), len(hpo_names))
    return build_terms(phenotypes, diseases, dermo, hpo_names)


def ensure_collection(client: QdrantClient, name: str, recreate: bool) -> None:
    if recreate and client.collection_exists(name):
        client.delete_collection(name)
    if not client.collection_exists(name):
        # int8 giảm ~4 lần RAM cho vector 4096 chiều; bản float vẫn nằm trên đĩa để chấm lại
        client.create_collection(
            name, vectors_config=VectorParams(size=settings.EMBEDDING_DIM, distance=Distance.COSINE, on_disk=True),
            quantization_config=ScalarQuantization(scalar=ScalarQuantizationConfig(type=ScalarType.INT8, always_ram=True)),
        )
        client.create_payload_index(name, field_name="type", field_schema=PayloadSchemaType.KEYWORD)


def main() -> None:
    parser = argparse.ArgumentParser(description="Dựng collection tên thuật ngữ đồ thị để link theo nghĩa (embedding Qwen3).")
    parser.add_argument("--derma-csv", default=str(_DEFAULT_DERMA_CSV), help="derma_nodes.csv (tập bệnh da liễu của PrimeKG)")
    parser.add_argument("--recreate", action="store_true", help="xoá collection cũ trước khi dựng")
    parser.add_argument("--dry-run", action="store_true", help="chỉ đếm, không embed / ghi")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    with open(args.derma_csv, encoding="utf-8") as f:
        derma_ids = [r["id"] for r in csv.DictReader(f) if r["type"] == "disease"]
    terms = asyncio.run(load_graph(derma_ids))
    logger.info("%d tên cần embed", len(terms))
    if args.dry_run:
        return
    collection = settings.QDRANT_KG_TERMS_COLLECTION
    client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY or None)
    ensure_collection(client, collection, args.recreate)
    embedding = EmbeddingClient()
    for i in range(0, len(terms), BATCH):
        batch = terms[i : i + BATCH]
        vectors, _, _ = embedding.embed([t["name"] for t in batch])
        client.upsert(collection, points=[
            PointStruct(id=get_point_id(f"{t['type']}|{t['id']}|{t['name'].lower()}"), vector=v, payload=t) for t, v in zip(batch, vectors, strict=True)
        ], wait=False)
        if (i // BATCH) % 20 == 0:
            logger.info("đã embed %d/%d", i + len(batch), len(terms))
    logger.info("xong: %s có %d điểm", collection, client.count(collection).count)


if __name__ == "__main__":
    main()
