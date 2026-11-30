import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import pytest

from fastapi.testclient import TestClient
from apps.api.main import app
from apps.api.services import create_session

@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c

@pytest.fixture
def roles(client):
    result = create_session()
    return {role: {'Authorization': 'Bearer '+token} for role,token in result['tokens'].items()}

def post(client, path, role, payload, expected=200):
    response = client.post('/api'+path, headers=role, json=payload)
    assert response.status_code == expected, response.text
    return response.json()

def draft(client, roles, **changes):
    data = {'medicine_id':'med_amlo','remaining_tablets':2,'requested_packs':1}
    data.update(changes)
    return post(client, '/refills/draft', roles['parent'], data)

def action(client, roles, refill, route, role, **changes):
    data = {'version':refill['version'], 'idempotency_key':uuid4().hex}
    data.update(changes)
    return post(client, f"/refills/{refill['id']}/{route}", roles[role], data)

def test_correction_readback_version_and_full_handoff(client, roles):
    first = draft(client, roles)
    corrected = draft(client, roles, draft_id=first['id'], remaining_tablets=3)
    assert corrected['id'] == first['id']
    assert corrected['remaining_tablets'] == 3
    assert corrected['version'] == first['version']+1
    post(client, f"/refills/{first['id']}/submit", roles['parent'], {'version':first['version'],'idempotency_key':'stale'}, 409)
    submitted = action(client, roles, corrected, 'submit','parent')
    assert submitted['status'] == 'awaiting_family_approval'
    post(client, f"/refills/{first['id']}/fulfil", roles['merchant'], {'action':'accept','version':corrected['version'],'idempotency_key':'early','delivery_eta':datetime.now(timezone.utc).isoformat()},409)
    approved = action(client, roles, submitted, 'decision','family',action='approve')
    assert approved['status'] == 'awaiting_pharmacy_confirmation'
    accepted = action(client, roles, approved, 'fulfil','merchant',action='accept',delivery_eta=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat())
    assert accepted['merchant_confirmed'] is True
    assert accepted['delivery_eta']
    delivered = action(client, roles, accepted, 'fulfil','merchant',action='deliver')
    assert delivered['status'] == 'delivered'
    assert 'simulated' in delivered['delivery_source']
    # A new request/connection reads the persisted authoritative status and audit trail.
    saved = client.get('/api/context', headers=roles['parent']).json()
    assert len(saved['refills']) == 1
    assert saved['refills'][0]['status'] == 'delivered'
    assert len(saved['events']) == 6

def test_duplicate_submit_returns_same_result_and_rejects_key_reuse(client,roles):
    refill = draft(client,roles)
    payload = {'version':refill['version'],'idempotency_key':'same'}
    route = f"/refills/{refill['id']}/submit"
    first = post(client,route,roles['parent'],payload)
    second = post(client,route,roles['parent'],payload)
    assert first == second
    post(client,route,roles['parent'],dict(payload,version=99),409)
    state = client.get('/api/context',headers=roles['family']).json()
    assert len(state['events']) == 2

def test_concurrent_duplicate_approval_is_recorded_once(client,roles):
    refill = action(client,roles,draft(client,roles),'submit','parent')
    route = f"/refills/{refill['id']}/decision"
    payload = {'version':refill['version'],'idempotency_key':'approval','action':'approve'}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post('/api'+route,headers=roles['family'],json=payload),range(2)))
    assert [r.status_code for r in responses] == [200,200]
    state = client.get('/api/context',headers=roles['parent']).json()
    assert len([e for e in state['events'] if e['action']=='Family approved refill']) == 1

def test_roles_isolation_decline_and_scoped_reset(client,roles):
    other = create_session()
    other_parent = {'Authorization':'Bearer '+other['tokens']['parent']}
    refill = draft(client,roles)
    post(client,f"/refills/{refill['id']}/submit",roles['family'],{'version':1,'idempotency_key':'x'},403)
    assert client.get('/api/requests/'+refill['id'],headers=other_parent).status_code == 404
    refill = action(client,roles,refill,'submit','parent')
    declined = action(client,roles,refill,'decision','family',action='decline')
    assert declined['status'] == 'declined'
    post(client,f"/refills/{refill['id']}/fulfil",roles['merchant'],{'version':1,'idempotency_key':'x','action':'deliver'},409)
    post(client,'/reset',{'Authorization':'Bearer '+other['tokens']['family']},{})
    assert client.get('/api/context',headers=roles['parent']).json()['refills'][0]['status']=='declined'

