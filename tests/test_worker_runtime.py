from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
import json
import pytest
from temporalio.api.workflowservice.v1 import DescribeTaskQueueResponse
from temporalio.api.taskqueue.v1 import PollerInfo
from google.protobuf.timestamp_pb2 import Timestamp
from app import runtime, worker_health
from app.worker import connect_with_retry


def poller(age=0):
    timestamp = Timestamp()
    timestamp.FromDatetime(datetime.now(timezone.utc) - timedelta(seconds=age))
    return PollerInfo(identity="worker-test", last_access_time=timestamp)


def client(workflows, activities):
    return SimpleNamespace(
        service_client=SimpleNamespace(check_health=AsyncMock(return_value=True)),
        workflow_service=SimpleNamespace(
            describe_task_queue=AsyncMock(
                side_effect=[
                    DescribeTaskQueueResponse(pollers=workflows),
                    DescribeTaskQueueResponse(pollers=activities),
                ]
            )
        ),
    )


@pytest.mark.asyncio
async def test_actual_poller_readiness_requires_both_queue_types():
    assert (await runtime.worker_status(client([poller()], [poller()])))["ready"]
    missing = await runtime.worker_status(client([poller()], []))
    assert not missing["ready"] and missing["temporal_serving"]
    stale = await runtime.worker_status(client([poller(300)], [poller(300)]))
    assert not stale["ready"]


@pytest.mark.asyncio
async def test_unavailable_temporal_does_not_leak_exception_payload():
    c = client([], [])
    c.service_client.check_health.side_effect = RuntimeError(
        "secret connection material"
    )
    state = await runtime.worker_status(c)
    assert not state["ready"] and not state["temporal_serving"]
    assert "secret" not in json.dumps(state)


@pytest.mark.asyncio
async def test_worker_connection_retries_readiness_and_then_connects():
    c = client([], [])
    connect = AsyncMock(side_effect=[OSError("not started"), c])
    sleep = AsyncMock()
    assert await connect_with_retry(connect=connect, sleep=sleep, attempts=2) is c
    assert connect.await_count == 2 and sleep.await_count == 1


@pytest.mark.asyncio
async def test_worker_connection_failure_is_bounded():
    with pytest.raises(RuntimeError, match="could not connect"):
        await connect_with_retry(
            connect=AsyncMock(side_effect=OSError()), sleep=AsyncMock(), attempts=2
        )


def test_worker_health_rejects_missing_stale_and_unready_files(monkeypatch, tmp_path):
    monkeypatch.setattr(worker_health, "HEALTH_FILE", tmp_path / "health.json")
    assert not worker_health.healthy()
    worker_health.write_health(True, identity="test")
    assert worker_health.healthy()
    worker_health.write_health(False)
    assert not worker_health.healthy()
    worker_health.HEALTH_FILE.write_text(json.dumps({"ready": True, "timestamp": 0}))
    assert not worker_health.healthy()
    worker_health.HEALTH_FILE.write_text("broken")
    assert not worker_health.healthy()


def test_api_readiness_reports_missing_worker_and_diagnostics_are_authenticated(
    client, auth, monkeypatch
):
    status = {
        "ready": False,
        "temporal_serving": True,
        "message": "No workers",
        "namespace": "default",
        "task_queue": "fliptype-v1",
    }
    monkeypatch.setattr(runtime, "worker_status", AsyncMock(return_value=status))
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["detail"]["task_queue"] == "fliptype-v1"
    assert client.get("/api/v1/runtime/worker").status_code == 401
    assert client.get("/api/v1/runtime/worker", headers=auth).json() == status
