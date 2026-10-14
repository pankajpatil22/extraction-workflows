"""Actual Temporal server tests. Enable with RUN_TEMPORAL_TESTS=1."""
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4
import pytest
from temporalio import activity
from temporalio.client import Client
from temporalio.worker import Worker, Replayer
from temporalio.exceptions import CancelledError
from temporalio.client import WorkflowFailureError
from app.workflow import DynamicWorkflow
from app.activities import review_status, execution_status, ACTIVITIES
from app.db import Session, Record, put
from app.contracts import compile_definition

pytestmark = pytest.mark.skipif(os.getenv('RUN_TEMPORAL_TESTS') != '1', reason='Requires an explicitly enabled running Temporal server')

async def connect():
    return await Client.connect('localhost:7233')

def execution():
    with Session.begin() as s:
        return put(s,kind='execution',org='a',project='p',report='r',key=str(uuid4()),data={}).id

@pytest.mark.asyncio
async def test_retry_and_deterministic_replay():
    attempts=[]
    @activity.defn(name='document.load@1.0.0')
    async def flaky(payload:dict)->dict:
        attempts.append(activity.info().attempt)
        if activity.info().attempt < 3:
            raise RuntimeError('simulated transient outage')
        return {'document_id':payload['args']['document_id']}
    plan=compile_definition({'workflow_key':'retry','name':'retry','version':1,'activities':[{'id':'load','type':'document.load','inputs':{'document_id':'input.document_id'}}],'connections':[],'outputs':{'document_id':'steps.load.document_id'}})
    client=await connect(); queue='test-'+str(uuid4()); id=execution()
    async with Worker(client,task_queue=queue,workflows=[DynamicWorkflow],activities=[flaky,execution_status]):
        handle=await client.start_workflow(DynamicWorkflow.run,{'execution_id':id,'plan':plan,'inputs':{'document_id':'d'}},id=id,task_queue=queue)
        assert await asyncio.wait_for(handle.result(),20)=={'document_id':'d'}
        assert attempts==[1,2,3]
        await Replayer(workflows=[DynamicWorkflow]).replay_workflow(await handle.fetch_history())
    with Session() as s: assert s.get(Record,id).status=='completed'

async def wait_for_review(id):
    from sqlalchemy import select
    for _ in range(200):
        with Session() as s:
            rows=s.scalars(select(Record).where(Record.kind=='review')).all()
            if rows: return rows[0].id
        await asyncio.sleep(.05)
    raise AssertionError('No review created')

@pytest.mark.asyncio
@pytest.mark.parametrize('cancel',[False,True])
async def test_review_signal_resume_and_cancellation(cancel):
    id=execution()
    with Session.begin() as s:
        f=put(s,kind='fact',org='a',project='p',report='r',key='fact',status='pending',data={})
        fid=f.id
    plan=compile_definition({'workflow_key':'review','name':'review','version':1,'input_schema':{'type':'object','properties':{'fact_ids':{'type':'array'}},'required':['fact_ids']},'activities':[{'id':'review','type':'control.wait_for_review','inputs':{'fact_ids':'input.fact_ids'}}],'connections':[],'outputs':{'review_id':'steps.review.review_id'}})
    client=await connect(); queue='test-'+str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        async with Worker(client,task_queue=queue,workflows=[DynamicWorkflow],activities=[next(a for a in ACTIVITIES if getattr(a,'__temporal_activity_definition').name=='control.wait_for_review@1.0.0'),review_status,execution_status],activity_executor=pool):
            handle=await client.start_workflow(DynamicWorkflow.run,{'execution_id':id,'plan':plan,'inputs':{'fact_ids':[fid]}},id=id,task_queue=queue)
            rid=await wait_for_review(id)
            if cancel:
                await handle.cancel()
                with pytest.raises(WorkflowFailureError) as error:
                    await asyncio.wait_for(handle.result(),10)
                assert isinstance(error.value.cause, CancelledError)
            else:
                # A signal alone cannot authorize approval.
                await handle.signal('review_changed')
                await asyncio.sleep(.1)
                assert await handle.query('status')=='waiting_review'
                with Session.begin() as s: s.get(Record,rid).status='approved'
                await handle.signal('review_changed')
                assert await asyncio.wait_for(handle.result(),10)=={'review_id':rid}
    with Session() as s: assert s.get(Record,id).status==('cancelled' if cancel else 'completed')

@pytest.mark.asyncio
async def test_cancellation_during_inflight_activity():
    started=asyncio.Event()
    @activity.defn(name='document.load@1.0.0')
    async def slow(payload:dict)->dict:
        started.set()
        await asyncio.sleep(60)
        return {'document_id':'d'}
    plan=compile_definition({'workflow_key':'cancel-active','name':'cancel-active','version':1,'activities':[{'id':'load','type':'document.load','inputs':{'document_id':'input.document_id'}}],'connections':[],'outputs':{'document_id':'steps.load.document_id'}})
    client=await connect();queue='test-'+str(uuid4());id=execution()
    async with Worker(client,task_queue=queue,workflows=[DynamicWorkflow],activities=[slow,execution_status]):
        h=await client.start_workflow(DynamicWorkflow.run,{'execution_id':id,'plan':plan,'inputs':{'document_id':'d'}},id=id,task_queue=queue)
        await asyncio.wait_for(started.wait(),10)
        await h.cancel()
        with pytest.raises(WorkflowFailureError):await asyncio.wait_for(h.result(),10)
    with Session() as s:assert s.get(Record,id).status=='cancelled'

@pytest.mark.asyncio
async def test_cancel_requested_reconciles_already_completed_execution():
    from app.dispatch import dispatch_once
    @activity.defn(name='document.load@1.0.0')
    async def load(payload:dict)->dict:return {'document_id':'d'}
    plan=compile_definition({'workflow_key':'complete-race','name':'complete-race','version':1,'activities':[{'id':'load','type':'document.load','inputs':{'document_id':'input.document_id'}}],'connections':[],'outputs':{'document_id':'steps.load.document_id'}})
    client=await connect();queue='test-'+str(uuid4());id=execution()
    async with Worker(client,task_queue=queue,workflows=[DynamicWorkflow],activities=[load,execution_status]):
        h=await client.start_workflow(DynamicWorkflow.run,{'execution_id':id,'plan':plan,'inputs':{'document_id':'d'}},id=id,task_queue=queue)
        await asyncio.wait_for(h.result(),10)
    with Session.begin() as s:s.get(Record,id).status='cancel_requested'
    await dispatch_once(client)
    with Session() as s:assert s.get(Record,id).status=='completed'
