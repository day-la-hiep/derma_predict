import asyncio
import sys
from contextlib import asynccontextmanager

import uvicorn
import uvicorn.loops.asyncio as _uvloop

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    _uvloop.asyncio_loop_factory = lambda use_subprocess=False: asyncio.SelectorEventLoop
from derma_shared.log import RequestLogMiddleware, setup_logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.models  # noqa: F401  # pyright: ignore[reportUnusedImport]
from app.controller.deps import close_clients, get_rabbitmq_client
from app.controller.chunk_controller import router as chunk_router
from app.controller.clinical_term_controller import router as clinical_term_router
from app.controller.disease_controller import router as disease_router
from app.controller.document_controller import router as document_router
from app.controller.document_graph_controller import router as document_graph_router
from app.controller.exception_handler import register_exception_handlers
from app.config.settings import log_startup_infra, settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    log_startup_infra()
    await get_rabbitmq_client().connect()
    yield
    await close_clients()


app = FastAPI(title=settings.PROJECT_NAME, version="0.1.0", lifespan=lifespan)

setup_logging("knowledge")
app.add_middleware(RequestLogMiddleware)
register_exception_handlers(app)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_credentials=False, allow_methods=["*"], allow_headers=["*"]
)
app.include_router(document_router, prefix=settings.API_V1_PREFIX)
app.include_router(document_graph_router, prefix=settings.API_V1_PREFIX)
# router theo entity tự ghi đủ đường dẫn vì có cả endpoint công khai (/api/v1) lẫn nội bộ (/internal)
app.include_router(chunk_router)
app.include_router(disease_router)
app.include_router(clinical_term_router)

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.PORT, reload=False, loop="asyncio")
