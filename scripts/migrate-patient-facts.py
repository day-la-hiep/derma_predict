"""Chuyển fact từ API knowledge cũ sang hồ sơ identity; không xoá nguồn."""
import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "knowledge_service"))
import httpx
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from app.config.settings import settings


def convert(profile_id, source):
    lesions = {item["id"]: item for item in source.get("lesions", [])}
    long_term, clinical = [], []
    seen = set()
    for fact in source.get("facts", []) + source.get("unmapped", []):
        if fact["id"] in seen:
            continue
        seen.add(fact["id"])
        if fact["fact_type"] in {"allergy", "history", "medication"}:
            long_term.append({key: fact.get(key) for key in ("id", "fact_type", "label", "detail")}
                             | {"verified_at": fact.get("last_confirmed_at")})
        else:
            clinical.append({key: fact.get(key) for key in (
                "id", "fact_type", "label", "detail", "present", "category", "lesion_id", "onset_text", "onset_at",
                "graph_id", "graph_name", "source_message_id", "origin", "stale")}
                # clinical đọc stale là boolean (Jackson 3 không nhận null cho kiểu nguyên thuỷ)
                | {"patient_profile_id": profile_id, "present": fact.get("present") is not False,
                   "stale": bool(fact.get("stale")), "origin": fact.get("origin") or "text",
                   "site_text": lesions.get(fact.get("lesion_id"), {}).get("site_text"),
                   "created_at": fact.get("observed_at"), "updated_at": fact.get("last_confirmed_at")})
    return long_term, clinical


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="http://localhost:3054")
    parser.add_argument("--identity-dsn", default=os.getenv("IDENTITY_DATABASE_URL"))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--seed", type=Path)
    args = parser.parse_args()
    url = make_url(args.identity_dsn or settings.DATABASE_URL).set(drivername="postgresql+asyncpg", database="identity")
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            ids = list((await conn.execute(text("SELECT id FROM patient_profiles ORDER BY id"))).scalars())
        sources = {}
        if args.seed:
            import uuid
            for profile in json.loads(args.seed.read_text()):
                facts = []
                for item in profile["facts"]:
                    role = item["role"]
                    kind = ("allergy" if item.get("drug_kind") == "allergy" else "medication") if role == "DRUG" else "history" if role == "HISTORY" else "symptom" if role == "WITH_SYMPTOM" else "lesion"
                    facts.append(item | {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, profile["patient_id"] + json.dumps(item, sort_keys=True))), "fact_type": kind})
                sources[profile["patient_id"]] = {"facts": facts}
        else:
            async with httpx.AsyncClient(headers={"X-Internal-Key": settings.INTERNAL_API_KEY}, timeout=60) as client:
                for pid in ids:
                    response = await client.get(f"{args.source}/internal/patient-facts/{pid}")
                    response.raise_for_status()
                    sources[pid] = response.json()["data"]
        backup = Path(__file__).resolve().parents[1] / "tmp" / ("patient-facts-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f") + ".json")
        backup.parent.mkdir(exist_ok=True)
        with open(backup, "x", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
            json.dump(sources, stream, ensure_ascii=False, indent=2)
        converted = {pid: convert(pid, source) for pid, source in sources.items()}
        print(f"Đã sao lưu {len(ids)} hồ sơ tại {backup}")
        if not args.apply:
            print("Chưa ghi DB. Dùng --apply để chuyển dữ liệu.")
            return
        async with engine.begin() as conn:
            for column in ("long_term_facts", "clinical_facts"):
                await conn.execute(text(f"ALTER TABLE patient_profiles ADD COLUMN IF NOT EXISTS {column} TEXT NOT NULL DEFAULT '[]'"))
            for pid, (long_term, clinical) in converted.items():
                existing = (await conn.execute(text("SELECT long_term_facts, clinical_facts FROM patient_profiles WHERE id=:id FOR UPDATE"), {"id": pid})).one()
                for column, old, incoming in zip(("long_term_facts", "clinical_facts"), existing, (long_term, clinical)):
                    merged = {fact["id"]: fact for fact in incoming}
                    merged.update({fact["id"]: fact for fact in json.loads(old)})
                    await conn.execute(text(f"UPDATE patient_profiles SET {column}=:value WHERE id=:id"),
                                       {"id": pid, "value": json.dumps(list(merged.values()), ensure_ascii=False)})
        print("Đã chuyển dữ liệu; giữ nguyên Neo4j và báo cáo clinical.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
