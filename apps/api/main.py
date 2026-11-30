from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
import os
import asyncio
from contextlib import suppress
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from apps.api.db import init_db, SessionLocal
from sqlalchemy import text
from apps.api.auth import get_actor
from apps.api.services import context, execute
from apps.api.accounts import router as account_router, seed_demo, require_account, invitations
from apps.api.checkin_calls import router as checkin_router, scheduler_loop

@asynccontextmanager
async def lifespan(app):
    init_db()
    seed_demo()
    task = asyncio.create_task(scheduler_loop()) if os.getenv('IVR_SCHEDULER_ENABLED','true').lower()=='true' else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

app = FastAPI(title='Saath API', version='0.2.0', lifespan=lifespan)
app.include_router(account_router)
app.include_router(checkin_router)
from apps.api.integrations.twilio import router as twilio_router
app.include_router(twilio_router)

@app.middleware('http')
async def protect_browser_mutations(request: Request, call_next):
    origin = request.headers.get('origin')
    allowed = {str(request.base_url).rstrip('/'), os.getenv('APP_ORIGIN', '').rstrip('/')}
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and origin and origin.rstrip('/') not in allowed:
        return JSONResponse({'detail': 'Cross-origin action rejected.'}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/api/health')
def health():
    with SessionLocal() as db:
        db.execute(text('SELECT 1'))
    return {'status': 'ok'}

@app.post('/api/sessions', status_code=201)
def sessions(account=Depends(require_account)):
    return invitations(account)

@app.get('/api/context')
def get_context(actor=Depends(get_actor)):
    return context(actor)

@app.get('/api/requests/{request_id}')
def get_request(request_id: str, actor=Depends(get_actor)):
    state = context(actor)
    for collection in ('refills', 'callbacks', 'checkins'):
        for item in state[collection]:
            if item['id'] == request_id:
                return item
    raise HTTPException(404, 'Request not found in this demo session.')

# Every service validates consequential fields; unknown UI metadata is ignored.
def register(path, operation):
    def handler(payload: dict, actor=Depends(get_actor)):
        return execute(actor, operation, payload)
    app.add_api_route('/api'+path, handler, methods=['POST'], name=operation)

def register_entity(path, operation):
    def handler(entity_id: str, payload: dict, actor=Depends(get_actor)):
        return execute(actor, operation, payload, entity_id)
    app.add_api_route('/api'+path, handler, methods=['POST'], name=operation)

register('/profile', 'profile_update')
register('/medicines', 'medicine_add')
register('/refills/draft', 'refill_draft')
register_entity('/refills/{entity_id}/submit', 'refill_submit')
register_entity('/refills/{entity_id}/decision', 'refill_decision')
register_entity('/refills/{entity_id}/fulfil', 'refill_fulfil')
register_entity('/refills/{entity_id}/resolve', 'refill_resolve')
register('/checkins/draft', 'checkin_draft')
register_entity('/checkins/{entity_id}/confirm', 'checkin_confirm')
register('/callbacks', 'callback_create')
register_entity('/callbacks/{entity_id}/respond', 'callback_respond')

@app.post('/api/reset')
def reset(actor=Depends(get_actor)):
    return execute(actor, 'reset', {})

# Imported before startup so the provider's durable binding tables join metadata.
try:
    from apps.api.integrations.vapi import router as voice_router
    app.include_router(voice_router)
except ModuleNotFoundError as exc:
    if exc.name not in ('apps.api.integrations', 'apps.api.integrations.vapi'):
        raise

WEB_DIST = Path(__file__).resolve().parents[1] / 'web' / 'dist'
DECK_DIR = Path(__file__).resolve().parents[2] / 'deck'

@app.get('/deck', include_in_schema=False)
def deck():
    return RedirectResponse('/deck/')

app.mount('/deck', StaticFiles(directory=DECK_DIR, html=True), name='deck')

@app.get('/{path:path}', include_in_schema=False)
def frontend(path: str):
    if path == 'api' or path.startswith('api/'):
        raise HTTPException(404, 'API route not found.')
    candidate = (WEB_DIST / path).resolve()
    if candidate.is_relative_to(WEB_DIST.resolve()) and candidate.is_file():
        return FileResponse(candidate)
    if (WEB_DIST / 'index.html').is_file():
        return FileResponse(WEB_DIST / 'index.html')
    raise HTTPException(404, 'Frontend not built. Run npm run build in apps/web.')
