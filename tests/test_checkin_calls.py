import copy
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from apps.api.main import app
from apps.api.db import SessionLocal
from apps.api.checkin_calls import CheckinPlan,CheckinCall,default_plan,questionnaire,next_occurrence
from apps.api import checkin_calls as cc
from apps.api.services.workflow import initial_state

@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setenv('APP_ORIGIN','http://testserver')
    with TestClient(app) as client:
        result=client.post('/api/auth/register',json={'username':'ivr_'+uuid4().hex[:12],'password':'secure-test-password','display_name':'Kiran','parent_name':'Meera'}).json()
        yield client,result

@pytest.fixture
def connected(monkeypatch):
    monkeypatch.setattr(cc,'setup_status',lambda:{'ready':True,'missing':[],'scheduler_enabled':True})
    for name,value in {'VAPI_CHECKIN_ASSISTANT_ID':'assistant-checkin','VAPI_PHONE_NUMBER_ID':'phone-imported','VAPI_ORG_ID':'org-test','VAPI_SERVER_SECRET':'server-test'}.items():monkeypatch.setenv(name,value)


def plan(client,**changes):
    config=default_plan();config.update(phone_number='+919876543210',parent_agreed=True,version=0)
    config.update(changes)
    response=client.post('/api/checkin-calls/plan',json=config)
    assert response.status_code==200,response.text
    return response.json()

def start(client,version=1,mode='preview',key=None):
    response=client.post('/api/checkin-calls/start',json={'mode':mode,'version':version,'confirmed':True,'idempotency_key':key or uuid4().hex})
    assert response.status_code==200,response.text
    return response.json()

def preview_answer(client,rid,qid,answer):
    response=client.post(f'/api/checkin-calls/{rid}/preview-answer',json={'action':'prepare','question_id':qid,'answer':answer})
    assert response.status_code==200,response.text
    return response.json()

def test_plan_is_account_owned_validated_and_versioned(owner):
    client,user=owner
    assert TestClient(app).get('/api/checkin-calls/plan').status_code==401
    saved=plan(client)
    assert saved['version']==1 and saved['config']['enabled'] is False
    assert client.post('/api/checkin-calls/plan',json={**saved['config'],'version':0}).status_code==409
    assert client.post('/api/checkin-calls/plan',json={**saved['config'],'version':1,'phone_number':'123'}).status_code==422
    assert client.post('/api/checkin-calls/plan',json={**saved['config'],'version':1,'timezone':'Not/AZone'}).status_code==422
    assert client.post('/api/checkin-calls/plan',json={**saved['config'],'version':1,'days':[]}).status_code==422
    invites=client.post('/api/sessions').json()
    with TestClient(app) as guest:
        assert guest.get('/api/checkin-calls/plan',headers={'Authorization':'Bearer '+invites['tokens']['family']}).status_code==401
    with TestClient(app) as other:
        other.post('/api/auth/register',json={'username':'other_'+uuid4().hex[:12],'password':'secure-test-password','display_name':'Another','parent_name':'Other parent'})
        assert other.get('/api/checkin-calls/plan').json()['version']==0
        assert other.get('/api/checkin-calls').json()['calls']==[]

def test_dummy_and_missing_setup_cannot_enable_or_dial(owner,monkeypatch):
    client,_=owner
    monkeypatch.setattr(cc,'setup_status',lambda:{'ready':False,'missing':['VAPI_PHONE_NUMBER_ID'],'scheduler_enabled':True})
    assert client.post('/api/checkin-calls/plan',json={**default_plan(),'phone_number':'+919876543210','parent_agreed':True,'enabled':True,'version':0}).status_code==422
    plan(client)
    assert client.post('/api/checkin-calls/start',json={'mode':'live','version':1,'confirmed':True,'idempotency_key':uuid4().hex}).status_code==503
    with TestClient(app) as demo:
        demo.post('/api/auth/login',json={'username':'testuer','password':'tesuser'})
        current=demo.get('/api/checkin-calls/plan').json()
        cfg={**current['config'],'phone_number':'+919876543210','parent_agreed':True,'enabled':True,'version':current['version']}
        assert demo.post('/api/checkin-calls/plan',json=cfg).status_code==403

