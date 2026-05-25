"""
Declara e cria toda a topologia de filas no RabbitMQ.
Idempotente: pode ser chamado múltiplas vezes sem efeito colateral.
"""

from __future__ import annotations

from typing import TypedDict

import aio_pika
from aio_pika import ExchangeType
from aio_pika.abc import AbstractExchange, AbstractQueue

from src.config import settings

_RK_FAILED = "failed"
_RK_RETRY = "retry"


class Topology(TypedDict):
    main_exchange: AbstractExchange
    dlx: AbstractExchange
    ocr_queue: AbstractQueue
    retry_queue: AbstractQueue
    failed_queue: AbstractQueue


async def setup_topology(channel: aio_pika.abc.AbstractChannel) -> Topology:
    """
    Topologia:

    pdf.exchange (direct) ──► pdf.ocr ──[nack]──► pdf.dlx ──► pdf.retry (TTL) ──► pdf.exchange
                                                            └──► pdf.failed (permanente)
    """
    main_exchange = await channel.declare_exchange(
        settings.exchange_main,
        ExchangeType.DIRECT,
        durable=True,
    )
    dlx = await channel.declare_exchange(
        settings.exchange_dlx,
        ExchangeType.DIRECT,
        durable=True,
    )

    ocr_queue = await channel.declare_queue(
        settings.queue_ocr,
        durable=True,
        arguments={
            "x-dead-letter-exchange": settings.exchange_dlx,
            "x-dead-letter-routing-key": _RK_FAILED,
        },
    )

    # TTL definido por mensagem (não fixo na fila) para permitir backoff exponencial
    retry_queue = await channel.declare_queue(
        settings.queue_retry,
        durable=True,
        arguments={
            "x-dead-letter-exchange": settings.exchange_main,
            "x-dead-letter-routing-key": settings.routing_key,
        },
    )

    failed_queue = await channel.declare_queue(
        settings.queue_failed,
        durable=True,
        arguments={"x-message-ttl": 7 * 24 * 60 * 60 * 1000},
    )

    await ocr_queue.bind(main_exchange, routing_key=settings.routing_key)
    await retry_queue.bind(dlx, routing_key=_RK_RETRY)
    await failed_queue.bind(dlx, routing_key=_RK_FAILED)

    return Topology(
        main_exchange=main_exchange,
        dlx=dlx,
        ocr_queue=ocr_queue,
        retry_queue=retry_queue,
        failed_queue=failed_queue,
    )
