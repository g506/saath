# Verification · 30 November 2026

- Python 3.13 local: 14 backend and Vapi adapter integration tests passed using isolated SQLite databases.
- Docker Python 3.12 + PostgreSQL 16: the same 14 tests passed against PostgreSQL. Alembic applied initial schema successfully during app startup.
- React TypeScript check and Vite production build passed.
- Installed Chrome: deterministic Playwright refill journey passed using separate parent, family, and merchant browser profiles, sharing only the role-specific invitation links. It corrects two tablets to three in one draft, submits, approves, accepts with ETA, records simulated delivery, and reloads the parent page to verify persistence.
- Desktop family and parent screenshots and a 390px mobile screenshot inspected. Mobile decoration overlap and delivered-status presentation corrected; final production build passed.
- Docker Compose application built and started with PostgreSQL. Health endpoint verifies a database connection.

Run the browser check against a running app:

```sh
cd apps/web
SAATH_TEST_URL=http://127.0.0.1:8000 npm run test:e2e
```

The test uses an installed Google Chrome. Screenshots are written to ignored `apps/web/test-results/`.

Vapi unit/integration checks cover scoped JWT claims, role restrictions, webhook authentication, provider-verified call binding, session isolation, shared business services, repeated webhook preparation, and rejected unauthorized tools. A further regression verifies that approved medicine, quantity, and quote cannot be changed under an old approval; replacement purchase details start an unapproved draft. They mock provider call lookup; they do not establish live recognition, spoken Hindi quality, microphone behavior, or end-to-end provider authentication. Those checks require configured credentials and a real browser conversation using the evaluation in `docs/voice.md`.

## Account update

- 21 backend tests pass on SQLite and PostgreSQL, including account isolation, demo account credentials and password hashing, persistent sessions, logout revocation, role restrictions, invitation expiry, cross-origin rejection, login throttling, and Secure cookies on HTTPS.
- Two Chrome tests pass: wrong-password rejection and dummy-account login/reload/logout, plus new-account registration, saved medicine setup, and the parent/family/pharmacy refill journey across separate browser profiles.
- Desktop and mobile sign-in screenshots inspected.

## Scheduled parent check-ins

- 32 backend tests pass on SQLite and PostgreSQL. New cases cover plan ownership/versioning, connection and dummy-account gates, confirmed/corrected readings, sugar units and actual reading context, preview isolation, parent identity/agreement, duplicate dispatch, no-answer, unknown provider outcomes, date/time medicine reports, early provider-verified binding and paused plans.
- The phone check-in browser scenario registers a family, saves a prescribed medicine and its times, configures call questions, previews BP correction, sugar not measured, a taken dose and walk duration, and reloads persisted results. A second preview starts without carrying answers from the previous preview.
- Live Twilio/Vapi calls are not yet verified: the imported caller number, saved check-in assistant, private key and organization ID must be configured first. Tests mock the provider and do not dial.

## Single-page interface

The current browser suite checks account login/logout, call-plan configuration and previewed BP/sugar/medicine/walk answers, and the top-right Parent/Children toggle. The toggle stays on `/`, persists the selected view after reload, preserves unsaved call-plan edits and has no sidebar or section tabs. Desktop and mobile captures cover both views. Legacy refill/pharmacy browser screens were removed; their backend rules remain covered by the API tests.

## Submission audit

- GitHub repository `g506/saath` is public. Application/configuration Python, TypeScript, TSX and CSS total 1,840 lines across 24 files (excluding browser tests, dependencies and generated output). Git history records implementation commits on 30 November 2026; eligibility and authorship remain for the organizers to assess.
- Root `docker-compose.yml` builds the application and publishes `8000:8000`. PostgreSQL starts automatically with a fresh volume and migrations.
- A separate copy exported from Git was built and started with no `.env`, cleared provider environment variables, and a new database. `/api/health` returned `ok`; `/` served the built React application.
- All three Chrome tests passed against that fresh instance: demo login/logout, account and questionnaire preview, and desktop/mobile Parent/Children switching. No phone calls were made.
- Tracked `.env.example` contains blank provider credentials and a local database default. Live voice requires provider setup; key-free account/configuration/preview flows work without it.
- No YouTube submission URL is recorded in the repository. Video visibility, duration (at most three minutes), and final submission remain unverified.

## Care progress KPIs

Children view has daily confirmed taken-dose and measured-reading totals, walk status, saved-check configuration, and a selectable activity calendar for the last 30 days. Parent view has three larger daily progress cards. Calendar dates use the saved plan timezone. Corrections replace prior reports for the same dose/reading; unconfirmed answers, not-measured readings and questionnaire previews do not add activity. Missing reports remain unconfirmed; current configuration is not used to infer historical adherence.

The four-test Chrome suite checks latest-answer corrections, unconfirmed-dose exclusion, saved-plan KPI updates, selectable historical readings, shared Parent/Children totals, preview isolation and mobile overflow.

## Direct Twilio + OpenAI IVR

37 backend tests pass with isolated SQLite and a separate Docker PostgreSQL database. All four Chrome browser scenarios also pass. New mocked-provider tests cover personalised Hindi consent, read-back and correction, saving only after confirmation, duplicate webhook delivery, invalid signatures/call binding, stale turns, extraction timeout, out-of-order status callbacks and strict OpenAI extraction requests with `store=false`. Provider lookup and OpenAI responses are mocked: no carrier delivery or real speech recognition has been claimed. Live calls still require a rotated Twilio token and OpenAI key.

## Parent phone-style interface

Parent view presents the browser companion as a phone-call screen. The timer starts only on the provider call-start event; mute requires a connected call; end cancels pending connection work. Five Chrome browser scenarios pass, including desktop/mobile layout, the on-screen mobile call button, and cancelling a delayed connection without contacting the voice provider. Carrier calls still take place through the parent’s actual phone; the browser screen does not pretend a phone-network call is active.