def test_unavailable_remains_unresolved_until_explicit_resolution(client,roles):
    refill = action(client,roles,draft(client,roles),'submit','parent')
    refill = action(client,roles,refill,'decision','family',action='approve')
    refill = action(client,roles,refill,'fulfil','merchant',action='unavailable')
    assert refill['status']=='unavailable' and refill['issue_resolved'] is False
    assert refill['delivery_eta'] is None
    resolved = post(client,f"/refills/{refill['id']}/resolve",roles['family'],{'note':'Priya will arrange another pharmacy.'})
    assert resolved['issue_resolved'] is True
    assert resolved['status'] == 'unavailable'

def test_checkins_have_independent_dose_dates_and_require_confirmation(client,roles):
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo('Asia/Kolkata')).date()
    items=[]
    for med,day,period,status in [('med_amlo',today,'morning','taken'),('med_met',today-timedelta(days=1),'evening','missed')]:
        item = post(client,'/checkins/draft',roles['parent'],{'medicine_id':med,'date':day.isoformat(),'period':period,'status':status})
        assert item['confirmed'] is False
        items.append(post(client,f"/checkins/{item['id']}/confirm",roles['parent'],{'version':item['version'],'idempotency_key':uuid4().hex}))
    assert all(item['confirmed'] for item in items)
    assert items[0]['date'] != items[1]['date']
    correction = post(client,'/checkins/draft',roles['parent'],{'medicine_id':'med_met','date':(today-timedelta(days=1)).isoformat(),'period':'evening','status':'unsure'})
    assert correction['id'] == items[1]['id'] and correction['confirmed'] is False
    state = client.get('/api/context',headers=roles['parent']).json()
    assert len(state['checkins']) == 2
    assert state['checkins'][1]['status'] == 'taken'

def test_callback_needs_confirmation_and_never_auto_completes(client,roles):
    payload={'recipient':'Priya','requested_time':(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(),'confirmed':False,'idempotency_key':'callback'}
    post(client,'/callbacks',roles['parent'],payload,422)
    payload['confirmed']=True
    callback=post(client,'/callbacks',roles['parent'],payload)
    assert callback['status']=='requested'
    same=post(client,'/callbacks',roles['parent'],payload)
    assert same['id']==callback['id']
    acknowledged=post(client,f"/callbacks/{callback['id']}/respond",roles['family'],{'action':'acknowledge','response':'I will call shortly.'})
    assert acknowledged['status']=='acknowledged'
    saved=client.get('/api/context',headers=roles['parent']).json()
    assert saved['callbacks'][0]['status']=='acknowledged'

def test_unknown_medicine_missing_auth_and_api_fallback(client,roles):
    post(client,'/refills/draft',roles['parent'],{'medicine_id':'unknown','remaining_tablets':3,'requested_packs':1},422)
    assert client.get('/api/context').status_code==401
    assert client.get('/api/unknown').status_code==404
    assert client.get('/api/context',headers=roles['parent']).json()['refills']==[]

def test_approved_purchase_details_cannot_be_changed_under_old_approval(client, roles):
    refill = action(client, roles, draft(client, roles), 'submit', 'parent')
    approved = action(client, roles, refill, 'decision', 'family', action='approve')
    post(client, '/refills/draft', roles['parent'], {
        'draft_id': approved['id'], 'medicine_id': 'med_met',
        'remaining_tablets': 3, 'requested_packs': 2,
    }, 409)
    saved = client.get('/api/requests/' + approved['id'], headers=roles['family']).json()
    assert saved['medicine_id'] == 'med_amlo'
    assert saved['requested_packs'] == 1
    assert saved['quote'] == 42
    assert saved['approved_version'] == saved['version']
    replacement = draft(client, roles, medicine_id='med_met', requested_packs=2)
    assert replacement['id'] != approved['id']
    assert replacement['status'] == 'draft'
    assert 'approved_version' not in replacement
    post(client, f"/refills/{replacement['id']}/fulfil", roles['merchant'], {
        'action': 'accept', 'version': replacement['version'],
        'idempotency_key': uuid4().hex,
        'delivery_eta': (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
    }, 409)


def test_repeated_prepare_tool_call_keeps_same_draft_version(client,roles):
    payload={'medicine_id':'med_amlo','remaining_tablets':3,'requested_packs':1,'idempotency_key':'vapi:call:tool'}
    first=post(client,'/refills/draft',roles['parent'],payload)
    again=post(client,'/refills/draft',roles['parent'],payload)
    assert first == again
    state=client.get('/api/context',headers=roles['parent']).json()
    assert len(state['refills']) == 1 and len(state['events']) == 1
