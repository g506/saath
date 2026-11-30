import base64
import hashlib
import hmac
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from apps.api.main import app
from apps.api.services import create_session
from apps.api.integrations import vapi

@pytest.fixture
def voice(monkeypatch):
    for key, value in {'VAPI_PRIVATE_API_KEY':'private-test-key','VAPI_ORG_ID':'org-test','VAPI_ASSISTANT_ID':'assistant-test','VAPI_SERVER_SECRET':'webhook-test-secret','APP_ORIGIN':'https://saath.example'}.items():
        monkeypatch.setenv(key,value)
    with TestClient(app) as client:
        tokens=create_session()['tokens']
        yield client, {r:{'Authorization':'Bearer '+t} for r,t in tokens.items()}

def event(call_id,name='get_parent_context',arguments=None):
    return {'message':{'type':'tool-calls','call':{'id':call_id},'toolCallList':[{'id':'tool-1','function':{'name':name,'arguments': arguments or {}}}]}}

def test_public_token_scoped_and_parent_only(voice):
    client,roles=voice
    assert client.get('/api/voice/config',headers=roles['family']).status_code==403
    response=client.get('/api/voice/config',headers=roles['parent'])
    assert response.headers['cache-control']=='no-store'
    config=response.json()
    header,payload,signature=config['public_key'].split('.')
    expected=hmac.new(b'private-test-key',(header+'.'+payload).encode(),hashlib.sha256).digest()
    assert base64.urlsafe_b64decode(signature+'==')==expected
    claims=json.loads(base64.urlsafe_b64decode(payload+'=='))
    assert claims['exp']-claims['iat']==600
    assert claims['token']['restrictions']=={'allowedOrigins':['https://saath.example'],'allowedAssistantIds':['assistant-test']}
    assert 'private-test-key' not in response.text

def test_authenticated_webhook_cannot_select_unbound_session(voice):
    client,roles=voice
    body=event(str(uuid4()))
    assert client.post('/api/voice/webhook',json=body).status_code==401
    result=client.post('/api/voice/webhook',json=body,headers={'Authorization':'Bearer webhook-test-secret'}).json()
    assert json.loads(result['results'][0]['result'])['action_succeeded'] is False

def test_provider_verified_nonce_binding_and_shared_service_tools(voice,monkeypatch):
    client,roles=voice
    nonce=client.get('/api/voice/config',headers=roles['parent']).json()['binding_nonce']
    call_id=str(uuid4())
    call={'id':call_id,'assistantId':'assistant-test','orgId':'org-test','type':'webCall','status':'in-progress','assistantOverrides':{'metadata':{'saath_binding_nonce':nonce}}}
    monkeypatch.setattr(vapi,'fetch_call',lambda cid,*args:{**call,'id':cid})
    assert client.post('/api/voice/bind',headers=roles['parent'],json={'call_id':call_id}).json()=={'bound':True}
    wh={'Authorization':'Bearer webhook-test-secret'}
    result=client.post('/api/voice/webhook',headers=wh,json=event(call_id,'prepare_refill_request',{'medicine_id':'med_amlo','remaining_tablets':3,'requested_packs':1})).json()
    refill=json.loads(result['results'][0]['result'])
    assert refill['status']=='draft' and refill['remaining_tablets']==3
    context=client.get('/api/context',headers=roles['parent']).json()
    assert context['refills'][0]['id']==refill['id']
    retried=client.post('/api/voice/webhook',headers=wh,json=event(call_id,'prepare_refill_request',{'medicine_id':'med_amlo','remaining_tablets':3,'requested_packs':1})).json()
    assert json.loads(retried['results'][0]['result'])==refill
    assert len(client.get('/api/context',headers=roles['parent']).json()['refills'])==1
    denied=client.post('/api/voice/webhook',headers=wh,json=event(call_id,'approve_refill',{'request_id':refill['id']})).json()
    assert json.loads(denied['results'][0]['result'])['action_succeeded'] is False
    # Reusing a challenge for a different call cannot rebind it.
    assert client.post('/api/voice/bind',headers=roles['parent'],json={'call_id':str(uuid4())}).status_code==409

def test_provider_call_cannot_be_bound_by_another_session(voice,monkeypatch):
    client,roles=voice
    nonce=client.get('/api/voice/config',headers=roles['parent']).json()['binding_nonce']
    other=create_session()['tokens']['parent']
    monkeypatch.setattr(vapi,'fetch_call',lambda cid,*args:{'id':cid,'assistantId':'assistant-test','orgId':'org-test','type':'webCall','status':'in-progress','assistantOverrides':{'metadata':{'saath_binding_nonce':nonce}}})
    assert client.post('/api/voice/bind',headers={'Authorization':'Bearer '+other},json={'call_id':str(uuid4())}).status_code==403