def test_preview_corrections_require_readback_and_never_create_real_health_records(owner):
    client,_=owner
    plan(client)
    run=start(client,key='same-preview-key')
    same=start(client,key='same-preview-key')
    assert same['id']==run['id']
    first=preview_answer(client,run['id'],'bp',{'status':'measured','systolic':120,'diastolic':80})
    corrected=preview_answer(client,run['id'],'bp',{'status':'measured','systolic':125,'diastolic':82})
    assert corrected['version']==first['version']+1
    route=f"/api/checkin-calls/{run['id']}/preview-answer"
    assert client.post(route,json={'action':'confirm','question_id':'bp','version':first['version']}).status_code==409
    body={'action':'confirm','question_id':'bp','version':corrected['version']}
    saved=client.post(route,json=body).json()
    assert saved['confirmed'] is True
    assert client.post(route,json=body).json()==saved
    state=client.get('/api/context').json()
    assert state.get('observations',[])==[] and state['checkins']==[]
    call=client.get('/api/checkin-calls').json()['calls'][0]
    assert call['answers']['bp']['answer']['systolic']==125
    assert 'sugar' not in call['answers']
    assert 'nonce' not in call and 'phone_number' not in call

def test_units_and_unmeasured_answers_are_not_guessed(owner):
    client,_=owner;plan(client,sugar_unit='mmol/L');run=start(client)
    route=f"/api/checkin-calls/{run['id']}/preview-answer"
    assert client.post(route,json={'action':'prepare','question_id':'sugar','answer':{'status':'measured','value':90,'unit':'mg/dL'}}).status_code==422
    missing=preview_answer(client,run['id'],'sugar',{'status':'not_measured'})
    assert missing['answer']=={'status':'not_measured'}
    assert client.post(route,json={'action':'prepare','question_id':'unconfigured','answer':{'status':'yes'}}).status_code==422
    assert client.post(route,json={'action':'prepare','question_id':'bp','answer':{'status':'measured','systolic':120}}).status_code==422

def test_timezone_schedule_and_separate_medicine_dose_dates():
    config=default_plan();config.update(call_times=['09:00','20:00'],days=[0,1,2,3,4,5,6],medicine_times=[{'medicine_id':'med_amlo','times':['08:00']},{'medicine_id':'med_met','times':['22:00']}])
    after=int(datetime(2026,11,30,3,0,tzinfo=timezone.utc).timestamp()) # 08:30 India
    next_due=next_occurrence(config,after)
    assert datetime.fromtimestamp(next_due,timezone.utc).isoformat()=='2026-11-30T03:30:00+00:00'
    questions=questionnaire(config,initial_state(),next_due)
    doses=[q for q in questions if q['kind']=='medicine']
    assert {(q['dose_date'],q['dose_time']) for q in doses}=={('2026-11-29','22:00'),('2026-11-30','08:00')}
    assert len({q['id'] for q in doses})==2
    # A selected Monday-only plan moves to next Monday after the last slot.
    config['days']=[0]
    after=int(datetime(2026,11,30,15,0,tzinfo=timezone.utc).timestamp())
    assert datetime.fromtimestamp(next_occurrence(config,after),timezone.utc).day==7

