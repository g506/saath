# Saath · साथ

A Hindi/Hinglish medicine companion prototype with persistent user accounts and a separate dummy family profile. React + FastAPI + PostgreSQL, with optional Vapi browser voice. Parent confirmation, family approval, and simulated pharmacy fulfilment share the same persisted records.

![Saath family dashboard showing the dummy care profile, medicine reports, refill requests, and callback updates](docs/images/family-dashboard.png)

## Start with Docker

```sh
cp .env.example .env
docker compose up --build
```

Open http://localhost:8000 and create an account, or sign in to the shared dummy account with username **testuer** and password **tesuser**. New accounts start with their own parent/family names and an empty medicine plan. Add an existing prescribed plan from **Care profile**. Use the sharing icon for role-specific links that work on another browser or device and expire after seven days. Phone microphone use requires HTTPS; a plain LAN HTTP address does not enable live voice.

The application requires sign-in; typed workflows work without voice credentials. Pharmacy fulfilment and catalogue prices are always simulated. Live voice requires a saved Vapi assistant and credentials; see [voice setup](docs/voice.md).

## Automated parent phone check-ins

From **Family dashboard → Calls**, configure the parent’s number, call days/times and timezone, BP/sugar questions, exact saved medicine timings, and the daily walk question. Each call records separately confirmed answers. The child can review call history and incomplete check-ins in the app.

Try **Preview questionnaire** without dialing. Live calls use a Twilio number imported into Vapi and a saved check-in assistant. Plans start paused; shared dummy accounts cannot make phone calls. See the [phone check-in setup](docs/phone-checkins.md) for credentials, Twilio connection and scheduling behavior.

## Develop without Docker

Use Python 3.12 or 3.13 and Node 22+.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cd apps/web
npm ci
npm run build
cd ../..
DATABASE_URL=sqlite:///./saath.db alembic upgrade head
DATABASE_URL=sqlite:///./saath.db uvicorn apps.api.main:app --reload --port 8000
```

SQLite is a local convenience. Docker and hosted deployments use PostgreSQL. For frontend hot reload, run `npm run dev` from `apps/web` alongside the API; Vite proxies `/api` to port 8000.

```sh
.venv/bin/python -m pytest tests -q
cd apps/web && npm run build
```

## Demo journey

See [demo guide](docs/demo.md), [API contract](docs/api-contract.md), [deployment](docs/deployment.md), and [verification results](docs/verification.md).

This is a prototype with fictional medicine plans, sample prices, capability links, and no real purchases or outbound messages. Phone calls require explicit configuration and parent agreement. Do not put real patient data into this demo. Dose reports describe what a parent reports; Saath does not prescribe, change dosing, or infer adherence from silence.

## Accounts

Passwords use salted scrypt hashes. Browser login sessions use HttpOnly, SameSite cookies (Secure on HTTPS), expire after 30 days, and are revoked on sign-out. Account records and care profiles persist in PostgreSQL. Failed sign-in attempts are throttled. An account owner can use the three prototype views for their own care profile; the pharmacy view remains a simulation. Shared invitation links grant only their named role.

`testuer` / `tesuser` is a deliberately shared dummy account. Its sample family and medicines are separate from registered accounts. Demo reset affects everyone using this one shared dummy profile, and cannot reset a registered user's profile. Username/password registration is supported; email verification and password recovery are not yet implemented.
