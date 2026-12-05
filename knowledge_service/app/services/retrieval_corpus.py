from app.config.settings import settings
from app.infra.embedding_client import EmbeddingClient
from app.services.retrieval_service import RetrievalCorpus

_embedding = EmbeddingClient()


async def embed_query(query: str) -> list[float]:
    return await _embedding.aembed_query(query)


DOCUMENT_CORPUS = RetrievalCorpus(
    name="document",
    collections=lambda: [settings.QDRANT_DOCUMENT_COLLECTION],
    id_key="chunk_id",
    embed_query=embed_query,
)

CORPORA = {DOCUMENT_CORPUS.name: DOCUMENT_CORPUS}