def test_live_call_nonce_binding_identity_confirmation_and_reports(owner,connected,monkeypatch):
    client,user=owner;plan(client)
    cid=str(uuid4());sent=[]
    def provider(method,path,payload=None):
        sent.append((method,path,payload));return {'id':cid}
    monkeypatch.setattr(cc,'provider_request',provider)
    run=start(client,mode='live',key='one-live-request')
    assert run['status']=='queued'
    assert start(client,mode='live',key='one-live-request')['id']==run['id']
    assert len(sent)==1
    payload=sent[0][2]
    assert payload['customer']['number']=='+919876543210' and payload['phoneNumberId']=='phone-imported'
    assert payload['assistantId']=='assistant-checkin' and 'server' not in payload['assistantOverrides']
    wh={'Authorization':'Bearer server-test'}
    def tool(name,args):
        response=client.post('/api/voice/webhook',headers=wh,json={'message':{'type':'tool-calls','call':{'id':cid},'toolCallList':[{'id':uuid4().hex,'function':{'name':name,'arguments':args}}]}})
        assert response.status_code==200,response.text
        return json.loads(response.json()['results'][0]['result'])
    assert 'questions' not in tool('get_checkin_context',{})
    assert tool('prepare_checkin_answer',{'question_id':'bp','answer':{'status':'not_measured'}})['action_succeeded'] is False
    assert tool('begin_checkin',{'identity_confirmed':True,'parent_agreed':True})['participation']=='accepted'
    prepared=tool('prepare_checkin_answer',{'question_id':'sugar','answer':{'status':'measured','value':110,'unit':'mg/dL','reading_context':'after_meal'}})
    confirmed=tool('confirm_checkin_answer',{'question_id':'sugar','version':prepared['version']})
    assert confirmed['confirmed'] is True
    assert tool('confirm_checkin_answer',{'question_id':'sugar','version':prepared['version']})==confirmed
    cc.apply_provider_event(run['id'],{'type':'end-of-call-report','endedReason':'customer-ended-call'})
    cc.apply_provider_event(run['id'],{'type':'status-update','status':'ringing'})
    records=client.get('/api/checkin-calls').json()['calls']
    assert records[0]['status']=='partial'
    state=client.get('/api/context').json()
    assert len(state['observations'])==1 and state['observations'][0]['answer']['value']==110
    assert state['observations'][0]['answer']['reading_context']=='after_meal'
    assert state['observations'][0]['answer']['requested_context']=='fasting'
    assert state['checkins']==[] # No invented medicine reports for unanswered questions.
    assert client.get('/api/context',headers={'X-Saath-Role':'merchant'}).json()['observations']==[]
    assert client.post(f"/api/checkin-calls/{run['id']}/preview-answer",json={'action':'prepare','question_id':'bp','answer':{'status':'not_measured'}}).status_code==403

def test_no_answer_and_uncertain_dispatch_never_redial_or_infer_data(owner,connected,monkeypatch):
    client,_=owner;plan(client)
    calls=[]
    def timeout(*args):calls.append(args);raise RuntimeError('network timeout')
    monkeypatch.setattr(cc,'provider_request',timeout)
    run=start(client,mode='live',key='timeout-request-key')
    assert run['status']=='dispatch_unknown'
    assert start(client,mode='live',key='timeout-request-key')['id']==run['id']
    assert len(calls)==1
    cc.apply_provider_event(run['id'],{'type':'end-of-call-report','endedReason':'customer-did-not-answer'})
    cc.apply_provider_event(run['id'],{'type':'status-update','status':'ended'})
    saved=client.get('/api/checkin-calls').json()['calls'][0]
    assert saved['status']=='no_answer' and saved['answers']=={}
    assert client.get('/api/context').json().get('observations',[])==[]

def test_scheduler_claims_once_and_skips_late_calls(owner,connected,monkeypatch):
    client,user=owner;plan(client)
    now=int(time.time());dispatched=[]
    monkeypatch.setattr(cc,'dispatch_call',lambda rid:dispatched.append(rid))
    def due(at):
        with SessionLocal.begin() as db:
            saved=db.get(CheckinPlan,user['session_id']);saved.config={**saved.config,'enabled':True};saved.next_due_at=at
    due(now-10)
    with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(lambda _:cc.scheduler_tick(now),range(2)))
    assert len(dispatched)==1
    due(now-3600);cc.scheduler_tick(now)
    assert len(dispatched)==1
    with SessionLocal() as db:
        runs=db.scalars(select(CheckinCall).where(CheckinCall.session_id==user['session_id'])).all()
        assert len(runs)==2 and any(r.status=='skipped' for r in runs)

