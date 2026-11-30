import base64
import copy
import hashlib
import hmac
import time
from urllib.parse import urlencode, urlparse, parse_qs
from uuid import uuid4
from xml.etree.ElementTree import fromstring

import httpx
import pytest
from fastapi.testclient import TestClient
from apps.api.main import app
from apps.api.db import SessionLocal
from apps.api import checkin_calls as cc
from apps.api.integrations import twilio as tw

ACCOUNT='AC'+'a'*32
CALL='CA'+'b'*32
TOKEN='test-token-never-use-in-production'

@pytest.fixture
def ivr(monkeypatch):
    monkeypatch.setitem(globals(),'CALL','CA'+uuid4().hex)
    for key,value in {'APP_ORIGIN':'https://saath.example','CALL_PROVIDER':'twilio','TWILIO_ACCOUNT_SID':ACCOUNT,'TWILIO_AUTH_TOKEN':TOKEN,'TWILIO_PHONE_NUMBER':'+15555550123','OPENAI_API_KEY':'test-key'}.items():monkeypatch.setenv(key,value)
    sent=[]
    def request(method,path,data=None):
        sent.append((method,path,data))
        return {'sid':CALL,'status':'queued','to':'+919876543210','from':'+15555550123'}
    monkeypatch.setattr(tw,'twilio_request',request)
    with TestClient(app,base_url='https://saath.example') as client:
        client.post('/api/auth/register',json={'username':'tw_'+uuid4().hex[:12],'password':'long-test-password','display_name':'Family','parent_name':'Govind'})
        saved=client.post('/api/checkin-calls/plan',json={**cc.default_plan(),'phone_number':'+919876543210','parent_agreed':True,'ask_sugar':False,'ask_walk':False,'version':0}).json()
        run=client.post('/api/checkin-calls/start',json={'mode':'live','version':saved['version'],'confirmed':True,'idempotency_key':uuid4().hex}).json()
        assert run['status']=='queued',run
        with SessionLocal() as db:
            row=db.get(cc.CheckinCall,run['id']);voice=tw.callback(row);status=tw.callback(row,'status')
        yield client,run,voice,status,sent

def signed(client,url,**fields):
    form={'AccountSid':ACCOUNT,'CallSid':CALL,'To':'+919876543210','From':'+15555550123',**fields}
    message=url+''.join(k+str(form[k]) for k in sorted(form))
    signature=base64.b64encode(hmac.new(TOKEN.encode(),message.encode(),hashlib.sha1).digest()).decode()
    path=urlparse(url).path+('?' + urlparse(url).query if urlparse(url).query else '')
    return client.post(path,content=urlencode(form),headers={'Content-Type':'application/x-www-form-urlencoded','X-Twilio-Signature':signature})

def action(response):
    assert response.status_code==200,response.text
    return fromstring(response.text).find('Gather').attrib['action']

def test_personalized_hindi_consent_readback_correction_and_idempotent_recording(ivr,monkeypatch):
    client,run,url,status,sent=ivr
    assert sent[0][2]['To']=='+919876543210'
    assert sent[0][2]['TimeLimit']=='600'
    assert 'Record' not in sent[0][2]
    greeting=signed(client,url)
    assert 'नमस्ते Govind जी' in greeting.text and 'hi-IN' in greeting.text
    consent=action(greeting)
    q=action(signed(client,consent,Digits='1'))
    assert 'ब्लड प्रेशर' in signed(client,consent,Digits='1').text # replay stays on same turn
    results=iter([{'status':'measured','systolic':120,'diastolic':80},{'status':'measured','systolic':125,'diastolic':82}])
    monkeypatch.setattr(tw,'interpret',lambda *args:next(results))
    first=signed(client,q,SpeechResult='एक सौ बीस अस्सी')
    assert '120 / 80' in first.text
    state=client.get('/api/context').json();assert not state.get('observations')
    correction=action(signed(client,action(first),Digits='2'))
    revised=signed(client,correction,SpeechResult='नहीं एक सौ पच्चीस बयासी')
    assert '125 / 82' in revised.text
    confirm=action(revised)
    done=signed(client,confirm,Digits='1');assert '<Hangup' in done.text
    assert signed(client,confirm,Digits='1').status_code==200
    state=client.get('/api/context').json()
    assert len(state['observations'])==1 and state['observations'][0]['answer']['systolic']==125
    with SessionLocal() as db:assert db.get(cc.CheckinCall,run['id']).status=='completed'

