from __future__ import annotations

import aio_pika
import structlog

from src.config import settings
from src.models import PDFJob
from src.topology import setup_topology

log = structlog.get_logger()


async def publish_job(job: PDFJob) -> None:
    """Publica um job de OCR na fila principal."""
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)

    async with connection:
        channel = await connection.channel()
        topology = await setup_topology(channel)

        message = aio_pika.Message(
            body=job.model_dump_json().encode(),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
            headers={"retry_count": 0},
        )

        await topology["main_exchange"].publish(
            message,
            routing_key=settings.routing_key,
        )

        log.info("job.published", job_id=job.job_id, file=job.original_name)
