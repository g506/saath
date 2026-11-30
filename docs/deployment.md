# Deployment

The Docker image builds React and serves it from FastAPI on one origin. PostgreSQL is a separate service. Railway detects the root Dockerfile. Set the service health-check path to `/api/health` with a 120-second timeout. These settings are configured on the dedicated hosted service; no deprecated `railway.json` is used.

## Railway

From this checkout:

```sh
railway up
```

Use a dedicated Saath project and add PostgreSQL. Set the application service's `DATABASE_URL` to `${{Postgres.DATABASE_URL}}` (use your database service's actual name). Set `APP_ORIGIN` to the generated HTTPS application origin, then configure the Vapi variables from `.env.example` only when enabling live voice.

Generate an HTTPS domain for the application. Verify the exact deployment reaches `SUCCESS`, then check `/api/health` and sign-in, the Parent / Children toggle, and the key-free questionnaire preview. An uploaded or queued deployment is not a successful deployment.

The app's SQLite default is for local development only. Always supply PostgreSQL on Railway; container-local SQLite is not durable across deployments. Keep private provider keys server-side and webhook server credentials set on the saved Vapi tool configuration. Configure an assistant-scoped JWT and test the actual phone microphone on HTTPS.

## Demo access

Visitors sign in or create a persistent username/password account. Each account owns a separate care profile. The seeded shared dummy account is `testuer` / `tesuser`. Account owners can create parent, family, and pharmacy invitation links that expire after seven days. Sharing a link grants access to that profile in the named role; keep these links private. The pharmacy role represents simulated fulfilment. This prototype has no email verification or password recovery, prescription upload, real fulfilment, or outbound messages.

Database schema changes are managed with Alembic. See the repository migration configuration and backend startup for the initial schema strategy. Back up persistent data before changing schemas. Demo reset is scoped to the calling family's session.

## Scheduled outbound calls

See [phone check-ins](phone-checkins.md) for the imported Twilio number and saved outbound assistant. The app runs a durable scheduler with `IVR_SCHEDULER_ENABLED=true`; keep Railway application sleeping disabled. Every account’s call plan is paused until that family explicitly saves an enabled plan. PostgreSQL coordinates scheduled slots across replicas. The shared dummy account cannot make live calls.
