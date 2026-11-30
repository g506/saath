from fastapi import Header, Request, HTTPException
from apps.api.services import authenticate, Actor
from apps.api.accounts import require_account

def get_actor(request: Request, authorization: str | None = Header(default=None), x_saath_role: str = Header(default='family')):
    if authorization and authorization.startswith('Bearer '):
        return authenticate(authorization[7:])
    account = require_account(request.cookies.get('saath_account'))
    if x_saath_role not in ('parent', 'family', 'merchant'):
        raise HTTPException(403, 'Unknown care role.')
    return Actor(account.care_session_id, x_saath_role)
