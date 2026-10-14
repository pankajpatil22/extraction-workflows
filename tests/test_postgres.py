"""Use a disposable schema in an explicitly configured PostgreSQL test database."""
import os
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError
from app.db import Base, Record, RecordLink, put
from app.activities import resolve

@pytest.mark.skipif(not os.getenv('POSTGRES_TEST_URL'),reason='PostgreSQL integration requires POSTGRES_TEST_URL')
def test_postgres_label_resolution_and_foreign_keys():
    schema='test_'+uuid4().hex
    root=create_engine(os.environ['POSTGRES_TEST_URL'])
    with root.begin() as c:c.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine=create_engine(os.environ['POSTGRES_TEST_URL'],connect_args={'options':'-csearch_path='+schema})
    try:
        Base.metadata.create_all(engine)
        Session=sessionmaker(engine)
        with Session.begin() as s:
            first=put(s,kind='fact',org='a',project='p',report='r',key='one',status='approved',data={'labels':['site.year','alias.year'],'value':1987,'document_id':'synthetic','location':{'page':1},'evidence':'1987'})
            fid=first.id
            put(s,kind='fact',org='b',project='p',report='r',key='foreign',status='approved',data={'labels':['site.year'],'value':1900,'document_id':'other','location':{'page':1},'evidence':'1900'})
        with Session() as s:
            result=resolve(s,Record(org='a',project='p',report='r'),['site.year','alias.year'],'approved_only')
            assert result['facts']['site.year']['value']==1987
            assert result['facts']['site.year']['fact_ids']==[fid]
            assert not result['conflicts']
        with pytest.raises(IntegrityError):
            with Session.begin() as s:s.add(RecordLink(source_id=fid,target_id=str(uuid4()),relation='must_exist'))
    finally:
        engine.dispose()
        with root.begin() as c:c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        root.dispose()
