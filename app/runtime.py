"""Operational checks against actual Temporal pollers; never infer work from a PID."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from temporalio.client import Client
from temporalio.api.workflowservice.v1 import DescribeTaskQueueRequest
from temporalio.api.taskqueue.v1 import TaskQueue
from temporalio.api.enums.v1 import TaskQueueType
from .config import settings

POLLER_MAX_AGE = 120


async def worker_status(client=None):
    base = {
        "namespace": settings.temporal_namespace,
        "task_queue": settings.task_queue,
        "temporal_address": settings.temporal_address,
        "poller_max_age_seconds": POLLER_MAX_AGE,
    }
    try:
        client = client or await asyncio.wait_for(
            Client.connect(
                settings.temporal_address, namespace=settings.temporal_namespace
            ),
            timeout=5,
        )
        if not await client.service_client.check_health(timeout=timedelta(seconds=3)):
            raise RuntimeError("Temporal is not serving")
        now = datetime.now(timezone.utc)

        async def describe(kind):
            response = await client.workflow_service.describe_task_queue(
                DescribeTaskQueueRequest(
                    namespace=settings.temporal_namespace,
                    task_queue=TaskQueue(name=settings.task_queue),
                    task_queue_type=kind,
                ),
                timeout=timedelta(seconds=3),
            )
            return [
                {
                    "identity": p.identity,
                    "last_seen": p.last_access_time.ToDatetime(
                        tzinfo=timezone.utc
                    ).isoformat(),
                }
                for p in response.pollers
                if -5
                <= (
                    now - p.last_access_time.ToDatetime(tzinfo=timezone.utc)
                ).total_seconds()
                <= POLLER_MAX_AGE
            ]

        workflows, activities = await asyncio.gather(
            describe(TaskQueueType.TASK_QUEUE_TYPE_WORKFLOW),
            describe(TaskQueueType.TASK_QUEUE_TYPE_ACTIVITY),
        )
        ready = bool(workflows and activities)
        return {
            **base,
            "ready": ready,
            "temporal_serving": True,
            "workflow_pollers": workflows,
            "activity_pollers": activities,
            "message": "Workflow and activity pollers detected"
            if ready
            else "No recent workflow/activity worker pollers on the configured queue. Start or inspect the worker service; existing executions remain queued.",
        }
    except (Exception,) as exc:
        return {
            **base,
            "ready": False,
            "temporal_serving": False,
            "workflow_pollers": [],
            "activity_pollers": [],
            "message": "Cannot reach the configured Temporal service",
            "error_type": type(exc).__name__,
            "rpc_status": getattr(getattr(exc, "status", None), "name", None),
        }


async def check():
    status = await worker_status()
    print(json.dumps(status, indent=2))
    return 0 if status["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(check()))