def test_a_paused_plan_cannot_dispatch_a_previously_claimed_slot(owner,connected,monkeypatch):
    client,user=owner;plan(client)
    with SessionLocal.begin() as db:
        saved=db.get(CheckinPlan,user['session_id'])
        state=initial_state();state['profile']['is_demo']=False
        run=cc.make_call(db,saved,state,int(time.time()),'scheduled:paused-test','live');rid=run.id
    sent=[];monkeypatch.setattr(cc,'provider_request',lambda *args:sent.append(args))
    cc.dispatch_call(rid)
    assert sent==[]
    with SessionLocal() as db:assert db.get(CheckinCall,rid).status=='skipped'

def test_two_medicine_times_remain_separate_and_confirmation_is_idempotent(owner,connected):
    from apps.api.db import CareSession
    client,user=owner
    medicine=client.post('/api/medicines',json={'name':'Saved prescription','strength':'5 mg','label':'Subah wali','period':'morning','pack_size':10,'price':42}).json()
    plan(client,ask_bp=False,ask_sugar=False,ask_walk=False,medicine_times=[{'medicine_id':medicine['id'],'times':['07:00','08:00']}])
    when=int(datetime(2026,11,30,3,30,tzinfo=timezone.utc).timestamp())
    with SessionLocal.begin() as db:
        saved=db.get(CheckinPlan,user['session_id']);care=db.get(CareSession,user['session_id'])
        run=cc.make_call(db,saved,care.state,when,'manual:two-distinct-doses','live');rid=run.id
    cc.tool_action(rid,'begin_checkin',{'identity_confirmed':True,'parent_agreed':True})
    questions=cc.tool_action(rid,'get_checkin_context',{})['questions']
    assert len(questions)==2
    for index,q in enumerate(questions):
        draft=cc.tool_action(rid,'prepare_checkin_answer',{'question_id':q['id'],'answer':{'status':'missed' if index==0 else 'taken'}})
        saved=cc.tool_action(rid,'confirm_checkin_answer',{'question_id':q['id'],'version':draft['version']})
        assert cc.tool_action(rid,'confirm_checkin_answer',{'question_id':q['id'],'version':draft['version']})==saved
    context=client.get('/api/context').json()
    assert len(context['observations'])==2
    assert {(r['dose_time'],r['status']) for r in context['checkins']}=={('07:00','missed'),('08:00','taken')}

def test_early_webhook_verifies_provider_nonce_and_customer_before_binding(owner,connected,monkeypatch):
    client,user=owner;plan(client)
    monkeypatch.setattr(cc,'provider_request',lambda *args:(_ for _ in ()).throw(RuntimeError('timeout')))
    public=start(client,mode='live')
    with SessionLocal() as db:
        run=db.get(CheckinCall,public['id']);nonce=run.nonce
    cid=str(uuid4())
    call={'id':cid,'assistantOverrides':{'metadata':{'saath_checkin_nonce':nonce}}}
    verified={**call,'assistantId':'assistant-checkin','orgId':'org-test','phoneNumberId':'phone-imported','type':'outboundPhoneCall','customer':{'number':'+919876543210'}}
    monkeypatch.setattr(cc,'provider_request',lambda *args:{**verified,'customer':{'number':'+919111111111'}})
    with pytest.raises(Exception) as error:cc.resolve_provider_call(call)
    assert error.value.status_code==403
    with SessionLocal() as db:assert db.get(CheckinCall,public['id']).provider_call_id is None
    monkeypatch.setattr(cc,'provider_request',lambda *args:verified)
    assert cc.resolve_provider_call(call)==public['id']
    with SessionLocal() as db:
        run=db.get(CheckinCall,public['id']);assert run.provider_call_id==cid and run.status=='queued'
