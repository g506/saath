"""Saved-assistant Vapi transport. Business rules remain in services."""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.request
import urllib.error
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import String, Integer, ForeignKey, select, update
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base, SessionLocal
from ... import services
from ...auth import get_actor

router = APIRouter(prefix='/api/voice', tags=['voice'])


class VoiceChallenge(Base):
    __tablename__ = 'voice_challenges'
    nonce: Mapped[str] = mapped_column(String(80), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey('care_sessions.id'))
    expires_at: Mapped[int] = mapped_column(Integer)
    call_id: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)


def parent_actor(actor=Depends(get_actor)):
    if actor.role != 'parent':
        raise HTTPException(403, 'Parent role required')
    return actor


def settings():
    names = ['VAPI_PRIVATE_API_KEY', 'VAPI_ORG_ID', 'VAPI_ASSISTANT_ID', 'VAPI_SERVER_SECRET', 'APP_ORIGIN']
    return {name: os.getenv(name, '').strip() for name in names}


def public_jwt(config):
    def encode(value):
        return base64.urlsafe_b64encode(json.dumps(value, separators=(',', ':')).encode()).rstrip(b'=').decode()
    now = int(time.time())
    payload = {'orgId': config['VAPI_ORG_ID'], 'iat': now, 'exp': now + 600,
               'token': {'tag': 'public', 'restrictions': {
                   'allowedOrigins': [config['APP_ORIGIN'].rstrip('/')],
                   'allowedAssistantIds': [config['VAPI_ASSISTANT_ID']]}}}
    data = encode({'alg': 'HS256', 'typ': 'JWT'}) + '.' + encode(payload)
    signature = hmac.new(config['VAPI_PRIVATE_API_KEY'].encode(), data.encode(), hashlib.sha256).digest()
    return data + '.' + base64.urlsafe_b64encode(signature).rstrip(b'=').decode()


@router.get('/config')
def voice_config(response: Response, actor=Depends(parent_actor)):
    response.headers['Cache-Control'] = 'no-store'
    config = settings()
    if not all(config.values()):
        return {'enabled': False, 'message': 'Live browser voice is not configured. Use the labelled key-free demo below.'}
    nonce = secrets.token_urlsafe(32)
    with SessionLocal.begin() as db:
        db.add(VoiceChallenge(nonce=nonce, session_id=actor.session_id, expires_at=int(time.time()) + 600))
    context = services.context(actor)
    timezone = context['profile'].get('timezone', 'Asia/Kolkata')
    return {'enabled': True, 'assistant_id': config['VAPI_ASSISTANT_ID'], 'public_key': public_jwt(config),
            'binding_nonce': nonce, 'timezone': timezone, 'local_date': datetime.now(ZoneInfo(timezone)).date().isoformat()}


def fetch_call(call_id, private_key):
    request = urllib.request.Request('https://api.vapi.ai/call/' + call_id,
                                     headers={'Authorization': 'Bearer ' + private_key})
    try:
        with urllib.request.urlopen(request, timeout=8) as result:
            return json.load(result)
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise HTTPException(502, 'Could not verify voice call. Try again.')


class BindInput(BaseModel):
    call_id: str


@router.post('/bind')
async def bind_call(body: BindInput, actor=Depends(parent_actor)):
    config = settings()
    if not all(config.values()):
        raise HTTPException(503, 'Live voice is not configured')
    try:
        UUID(body.call_id)
    except ValueError:
        raise HTTPException(422, 'Invalid call id')
    call = await asyncio.to_thread(fetch_call, body.call_id, config['VAPI_PRIVATE_API_KEY'])
    if call.get('id') != body.call_id or call.get('assistantId') != config['VAPI_ASSISTANT_ID'] or call.get('orgId') != config['VAPI_ORG_ID'] or call.get('type') != 'webCall' or call.get('status') == 'ended':
        raise HTTPException(403, 'Call is not an active authorized Saath browser call')
    # This value is read from Vapi's server response, never the bind request.
    nonce = ((call.get('assistantOverrides') or {}).get('metadata') or {}).get('saath_binding_nonce')
    if not nonce:
        nonce = ((call.get('assistant') or {}).get('metadata') or {}).get('saath_binding_nonce')
    if not isinstance(nonce, str):
        raise HTTPException(403, 'Voice call lacks a binding challenge')
    with SessionLocal.begin() as db:
        record = db.get(VoiceChallenge, nonce)
        if not record or record.session_id != actor.session_id or record.expires_at < int(time.time()):
            raise HTTPException(403, 'Voice binding challenge is invalid or expired')
        if record.call_id == body.call_id:
            return {'bound': True}
        result = db.execute(update(VoiceChallenge).where(VoiceChallenge.nonce == nonce, VoiceChallenge.call_id.is_(None)).values(call_id=body.call_id))
        if result.rowcount != 1:
            raise HTTPException(409, 'Voice binding challenge already used')
    return {'bound': True}


