import io
import hashlib
import pytest
from app.db import Session, put, Record
from app.activities import resolve, run_operation
from app.main import Decision, review_fact
from app.security import Identity
from app.storage import storage
from scripts.build_examples import PROMPT, LABELS, definition
from tests.conftest import token


def seed(kind, **kwargs):
    with Session.begin() as s:
        r=put(s,kind=kind,org=kwargs.pop('org','a'),project=kwargs.pop('project','p'),report=kwargs.pop('report','r'),key=kwargs.pop('key','seed'),data=kwargs.pop('data',{}),**kwargs)
        return r.id


def test_auth_and_tenant_isolation(client, auth):
    id=seed('fact',org='b',data={'value':42})
    assert client.get('/api/v1/facts',headers=auth).json()==[]
    assert client.post(f'/api/v1/facts/{id}/review',headers=auth,json={'decision':'approved'}).status_code==404
    professional={'Authorization':'Bearer '+token(role='professional')}
    assert client.post('/api/v1/prompts',headers=professional,json=PROMPT).status_code==403
    assert client.get('/api/v1/facts').status_code in {401,403}
    bad={'Authorization':'Bearer '+token(role='professional',reports=['other'])}
    own=seed('fact',key='own')
    assert client.post(f'/api/v1/facts/{own}/review',headers=bad,json={'decision':'approved'}).status_code==403


def test_graph_publish_immutable_and_execution_idempotency(client,auth):
    p=client.post('/api/v1/prompts',headers=auth,json=PROMPT).json()
    assert client.post(f"/api/v1/prompts/{p['id']}/publish",headers=auth).status_code==200
    data={'key':'building-permit-analysis','version':1,'data':definition(p['id'])}
    w=client.post('/api/v1/workflows',headers=auth,json=data).json()
    assert client.post(f"/api/v1/workflows/{w['id']}/publish",headers=auth).status_code==200
    assert client.put(f"/api/v1/workflows/{w['id']}",headers=auth,json=data).status_code==409
    d=seed('document')
    body={'project_id':'p','report_id':'r','inputs':{'document_id':d}}
    h={**auth,'Idempotency-Key':'same-request'}
    a=client.post(f"/api/v1/workflows/{w['id']}/execute",headers=h,json=body)
    b=client.post(f"/api/v1/workflows/{w['id']}/execute",headers=h,json=body)
    assert a.status_code==b.status_code==202
    assert a.json()['id']==b.json()['id']
    other=seed('document',key='other')
    body['inputs']['document_id']=other
    assert client.post(f"/api/v1/workflows/{w['id']}/execute",headers=h,json=body).status_code==409
    assert client.post(f"/api/v1/executions/{a.json()['id']}/cancel",headers=auth).json()['status']=='cancelled'


def test_upload_limits_registration_and_path_security(client,auth):
    r=client.post('/api/v1/documents/upload',headers=auth,data={'project_id':'p','report_id':'r'},files={'file':('evil.pdf',b'not a PDF','application/pdf')})
    assert r.status_code==422
    assert client.post('/api/v1/documents/register',headers=auth,json={'project_id':'p','report_id':'r','storage_key':'b/private.pdf','format':'pdf','checksum':'0'*64}).status_code==422
    with pytest.raises(ValueError): storage.read('a/../../etc/passwd')


def test_resolution_preserves_conflicts_and_review(client,auth):
    for i,(year,status) in enumerate([(1987,'approved'),(1990,'approved'),(2000,'pending')]):
        seed('fact',key=str(i),status=status,data={'value':year,'labels':['site.year'],'document_id':'d','location':{'page':1},'evidence':str(year)})
    with Session() as s:
        e=Record(org='a',project='p',report='r')
        for policy in ['approved_only','latest_approved','include_pending','require_review']:
            r=resolve(s,e,['site.year','missing'],policy)
            assert r['conflicts'] and r['missing_labels']==['missing']
            assert 'site.year' not in r['facts']


