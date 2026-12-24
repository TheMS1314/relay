import aio_pika
from aio_pika import ExchangeType

from .config import settings

EXCHANGE_NAME = "relay.events"
DEAD_LETTER_EXCHANGE = "relay.dead-letter"


async def open_connection() -> aio_pika.RobustConnection:
    return await aio_pika.connect_robust(settings.rabbitmq_url)


async def declare_topology(channel: aio_pika.abc.AbstractChannel) -> aio_pika.abc.AbstractExchange:
    exchange = await channel.declare_exchange(EXCHANGE_NAME, ExchangeType.DIRECT, durable=True)
    dead_exchange = await channel.declare_exchange(DEAD_LETTER_EXCHANGE, ExchangeType.DIRECT, durable=True)
    dead_queue = await channel.declare_queue("relay.dead-letter.queue", durable=True, arguments={"x-queue-type": "quorum"})
    await dead_queue.bind(dead_exchange, routing_key="dead-letter")
    return exchange


async def ensure_destination_queue(channel: aio_pika.abc.AbstractChannel, destination_id: str) -> aio_pika.abc.AbstractQueue:
    exchange = await declare_topology(channel)
    queue = await channel.declare_queue(
        f"destination.v2.{destination_id}",
        durable=True,
        arguments={"x-queue-type": "quorum", "x-dead-letter-exchange": DEAD_LETTER_EXCHANGE, "x-dead-letter-routing-key": "dead-letter"},
    )
    await queue.bind(exchange, routing_key=f"destination.{destination_id}")
    return queue
