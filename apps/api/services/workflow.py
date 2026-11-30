from __future__ import annotations
import copy
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select, text
from apps.api.db import CareSession, Credential, SessionLocal, engine

MEDICINES = [
    {'id': 'med_amlo', 'name': 'Amlodipine', 'strength': '5 mg', 'label': 'Subah wali dawai', 'pack_size': 10, 'price': 42, 'schedule': ['morning']},
    {'id': 'med_met', 'name': 'Metformin', 'strength': '500 mg', 'label': 'Raat wali dawai', 'pack_size': 15, 'price': 36, 'schedule': ['evening']},
]

@dataclass(frozen=True)
class Actor:
    session_id: str
    role: str

def now():
    return datetime.now(timezone.utc).isoformat()

def uid(prefix):
    return prefix + '_' + secrets.token_hex(8)

def initial_state():
    return {'profile': {'name': 'Asha Sharma', 'family_name': 'Priya', 'timezone': 'Asia/Kolkata', 'language': 'Hindi / Hinglish', 'is_demo': True}, 'medicines': copy.deepcopy(MEDICINES), 'refills': [], 'checkins': [], 'callbacks': [], 'stock_observations': [], 'events': [], '_idempotency': {}}

def error(message, status=409):
    raise HTTPException(status_code=status, detail=message)

def create_session():
    sid = uid('session')
    tokens = {role: secrets.token_urlsafe(32) for role in ('parent', 'family', 'merchant')}
    with SessionLocal.begin() as db:
        db.add(CareSession(id=sid, state=initial_state()))
        db.flush()
        for role, token in tokens.items():
            db.add(Credential(digest=hashlib.sha256(token.encode()).hexdigest(), session_id=sid, role=role))
    return {'session_id': sid, 'tokens': tokens}

def authenticate(token):
    if not token:
        error('A demo role token is required.', 401)
    with SessionLocal() as db:
        cred = db.get(Credential, hashlib.sha256(token.encode()).hexdigest())
        if not cred or (cred.expires_at is not None and cred.expires_at <= int(time.time())):
            error('This invitation is invalid. Open a valid demo link.', 401)
        return Actor(cred.session_id, cred.role)

def context(actor):
    with SessionLocal() as db:
        row = db.get(CareSession, actor.session_id)
        if not row:
            error('Session not found.', 404)
        state = copy.deepcopy(row.state)
        state.pop('_idempotency', None)
        if actor.role == 'merchant':
            # Pharmacy access never includes the parent's health or callback reports.
            for key in ('observations', 'checkins', 'callbacks', 'stock_observations'):
                state[key] = []
        state['local_date'] = datetime.now(ZoneInfo(state['profile']['timezone'])).date().isoformat()
        return state

def medicine(state, mid):
    item = next((m for m in state['medicines'] if m['id'] == mid), None)
    if not item:
        error('Choose a saved medicine; this reference is unclear.', 422)
    return item

def entity(state, collection, eid):
    item = next((m for m in state[collection] if m['id'] == eid), None)
    if not item:
        error('Request not found in this demo session.', 404)
    return item

def event(state, actor, action, detail):
    state['events'].insert(0, {'id': uid('event'), 'actor': actor.role, 'action': action, 'detail': detail, 'created_at': now()})

def integer(data, key, low, high):
    value = data.get(key)
    if type(value) is not int or not low <= value <= high:
        error(f'{key} must be an integer from {low} to {high}.', 422)
    return value

def require_version(item, data):
    if type(data.get('version')) is not int or data['version'] != item['version']:
        error('Details changed. Refresh and confirm the current version.')

def require_text(data, key, max_len=500):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > max_len:
        error(f'{key} is required (up to {max_len} characters).', 422)
    return value.strip()

def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError()
        return parsed.isoformat()
    except (AttributeError, TypeError, ValueError):
        error('Use a complete date and time with timezone.', 422)

ROLES = {'profile_update':'family','medicine_add':'family','refill_draft':'parent','refill_submit':'parent','refill_decision':'family','refill_fulfil':'merchant','refill_resolve':'family','checkin_draft':'parent','checkin_confirm':'parent','callback_create':'parent','callback_respond':'family','reset':'family'}
IDEMPOTENT = {'refill_submit','refill_decision','refill_fulfil','checkin_confirm','callback_create'}