def test_rejects_unsigned_wrong_identity_and_stale_turn(ivr):
    client,run,url,status,_=ivr
    assert client.post(urlparse(url).path,content='CallSid='+CALL,headers={'Content-Type':'application/x-www-form-urlencoded'}).status_code==403
    assert signed(client,url,To='+919999999999').status_code==403
    assert signed(client,url,CallSid='CA'+'c'*32).status_code==403
    assert signed(client,url+'?turn=100',Digits='1').status_code==409
    denied=signed(client,action(signed(client,url)),Digits='2')
    assert '<Hangup' in denied.text
    assert not client.get('/api/context').json().get('observations')

def test_provider_failure_or_silence_does_not_invent_answers(ivr,monkeypatch):
    client,run,url,status,_=ivr
    question=action(signed(client,action(signed(client,url)),Digits='1'))
    def unavailable(*args):raise httpx.ReadTimeout('test')
    monkeypatch.setattr(tw,'interpret',unavailable)
    for _ in range(2):question=action(signed(client,question,SpeechResult='unclear'))
    done=signed(client,question,SpeechResult='unclear')
    assert '<Hangup' in done.text and not client.get('/api/context').json().get('observations')
    with SessionLocal() as db:assert db.get(cc.CheckinCall,run['id']).status=='partial'

def test_status_callbacks_ignore_out_of_order_and_reconcile_no_answer(ivr):
    client,run,url,status,_=ivr
    assert signed(client,status,CallStatus='ringing',SequenceNumber='2').status_code==200
    assert signed(client,status,CallStatus='queued',SequenceNumber='1').status_code==200
    with SessionLocal() as db:assert db.get(cc.CheckinCall,run['id']).status=='ringing'
    assert signed(client,status,CallStatus='no-answer',SequenceNumber='3').status_code==200
    with SessionLocal() as db:assert db.get(cc.CheckinCall,run['id']).status=='no_answer'

def test_openai_uses_structured_extraction_without_storing_audio_or_responses(monkeypatch):
    captured={}
    def post(url,**kwargs):
        captured.update(url=url,**kwargs)
        return httpx.Response(200,request=httpx.Request('POST',url),json={'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'{"status":"measured","systolic":120,"diastolic":80}'}]}]})
    monkeypatch.setattr(tw.httpx,'post',post)
    assert tw.interpret('answer',{'kind':'bp'},'एक सौ बीस अस्सी')['systolic']==120
    assert captured['json']['store'] is False and captured['json']['text']['format']['strict'] is True
    assert captured['timeout']==4


@pytest.mark.parametrize('code,expected',[(21219,'Verify the parent'),(21210,'caller number'),(21215,'destination country'),(21205,'webhook URL'),(20003,'authentication failed'),(29999,'Twilio rejected')])
def test_rejected_call_reports_safe_provider_error_code(monkeypatch,code,expected):
    def request(method,url,**kwargs):
        return httpx.Response(400,request=httpx.Request(method,url),json={'code':code,'message':'Sensitive provider detail +919999999999 secret-value'})
    monkeypatch.setattr(tw.httpx,'request',request)
    with pytest.raises(cc.ProviderRejected) as error:tw.twilio_request('POST','Calls.json',{})
    message=str(error.value)
    assert str(code) in message and expected in message
    assert '+919999999999' not in message and 'secret-value' not in message
