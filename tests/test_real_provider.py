import os
import pytest
from jsonschema import validate
from app.ai import provider
from app.config import settings
from scripts.build_examples import SCHEMA

@pytest.mark.skipif(os.getenv('RUN_REAL_AI_TESTS')!='1',reason='Real provider calls require explicit opt-in and credentials')
def test_explicit_live_provider():
    assert settings.ai_provider in {'openai','azure'}
    assert settings.ai_api_key
    facts={'site.construction_year':{'value':1987,'status':'approved','fact_ids':['synthetic-fact-1']}}
    output,usage=provider.generate('Return a draft narrative and claims citing only synthetic-fact-1. Do not invent facts.','Synthetic test evidence: construction year 1987; fact id synthetic-fact-1',SCHEMA,facts)
    validate(output,SCHEMA)
    assert output['draft'] is True
    assert all(set(c['fact_ids'])=={'synthetic-fact-1'} for c in output['claims'])