def execute(actor: Actor, operation: str, data: dict, entity_id=None):
    if operation not in ROLES:
        error('Unknown action.', 404)
    if actor.role != ROLES[operation]:
        error('This role cannot perform that action.', 403)
    with SessionLocal() as db:
        if engine.dialect.name == 'sqlite':
            db.execute(text('BEGIN IMMEDIATE'))
        row = db.execute(select(CareSession).where(CareSession.id == actor.session_id).with_for_update()).scalar_one_or_none()
        if row is None:
            error('Session not found.', 404)
        state = copy.deepcopy(row.state)
        fingerprint = json.dumps([operation, entity_id, {k:v for k,v in data.items() if k != 'idempotency_key'}], sort_keys=True)
        key = None
        if operation in IDEMPOTENT or data.get('idempotency_key'):
            key = actor.role + ':' + require_text(data, 'idempotency_key', 200)
            prior = state['_idempotency'].get(key)
            if prior:
                if prior['fingerprint'] != fingerprint:
                    error('Idempotency key was already used for different details.')
                return prior['result']
        result = apply(state, actor, operation, data, entity_id)
        if key:
            state['_idempotency'][key] = {'fingerprint': fingerprint, 'result': copy.deepcopy(result)}
        row.state = state
        db.commit()
        return result

