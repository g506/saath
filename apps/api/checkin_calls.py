"""Account-owned outbound check-ins, durable schedules and confirmed answers."""
import asyncio
import copy
import json
import logging
import math
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import ForeignKey, Integer, JSON, String, UniqueConstraint, select, text
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.accounts import require_account
from apps.api.db import Base, CareSession, SessionLocal, engine
from apps.api.services.workflow import event, Actor, uid

router = APIRouter(prefix='/api/checkin-calls', tags=['scheduled check-ins'])
log = logging.getLogger('saath.checkins')
TERMINAL = {'completed','partial','no_answer','busy','failed','declined','skipped','dispatch_unknown'}
REQUIRED = ['VAPI_PRIVATE_API_KEY','VAPI_ORG_ID','VAPI_SERVER_SECRET','VAPI_CHECKIN_ASSISTANT_ID','VAPI_PHONE_NUMBER_ID']

class CheckinPlan(Base):
    __tablename__ = 'checkin_plans'
    session_id: Mapped[str] = mapped_column(ForeignKey('care_sessions.id'), primary_key=True)
    config: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer)
    next_due_at: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

class CheckinCall(Base):
    __tablename__ = 'checkin_calls'
    __table_args__ = (UniqueConstraint('session_id','slot_key',name='uq_checkin_slot'),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey('care_sessions.id'), index=True)
    slot_key: Mapped[str] = mapped_column(String(180))
    nonce: Mapped[str] = mapped_column(String(80), unique=True)
    provider_call_id: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String(32))
    mode: Mapped[str] = mapped_column(String(16))
    planned_at: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict] = mapped_column(JSON)

def locked(db):
    if engine.dialect.name == 'sqlite':
        db.execute(text('BEGIN IMMEDIATE'))

def fail(message, code=422):
    raise HTTPException(code,message)

def setup_status():
    provider=os.getenv('CALL_PROVIDER','vapi').lower()
    required=REQUIRED if provider=='vapi' else ['TWILIO_ACCOUNT_SID','TWILIO_AUTH_TOKEN','TWILIO_PHONE_NUMBER','OPENAI_API_KEY','APP_ORIGIN'] if provider=='twilio' else ['CALL_PROVIDER']
    missing = [key for key in required if not os.getenv(key,'').strip()]
    if provider=='twilio' and not os.getenv('APP_ORIGIN','').startswith('https://') and 'APP_ORIGIN' not in missing:missing.append('APP_ORIGIN (HTTPS required)')
    return {'ready':not missing,'missing':missing,'provider':provider,'scheduler_enabled':os.getenv('IVR_SCHEDULER_ENABLED','true').lower()=='true'}

def default_plan():
    return {'enabled':False,'phone_number':'','timezone':'Asia/Kolkata','language':'Hindi / Hinglish',
            'call_times':['09:00'],'days':[0,1,2,3,4,5,6],'ask_bp':True,'ask_sugar':True,
            'sugar_unit':'mg/dL','sugar_context':'fasting','ask_walk':True,'medicine_times':[],
            'parent_agreed':False}

