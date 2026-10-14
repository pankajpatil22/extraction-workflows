import asyncio
import time
from uuid import uuid4
import httpx
from temporalio.client import Client, WorkflowExecutionStatus
from app.config import settings

def run(token, fact_ids):
    with httpx.Client(base_url='http://localhost:8000',headers={'Authorization':'Bearer '+token},timeout=30) as c:
        def post(path,body=None,**kwargs):
            r=c.post('/api/v1'+path,json=body,**kwargs);r.raise_for_status();return r.json()
        key='cancel-smoke-'+str(uuid4())
        plan={'workflow_key':key,'name':'Cancellation smoke','version':1,'input_schema':{'type':'object','properties':{'fact_ids':{'type':'array','items':{'type':'string'}}},'required':['fact_ids'],'additionalProperties':False},'activities':[{'id':'review','type':'control.wait_for_review','inputs':{'fact_ids':'input.fact_ids'}}],'connections':[],'outputs':{'review_id':'steps.review.review_id'}}
        w=post('/workflows',{'key':key,'version':1,'data':plan});post('/workflows/'+w['id']+'/publish')
        e=post('/workflows/'+w['id']+'/execute',{'project_id':'project-demo','report_id':'report-demo','inputs':{'fact_ids':fact_ids}},headers={'Idempotency-Key':str(uuid4())})
        for _ in range(100):
            r=c.get('/api/v1/executions/'+e['id']);r.raise_for_status()
            if r.json()['status']=='waiting_review':break
            time.sleep(.1)
        else:raise AssertionError('Review did not begin')
        post('/executions/'+e['id']+'/cancel')
        for _ in range(100):
            state=c.get('/api/v1/executions/'+e['id']).json()['status']
            if state=='cancelled':break
            time.sleep(.1)
        else:raise AssertionError('Cancellation did not persist')
        async def verify():
            client=await Client.connect(settings.temporal_address,namespace=settings.temporal_namespace)
            description=await client.get_workflow_handle(e['id']).describe()
            assert description.status==WorkflowExecutionStatus.CANCELED
        asyncio.run(verify())
        print({'execution_id':e['id'],'cancellation':'REST, dispatcher, Temporal, and database agree'})
