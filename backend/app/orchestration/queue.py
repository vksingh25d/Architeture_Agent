"""Evaluation job queue. Local: in-process asyncio worker. Azure: Service Bus queue consumed by the worker container
(`python -m app.worker`) with peek-lock, max delivery count and dead-lettering."""

import asyncio
import json
from collections.abc import Awaitable, Callable

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
Handler = Callable[[str], Awaitable[None]]


class InProcessQueue:
    name = "in-process asyncio queue (LOCAL DEV)"

    def __init__(self):
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self.task: asyncio.Task | None = None

    async def enqueue(self, evaluation_id: str) -> None:
        await self.queue.put(evaluation_id)

    def start(self, handler: Handler) -> None:
        async def loop():
            while True:
                evaluation_id = await self.queue.get()
                try:
                    await handler(evaluation_id)
                except Exception:  # noqa: BLE001
                    logger.exception("Evaluation job failed", extra={"extra_fields": {"evaluation_id": evaluation_id}})
                finally:
                    self.queue.task_done()

        if self.task is None:
            self.task = asyncio.create_task(loop())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            self.task = None


class ServiceBusQueue:
    name = "Azure Service Bus"

    def __init__(self, namespace: str, queue: str):
        self.namespace = namespace
        self.queue_name = queue

    async def enqueue(self, evaluation_id: str) -> None:
        from azure.identity.aio import DefaultAzureCredential
        from azure.servicebus import ServiceBusMessage
        from azure.servicebus.aio import ServiceBusClient

        async with ServiceBusClient(self.namespace, DefaultAzureCredential()) as client, client.get_queue_sender(self.queue_name) as sender:
            await sender.send_messages(ServiceBusMessage(json.dumps({"evaluation_id": evaluation_id}), message_id=evaluation_id))

    def start(self, handler: Handler) -> None:
        logger.info("Service Bus consumer runs in the dedicated worker process")

    async def stop(self) -> None:
        return None


_queue = None


def get_queue():
    global _queue
    if _queue is None:
        s = get_settings()
        _queue = (
            ServiceBusQueue(s.azure_servicebus_namespace, s.azure_servicebus_queue)
            if s.queue_provider == "azure" and s.azure_servicebus_namespace
            else InProcessQueue()
        )
    return _queue
