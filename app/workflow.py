import asyncio
from datetime import timedelta
from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import is_cancelled_exception

@workflow.defn(name="FlipTypeDynamicV1")
class DynamicWorkflow:
    def __init__(self):
        self.wake = False
        self.state = "starting"

    @workflow.signal
    def review_changed(self):
        self.wake = True

    @workflow.query
    def status(self) -> str:
        return self.state

    async def status_activity(self, id, status, **extra):
        await workflow.execute_activity("execution_status", {"execution_id": id, "status": status, **extra}, start_to_close_timeout=timedelta(seconds=30))

    @workflow.run
    async def run(self, payload: dict) -> dict:
        id = payload["execution_id"]
        steps = {}
        def value(ref):
            p = ref.split(".")
            return payload["inputs"][p[1]] if p[0] == "input" else steps[p[1]][p[2]]
        try:
            self.state = "running"
            await self.status_activity(id, self.state)
            for node in payload["plan"]["activities"]:
                args = {k: value(ref) for k, ref in node["inputs"].items()}
                output = await workflow.execute_activity(node["type"] + "@" + node["version"], {"execution_id": id, "node": node, "args": args}, start_to_close_timeout=timedelta(minutes=5), heartbeat_timeout=timedelta(seconds=120) if node["type"].startswith("document.extract_") else None, retry_policy=RetryPolicy(initial_interval=timedelta(seconds=1), maximum_attempts=3))
                steps[node["id"]] = output
                if node["type"] == "control.wait_for_review":
                    self.state = "waiting_review"
                    deadline = workflow.now() + timedelta(days=30)
                    while True:
                        self.wake = False
                        status = await workflow.execute_activity("review_status", output, start_to_close_timeout=timedelta(seconds=30))
                        if status == "approved":
                            break
                        if status == "rejected":
                            raise RuntimeError("Professional review rejected")
                        if workflow.now() >= deadline:
                            raise RuntimeError("Professional review timed out after 30 days")
                        try:
                            await workflow.wait_condition(lambda: self.wake, timeout=timedelta(hours=1))
                        except asyncio.TimeoutError:
                            pass
                    self.state = "running"
                    await self.status_activity(id, self.state)
            outputs = {k: value(ref) for k, ref in payload["plan"]["outputs"].items()}
            self.state = "completed"
            await self.status_activity(id, self.state, outputs=outputs)
            return outputs
        except (Exception, asyncio.CancelledError) as exc:
            if is_cancelled_exception(exc):
                self.state = "cancelled"
                await asyncio.shield(self.status_activity(id, self.state))
            else:
                self.state = "failed"
                await self.status_activity(id, self.state, error="Workflow failed; inspect authorized Temporal execution history")
            raise


@workflow.defn(name="FlipTypeScheduledV1")
class ScheduledWorkflow:
    @workflow.run
    async def run(self, schedule_id: str) -> dict:
        payload = await workflow.execute_activity("scheduled_payload", {"schedule_id": schedule_id, "workflow_id": workflow.info().workflow_id}, start_to_close_timeout=timedelta(seconds=30))
        return await workflow.execute_child_workflow(DynamicWorkflow.run, payload, id=payload["execution_id"])
