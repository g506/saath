from fastapi import Header
from apps.api.services import authenticate

def get_actor(authorization: str | None = Header(default=None)):
    token = authorization[7:] if authorization and authorization.startswith('Bearer ') else ''
    return authenticate(token)
