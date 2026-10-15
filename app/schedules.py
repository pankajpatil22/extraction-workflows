import hashlib
import json
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from jsonschema import validate
from temporalio import activity, workflow
from temporalio.client import Schedule, ScheduleSpec, ScheduleActionStartWorkflow, SchedulePolicy, ScheduleState, ScheduleOverlapPolicy, ScheduleUpdate, ScheduleAlreadyRunningError
from temporalio.service import RPCError, RPCStatusCode
from temporalio.exceptions import ApplicationError
from datetime import timedelta
from .config import settings
from .db import Session, Record, put, get_record, serialize
from .security import identity, Identity, admin, scope, access

router = APIRouter(prefix='/api/v1/schedules')

class ScheduleBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    workflow_id: str
    binding_id: str | None = None
    project_id: str
    report_id: str
    cron: str = Field(min_length=9, max_length=100)
    timezone: str = 'UTC'
    inputs: dict
    overlap_policy: str = 'SKIP'
    enabled: bool = True


def checked(body, u, s):
    admin(u)
    scope(u, body.project_id, body.report_id)
    try:
        ZoneInfo(body.timezone)
    except ZoneInfoNotFoundError:
        raise ValueError('Unknown timezone')
    if len(body.cron.split()) != 5:
        raise ValueError('Use a five-field cron expression')
    if body.overlap_policy not in {'SKIP','BUFFER_ONE','CANCEL_OTHER'}:
        raise ValueError('Unsupported overlap policy')
    w = get_record(s, body.workflow_id, 'workflow')
    access(u, w)
    if w.status != 'published':
        raise ValueError('Schedules require published workflow versions')
    validate(body.inputs, w.data['input_schema'])
    if w.data.get('schema_version')==2:
        from .domain import report,fetch,readiness,validate_compatibility
        if not body.binding_id:raise ValueError('Configured workflows require an explicitly pinned binding revision')
        binding=fetch(s,body.binding_id,u,'binding')
        if binding.data['workflow_id']!=w.id:raise ValueError('Schedule binding/workflow mismatch')
        action=get_record(s,binding.data['action_record_id'],'action')
        r=report(s,body.report_id,u)
        validate_compatibility(s,w,action,u.org,binding.data.get('source_rule_id'))
        state=readiness(s,r,action,binding,body.inputs.get('document_id'))
        if not state['ready']:raise ValueError('Schedule prerequisites are not ready: '+', '.join(state['disabled_reasons']))
    if 'document_id' in body.inputs:
        d = get_record(s, body.inputs['document_id'], 'document')
        access(u, d)
        if (d.project,d.report) != (body.project_id,body.report_id):
            raise ValueError('Scheduled document scope mismatch')
    return body.model_dump()

@router.post('', status_code=202)
def create(body: ScheduleBody, u: Identity = Depends(identity)):
    with Session.begin() as s:
        data = checked(body,u,s)
        r = put(s, kind='schedule',org=u.org,project=body.project_id,report=body.report_id,key=str(uuid4()),status='active' if body.enabled else 'paused',data={**data,'actor':u.sub})
        put(s,kind='audit',org=u.org,project=r.project,report=r.report,key=str(uuid4()),data={'actor':u.sub,'action':'manage_schedule','record_id':r.id})
        return serialize(r)

@router.get('')
def list_schedules(u: Identity = Depends(identity)):
    admin(u)
    with Session() as s:
        return [serialize(r) for r in s.scalars(select(Record).where(Record.kind=='schedule', Record.org==u.org, Record.status!='deleted')).all()]

@router.put('/{id}', status_code=202)
def revise(id: str,body: ScheduleBody,u: Identity = Depends(identity)):
    with Session.begin() as s:
        r = get_record(s,id,'schedule'); access(u,r)
        data = checked(body,u,s)
        if (r.project,r.report)!=(body.project_id,body.report_id):
            raise ValueError('Cannot change schedule scope')
        r.data={**data,'actor':u.sub}
        r.status='active' if body.enabled else 'paused'
        put(s,kind='audit',org=u.org,project=r.project,report=r.report,key=str(uuid4()),data={'actor':u.sub,'action':'manage_schedule','record_id':r.id})
        return serialize(r)


def set_state(id,u,status):
    admin(u)
    with Session.begin() as s:
        r=get_record(s,id,'schedule'); access(u,r)
        r.status=status
        r.data={**r.data,'applied':None}
        put(s,kind='audit',org=u.org,project=r.project,report=r.report,key=str(uuid4()),data={'actor':u.sub,'action':'manage_schedule','record_id':r.id})
        return serialize(r)

