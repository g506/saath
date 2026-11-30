import hashlib
import time
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from apps.api.main import app
from apps.api.accounts import Account, LoginSession, password_matches
from apps.api.db import Credential, SessionLocal

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('APP_ORIGIN', 'http://testserver')
    with TestClient(app) as c:
        yield c

def register(client, **changes):
    data={'username':'family_'+uuid4().hex[:12],'password':'a-long-test-password','display_name':'Kiran','parent_name':'Meera'}
    data.update(changes)
    response=client.post('/api/auth/register',json=data)
    assert response.status_code==201, response.text
    return response.json(),data

def test_public_visitors_must_sign_in(client):
    assert client.get('/api/auth/me').status_code==401
    assert client.get('/api/context').status_code==401
    assert client.post('/api/sessions').status_code==401

def test_demo_account_has_only_dummy_data_and_hashed_password(client):
    response=client.post('/api/auth/login',json={'username':'testuer','password':'tesuser'})
    assert response.status_code==200
    assert response.json()['user']['is_demo'] is True
    assert response.json()['tokens']=={}
    assert 'httponly' in response.headers['set-cookie'].lower()
    state=client.get('/api/context').json()
    assert state['profile']['is_demo'] is True
    assert state['profile']['name']=='Asha Sharma'
    assert len(state['medicines'])==2
    with SessionLocal() as db:
        account=db.scalar(select(Account).where(Account.username=='testuer'))
        assert account.password_hash!='tesuser'
        assert password_matches('tesuser',account.password_hash)
        assert not password_matches('incorrect',account.password_hash)

def test_registration_profile_isolation_and_persistent_login(client):
    user,credentials=register(client)
    state=client.get('/api/context').json()
    assert state['profile']['name']=='Meera' and state['profile']['family_name']=='Kiran'
    assert state['profile']['is_demo'] is False
    assert state['medicines']==[]
    cookie=client.cookies.get('saath_account')
    with SessionLocal() as db:
        assert db.get(LoginSession,hashlib.sha256(cookie.encode()).hexdigest()).account_id==user['user']['id']
    with TestClient(app) as another:
        assert another.post('/api/auth/login',json={'username':'testuer','password':'tesuser'}).status_code==200
        assert another.get('/api/context').json()['profile']['name']=='Asha Sharma'
    assert client.post('/api/reset',json={}).status_code==403
    assert client.post('/api/auth/logout').status_code==200
    assert client.get('/api/context').status_code==401
    # The copied cookie is revoked on the server, not merely removed from the browser.
    client.cookies.set('saath_account',cookie)
    assert client.get('/api/auth/me').status_code==401
    client.cookies.clear()
    assert client.post('/api/auth/login',json=credentials).status_code==200
    assert client.get('/api/auth/me').json()['user']['id']==user['user']['id']
    assert client.get('/api/context').json()['profile']['name']=='Meera'

def test_cookie_account_supports_roles_and_voice_parent_context(client):
    register(client)
    assert client.get('/api/voice/config',headers={'X-Saath-Role':'parent'}).status_code==200
    assert client.get('/api/voice/config',headers={'X-Saath-Role':'family'}).status_code==403
    assert client.get('/api/context',headers={'X-Saath-Role':'admin'}).status_code==403
    assert client.post('/api/profile',headers={'X-Saath-Role':'parent'},json={'name':'Other','family_name':'Other'}).status_code==403
    assert client.post('/api/profile',json={'name':'New parent','family_name':'New family'}).status_code==200
    medicine=client.post('/api/medicines',json={'name':'Existing medicine','strength':'Prescribed strength','label':'Saved morning medicine','period':'morning','pack_size':10,'price':30})
    assert medicine.status_code==200
    assert len(client.get('/api/context').json()['medicines'])==1

def test_expiring_invites_remain_role_scoped(client):
    register(client)
    invites=client.post('/api/sessions').json()
    token=invites['tokens']['parent']
    with TestClient(app) as guest:
        headers={'Authorization':'Bearer '+token}
        assert guest.get('/api/context',headers=headers).status_code==200
        assert guest.post('/api/profile',headers=headers,json={'name':'Bad','family_name':'Bad'}).status_code==403
        assert guest.post('/api/sessions',headers=headers).status_code==401
        with SessionLocal.begin() as db:
            db.get(Credential,hashlib.sha256(token.encode()).hexdigest()).expires_at=int(time.time())-1
        assert guest.get('/api/context',headers=headers).status_code==401

def test_invalid_password_duplicate_and_cross_origin_rejected(client):
    user,credentials=register(client)
    client.post('/api/auth/logout')
    assert client.post('/api/auth/login',json={**credentials,'password':'bad'}).status_code==401
    assert client.post('/api/auth/register',json=credentials).status_code==409
    assert client.post('/api/auth/register',json={**credentials,'username':'other_'+uuid4().hex[:12],'password':'short'}).status_code==422
    assert client.post('/api/auth/login',json=credentials,headers={'Origin':'https://attacker.example'}).status_code==403
    for _ in range(8):
        client.post('/api/auth/login',json={'username':'missing_'+user['user']['id'],'password':'bad'})
    assert client.post('/api/auth/login',json={'username':'missing_'+user['user']['id'],'password':'bad'}).status_code==429

def test_cookie_secure_when_hosted(client,monkeypatch):
    monkeypatch.setenv('APP_ORIGIN','https://saath.example')
    response=client.post('/api/auth/login',json={'username':'testuer','password':'tesuser'})
    assert 'secure' in response.headers['set-cookie'].lower()
