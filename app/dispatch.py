"""Recoverable DB-backed execution intent dispatcher. Safe to run in multiple API replicas."""
import asyncio
import logging
from sqlalchemy import select
from temporalio.client import Client
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from .config import settings
from .db import Session, Record

log = logging.getLogger(__name__)

async def dispatch_once(client):
    with Session() as s:
        pending = s.scalars(select(Record).where(Record.kind == "execution", Record.status.in_(["queued", "dispatching", "cancel_requested"]))).all()
    for e in pending:
        handle = client.get_workflow_handle(e.id)
        if e.status == "cancel_requested":
            from temporalio.service import RPCError, RPCStatusCode
            from temporalio.client import WorkflowExecutionStatus
            try:
                await handle.cancel()
                description = await handle.describe()
                final = {WorkflowExecutionStatus.COMPLETED: "completed", WorkflowExecutionStatus.FAILED: "failed", WorkflowExecutionStatus.CANCELED: "cancelled", WorkflowExecutionStatus.TERMINATED: "cancelled", WorkflowExecutionStatus.TIMED_OUT: "failed"}.get(description.status)
            except RPCError as exc:
                if exc.status != RPCStatusCode.NOT_FOUND:
                    raise
                final = "cancelled"
            if final:
                with Session.begin() as s:
                    current = s.get(Record, e.id, with_for_update=True)
                    if current.status == "cancel_requested":
                        current.status = final
            continue
        with Session.begin() as s:
            current = s.get(Record, e.id, with_for_update=True)
            if current.status not in {"queued", "dispatching"}:
                continue
            current.status = "dispatching"
        try:
            await client.start_workflow("FlipTypeDynamicV1", {"execution_id": e.id, "plan": e.data["plan"], "inputs": e.data["inputs"]}, id=e.id, task_queue=settings.task_queue, id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE)
        except WorkflowAlreadyStartedError:
            pass
        with Session.begin() as s:
            # Conditional update avoids overwriting running/completed worker state.
            from sqlalchemy import update
            s.execute(update(Record).where(Record.id == e.id, Record.status == "dispatching").values(status="submitted"))

async def deliver_reviews(client):
    from temporalio.service import RPCError, RPCStatusCode
    with Session() as s:
        decisions = s.scalars(select(Record).where(Record.kind == "review", Record.status.in_(["approved", "rejected", "correction_requested"]))).all()
    for r in decisions:
        if r.data.get("protocol")==2 or r.data.get("signal_delivered"):
            continue
        try:
            await client.get_workflow_handle(r.data["execution_id"]).signal("review_changed")
        except RPCError as exc:
            if exc.status != RPCStatusCode.NOT_FOUND:
                continue
        with Session.begin() as s:
            current = s.get(Record, r.id)
            if current.status == r.status:
                current.data = {**current.data, "signal_delivered": True}

async def deliver_outbox(client):
    from .db import OutboxEvent
    with Session() as s:
        pending=s.scalars(select(OutboxEvent).where(OutboxEvent.status=='pending')).all()
    for event in pending:
        try:
            await client.get_workflow_handle(event.execution_id).signal('review_changed')
        except Exception:
            with Session.begin() as s:
                current=s.get(OutboxEvent,event.id);current.attempts+=1
            continue
        with Session.begin() as s:
            current=s.get(OutboxEvent,event.id);current.status='delivered';current.attempts+=1

async def loop():
    while True:
        try:
            client = await Client.connect(settings.temporal_address, namespace=settings.temporal_namespace)
            while True:
                await dispatch_once(client)
                await deliver_reviews(client)
                await deliver_outbox(client)
                from .schedules import reconcile
                await reconcile(client)
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Temporal dispatch unavailable (%s); persisted intents will retry", type(exc).__name__)
            await asyncio.sleep(3)
