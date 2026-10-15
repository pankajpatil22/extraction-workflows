import asyncio
from datetime import timedelta
from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import is_cancelled_exception
from .plan import reference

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
        if payload["plan"].get("schema_version",1)==2:
            return await self.run_v2(payload)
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
                    signal_only = workflow.patched("signal-driven-review-v1")
                    deadline = None if signal_only else workflow.now() + timedelta(days=30)
                    while True:
                        self.wake = False
                        status = await workflow.execute_activity("review_status", output, start_to_close_timeout=timedelta(seconds=30))
                        if status == "approved":
                            break
                        if status == "rejected":
                            raise RuntimeError("Professional review rejected")
                        if deadline is not None and workflow.now() >= deadline:
                            raise RuntimeError("Professional review timed out after 30 days")
                        try:
                            await workflow.wait_condition(lambda: self.wake, timeout=None if signal_only else timedelta(hours=1))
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


    async def run_v2(self, payload):
        """Input-versioned extension: old v1 histories retain their original command path."""
        id=payload['execution_id'];plan=payload['plan'];steps={}
        nodes={n['id']:n for n in plan['activities']}
        target_ids={c['to'] for c in plan['connections']}
        current=next(n for n in nodes if n not in target_ids)
        try:
            while current:
                node=nodes[current]
                self.state='running'
                await self.status_activity(id,self.state,current_node=current)
                args={k:reference(ref,payload['inputs'],steps) for k,ref in node['inputs'].items()}
                output=await workflow.execute_activity(node['type']+'@'+node['version'],{'execution_id':id,'node':node,'args':args},start_to_close_timeout=timedelta(minutes=5),retry_policy=RetryPolicy(initial_interval=timedelta(seconds=1),maximum_attempts=3))
                if node['type']=='control.wait_for_review':
                    self.state='waiting_review'
                    signal_driven=workflow.patched('signal-driven-review-v1')
                    seconds=node['config'].get('deadline_seconds') if signal_driven else node['config'].get('deadline_seconds',2592000)
                    deadline=workflow.now()+timedelta(seconds=seconds) if seconds is not None else None
                    while True:
                        self.wake=False
                        decision=await workflow.execute_activity('review_state',{'review_id':output['review_id']},start_to_close_timeout=timedelta(seconds=30))
                        if decision['status']=='approved':
                            output={**output,'fact_ids':decision['fact_ids']};break
                        if decision['status'] in {'rejected','cancelled','expired'}:raise RuntimeError('Review did not approve the evidence')
                        remaining=deadline-workflow.now() if deadline is not None else None
                        if remaining is not None and remaining.total_seconds()<=0:raise RuntimeError('Professional review deadline exceeded')
                        timeout=remaining if signal_driven else min(remaining,timedelta(hours=1))
                        try:await workflow.wait_condition(lambda:self.wake,timeout=timeout)
                        except asyncio.TimeoutError:pass
                steps[current]=output
                edges=[c for c in plan['connections'] if c['from']==current]
                if node['type']=='control.condition':
                    edges=[c for c in edges if c['when']==output['matched']]
                current=edges[0]['to'] if edges else None
            outputs={k:reference(ref,payload['inputs'],steps) for k,ref in plan['outputs'].items()}
            self.state='completed';await self.status_activity(id,self.state,outputs=outputs)
            return outputs
        except (Exception,asyncio.CancelledError) as exc:
            self.state='cancelled' if is_cancelled_exception(exc) else 'failed'
            await asyncio.shield(self.status_activity(id,self.state,error=None if self.state=='cancelled' else 'Configured workflow failed; inspect evidence coverage, review, and authorized execution history'))
            raise


@workflow.defn(name="FlipTypeScheduledV1")
class ScheduledWorkflow:
    @workflow.run
    async def run(self, schedule_id: str) -> dict:
        options = {'retry_policy':RetryPolicy(maximum_attempts=3)} if workflow.patched('bounded-schedule-load-v2') else {}
        payload = await workflow.execute_activity("scheduled_payload", {"schedule_id": schedule_id, "workflow_id": workflow.info().workflow_id}, start_to_close_timeout=timedelta(seconds=30), **options)
        return await workflow.execute_child_workflow(DynamicWorkflow.run, payload, id=payload["execution_id"])
