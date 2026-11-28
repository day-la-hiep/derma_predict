import json
from datetime import datetime
from typing import Any

from sqlalchemy import text

from app.infra.postgres_client import PostgresClient


class UnmappedTermRepository:
    def __init__(self, postgres: PostgresClient) -> None:
        self._postgres = postgres

    def upsert(self, patient_id: str, key: str, fact: dict[str, Any], source: str) -> None:
        with self._postgres.sync_session_factory.begin() as session:
            session.execute(text("""
                INSERT INTO graph_unmapped_terms AS t
                    (patient_id, key, role, text, first_seen, last_confirmed, sources, fact)
                VALUES (:patient_id, :key, :role, :label, :at, :at,
                        jsonb_build_array(CAST(:source AS text)), CAST(:fact AS jsonb))
                ON CONFLICT (patient_id, key) DO UPDATE SET
                    first_seen = least(t.first_seen, excluded.first_seen),
                    last_confirmed = greatest(t.last_confirmed, excluded.last_confirmed),
                    sources = CASE WHEN t.sources ? :source THEN t.sources ELSE t.sources || excluded.sources END,
                    fact = CASE WHEN excluded.last_confirmed >= t.last_confirmed THEN excluded.fact ELSE t.fact END
            """), {"patient_id": patient_id, "key": key, "role": fact["role"], "label": fact["text"],
                   "at": datetime.fromisoformat(fact["last_confirmed"]), "source": source, "fact": json.dumps(fact)})

    def read(self, patient_id: str) -> list[dict[str, Any]]:
        with self._postgres.sync_session_factory() as session:
            return [dict(row) for row in session.execute(text("""
                SELECT key AS fid, fact AS props, first_seen, sources FROM graph_unmapped_terms
                WHERE patient_id = :patient_id ORDER BY first_seen, key
            """), {"patient_id": patient_id}).mappings()]

    def list_patient_ids(self) -> list[str]:
        with self._postgres.sync_session_factory() as session:
            return list(session.execute(text(
                "SELECT DISTINCT patient_id FROM graph_unmapped_terms WHERE fact->>'status' = 'current' ORDER BY patient_id"
            )).scalars())

    def resolve(self, patient_id: str, keys: list[str], at: datetime) -> None:
        if not keys:
            return
        with self._postgres.sync_session_factory.begin() as session:
            session.execute(text("""
                UPDATE graph_unmapped_terms SET fact = fact || '{"status":"resolved"}'::jsonb
                WHERE patient_id = :patient_id AND key = ANY(:keys) AND last_confirmed <= :at
            """), {"patient_id": patient_id, "keys": keys, "at": at})
