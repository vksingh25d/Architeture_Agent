"""Azure worker: consumes evaluation requests from Service Bus (peek-lock, dead-letter after max deliveries)."""

import asyncio
import json

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.services.evaluation_service import process_evaluation

logger = get_logger("aea.worker")


async def main() -> None:
    from azure.identity.aio import DefaultAzureCredential
    from azure.servicebus.aio import ServiceBusClient

    s = get_settings()
    configure_logging(s.log_level)
    async with ServiceBusClient(s.azure_servicebus_namespace, DefaultAzureCredential()) as client:
        receiver = client.get_queue_receiver(s.azure_servicebus_queue, max_wait_time=30)
        async with receiver:
            while True:
                for msg in await receiver.receive_messages(max_message_count=s.agent_max_concurrency, max_wait_time=30):
                    try:
                        await process_evaluation(json.loads(str(msg))["evaluation_id"])
                        await receiver.complete_message(msg)
                    except Exception:  # noqa: BLE001
                        logger.exception("Evaluation message failed; abandoning for retry")
                        await receiver.abandon_message(msg)


if __name__ == "__main__":
    asyncio.run(main())
