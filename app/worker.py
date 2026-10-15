import asyncio
import logging
import os
import signal
import socket
from contextlib import suppress
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from temporalio.client import Client
from temporalio.worker import Worker
from .config import settings
from .activities import ACTIVITIES, review_status, execution_status, review_state
from .workflow import DynamicWorkflow, ScheduledWorkflow
from .schedules import scheduled_payload
from .runtime import worker_status
from .worker_health import HEALTH_FILE, write_health

log = logging.getLogger("fliptype.worker")


async def connect_with_retry(connect=None, sleep=asyncio.sleep, attempts=20):
    connect = connect or Client.connect
    for attempt in range(1, attempts + 1):
        try:
            client = await asyncio.wait_for(
                connect(
                    settings.temporal_address, namespace=settings.temporal_namespace
                ),
                timeout=5,
            )
            if not await client.service_client.check_health(
                timeout=timedelta(seconds=3)
            ):
                raise RuntimeError("Temporal not serving")
            return client
        except Exception as exc:
            log.warning(
                "Temporal connection attempt %s/%s failed (%s); address=%s namespace=%s",
                attempt,
                attempts,
                type(exc).__name__,
                settings.temporal_address,
                settings.temporal_namespace,
            )
            if attempt == attempts:
                raise RuntimeError(
                    "Worker could not connect to Temporal; inspect address, namespace and Temporal health"
                ) from exc
            await sleep(min(attempt, 5))


async def monitor(worker, client, identity):
    was_ready = None
    while True:
        status = await worker_status(client)
        own_workflow = any(
            p["identity"] == identity for p in status["workflow_pollers"]
        )
        own_activity = any(
            p["identity"] == identity for p in status["activity_pollers"]
        )
        ready = worker.is_running and own_workflow and own_activity
        write_health(
            ready,
            identity=identity,
            namespace=settings.temporal_namespace,
            task_queue=settings.task_queue,
        )
        if ready != was_ready:
            log.info(
                "Worker %s; identity=%s namespace=%s queue=%s",
                "READY: polling workflows and activities"
                if ready
                else "NOT READY: waiting for own Temporal pollers",
                identity,
                settings.temporal_namespace,
                settings.task_queue,
            )
            was_ready = ready
        await asyncio.sleep(5)


async def main():
    settings.validate_auth_configuration()
    HEALTH_FILE.unlink(missing_ok=True)
    write_health(False)
    log.info(
        "Starting worker: Temporal=%s namespace=%s task_queue=%s",
        settings.temporal_address,
        settings.temporal_namespace,
        settings.task_queue,
    )
    client = await connect_with_retry()
    identity = f"fliptype-worker-{socket.gethostname()}-{os.getpid()}"
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)
    with ThreadPoolExecutor(max_workers=8) as pool:
        worker = Worker(
            client,
            identity=identity,
            task_queue=settings.task_queue,
            workflows=[DynamicWorkflow, ScheduledWorkflow],
            activities=[
                *ACTIVITIES,
                review_status,
                execution_status,
                review_state,
                scheduled_payload,
            ],
            activity_executor=pool,
            max_concurrent_activities=8,
            graceful_shutdown_timeout=timedelta(seconds=25),
        )
        log.info(
            "Registered %s Activity implementations; workflow polling starting",
            len(ACTIVITIES) + 4,
        )
        running = asyncio.create_task(worker.run())
        checking = asyncio.create_task(monitor(worker, client, identity))
        stopping = asyncio.create_task(stop.wait())
        try:
            done, _ = await asyncio.wait(
                {running, stopping, checking}, return_when=asyncio.FIRST_COMPLETED
            )
            if checking in done:
                await checking
            if stopping in done:
                log.info("Worker shutdown requested")
                await worker.shutdown()
            await running
        finally:
            if not running.done():
                await worker.shutdown()
                with suppress(Exception, asyncio.CancelledError):
                    await running
            checking.cancel()
            stopping.cancel()
            write_health(False, identity=identity)
            with suppress(asyncio.CancelledError, Exception):
                await checking
            with suppress(asyncio.CancelledError):
                await stopping
            log.info("Worker stopped")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        asyncio.run(main())
    except Exception:
        log.exception(
            "Worker startup/runtime failure; the process will exit so Docker can restart it"
        )
        raise