@router.post('/{id}/pause', status_code=202)
def pause(id:str,u:Identity=Depends(identity)): return set_state(id,u,'paused')

@router.post('/{id}/resume', status_code=202)
def resume(id:str,u:Identity=Depends(identity)): return set_state(id,u,'active')

@router.delete('/{id}', status_code=202)
def delete(id:str,u:Identity=Depends(identity)): return set_state(id,u,'deleted')


def fingerprint(r):
    return hashlib.sha256(json.dumps({'status':r.status,'data':{k:v for k,v in r.data.items() if k not in {'applied','sync_error'}}},sort_keys=True).encode()).hexdigest()

async def reconcile(client):
    with Session() as s:
        records=s.scalars(select(Record).where(Record.kind=='schedule')).all()
    for r in records:
        desired=fingerprint(r)
        if r.data.get('applied')==desired:
            continue
        handle=client.get_schedule_handle(r.id)
        try:
            if r.status=='deleted':
                try: await handle.delete()
                except RPCError as exc:
                    if exc.status!=RPCStatusCode.NOT_FOUND: raise
            else:
                d=r.data
                schedule=Schedule(action=ScheduleActionStartWorkflow('FlipTypeScheduledV1',r.id,id='schedule-'+r.id,task_queue=settings.task_queue),spec=ScheduleSpec(cron_expressions=[d['cron']],time_zone_name=d['timezone']),policy=SchedulePolicy(overlap=ScheduleOverlapPolicy[d['overlap_policy']],catchup_window=timedelta(minutes=5)),state=ScheduleState(paused=r.status!='active'))
                try:
                    await client.create_schedule(r.id,schedule)
                except ScheduleAlreadyRunningError:
                    await handle.update(lambda _:ScheduleUpdate(schedule=schedule))
            with Session.begin() as s:
                current=s.get(Record,r.id)
                if fingerprint(current)==desired:
                    current.data={**current.data,'applied':desired,'sync_error':None}
        except RPCError as exc:
            with Session.begin() as s:
                current=s.get(Record,r.id)
                current.data={**current.data,'sync_error':f'Temporal RPC status {exc.status.name}'}

@activity.defn
async def scheduled_payload(args:dict)->dict:
    with Session.begin() as s:
        schedule=get_record(s,args['schedule_id'],'schedule')
        if schedule.status!='active':
            raise ApplicationError('Schedule is inactive',non_retryable=True)
        w=get_record(s,schedule.data['workflow_id'],'workflow')
        if w.org!=schedule.org or w.status!='published':
            raise ApplicationError('Invalid published workflow',non_retryable=True)
        if w.data.get('schema_version')==2:
            from .domain import report,pin_execution,digest
            from .security import Identity
            u=Identity(sub='schedule:'+schedule.data['actor'],org=schedule.org,role='platform_admin')
            r=report(s,schedule.report,u,lock=True)
            b=get_record(s,schedule.data['binding_id'],'binding')
            a=get_record(s,b.data['action_record_id'],'action')
            previous=s.scalar(select(Record).where(Record.kind=='execution',Record.org==schedule.org,Record.project==schedule.project,Record.report==schedule.report,Record.key==digest({'idempotency_key':args['workflow_id']})))
            if previous:e=previous
            else:
                try:e=pin_execution(s,r,a,b,w,schedule.data['inputs'],u,args['workflow_id'])
                except HTTPException as exc:raise ApplicationError('Scheduled sources or approval prerequisites are not ready',non_retryable=True) from None
                e.status='scheduled';e.data={**e.data,'schedule_id':schedule.id}
            return {'execution_id':e.id,'plan':e.data['plan'],'inputs':e.data['inputs']}
        key=hashlib.sha256(args['workflow_id'].encode()).hexdigest()
        e=put(s,kind='execution',org=schedule.org,project=schedule.project,report=schedule.report,key=key,status='scheduled',data={'workflow_id':w.id,'plan':w.data,'inputs':schedule.data['inputs'],'schedule_id':schedule.id,'actor':schedule.data['actor']})
        return {'execution_id':e.id,'plan':e.data['plan'],'inputs':e.data['inputs']}

# Workflow class lives in workflow.py to keep database/provider imports outside the sandbox.
