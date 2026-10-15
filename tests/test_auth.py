import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from temporalio.client import Client

from app.config import Settings, settings
from app.db import Session, Record, put
from app.main import app
from tests.conftest import token


def mode(monkeypatch, env, enabled):
    monkeypatch.setattr(settings, 'app_env', env)
    monkeypatch.setattr(settings, 'auth_enabled', enabled)


def test_local_requests_supply_fixed_development_identity(client, monkeypatch):
    mode(monkeypatch, 'local', False)
    monkeypatch.setattr(settings, 'jwt_secret', '')
    assert client.get('/api/v1/activities').status_code == 200
    # Schedules use the same dependency in a separate router and require admin access.
    assert client.get('/api/v1/schedules').status_code == 200
    result = client.post('/api/v1/labels', json={
        'key': 'local.test', 'version': 1,
        'data': {'validation_schema': {'type': 'string'}},
    }, headers={'Authorization': 'Bearer invalid', 'X-Organization-ID': 'other'})
    assert result.status_code == 201
    assert result.json()['organization_id'] == 'demo'
    with Session() as s:
        from sqlalchemy import select
        audit = s.scalar(select(Record).where(Record.kind == 'audit'))
        assert audit.data['actor'] == 'local-development'


def test_local_bypass_keeps_tenant_ownership_checks(client, monkeypatch):
    mode(monkeypatch, 'local', False)
    with Session.begin() as s:
        foreign = put(s, kind='workflow', org='other', key='private', data={})
        id = foreign.id
    assert client.get('/api/v1/workflows/' + id).status_code == 404


@pytest.mark.parametrize('env', ['local', 'staging', 'production', 'development'])
def test_auth_enabled_rejects_unauthenticated_requests(client, monkeypatch, env):
    mode(monkeypatch, env, True)
    for path in ['/api/v1/activities', '/api/v1/workflows', '/api/v1/schedules']:
        response = client.get(path)
        assert response.status_code == 401
        assert response.headers['www-authenticate'] == 'Bearer'
    assert client.get('/api/v1/activities', headers={'Authorization': 'Bearer invalid'}).status_code == 401
    assert client.get('/api/v1/activities', headers={'Authorization': 'Bearer ' + token()}).status_code == 200


@pytest.mark.parametrize('env', ['staging', 'production'])
def test_nonlocal_roles_and_permissions_are_preserved(client, monkeypatch, env):
    mode(monkeypatch, env, True)
    professional = {'Authorization': 'Bearer ' + token(role='professional')}
    assert client.get('/api/v1/activities', headers=professional).status_code == 200
    assert client.get('/api/v1/schedules', headers=professional).status_code == 403
    invalid_role = {'Authorization': 'Bearer ' + token(role='unknown')}
    assert client.get('/api/v1/activities', headers=invalid_role).status_code == 401


@pytest.mark.parametrize('env', ['staging', 'production', 'development', 'LOCAL', ''])
def test_disabled_auth_nonlocal_configuration_fails(monkeypatch, env):
    monkeypatch.setenv('APP_ENV', env)
    monkeypatch.setenv('AUTH_ENABLED', 'false')
    with pytest.raises(ValidationError, match='permitted only when APP_ENV=local'):
        Settings(_env_file=None)


def test_local_configuration_and_secure_defaults(monkeypatch):
    monkeypatch.setenv('APP_ENV', 'local')
    monkeypatch.setenv('AUTH_ENABLED', 'false')
    assert Settings(_env_file=None).local_auth_disabled
    monkeypatch.delenv('APP_ENV')
    monkeypatch.delenv('AUTH_ENABLED')
    default = Settings(_env_file=None)
    assert default.app_env == 'production'
    assert default.auth_enabled is True
    assert not default.local_auth_disabled


@pytest.mark.parametrize('env', ['staging', 'production'])
def test_api_startup_refuses_disabled_nonlocal_auth(monkeypatch, env):
    import app.main as main
    mode(monkeypatch, env, False)
    dispatcher = AsyncMock()
    monkeypatch.setattr(main, 'loop', dispatcher)
    with pytest.raises(ValueError, match='APP_ENV=local'):
        with TestClient(app):
            pass
    dispatcher.assert_not_called()


def test_runtime_guard_never_bypasses_nonlocal_auth(client, monkeypatch):
    # Defensive guard even if settings are changed after configuration validation.
    mode(monkeypatch, 'production', False)
    assert client.get('/api/v1/activities').status_code == 401


def test_local_startup_without_jwt_and_readiness(client, monkeypatch):
    import app.main as main
    mode(monkeypatch, 'local', False)
    monkeypatch.setattr(settings, 'jwt_secret', '')
    async def idle():
        await asyncio.Event().wait()
    monkeypatch.setattr(main, 'loop', idle)
    import app.runtime as runtime
    monkeypatch.setattr(runtime, 'worker_status', AsyncMock(return_value={'ready':True,'namespace':'default','task_queue':'fliptype-v1'}))
    with TestClient(app) as running:
        assert running.get('/api/v1/activities').status_code == 200
        assert running.get('/health/ready').status_code == 200


def test_swagger_security_tracks_auth_mode_without_mutating_schemas(client, monkeypatch):
    mode(monkeypatch, 'production', True)
    secured = client.get('/openapi.json').json()
    assert secured['paths']['/api/v1/activities']['get']['security'] == [{'HTTPBearer': []}]
    mode(monkeypatch, 'local', False)
    local = client.get('/openapi.json').json()
    assert 'security' not in local
    assert 'securitySchemes' not in local['components']
    for path in local['paths'].values():
        for operation in path.values():
            if isinstance(operation, dict):
                assert 'security' not in operation
    assert local['components']['schemas'] == secured['components']['schemas']
    assert client.get('/docs').status_code == 200
    mode(monkeypatch, 'staging', True)
    assert client.get('/openapi.json').json() == secured


def test_invalid_configuration_does_not_echo_credentials():
    secret = 'auth-config-test-secret-not-for-logging'
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, app_env='production', auth_enabled=False, jwt_secret=secret)
    assert secret not in str(error.value)
