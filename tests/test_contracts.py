from copy import deepcopy
import pytest
from app.contracts import compile_definition, render
from scripts.build_examples import definition

def test_valid_plan():
    assert len(compile_definition(definition('prompt'))['activities']) == 9

@pytest.mark.parametrize('mutation', ['cycle','arbitrary','forward','type','version'])
def test_invalid_graph(mutation):
    d=definition('p')
    if mutation=='cycle': d['connections'].append({'from':'save','to':'load'})
    if mutation=='arbitrary': d['activities'][0]['type']='os.system'
    if mutation=='forward': d['activities'][0]['inputs']['document_id']='steps.save.result_id'
    if mutation=='type': d['activities'][1]['inputs']['document_id']='steps.extract.page_count'
    if mutation=='version': d['activities'][0]['version']='9.0.0'
    with pytest.raises(ValueError): compile_definition(d)

def test_safe_render_and_missing_data():
    fact={'value':1987,'status':'approved','fact_ids':['f']}
    assert '1987' in render('{{ facts.site.year }}', ['site.year'], {'site.year':fact})
    for t in ['{{ __import__("os") }}','{{ facts.undeclared }}', '{{ facts.site.year.__class__ }}']:
        with pytest.raises(ValueError): render(t, ['site.year'], {})
    with pytest.raises(ValueError): render('{{ facts.site.year }}', ['site.year'], {})
    assert 'UNKNOWN' in render('{{ facts.site.year }}',['site.year'],{},'unknown')