def dispatch(actor, name, arguments):
    if name == 'get_parent_context':
        result = services.context(actor)
        timezone = result['profile'].get('timezone', 'Asia/Kolkata')
        return {**result, 'local_date': datetime.now(ZoneInfo(timezone)).date().isoformat(), 'timezone': timezone}
    if name == 'get_request_status':
        request_id = arguments.get('request_id')
        context = services.context(actor)
        for key in ('refills', 'callbacks'):
            for item in context[key]:
                if item['id'] == request_id:
                    return item
        raise HTTPException(404, 'Request not found in authorized care session')
    operations = {
        'prepare_checkin_report': ('checkin_draft', None),
        'confirm_checkin_report': ('checkin_confirm', 'report_id'),
        'prepare_refill_request': ('refill_draft', None),
        'submit_refill_request': ('refill_submit', 'request_id'),
        'request_family_callback': ('callback_create', None),
    }
    if name not in operations:
        raise HTTPException(400, 'Unknown or unauthorized tool')
    operation, id_field = operations[name]
    payload = dict(arguments)
    entity_id = payload.pop(id_field, None) if id_field else None
    if id_field and not entity_id:
        raise HTTPException(422, 'Prepared request id required')
    return services.execute(actor, operation, payload, entity_id)


@router.post('/webhook')
async def webhook(body: dict, authorization: str = Header(default='')):
    secret = os.getenv('VAPI_SERVER_SECRET', '')
    if not secret or not hmac.compare_digest(authorization, 'Bearer ' + secret):
        raise HTTPException(401, 'Invalid voice server credential')
    message = body.get('message', {})
    if not isinstance(message, dict):
        raise HTTPException(422, 'Invalid event')
    from ...checkin_calls import handle_webhook
    outbound = await asyncio.to_thread(handle_webhook, message)
    if outbound is not None:
        return outbound
    if message.get('type') != 'tool-calls':
        return {'received': True}
    call_id = (message.get('call') or {}).get('id')
    with SessionLocal() as db:
        binding = db.scalar(select(VoiceChallenge).where(VoiceChallenge.call_id == call_id)) if call_id else None
        # A call can outlive its ten-minute start token, but never grants indefinite access.
        if binding and binding.expires_at + 3600 >= int(time.time()):
            actor = services.Actor(binding.session_id, 'parent')
        else:
            actor = None
    calls = message.get('toolCallList', [])
    if not isinstance(calls, list) or len(calls) > 20:
        raise HTTPException(422, 'Invalid tool list')
    results = []
    for tool in calls:
        tool_id = tool.get('id', '')
        try:
            if not actor:
                raise HTTPException(409, 'Voice binding pending or expired. Wait briefly and retry; no action performed.')
            function = tool.get('function') or {}
            arguments = function.get('arguments', {})
            if isinstance(arguments, str):
                arguments = json.loads(arguments)
            if not isinstance(arguments, dict):
                raise ValueError('Tool arguments must be an object')
            if function.get('name') in ('prepare_refill_request', 'prepare_checkin_report'):
                if not isinstance(tool_id, str) or not tool_id or len(tool_id) > 100:
                    raise ValueError('Stable tool call id required')
                arguments['idempotency_key'] = 'vapi:' + str(call_id) + ':' + tool_id
            result = dispatch(actor, function.get('name'), arguments)
        except HTTPException as exc:
            result = {'error': exc.detail, 'status_code': exc.status_code, 'action_succeeded': False}
        except (ValueError, TypeError, KeyError):
            result = {'error': 'Invalid tool arguments; clarify and retry.', 'action_succeeded': False}
        results.append({'toolCallId': tool_id, 'result': json.dumps(result, ensure_ascii=False)})
    return {'results': results}
