# Saath · साथ

A Hindi/Hinglish medicine companion prototype for one fictional family. React + FastAPI + PostgreSQL, with optional Vapi browser voice. Parent confirmation, family approval, and simulated pharmacy fulfilment share the same persisted records.

## Start with Docker

```sh
cp .env.example .env
docker compose up --build
```

Open http://localhost:8000/parent. Use **Share demo** to open the family and pharmacy views on another browser or device. Phone microphone use requires HTTPS; a plain LAN HTTP address does not enable live voice.

The default mode is a key-free demo with explicit forms and confirmation. Pharmacy fulfilment and catalogue prices are always simulated. Live voice requires a saved Vapi assistant and credentials; see [voice setup](docs/voice.md).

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
DATABASE_URL=sqlite:///./saath.db uvicorn apps.api.main:app --reload --port 8000
```

SQLite is a local convenience. Docker and hosted deployments use PostgreSQL. For frontend hot reload, run `npm run dev` from `apps/web` alongside the API; Vite proxies `/api` to port 8000.

```sh
.venv/bin/python -m pytest tests -q
cd apps/web && npm run build
```

## Demo journey

See [demo guide](docs/demo.md), [API contract](docs/api-contract.md), [deployment](docs/deployment.md), and [verification results](docs/verification.md).

This is a prototype with fictional medicine plans, sample prices, capability links, and no real purchases, messages, or phone calls. Do not put real patient data into this demo. Dose reports describe what a parent reports; Saath does not prescribe, change dosing, or infer adherence from silence.