def apply(state, actor, op, data, eid):
    if op == 'profile_update':
        state['profile'].update(name=require_text(data, 'name', 100), family_name=require_text(data, 'family_name', 100))
        event(state, actor, 'Care profile updated', 'Parent and family names updated.')
        return copy.deepcopy(state['profile'])
    if op == 'medicine_add':
        name, strength = require_text(data, 'name', 100), require_text(data, 'strength', 100)
        label = require_text(data, 'label', 100)
        period = data.get('period')
        if period not in ('morning', 'evening'):
            error('Choose the period from the existing prescribed schedule.', 422)
        pack_size = integer(data, 'pack_size', 1, 1000)
        price = integer(data, 'price', 0, 100000)
        med = {'id': uid('med'), 'name': name, 'strength': strength, 'label': label,
               'pack_size': pack_size, 'price': price, 'schedule': [period]}
        state['medicines'].append(med)
        event(state, actor, 'Saved medicine added', name + ' ' + strength)
        return copy.deepcopy(med)
    if op == 'reset':
        if not state['profile'].get('is_demo', True):
            error('Reset is available only for the dummy demo profile.', 403)
        state.clear()
        state.update(initial_state())
        event(state, actor, 'Demo reset', 'Only this fictional family session was reset.')
        return {'ok': True}
    if op == 'refill_draft':
        med = medicine(state, data.get('medicine_id'))
        remaining = integer(data, 'remaining_tablets', 0, 1000)
        packs = integer(data, 'requested_packs', 1, 20)
        item = entity(state, 'refills', data['draft_id']) if data.get('draft_id') else None
        if item and item['status'] != 'draft':
            error('Only an unsubmitted draft may be corrected.')
        if item is None:
            # Reuse an open draft for this medicine, even after a repeated prepare tool call.
            item = next((r for r in state['refills'] if r['status'] == 'draft' and r['medicine_id'] == med['id']), None)
        if item is None:
            item = {'id': uid('refill'), 'created_at': now(), 'version': 0, 'status': 'draft', 'delivery_eta': None, 'issue_resolved': False, 'merchant_confirmed': False}
            state['refills'].insert(0, item)
        item.update(medicine_id=med['id'], medicine_name=med['name']+' '+med['strength'], remaining_tablets=remaining, requested_packs=packs, quote=med['price'] * packs, pack_size=med['pack_size'], pharmacy='Seva Pharmacy', quote_source='Sample demo catalogue', version=item['version'] + 1)
        event(state, actor, 'Refill draft prepared', f"{item['medicine_name']}: {packs} strip(s), {remaining} tablets remaining. Sample quote ₹{item['quote']}.")
        return copy.deepcopy(item)
    if op.startswith('refill_'):
        item = entity(state, 'refills', eid)
        if op == 'refill_resolve':
            if item['status'] != 'unavailable':
                error('Only an unavailable-item issue can be resolved.')
            note = require_text(data, 'note')
            item.update(issue_resolved=True, resolution_note=note)
            event(state, actor, 'Unavailable issue resolved', note)
            return copy.deepcopy(item)
        require_version(item, data)
        status = item['status']
        if op == 'refill_submit':
            if status != 'draft':
                error('This draft has already been submitted.')
            item.update(status='awaiting_family_approval', parent_confirmed_version=item['version'])
            state.setdefault('stock_observations', []).insert(0, {'id': uid('stock'), 'medicine_id': item['medicine_id'], 'remaining_tablets': item['remaining_tablets'], 'source': 'Parent confirmed report', 'created_at': now(), 'refill_id': item['id']})
            action = 'Parent confirmed refill'
        elif op == 'refill_decision':
            if status != 'awaiting_family_approval':
                error('This request is not awaiting family approval.')
            action = data.get('action')
            if action == 'approve':
                item.update(status='awaiting_pharmacy_confirmation', approved_version=item['version'])
                action = 'Family approved refill'
            elif action == 'decline':
                item.update(status='declined')
                action = 'Family declined refill'
            elif action == 'clarify':
                item['clarification_note'] = require_text(data, 'note')
                action = 'Family asked for clarification'
            else:
                error('Choose approve, decline, or clarify.', 422)
        else:
            action = data.get('action')
            if action in ('accept', 'unavailable'):
                if status != 'awaiting_pharmacy_confirmation' or item.get('approved_version') != item['version']:
                    error('The pharmacy can respond only after family approval of these details.')
                if action == 'accept':
                    eta = timestamp(data.get('delivery_eta'))
                    item.update(status='confirmed', merchant_confirmed=True, delivery_eta=eta)
                    action = 'Demo pharmacy accepted refill'
                else:
                    item.update(status='unavailable', issue_resolved=False, delivery_eta=None)
                    action = 'Demo pharmacy reported item unavailable'
            elif action == 'deliver':
                if status != 'confirmed':
                    error('Only an accepted request can be marked delivered.')
                item.update(status='delivered', delivered_at=now(), delivery_source='Demo pharmacy operator — simulated fulfilment')
                action = 'Simulated delivery recorded'
            else:
                error('Choose accept, unavailable, or deliver.', 422)
        item['updated_at'] = now()
        if data.get('note'):
            item['note'] = str(data['note'])[:500]
        event(state, actor, action, item['medicine_name'])
        return copy.deepcopy(item)
    if op == 'checkin_draft':
        med = medicine(state, data.get('medicine_id'))
        try:
            report_date = date.fromisoformat(data.get('date', ''))
        except (TypeError, ValueError):
            error('Use a specific calendar date for the dose.', 422)
        if report_date > datetime.now(ZoneInfo(state['profile']['timezone'])).date():
            error('A dose report cannot be for a future date.', 422)
        period, status = data.get('period'), data.get('status')
        if period not in med['schedule'] or status not in ('taken', 'missed', 'unsure'):
            error('Choose a scheduled dose and taken, missed, or unsure.', 422)
        # Corrections target the same medicine/date/dose; confirmation must be renewed.
        item = next((r for r in state['checkins'] if (r['medicine_id'],r['date'],r['period']) == (med['id'],report_date.isoformat(),period)), None)
        if item is None:
            item = {'id': uid('checkin'), 'created_at': now(), 'version': 0}
            state['checkins'].insert(0, item)
        item.update(medicine_id=med['id'], medicine_name=med['name'], date=report_date.isoformat(), period=period, status=status, reason=str(data.get('reason') or '')[:500], confirmed=False, version=item['version']+1, source='Parent report')
        return copy.deepcopy(item)
    if op == 'checkin_confirm':
        item = entity(state, 'checkins', eid)
        require_version(item, data)
        if item['confirmed']:
            error('This dose report is already confirmed.')
        item.update(confirmed=True, confirmed_at=now())
        event(state, actor, 'Dose report confirmed', f"{item['medicine_name']} · {item['date']} {item['period']} · {item['status']}")
        return copy.deepcopy(item)
    if op == 'callback_create':
        if data.get('confirmed') is not True:
            error('Read back and confirm the callback details first.', 422)
        recipient = require_text(data, 'recipient', 100)
        if recipient.lower() != state['profile']['family_name'].lower():
            error('Choose the linked family member ' + state['profile']['family_name'] + '.', 422)
        requested_time = timestamp(data.get('requested_time'))
        item = {'id': uid('callback'), 'created_at': now(), 'recipient': recipient, 'requested_time': requested_time, 'status': 'requested', 'response': None}
        state['callbacks'].insert(0, item)
        event(state, actor, 'Family callback requested', f'{recipient} · {requested_time}')
        return copy.deepcopy(item)
    if op == 'callback_respond':
        item = entity(state, 'callbacks', eid)
        action = data.get('action')
        if item['status'] == 'completed':
            error('This callback has already been completed.')
        if action == 'acknowledge':
            item['status'] = 'acknowledged'
        elif action == 'propose':
            item.update(status='alternative_proposed', proposed_time=timestamp(data.get('proposed_time')))
        elif action == 'complete':
            if item['status'] not in ('acknowledged', 'alternative_proposed'):
                error('Acknowledge the callback before recording completion.')
            item.update(status='completed', completed_at=now())
        else:
            error('Choose acknowledge, propose, or complete.', 422)
        item['response'] = str(data.get('response') or '')[:500]
        event(state, actor, 'Callback '+item['status'].replace('_',' '), item['recipient'])
        return copy.deepcopy(item)
    error('Unknown action.', 404)
