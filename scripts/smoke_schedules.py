"""Live schedule CRUD, reconciliation and scheduled child-workflow smoke test."""
import asyncio
import time
from uuid import uuid4
import httpx
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode
from sqlalchemy import select
from app.config import settings
from app.db import Session, Record

async def run(token, document_id):
    headers={'Authorization':'Bearer '+token}
    with httpx.Client(base_url='http://localhost:8000',headers=headers,timeout=30) as c:
        def post(path,body=None):
            r=c.post('/api/v1'+path,json=body); r.raise_for_status(); return r.json()
        key='schedule-smoke-'+str(uuid4())
        definition={'workflow_key':key,'name':'Schedule load smoke','version':1,'activities':[{'id':'load','type':'document.load','inputs':{'document_id':'input.document_id'}}],'connections':[],'outputs':{'document_id':'steps.load.document_id'}}
        w=post('/workflows',{'key':key,'version':1,'data':definition})
        post('/workflows/'+w['id']+'/publish')
        body={'workflow_id':w['id'],'project_id':'project-demo','report_id':'report-demo','cron':'0 0 * * *','timezone':'UTC','inputs':{'document_id':document_id},'overlap_policy':'SKIP'}
        r=post('/schedules',body); sid=r['id']
        client=await Client.connect(settings.temporal_address)
        handle=client.get_schedule_handle(sid)
        async def synced():
            for _ in range(100):
                schedules=c.get('/api/v1/schedules').json()
                current=next(x for x in schedules if x['id']==sid)
                if current['data'].get('applied'):
                    return
                if current['data'].get('sync_error'):
                    raise AssertionError(current['data']['sync_error'])
                await asyncio.sleep(.1)
            raise AssertionError('Schedule did not synchronize')
        await synced()
        await handle.trigger()
        eid=None
        for _ in range(200):
            with Session() as s:
                for e in s.scalars(select(Record).where(Record.kind=='execution')).all():
                    if e.data.get('schedule_id')==sid:
                        eid=e.id
                        if e.status=='completed': break
                else:
                    await asyncio.sleep(.1)
                    continue
                assert e.data['outputs']['document_id']==document_id
                break
        else: raise AssertionError('Scheduled workflow did not complete')
        post('/schedules/'+sid+'/pause'); await synced()
        assert (await handle.describe()).schedule.state.paused
        post('/schedules/'+sid+'/resume'); await synced()
        assert not (await handle.describe()).schedule.state.paused
        body['cron']='0 1 * * *'
        update=c.put('/api/v1/schedules/'+sid,json=body);update.raise_for_status();await synced()
        deleted=c.delete('/api/v1/schedules/'+sid); deleted.raise_for_status()
        for _ in range(100):
            try: await handle.describe()
            except RPCError as exc:
                assert exc.status==RPCStatusCode.NOT_FOUND
                print({'schedule_id':sid,'execution_id':eid,'schedule_checks':'create, trigger, execute, pause, resume, update, delete passed'})
                return
            await asyncio.sleep(.1)
        raise AssertionError('Schedule not deleted')
