from __future__ import annotations

import asyncio
import signal
import sys

import aio_pika
import structlog

from src.config import settings
from src.database import init_db, update_job_done, update_job_failed
from src.models import OCRResult, PDFJob
from src.ocr.extractor import extract_pages
from src.topology import setup_topology

log = structlog.get_logger()


async def _handle_message(
    message: aio_pika.abc.AbstractIncomingMessage,
    dlx: aio_pika.abc.AbstractExchange,
) -> None:
    async with message.process(requeue=False):
        job = PDFJob.model_validate_json(message.body)
        retry_count: int = message.headers.get("retry_count", 0)
        bound_log = log.bind(job_id=job.job_id, attempt=retry_count + 1)
        bound_log.info("job.started")

        try:
            pages, method = extract_pages(job.file_path)
            result = OCRResult(job_id=job.job_id, pages=pages, method=method)
            await update_job_done(job.job_id, result)
            bound_log.info("job.done", pages=result.page_count, method=method)

        except Exception as exc:
            bound_log.warning("job.failed", error=str(exc))
            await _handle_failure(message, job, retry_count, dlx, str(exc))


async def _handle_failure(
    original: aio_pika.abc.AbstractIncomingMessage,
    job: PDFJob,
    retry_count: int,
    dlx: aio_pika.abc.AbstractExchange,
    error: str,
) -> None:
    next_attempt = retry_count + 1

    if next_attempt >= settings.max_retries:
        log.error("job.exhausted", job_id=job.job_id, attempts=next_attempt)
        await update_job_failed(job.job_id, error)
        dead = aio_pika.Message(
            body=original.body,
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
            headers={**original.headers, "failure_reason": "max_retries_exceeded"},
        )
        await dlx.publish(dead, routing_key="failed")
        return

    delay_ms = settings.retry_base_delay_ms * (2 ** retry_count)
    log.info("job.retry_scheduled", job_id=job.job_id, delay_ms=delay_ms)

    retry_msg = aio_pika.Message(
        body=original.body,
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        content_type="application/json",
        headers={**original.headers, "retry_count": next_attempt},
        expiration=str(delay_ms),
    )
    await dlx.publish(retry_msg, routing_key="retry")


async def consume_one(timeout: float = 5.0) -> bool:
    """Processa exatamente uma mensagem da fila. Usado nos testes de integração."""
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        topology = await setup_topology(channel)
        queue = topology["ocr_queue"]
        dlx = topology["dlx"]

        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while loop.time() < deadline:
            message = await queue.get(fail=False)
            if message is not None:
                await _handle_message(message, dlx)
                return True
            await asyncio.sleep(0.1)

    return False


async def run_worker() -> None:
    await init_db()

    connection = await aio_pika.connect_robust(settings.rabbitmq_url)

    async with connection:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=1)

        topology = await setup_topology(channel)
        log.info("worker.ready", queue=settings.queue_ocr)

        async with topology["ocr_queue"].iterator() as queue_iter:
            async for message in queue_iter:
                await _handle_message(message, topology["dlx"])


def main() -> None:
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.add_log_level,
            structlog.dev.ConsoleRenderer(),
        ]
    )

    loop = asyncio.new_event_loop()

    if sys.platform != "win32":
        def _shutdown(sig: signal.Signals) -> None:
            log.info("worker.shutdown", signal=sig.name)
            loop.stop()

        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _shutdown, sig)

    try:
        loop.run_until_complete(run_worker())
    except KeyboardInterrupt:
        log.info("worker.shutdown", signal="SIGINT")
    finally:
        loop.close()


if __name__ == "__main__":
    main()