def test_rule_facts_labels_review_prompt_and_save(client,auth,monkeypatch):
    import pymupdf
    import app.activities as activities
    monkeypatch.setattr(activities.activity,'heartbeat',lambda *args:None)
    for label in LABELS:
        assert client.post('/api/v1/labels',headers=auth,json=label).status_code==201
    p=client.post('/api/v1/prompts',headers=auth,json=PROMPT).json()
    client.post(f"/api/v1/prompts/{p['id']}/publish",headers=auth)
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72,72),'Construction Year: 1987\nCurrent Use: warehouse')
        content=pdf.tobytes()
    d=client.post('/api/v1/documents/upload',headers=auth,data={'project_id':'p','report_id':'r'},files={'file':('permit.pdf',content,'application/pdf')}).json()
    eid=seed('execution',data={})
    plan=definition(p['id'])
    steps={}
    with Session.begin() as s:
        e=s.get(Record,eid)
        for node in plan['activities']:
            args={}
            for k,ref in node['inputs'].items():
                parts=ref.split('.')
                args[k]=d['id'] if parts[0]=='input' else steps[parts[1]][parts[2]]
            out=run_operation(s,e,node,args)
            steps[node['id']]=out
            if node['type']=='control.wait_for_review':
                review=s.get(Record,out['review_id'])
                assert review.status=='pending'
                for fid in review.data['fact_ids']:
                    review_fact(s,s.get(Record,fid),Decision(decision='approved'),Identity(sub='ep',org='a',role='professional',projects=['p'],reports=['r']))
                review.status='approved'
        result=s.get(Record,steps['save']['result_id'])
        assert result.status=='draft'
        assert len(result.data['input_fact_ids'])==2
        assert '1987' in result.data['output']['narrative']
        assert 'warehouse' in result.data['output']['narrative']

def test_missing_labels_prevent_provider_call(client,auth,monkeypatch):
    from app.ai import provider
    monkeypatch.setattr(provider,'generate',lambda *args: pytest.fail('AI must not run with missing required labels'))
    p=client.post('/api/v1/prompts',headers=auth,json=PROMPT).json()
    client.post(f"/api/v1/prompts/{p['id']}/publish",headers=auth)
    eid=seed('execution')
    rid=seed('resolution',data={'facts':{},'missing_labels':['site.current_use'],'conflicts':[]})
    with Session.begin() as s:
        with pytest.raises(ValueError,match='Missing required label'):
            run_operation(s,s.get(Record,eid),{'id':'generate','type':'ai.execute_prompt','config':{'prompt_id':p['id']}},{'resolution_id':rid})


def test_side_effect_activity_result_is_idempotent(monkeypatch):
    from sqlalchemy import select,func
    from app.activities import execute
    eid=seed('execution',status='running')
    did=seed('document')
    payload={'execution_id':eid,'node':{'id':'load','type':'document.load','config':{}},'args':{'document_id':did}}
    assert execute(payload)==execute(payload)=={'document_id':did}
    with Session() as s:
        assert s.scalar(select(func.count()).select_from(Record).where(Record.kind=='activity_execution'))==1


def test_audited_conflict_override_preserves_originals(client,auth):
    one=seed('fact',key='one',status='approved',data={'value':1987,'labels':['site.year'],'document_id':'d','location':{'page':1},'evidence':'1987'})
    two=seed('fact',key='two',status='approved',data={'value':1990,'labels':['site.year'],'document_id':'d','location':{'page':2},'evidence':'1990'})
    r=client.post('/api/v1/facts/resolve-conflict',headers=auth,json={'selected_fact_id':one,'superseded_fact_ids':[two],'comment':'Original permit is authoritative'})
    assert r.status_code==201
    with Session() as s:
        resolution=resolve(s,Record(org='a',project='p',report='r'),['site.year'],'approved_only')
        assert resolution['facts']['site.year']['value']==1987
        assert not resolution['conflicts']
        assert s.get(Record,two).data['value']==1990


def test_schedule_permissions_and_validation(client,auth):
    p=client.post('/api/v1/prompts',headers=auth,json=PROMPT).json()
    client.post(f"/api/v1/prompts/{p['id']}/publish",headers=auth)
    w=client.post('/api/v1/workflows',headers=auth,json={'key':'building-permit-analysis','version':1,'data':definition(p['id'])}).json()
    client.post(f"/api/v1/workflows/{w['id']}/publish",headers=auth)
    did=seed('document')
    body={'workflow_id':w['id'],'project_id':'p','report_id':'r','cron':'0 0 * * *','inputs':{'document_id':did}}
    professional={'Authorization':'Bearer '+token(role='professional')}
    assert client.post('/api/v1/schedules',headers=professional,json=body).status_code==403
    body['timezone']='Not/A_Zone'
    assert client.post('/api/v1/schedules',headers=auth,json=body).status_code==422
    body['timezone']='UTC'
    r=client.post('/api/v1/schedules',headers=auth,json=body)
    assert r.status_code==202
    assert client.post('/api/v1/schedules/'+r.json()['id']+'/pause',headers=auth).json()['status']=='paused'
