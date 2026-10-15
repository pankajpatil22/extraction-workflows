import asyncio
from concurrent.futures import ThreadPoolExecutor
from temporalio.client import Client
from temporalio.worker import Worker
from .config import settings
from .activities import ACTIVITIES, review_status, execution_status, review_state
from .workflow import DynamicWorkflow, ScheduledWorkflow
from .schedules import scheduled_payload

async def main():
    client = await Client.connect(settings.temporal_address, namespace=settings.temporal_namespace)
    with ThreadPoolExecutor(max_workers=8) as pool:
        worker = Worker(client, task_queue=settings.task_queue, workflows=[DynamicWorkflow, ScheduledWorkflow], activities=[*ACTIVITIES, review_status, execution_status, review_state, scheduled_payload], activity_executor=pool, max_concurrent_activities=8)
        await worker.run()

if __name__ == "__main__":
    asyncio.run(main())
