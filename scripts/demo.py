"""Exercise actual REST -> Temporal -> review -> persisted result. No fake workflow runner."""
import json
import os
import time
from pathlib import Path
import httpx
from scripts.build_examples import PROMPT, LABELS, definition

ROOT = Path(__file__).resolve().parents[1]

def run(base_url, token, professional_token=None):
    with httpx.Client(base_url=base_url, headers={'Authorization': 'Bearer ' + token}, timeout=30) as c:
        def post(path, body=None, **kwargs):
            r = c.post('/api/v1' + path, json=body, **kwargs)
            r.raise_for_status()
            return r.json()
        for label in LABELS:
            post('/labels', label)
        p = post('/prompts', PROMPT)
        post('/prompts/' + p['id'] + '/publish')
        w = post('/workflows', {'key': 'building-permit-analysis', 'version': 1, 'data': definition(p['id'])})
        post('/workflows/' + w['id'] + '/publish')
        post('/section-bindings', {'report_type': 'phase_i_esa', 'section_id': '6.1', 'action_id': 'generate_history', 'button_label': 'Generate historical narrative', 'workflow_id': w['id']})
        with (ROOT / 'examples/synthetic_permit.pdf').open('rb') as f:
            r = c.post('/api/v1/documents/upload', data={'project_id': 'project-demo', 'report_id': 'report-demo'}, files={'file': ('permit.pdf', f, 'application/pdf')})
        r.raise_for_status()
        d = r.json()
        import uuid
        body = {'project_id': 'project-demo', 'report_id': 'report-demo', 'inputs': {'document_id': d['id']}}
        url = '/reports/report-demo/sections/6.1/actions/generate_history/execute?report_type=phase_i_esa'
        headers = {'Idempotency-Key': str(uuid.uuid4())}
        e = post(url, body, headers=headers)
        duplicate = post(url, body, headers=headers)
        assert e['id'] == duplicate['id']
        for _ in range(120):
            current = c.get('/api/v1/executions/' + e['id']).json()
            if current['status'] == 'waiting_review':
                reviews = c.get('/api/v1/reviews').json()
                review = next(r for r in reviews if r['data']['execution_id'] == e['id'])
                decision_headers = {'Authorization': 'Bearer ' + (professional_token or token)}
                post('/reviews/' + review['id'] + '/decision', {'decision': 'approved', 'comment': 'Verified against synthetic source'}, headers=decision_headers)
            if current['status'] == 'completed':
                results = c.get('/api/v1/executions/' + e['id'] + '/results').json()
                assert len(results) == 1
                assert '1987' in results[0]['data']['output']['narrative']
                assert 'warehouse' in results[0]['data']['output']['narrative']
                source_facts = c.get('/api/v1/facts', params={'project_id': 'project-demo', 'report_id': 'report-demo'}).json()
                current_ids = {f['id'] for f in source_facts if f['data']['document_id'] == d['id']}
                assert len(current_ids) == 2
                assert current_ids.issubset(set(results[0]['data']['input_fact_ids']))
                return {'execution_id': e['id'], 'status': current['status'], 'result': results[0]}
            if current['status'] in {'failed', 'cancelled'}:
                raise RuntimeError(json.dumps(current))
            time.sleep(1)
        raise TimeoutError('Workflow did not complete')

if __name__ == '__main__':
    print(json.dumps(run(os.getenv('API_URL', 'http://localhost:8000'), os.environ['DEMO_TOKEN'], os.getenv('PROFESSIONAL_TOKEN')), indent=2))
