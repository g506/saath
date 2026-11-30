"""Password accounts and revocable, HttpOnly browser sessions."""
import hashlib
import hmac
import os
import re
import secrets
import time

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, ForeignKey, Integer, String, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column
from apps.api.db import Base, CareSession, Credential, SessionLocal
from apps.api.services.workflow import initial_state, uid

router = APIRouter(prefix='/api/auth', tags=['accounts'])
COOKIE = 'saath_account'
LIFETIME = 30 * 24 * 60 * 60

class Account(Base):
    __tablename__ = 'accounts'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(256))
    care_session_id: Mapped[str] = mapped_column(ForeignKey('care_sessions.id'), unique=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)

class LoginSession(Base):
    __tablename__ = 'login_sessions'
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey('accounts.id'))
    expires_at: Mapped[int] = mapped_column(Integer)

class LoginThrottle(Base):
    __tablename__ = 'login_throttles'
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer)
    window_until: Mapped[int] = mapped_column(Integer)

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def password_hash(password):
    salt = secrets.token_hex(16)
    hashed = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return f'scrypt${salt}${hashed}'

def password_matches(password, encoded):
    try:
        method, salt, expected = encoded.split('$')
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
        return method == 'scrypt' and hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

DUMMY_HASH = password_hash(secrets.token_urlsafe(24))

def seed_demo():
    with SessionLocal.begin() as db:
        if db.scalar(select(Account).where(Account.username == 'testuer')):
            return
        sid = uid('session')
        state = initial_state()
        state['profile']['is_demo'] = True
        db.add(CareSession(id=sid, state=state))
        db.flush()
        db.add(Account(id=uid('user'), username='testuer', display_name='Test user',
                       password_hash=password_hash('tesuser'), care_session_id=sid, is_demo=True))

def require_account(saath_account: str | None = Cookie(default=None)):
    with SessionLocal() as db:
        login = db.get(LoginSession, digest(saath_account)) if saath_account else None
        if not login or login.expires_at <= int(time.time()):
            raise HTTPException(401, 'Please sign in to your Saath account.')
        account = db.get(Account, login.account_id)
        if not account:
            raise HTTPException(401, 'Please sign in to your Saath account.')
        return account

def account_result(account):
    return {'user': {'id': account.id, 'username': account.username, 'display_name': account.display_name,
                     'is_demo': account.is_demo},
            'session_id': account.care_session_id, 'tokens': {}, 'account': True}

def establish_login(db, account, request, response):
    # Logging in replaces this browser's previous session, without affecting other devices.
    old = request.cookies.get(COOKIE)
    previous = db.get(LoginSession, digest(old)) if old else None
    if previous:
        db.delete(previous)
    token = secrets.token_urlsafe(48)
    db.add(LoginSession(digest=digest(token), account_id=account.id, expires_at=int(time.time()) + LIFETIME))
    secure = request.url.scheme == 'https' or os.getenv('APP_ORIGIN', '').startswith('https://')
    response.set_cookie(COOKIE, token, max_age=LIFETIME, httponly=True, secure=secure, samesite='lax', path='/')
    response.headers['Cache-Control'] = 'no-store'
    return account_result(account)

class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)

class RegisterInput(LoginInput):
    password: str = Field(min_length=10, max_length=256)
    display_name: str = Field(min_length=1, max_length=100)
    parent_name: str = Field(min_length=1, max_length=100)

@router.post('/register', status_code=201)
def register(body: RegisterInput, request: Request, response: Response):
    username = body.username.strip().lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{2,63}', username):
        raise HTTPException(422, 'Use 3–64 letters, numbers, dots, hyphens or underscores for your username.')
    if not body.display_name.strip() or not body.parent_name.strip():
        raise HTTPException(422, 'Your name and parent’s name are required.')
    try:
        with SessionLocal.begin() as db:
            if username == 'testuer' or db.scalar(select(Account).where(Account.username == username)):
                raise HTTPException(409, 'This username is already in use.')
            sid = uid('session')
            state = initial_state()
            state['profile'].update(name=body.parent_name.strip(), family_name=body.display_name.strip(), is_demo=False)
            state['medicines'] = []
            db.add(CareSession(id=sid, state=state))
            db.flush()
            account = Account(id=uid('user'), username=username, display_name=body.display_name.strip(),
                              password_hash=password_hash(body.password), care_session_id=sid, is_demo=False)
            db.add(account)
            db.flush()
            return establish_login(db, account, request, response)
    except IntegrityError:
        raise HTTPException(409, 'This username is already in use.')

@router.post('/login')
def login(body: LoginInput, request: Request, response: Response):
    username = body.username.strip().lower()
    throttle_key = digest(username)
    now = int(time.time())
    with SessionLocal.begin() as db:
        throttle = db.get(LoginThrottle, throttle_key)
        if throttle and throttle.window_until > now and throttle.attempts >= 8:
            raise HTTPException(429, 'Too many sign-in attempts. Try again in five minutes.', headers={'Retry-After': '300'})
        account = db.scalar(select(Account).where(Account.username == username))
        valid = password_matches(body.password, account.password_hash if account else DUMMY_HASH)
        if valid:
            if throttle:
                db.delete(throttle)
            return establish_login(db, account, request, response)
        if not throttle:
            db.add(LoginThrottle(key=throttle_key, attempts=1, window_until=now + 300))
        elif throttle.window_until <= now:
            throttle.attempts, throttle.window_until = 1, now + 300
        else:
            throttle.attempts += 1
    raise HTTPException(401, 'Username or password is incorrect.')

@router.get('/me')
def me(response: Response, account=Depends(require_account)):
    response.headers['Cache-Control'] = 'no-store'
    return account_result(account)

@router.post('/logout')
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    with SessionLocal.begin() as db:
        login = db.get(LoginSession, digest(token)) if token else None
        if login:
            db.delete(login)
    response.delete_cookie(COOKIE, path='/')
    response.headers['Cache-Control'] = 'no-store'
    return {'ok': True}

def invitations(account):
    tokens = {role: secrets.token_urlsafe(32) for role in ('parent', 'family', 'merchant')}
    with SessionLocal.begin() as db:
        for role, token in tokens.items():
            db.add(Credential(digest=digest(token), session_id=account.care_session_id, role=role,
                              expires_at=int(time.time()) + 7 * 24 * 60 * 60))
    return {'session_id': account.care_session_id, 'tokens': tokens}
