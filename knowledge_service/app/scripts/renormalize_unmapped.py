import asyncio
from collections import defaultdict
from datetime import datetime
from typing import Any

from app.config.settings import settings
from app.dto.patient_fact import PatientFactInput
from app.infra.neo4j_client import Neo4jClient
from app.infra.postgres_client import PostgresClient
from app.repositories.unmapped_term_repository import UnmappedTermRepository
from app.services.patient_fact_graph_service import PatientFactGraphService


def to_fact_input(props: dict[str, Any]) -> PatientFactInput:
    """Fact đã lưu trong `graph_unmapped_terms` → input của apply_facts; cùng khoá identity nên ghi được thì dòng hàng đợi tự `resolved`."""
    return PatientFactInput(
        role=props["role"], label=props["text"], present=props.get("polarity") != "absent", detail=props.get("detail", ""),
        drug_kind=props.get("kind") or "taking", of=props.get("of") or "self", effect=props.get("effect") or "trigger",
        lesion_id=props.get("lesion_id"), onset_text=props.get("onset_text", ""), source_message_id=props.get("source_message_id"),
        observed_at=datetime.fromisoformat(props["last_confirmed"]),
    )


async def main() -> None:
    postgres = PostgresClient.from_settings()
    neo = Neo4jClient.from_settings()
    repo = UnmappedTermRepository(postgres)
    service = PatientFactGraphService(neo, repo)
    try:
        for patient_id in repo.list_patient_ids():
            # Giữ nguồn gốc (chat / profile / visit) của lần ghi đầu: nguồn quyết định quyền ghi (vd chẩn đoán chỉ từ bác sĩ)
            groups: dict[tuple[str, str], list[PatientFactInput]] = defaultdict(list)
            for row in repo.read(patient_id):
                if row["props"].get("status") == "current":
                    kind, _, ref = (row["sources"][0].split(":", 3) + ["", ""])[:3] if row["sources"] else ["chat", "", ""]
                    groups[(kind, ref)].append(to_fact_input(row["props"]))
            for (kind, ref), facts in groups.items():
                # Không gọi LLM: chỉ ghi bù những gì khớp tên/đồng nghĩa với từ vựng mới
                out = await service.apply_facts(patient_id, facts, source_kind=kind, source_ref=ref, allow_llm=False)
                print(patient_id, kind, f"ghi vào graph {out.applied}, vẫn chưa khớp {out.unmapped}, bỏ {len(out.skipped)}")
    finally:
        await neo.close()
        await postgres.close()


if __name__ == "__main__":
    asyncio.run(main())
