
import asyncio
import json
import logging
import threading

from aio_pika.abc import AbstractIncomingMessage

from app.controller.deps import (
    close_clients,
    get_document_graph_service,
    get_document_repository,
    get_document_ingest_pipeline_service,
    get_document_service,
    get_rabbitmq_client,
    get_redis_client,
)
from derma_shared.constants import (
    DOCUMENT_CANCEL_KEY,
    DOCUMENT_INGEST_CANCEL_CHANNEL,
    DOCUMENT_INGEST_QUEUE,
)
from derma_shared.log import setup_logging
from app.config.settings import log_startup_infra

logger = logging.getLogger("document_worker")

# (document_id, stage_id) -> cờ dừng của lần chạy đang diễn ra
_cancels: dict[tuple[str, str], threading.Event] = {}
_one_at_a_time = asyncio.Semaphore(1)


async def handle_message(message: AbstractIncomingMessage) -> None:
    async with message.process():
        try:
            payload = json.loads(message.body.decode("utf-8"))
            document_id = payload["document_id"]
            graph_job_id = payload.get("graph_job_id")
            stage_id = payload.get("stage_id")
            options = payload.get("options") or {}
        except Exception as exc:  # noqa: BLE001
            logger.warning("message không hợp lệ: %s", exc)
            return

        async with _one_at_a_time:
            if graph_job_id:
                try:
                    await asyncio.to_thread(get_document_graph_service().execute, document_id, graph_job_id, options)
                except Exception:
                    logger.exception("Job graph %s không ghi được kết quả", graph_job_id)
                return
            if not stage_id:
                logger.warning("Job tài liệu thiếu stage_id")
                return
            stage_status = await asyncio.to_thread(get_document_repository().status, document_id)
            if stage_status["stages"].get(stage_id, {}).get("state") != "running":
                logger.info("Bỏ message cũ của bước %s tài liệu %s", stage_id, document_id)
                return
            cancel = threading.Event()
            _cancels[(document_id, stage_id)] = cancel
            try:
                # bấm Dừng khi bước còn nằm trong queue: Pub/Sub đã lỡ nên đọc cờ key
                key = DOCUMENT_CANCEL_KEY.format(document_id=document_id, stage_id=stage_id)
                if await get_redis_client().get_del(key):
                    cancel.set()
                logger.info("chạy bước %s của %s", stage_id, document_id)
                svc = get_document_ingest_pipeline_service()
                # execute đã ghi failed/cancelled + nhật ký vào DB trước khi ném lỗi; chạy thẳng trên event loop vì
                # phần chờ (Mistral OCR, embedding) là async, phần CPU/thư viện đồng bộ đã tự đẩy ra thread
                await svc.execute(document_id, stage_id, options, cancel=cancel)
                logger.info("xong bước %s của %s", stage_id, document_id)
            except Exception as exc:  # noqa: BLE001
                logger.warning("bước %s của %s kết thúc không thành công: %s", stage_id, document_id, exc)
            finally:
                _cancels.pop((document_id, stage_id), None)


async def listen_cancel() -> None:
    async for msg in get_redis_client().subscribe(DOCUMENT_INGEST_CANCEL_CHANNEL):
        try:
            data = json.loads(str(msg["data"]))
            event = _cancels.get((data["document_id"], data["stage_id"]))
        except Exception as exc:  # noqa: BLE001
            logger.warning("message Dừng không hợp lệ: %s", exc)
            continue
        if event is not None:
            event.set()


async def main() -> None:
    setup_logging("document_worker")
    log_startup_infra()
    rabbit = get_rabbitmq_client()
    await rabbit.connect()
    # Job graph queued phải còn trong queue để xử lý cả khi API khởi động trước worker.
    await rabbit.declare_queue(DOCUMENT_INGEST_QUEUE)
    failed = await asyncio.to_thread(get_document_service().fail_orphaned_runs)
    await asyncio.to_thread(get_document_graph_service().fail_orphaned_jobs)
    if failed:
        logger.warning("đánh dấu failed %d bước bị bỏ dở từ lần chạy trước", failed)
    cancel_task = asyncio.create_task(listen_cancel())
    logger.info("đang lắng nghe queue '%s'", DOCUMENT_INGEST_QUEUE)
    await rabbit.consume(DOCUMENT_INGEST_QUEUE, handle_message)
    try:
        await asyncio.Event().wait()
    finally:
        cancel_task.cancel()
        await close_clients()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.getLogger("document_worker").info("đã dừng")
