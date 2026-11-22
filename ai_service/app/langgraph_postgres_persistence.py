from contextlib import asynccontextmanager
from typing import AsyncIterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.config.settings import settings


class _Saver(AsyncPostgresSaver):
    # `CREATE INDEX CONCURRENTLY` đợi mọi transaction đang mở của cả database (kể cả phiên "idle in transaction" của Core / Streamlit) nên `setup()` treo vô hạn,
    # và nếu bị ngắt giữa chừng sẽ để lại index INVALID. Bảng còn nhỏ lúc khởi động nên tạo index thường.
    MIGRATIONS = [m.replace("CREATE INDEX CONCURRENTLY", "CREATE INDEX") for m in AsyncPostgresSaver.MIGRATIONS]


@asynccontextmanager
async def postgres_persistence() -> AsyncIterator[BaseCheckpointSaver[str]]:
    """Checkpoint của chat graph nằm trong schema `langgraph` để Alembic của Core không đụng tới; tự tạo bảng khi mở."""
    url = settings.DATABASE_URL.replace("+asyncpg", "")
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        await conn.execute("CREATE SCHEMA IF NOT EXISTS langgraph")
    sep = "&" if "?" in url else "?"
    scoped = f"{url}{sep}options=-csearch_path%3Dlanggraph"
    # Dùng pool có `check` thay vì 1 connection: Postgres restart thì connection cũ chết, pool tự thay bằng connection mới.
    async with AsyncConnectionPool(
        scoped,
        max_size=10,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        check=AsyncConnectionPool.check_connection,
        open=False,
    ) as pool:
        saver = _Saver(pool)  # pyright: ignore[reportArgumentType]
        await saver.setup()
        yield saver
