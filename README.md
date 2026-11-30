<p align="center">
  <img src="apps/web/public/brand/saath-logo.svg" alt="Saath" width="240"/>
</p>

# Saath · साथ

The pitch deck is public at [`/deck`](https://saath-app-production.up.railway.app/deck/), with no sign-in required. The [PDF version](https://saath-app-production.up.railway.app/deck/saath-pitch-deck.pdf) is available on the same site.

A Hindi/Hinglish family check-in app with one page and a **Parent / Children** toggle at the top right. React + TypeScript + FastAPI + PostgreSQL, with Vapi browser voice and either Twilio + OpenAI or Vapi for outbound calls.

**Parent view**

![Saath Parent view with daily progress and voice companion](docs/images/parent-view-phone.png)

**Children view**

![Saath Children view with care KPIs and monthly activity chart](docs/images/children-view.png)

[Open Saath](https://saath-app-production.up.railway.app/)

## One page, two views

- **Children:** see daily medicine, reading and walk KPIs, saved-check configuration, and a GitHub-style activity calendar; configure the parent’s phone number, call times, BP/sugar questions, medicine timings and walk question; review recorded answers on the same page. Care details and saved medicines expand inline.
- **Parent:** a phone-style call screen with Saath’s identity, call status, connected-call timer, mute/repeat/end controls and the latest spoken response; daily progress cards and saved medicines stay alongside it.

Switch views without leaving the page. Unsaved call-plan edits stay in place when switching. There is no sidebar, pharmacy console or Today/Requests/Calls/Activity navigation.

## Start with Docker

```sh
docker compose up --build
```

No `.env` file or provider keys are required. `docker-compose.yml` publishes the app on port **8000** and starts PostgreSQL automatically. For optional live voice, copy `.env.example` to `.env` and configure your own credentials.

Open http://localhost:8000 and create an account, or use the shared dummy account:

- Username: **testuer**
- Password: **tesuser**

New accounts start with their own care profile and no sample medicines. In Children view, expand **Care details & saved medicines** to add an existing prescribed medicine, then set its exact times in the call plan.

## Voice and scheduled calls

**Preview questionnaire** works without phone credentials and does not dial or create health records. Live phone check-ins support direct Twilio + OpenAI (`CALL_PROVIDER=twilio`), or a saved Vapi check-in assistant with an imported Twilio number (`CALL_PROVIDER=vapi`). Plans start paused; the shared dummy account cannot make live phone calls.

See [phone check-in setup](docs/phone-checkins.md) for Twilio connection, credentials and scheduling behavior, and [browser voice setup](docs/voice.md) for the parent companion. Browser microphone access requires HTTPS or localhost.

In the demo account’s Parent view, **Talk to Saath** plays a bundled 40-second Hindi conversation with Play/Pause, Replay and Stop controls. It asks about BP medicine and an evening walk, then reminds the parent to measure BP before bed if included in their care plan. Both sides are scripted, with Hindi audio generated offline using the installed Lekha voice; the demo needs no API keys or microphone and saves no sample answers to care records. The transcript is available under “Read the demo script.”

## Develop without Docker

Use Python 3.12/3.13 and Node 22+.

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

SQLite is for local development. Docker and hosted deployments use PostgreSQL. For hot reload, run `npm run dev` from `apps/web` alongside the API; Vite proxies `/api` to port 8000.

```sh
.venv/bin/python -m pytest tests -q
cd apps/web
npm run build
npm run test:e2e
```

The browser tests use an installed Google Chrome and a running app at http://127.0.0.1:8000. See [verification](docs/verification.md), [API contract](docs/api-contract.md) and [deployment](docs/deployment.md).

## Accounts and reports

Passwords use salted scrypt hashes. Browser sessions use revocable HttpOnly, SameSite cookies, with Secure enabled on HTTPS. Each registered account owns a separate care profile. The dummy account is shared and contains sample data only. Email verification and password recovery are not yet implemented.

Saath records parent-confirmed reports. It does not diagnose, recommend medicines or change treatment. Unanswered questions stay unconfirmed. This prototype does not replace medical care.