def times(values):
    if not isinstance(values,list) or not 1<=len(values)<=4 or any(not isinstance(v,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',v) for v in values):
        fail('Choose one to four distinct times in HH:MM format.')
    if len(set(values))!=len(values): fail('Remove repeated times.')
    return sorted(values)

def validate_plan(data,state):
    result=default_plan()
    for key in ('enabled','ask_bp','ask_sugar','ask_walk','parent_agreed'):
        if type(data.get(key,result[key])) is not bool: fail(key+' must be true or false.')
        result[key]=data.get(key,result[key])
    phone=data.get('phone_number','').strip() if isinstance(data.get('phone_number',''),str) else ''
    if phone and not re.fullmatch(r'\+[1-9]\d{7,14}',phone): fail('Use the full parent phone number with country code, for example +91… .')
    result['phone_number']=phone
    tz=data.get('timezone','Asia/Kolkata')
    try: ZoneInfo(tz)
    except (ValueError,TypeError,ZoneInfoNotFoundError): fail('Choose a valid IANA timezone.')
    result['timezone']=tz
    language=data.get('language','Hindi / Hinglish')
    if language not in ('Hindi / Hinglish','English'): fail('Choose Hindi / Hinglish or English.')
    result['language']=language
    result['call_times']=times(data.get('call_times',result['call_times']))
    days=data.get('days',result['days'])
    if not isinstance(days,list) or not days or len(days)>7 or any(type(d) is not int or d not in range(7) for d in days): fail('Choose at least one day of the week.')
    result['days']=sorted(set(days))
    for key,options in [('sugar_unit',('mg/dL','mmol/L')),('sugar_context',('fasting','after_meal','random'))]:
        result[key]=data.get(key,result[key])
        if result[key] not in options: fail('Choose a supported '+key+'.')
    medicines=data.get('medicine_times',[])
    if not isinstance(medicines,list) or len(medicines)>20: fail('Choose up to 20 saved medicines.')
    seen=set()
    for entry in medicines:
        if not isinstance(entry,dict): fail('Invalid medicine schedule.')
        mid=entry.get('medicine_id')
        if mid in seen or not any(m['id']==mid for m in state['medicines']): fail('Choose each saved medicine once.')
        seen.add(mid)
        result['medicine_times'].append({'medicine_id':mid,'times':times(entry.get('times'))})
    if not any(result[k] for k in ('ask_bp','ask_sugar','ask_walk')) and not medicines: fail('Select at least one question or saved medicine.')
    if result['enabled'] and (not phone or not result['parent_agreed']): fail('Add the parent’s number and confirm they agreed to automated check-in calls.')
    return result

def next_occurrence(config, after):
    local=datetime.fromtimestamp(after,timezone.utc).astimezone(ZoneInfo(config['timezone']))
    for offset in range(9):
        day=local.date()+timedelta(days=offset)
        if day.weekday() not in config['days']: continue
        for clock in config['call_times']:
            hour,minute=map(int,clock.split(':'))
            candidate=datetime(day.year,day.month,day.day,hour,minute,tzinfo=ZoneInfo(config['timezone']))
            stamp=int(candidate.timestamp())
            # DST gaps are skipped; an ambiguous wall time fires once, at fold=0.
            roundtrip=datetime.fromtimestamp(stamp,timezone.utc).astimezone(ZoneInfo(config['timezone']))
            if roundtrip.hour==hour and roundtrip.minute==minute and stamp>after:return stamp
    fail('Could not calculate the next call time.')

def questionnaire(config,state,planned):
    local=datetime.fromtimestamp(planned,timezone.utc).astimezone(ZoneInfo(config['timezone']))
    report_date=local.date().isoformat()
    q=[]
    if config['ask_bp']: q.append({'id':'bp','kind':'bp','label':'Blood pressure','unit':'mmHg','report_date':report_date,'prompt':f'What blood pressure reading did you measure for {report_date}? Tell me the upper and lower numbers.'})
    if config['ask_sugar']: q.append({'id':'sugar','kind':'sugar','label':'Blood sugar','unit':config['sugar_unit'],'reading_context':config['sugar_context'],'report_date':report_date,'prompt':f"What is your {config['sugar_context'].replace('_',' ')} blood sugar reading for {report_date}, in {config['sugar_unit']}?"})
    slots=[]
    for offset in (-1,0):
        day=local.date()+timedelta(days=offset)
        for clock in config['call_times']:
            h,m=map(int,clock.split(':'))
            slot=datetime(day.year,day.month,day.day,h,m,tzinfo=local.tzinfo)
            if slot<local: slots.append(slot)
    previous=max(slots) if slots else local-timedelta(days=1)
    # At an exact scheduled slot, use the prior slot, never the current one.
    for entry in config['medicine_times']:
        med=next(m for m in state['medicines'] if m['id']==entry['medicine_id'])
        for offset in (-1,0):
            day=local.date()+timedelta(days=offset)
            for clock in entry['times']:
                h,m=map(int,clock.split(':'))
                dose=datetime(day.year,day.month,day.day,h,m,tzinfo=local.tzinfo)
                if previous<dose<=local:
                    q.append({'id':f"medicine:{med['id']}:{day.isoformat()}:{clock}",'kind':'medicine','medicine_id':med['id'],
                              'label':med['name']+' '+med['strength'],'dose_date':day.isoformat(),'dose_time':clock,
                              'period':'morning' if h<12 else 'evening','prompt':f"Did you take your saved {med['name']} {med['strength']} dose scheduled for {day.isoformat()} at {clock}?"})
    if config['ask_walk']:q.append({'id':'walk','kind':'walk','label':'Daily walk','report_date':report_date,'prompt':f'Did you go for a walk on {report_date}? If yes, for about how many minutes?'})
    return q

def public_call(run):
    state=run.state
    return {'id':run.id,'status':run.status,'mode':run.mode,'planned_at':datetime.fromtimestamp(run.planned_at,timezone.utc).isoformat(),
            'created_at':datetime.fromtimestamp(run.created_at,timezone.utc).isoformat(),'timezone':state['timezone'],
            'plan_version':state['plan_version'],'questions':state['questions'],'answers':state.get('answers',{}),
            'participation':state.get('participation'),'message':state.get('message'),'ended_reason':state.get('ended_reason')}

def make_call(db,plan,state,when,slot,mode):
    q=questionnaire(plan.config,state,when)
    if not q: fail('No questions are due at this time. Check the medicine times or select a reading/walk question.')
    run=CheckinCall(id=uid('call'),session_id=plan.session_id,slot_key=slot,nonce=secrets.token_urlsafe(32),
                    provider_call_id=None,status='preview' if mode=='preview' else 'dispatching',mode=mode,
                    planned_at=when,created_at=int(time.time()),updated_at=int(time.time()),
                    state={'phone_number':plan.config['phone_number'],'parent_name':state['profile']['name'],
                           'timezone':plan.config['timezone'],'language':plan.config['language'],'plan_version':plan.version,
                           'questions':q,'provider':os.getenv('CALL_PROVIDER','vapi').lower(),'answers':{},'participation':'accepted' if mode=='preview' else 'pending'})
    db.add(run);db.flush()
    return run

@router.get('/plan')
def get_plan(account=Depends(require_account)):
    with SessionLocal() as db:
        plan=db.get(CheckinPlan,account.care_session_id)
        return {'config':plan.config if plan else default_plan(),'version':plan.version if plan else 0,
                'next_due_at':datetime.fromtimestamp(plan.next_due_at,timezone.utc).isoformat() if plan and plan.next_due_at else None,
                'setup':setup_status(),'is_demo':account.is_demo}

@router.post('/plan')
def save_plan(data:dict,account=Depends(require_account)):
    with SessionLocal() as db:
        locked(db)
        care=db.scalar(select(CareSession).where(CareSession.id==account.care_session_id).with_for_update())
        config=validate_plan(data,care.state)
        plan=db.get(CheckinPlan,account.care_session_id)
        version=plan.version if plan else 0
        if type(data.get('version')) is not int or data.get('version')!=version: fail('The call plan changed. Reload it before saving.',409)
        if config['enabled']:
            if account.is_demo:fail('The shared dummy account cannot make live phone calls. Create your own account.',403)
            setup=setup_status()
            if not setup['ready'] or not setup['scheduler_enabled']:fail('Outbound calling setup is incomplete. Save the plan paused until the missing settings are configured.')
        next_due=next_occurrence(config,int(time.time())) if config['enabled'] else None
        if not plan:
            plan=CheckinPlan(session_id=account.care_session_id,version=1,config=config,next_due_at=next_due);db.add(plan)
        else:plan.config,plan.version,plan.next_due_at=config,version+1,next_due
        state=copy.deepcopy(care.state);state['profile'].update(timezone=config['timezone'],language=config['language']);event(state,Actor(account.care_session_id,'family'),'Call plan saved','Scheduled check-ins '+('enabled' if config['enabled'] else 'paused')+'.');care.state=state
        db.commit()
    return get_plan(account)

@router.get('')
def list_calls(account=Depends(require_account)):
    with SessionLocal() as db:
        runs=db.scalars(select(CheckinCall).where(CheckinCall.session_id==account.care_session_id).order_by(CheckinCall.created_at.desc()).limit(50)).all()
        return {'calls':[public_call(r) for r in runs]}

@router.post('/start')
def start_call(data:dict,account=Depends(require_account)):
    mode=data.get('mode','preview')
    if mode not in ('preview','live'): fail('Choose preview or live.')
    key=data.get('idempotency_key')
    if not isinstance(key,str) or not 8<=len(key)<=100:fail('A stable idempotency key is required.')
    with SessionLocal() as db:
        locked(db)
        care=db.scalar(select(CareSession).where(CareSession.id==account.care_session_id).with_for_update())
        plan=db.get(CheckinPlan,account.care_session_id)
        if not plan:fail('Save your check-in plan first.')
        if type(data.get('version')) is not int or data.get('version')!=plan.version:fail('Reload the current call plan before starting.',409)
        existing=db.scalar(select(CheckinCall).where(CheckinCall.session_id==account.care_session_id,CheckinCall.slot_key=='manual:'+key))
        if existing:
            if existing.mode!=mode:fail('This idempotency key belongs to a different call mode.',409)
            return public_call(existing)
        if mode=='live':
            if account.is_demo:fail('Live calling is unavailable in the shared dummy account.',403)
            if data.get('confirmed') is not True:fail('Confirm the parent’s number before placing a call.')
            if not plan.config['phone_number'] or not plan.config['parent_agreed']:fail('Save the parent’s number and agreement first.')
            if not setup_status()['ready']:fail('Outbound calling credentials are not configured.',503)
            recent=db.scalar(select(CheckinCall).where(CheckinCall.session_id==account.care_session_id,CheckinCall.mode=='live',CheckinCall.created_at>int(time.time())-300))
            if recent:fail('A call was already attempted in the last five minutes. Check its status before calling again.',409)
        when=int(time.time())
        run=make_call(db,plan,care.state,when,'manual:'+key,mode)
        rid=run.id;db.commit()
    if mode=='live':dispatch_call(rid)
    with SessionLocal() as db:return public_call(db.get(CheckinCall,rid))

class ProviderRejected(Exception):pass

def provider_request(method,path,payload=None):
    try:
        response=httpx.request(method,'https://api.vapi.ai'+path,json=payload,
                               headers={'Authorization':'Bearer '+os.getenv('VAPI_PRIVATE_API_KEY','')},timeout=20)
        if response.status_code>=400:
            if response.status_code<500:raise ProviderRejected('Provider rejected the call configuration. Check Vapi and Twilio setup.')
            raise RuntimeError('Provider status uncertain. Review Vapi call history before trying again.')
        return response.json()
    except (httpx.RequestError,ValueError):
        raise RuntimeError('Provider status uncertain. Review Vapi call history before trying again.')

def dispatch_call(rid):
    with SessionLocal() as db:
        run=db.get(CheckinCall,rid)
        if not run or run.status!='dispatching':return
        plan=db.get(CheckinPlan,run.session_id)
        if not plan or plan.version!=run.state['plan_version'] or not plan.config['parent_agreed'] or (run.slot_key.startswith('scheduled:') and not plan.config['enabled']):
            run.status='skipped';run.state={**run.state,'message':'Call plan changed or was paused before dispatch.'};db.commit();return
        state=copy.deepcopy(run.state);nonce=run.nonce
    if state.get('provider','vapi')=='twilio':
        from apps.api.integrations.twilio import dispatch
        dispatch(rid)
        return
    english=state['language']=='English'
    greeting=(f"Hello, this is Saath, your automated family check-in assistant. Am I speaking with {state['parent_name']}?" if english else f"Namaste, main Saath hoon, aapke parivaar ka automated check-in assistant. Kya main {state['parent_name']} ji se baat kar raha hoon?")
    payload={'assistantId':os.getenv('VAPI_CHECKIN_ASSISTANT_ID'),'phoneNumberId':os.getenv('VAPI_PHONE_NUMBER_ID'),
             'customer':{'number':state['phone_number']},'assistantOverrides':{'firstMessage':greeting,'metadata':{'saath_checkin_nonce':nonce}}}
    try:
        result=provider_request('POST','/call',payload)
        cid=result.get('id');UUID(cid)
        status='queued';message='Call sent to Vapi. Waiting for the parent to answer.'
    except ProviderRejected as exc:
        cid=None;status='failed';message=str(exc)
    except Exception:
        cid=None;status='dispatch_unknown';message='Dispatch result is uncertain. Check Vapi call history; Saath will not automatically redial.'
    with SessionLocal() as db:
        locked(db)
        run=db.scalar(select(CheckinCall).where(CheckinCall.id==rid).with_for_update())
        state=copy.deepcopy(run.state)
        if cid:
            if run.provider_call_id and run.provider_call_id!=cid:fail('Call binding conflict.',409)
            run.provider_call_id=cid
        if run.status=='dispatching':run.status=status;state['message']=message
        run.state=state;run.updated_at=int(time.time());db.commit()

def validate_answer(question,answer):
    if not isinstance(answer,dict):fail('Provide a structured answer.')
    status=answer.get('status')
    result={'status':status}
    kind=question['kind']
    if status in ('not_measured','unsure') and kind in ('bp','sugar'):return result
    def number(key):
        value=answer.get(key)
        if type(value) not in (int,float) or not math.isfinite(value) or value<=0 or value>100000:fail('Repeat the numeric '+key+'; do not guess.')
        return value
    if kind=='bp':
        if status!='measured':fail('Choose measured, not_measured, or unsure.')
        result.update(systolic=number('systolic'),diastolic=number('diastolic'),unit='mmHg')
    elif kind=='sugar':
        if status!='measured':fail('Choose measured, not_measured, or unsure.')
        if answer.get('unit')!=question['unit']:fail('Confirm the configured sugar unit with the parent; do not convert or guess units.')
        context=answer.get('reading_context')
        if context not in ('fasting','after_meal','random'):fail('Confirm whether the reported reading was fasting, after meal, or random.')
        result.update(value=number('value'),unit=question['unit'],reading_context=context,requested_context=question['reading_context'])
    elif kind=='medicine':
        if status not in ('taken','missed','unsure'):fail('Choose taken, missed, or unsure for this specific dose.')
    elif kind=='walk':
        if status not in ('yes','no','unsure'):fail('Choose yes, no, or unsure for the walk.')
        if status=='yes' and answer.get('minutes') is not None:result['minutes']=number('minutes')
    if answer.get('note'):
        if not isinstance(answer['note'],str) or len(answer['note'])>500:fail('Keep the note within 500 characters.')
        result['note']=answer['note']
    return result

def tool_action(rid,name,args):
    with SessionLocal() as db:
        locked(db)
        run=db.scalar(select(CheckinCall).where(CheckinCall.id==rid).with_for_update())
        if not run:fail('Call not found.',404)
        result=apply_checkin_action(db,run,name,args)
        db.commit()
        return result

def apply_checkin_action(db,run,name,args):
    state=copy.deepcopy(run.state)
    if name=='get_checkin_context':
        result={'parent_name':state['parent_name'],'timezone':state['timezone'],'language':state['language'],
                'local_date':datetime.now(ZoneInfo(state['timezone'])).date().isoformat(),
                'scheduled_local_date':datetime.fromtimestamp(run.planned_at,timezone.utc).astimezone(ZoneInfo(state['timezone'])).date().isoformat(),
                'participation':state['participation'],'mode':run.mode}
        if state['participation']=='accepted':result.update(questions=state['questions'],answers=state['answers'])
        return result
    if run.status in TERMINAL:
        prior=state['answers'].get(args.get('question_id'))
        if name=='confirm_checkin_answer' and prior and prior['confirmed'] and args.get('version')==prior['version']:
            return prior
        fail('This call has ended; no further answers can be recorded.',409)
    if name=='begin_checkin':
        if args.get('identity_confirmed') is not True or args.get('parent_agreed') is not True:
            state['participation']='declined';run.status='declined';result={'participation':'declined','instruction':'Thank the person and end the call. Do not ask health questions.'}
        else:
            state['participation']='accepted';result={'participation':'accepted','questions':state['questions'],'answers':state['answers']}
    elif name in ('prepare_checkin_answer','confirm_checkin_answer'):
        if state['participation']!='accepted':fail('Confirm the parent’s identity and agreement before asking or saving health questions.',403)
        question=next((q for q in state['questions'] if q['id']==args.get('question_id')),None)
        if not question:fail('This question is not part of the saved call questionnaire.')
        prior=state['answers'].get(question['id'])
        if name=='prepare_checkin_answer':
            answer=validate_answer(question,args.get('answer'))
            # Repeated provider tool delivery does not create another draft/version.
            if prior and prior['answer']==answer: return prior
            result={'question_id':question['id'],'answer':answer,'version':(prior['version']+1 if prior else 1),'confirmed':False}
            state['answers'][question['id']]=result
        else:
            if not prior or type(args.get('version')) is not int or args['version']!=prior['version']:fail('The answer changed. Read back and confirm the current version.',409)
            if prior['confirmed']:return prior
            result={**prior,'confirmed':True,'confirmed_at':datetime.now(timezone.utc).isoformat()}
            state['answers'][question['id']]=result
            if run.mode=='live':
                care=db.scalar(select(CareSession).where(CareSession.id==run.session_id).with_for_update())
                carestate=copy.deepcopy(care.state)
                observation={'id':uid('observation'),'kind':question['kind'],'question':question,'answer':result['answer'],
                             'call_id':run.id,'reported_for_date':question.get('report_date',question.get('dose_date')),'confirmed_at':result['confirmed_at'],'source':'Parent confirmed during automated phone check-in'}
                carestate.setdefault('observations',[]).insert(0,observation)
                if question['kind']=='medicine':
                    report=next((r for r in carestate['checkins'] if r['medicine_id']==question['medicine_id'] and r['date']==question['dose_date'] and r.get('dose_time')==question['dose_time']),None)
                    if report is None:
                        report={'id':uid('checkin'),'created_at':result['confirmed_at'],'version':0};carestate['checkins'].insert(0,report)
                    report.update(medicine_id=question['medicine_id'],medicine_name=question['label'],date=question['dose_date'],period=question['period'],dose_time=question['dose_time'],
                                  status=result['answer']['status'],reason=result['answer'].get('note',''),confirmed=True,version=report['version']+1,source=observation['source'],call_id=run.id)
                event(carestate,Actor(run.session_id,'parent'),'Phone check-in answer confirmed',question['label'])
                care.state=carestate
            if run.mode=='preview' and len(state['answers'])==len(state['questions']) and all(a['confirmed'] for a in state['answers'].values()):run.status='completed'
    else:fail('Unknown check-in action.',403)
    run.state=state;run.updated_at=int(time.time());return result

@router.post('/{rid}/preview-answer')
def preview_answer(rid:str,data:dict,account=Depends(require_account)):
    with SessionLocal() as db:
        run=db.get(CheckinCall,rid)
        if not run or run.session_id!=account.care_session_id:fail('Call not found.',404)
        if run.mode!='preview':fail('Live call answers can only be recorded by the bound voice assistant.',403)
    action=data.get('action')
    if action not in ('prepare','confirm'):fail('Choose prepare or confirm.')
    return tool_action(rid,'prepare_checkin_answer' if action=='prepare' else 'confirm_checkin_answer',data)

def apply_provider_event(rid,message):
    with SessionLocal() as db:
        locked(db)
        run=db.scalar(select(CheckinCall).where(CheckinCall.id==rid).with_for_update())
        if not run:return
        state=copy.deepcopy(run.state)
        status=message.get('status') or (message.get('call') or {}).get('status')
        ended=message.get('type')=='end-of-call-report' or status=='ended'
        if ended:
            reason=str(message.get('endedReason') or (message.get('call') or {}).get('endedReason') or state.get('ended_reason') or '')[:200]
            state['ended_reason']=reason
            if run.status!='declined':
                count=sum(a.get('confirmed') is True for a in state['answers'].values())
                if count==len(state['questions']) and count:run.status='completed'
                elif count:run.status='partial'
                elif 'busy' in reason:run.status='busy'
                elif any(part in reason for part in ('no-answer','did-not-answer','voicemail','no-user-response')):run.status='no_answer'
                elif 'error' in reason or 'failed' in reason:run.status='failed'
                else:run.status='partial'
            state['message']='Call ended. Questions without a confirmed answer remain unconfirmed.'
        elif run.status not in TERMINAL and status in ('queued','ringing','in-progress'):
            run.status={'in-progress':'in_progress'}.get(status,status)
        run.state=state;run.updated_at=int(time.time());db.commit()

def resolve_provider_call(call):
    cid=call.get('id')
    if not isinstance(cid,str):return None
    with SessionLocal() as db:
        run=db.scalar(select(CheckinCall).where(CheckinCall.provider_call_id==cid))
        if run:return run.id
    # Early webhooks can arrive before POST /call returns. Verify via Vapi itself.
    nonce=((call.get('assistantOverrides') or {}).get('metadata') or {}).get('saath_checkin_nonce') or ((call.get('assistant') or {}).get('metadata') or {}).get('saath_checkin_nonce')
    if not isinstance(nonce,str):return None
    with SessionLocal() as db:
        run=db.scalar(select(CheckinCall).where(CheckinCall.nonce==nonce))
        if not run or run.mode!='live':return None
        rid,phone=run.id,run.state['phone_number']
    try:UUID(cid)
    except (ValueError,TypeError):return None
    verified=provider_request('GET','/call/'+cid)
    vnonce=((verified.get('assistantOverrides') or {}).get('metadata') or {}).get('saath_checkin_nonce') or ((verified.get('assistant') or {}).get('metadata') or {}).get('saath_checkin_nonce')
    if vnonce!=nonce or verified.get('orgId')!=os.getenv('VAPI_ORG_ID') or verified.get('assistantId')!=os.getenv('VAPI_CHECKIN_ASSISTANT_ID') or verified.get('type')!='outboundPhoneCall' or (verified.get('customer') or {}).get('number')!=phone or verified.get('phoneNumberId')!=os.getenv('VAPI_PHONE_NUMBER_ID'):fail('Outbound call verification failed.',403)
    with SessionLocal() as db:
        locked(db);run=db.scalar(select(CheckinCall).where(CheckinCall.id==rid).with_for_update())
        if run.provider_call_id not in (None,cid):fail('Call binding conflict.',409)
        run.provider_call_id=cid
        if run.status=='dispatch_unknown':
            run.status='queued';run.state={**run.state,'message':'Call recovered from a verified provider webhook.'}
        db.commit()
    return rid

def handle_webhook(message):
    rid=resolve_provider_call(message.get('call') or {})
    if not rid:return None
    if message.get('type')!='tool-calls':
        apply_provider_event(rid,message);return {'received':True}
    calls=message.get('toolCallList',[])
    if not isinstance(calls,list) or len(calls)>20:fail('Invalid tool list.')
    results=[]
    for call in calls:
        try:
            fn=call.get('function') or {};args=fn.get('arguments') or {}
            if isinstance(args,str):args=json.loads(args)
            if not isinstance(args,dict):fail('Arguments must be an object.')
            result=tool_action(rid,fn.get('name'),args)
        except HTTPException as exc:result={'error':exc.detail,'action_succeeded':False}
        except (ValueError,TypeError):result={'error':'Clarify the answer and retry.','action_succeeded':False}
        results.append({'toolCallId':call.get('id'),'result':json.dumps(result,ensure_ascii=False)})
    return {'results':results}

def scheduler_tick(now=None):
    now=int(time.time()) if now is None else now
    if not setup_status()['ready'] or not setup_status()['scheduler_enabled']:return []
    dispatch=[]
    with SessionLocal() as db:
        locked(db)
        plans=db.scalars(select(CheckinPlan).where(CheckinPlan.next_due_at<=now).limit(20).with_for_update(skip_locked=True)).all()
        for plan in plans:
            if not plan.config['enabled']:plan.next_due_at=None;continue
            when=plan.next_due_at
            care=db.get(CareSession,plan.session_id)
            if care.state['profile'].get('is_demo',True):plan.next_due_at=None;continue
            slot='scheduled:'+str(when)
            existing=db.scalar(select(CheckinCall).where(CheckinCall.session_id==plan.session_id,CheckinCall.slot_key==slot))
            if not existing:
                try:
                    run=make_call(db,plan,care.state,when,slot,'live')
                except HTTPException:
                    plan.next_due_at=next_occurrence(plan.config,now);continue
                recent=db.scalar(select(CheckinCall).where(CheckinCall.session_id==plan.session_id,CheckinCall.mode=='live',CheckinCall.id!=run.id,CheckinCall.created_at>now-300))
                if now-when>900 or recent:
                    run.status='skipped';run.state={**run.state,'message':'Call window missed or another call was recently attempted. No automatic catch-up call was made.'}
                else:dispatch.append(run.id)
            plan.next_due_at=next_occurrence(plan.config,now)
        db.commit()
    for rid in dispatch:dispatch_call(rid)
    return dispatch

def reconcile_calls():
    with SessionLocal() as db:
        runs=db.scalars(select(CheckinCall).where(CheckinCall.mode=='live',CheckinCall.status.not_in(TERMINAL),CheckinCall.updated_at<int(time.time())-60).limit(20)).all()
        values=[(r.id,r.provider_call_id,r.created_at,r.state.get('provider','vapi')) for r in runs]
    for rid,cid,created,provider in values:
        try:
            if provider=='twilio':
                from apps.api.integrations.twilio import reconcile
                reconcile(rid,cid,created)
                continue
            if cid:apply_provider_event(rid,{'call':provider_request('GET','/call/'+cid)})
            elif created<int(time.time())-120:
                with SessionLocal.begin() as db:
                    run=db.get(CheckinCall,rid)
                    if run.status=='dispatching':run.status='dispatch_unknown';run.state={**run.state,'message':'Dispatch was interrupted. Review Vapi call history; automatic redial is disabled.'}
        except Exception:log.warning('Could not reconcile an outbound check-in; will retry status lookup.')

async def scheduler_loop():
    while True:
        try:
            await asyncio.to_thread(scheduler_tick)
            await asyncio.to_thread(reconcile_calls)
        except asyncio.CancelledError:raise
        except Exception:log.error('Scheduled check-in tick failed; no blind call retry performed.')
        await asyncio.sleep(20)
