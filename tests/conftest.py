import os
# Keep existing JWT tests independent of a developer's local .env bypass.
os.environ['APP_ENV'] = 'production'
os.environ['AUTH_ENABLED'] = 'true'
os.environ['DATABASE_URL'] = 'sqlite:////tmp/fliptype-unit-tests.db'
os.environ['JWT_SECRET'] = 'unit-test-only-secret-with-more-than-32-characters'
os.environ['STORAGE_ROOT'] = '/tmp/fliptype-unit-artifacts'
import jwt
import pytest
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from app.db import Base, engine
from app.main import app
from app.config import settings

def token(org='a', role='platform_admin', projects=None, reports=None):
    return jwt.encode({'sub':'test-user','org':org,'role':role,'projects':projects or ['p'],'reports':reports or ['r'],'iss':settings.jwt_issuer,'aud':settings.jwt_audience,'exp':datetime.now(timezone.utc)+timedelta(minutes=5)}, settings.jwt_secret, algorithm='HS256')

@pytest.fixture(autouse=True)
def database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield

@pytest.fixture
def client():
    # No lifespan: unit/API tests must not contact Temporal.
    return TestClient(app)

@pytest.fixture
def auth():
    return {'Authorization':'Bearer '+token()}
