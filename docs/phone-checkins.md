# Parent phone check-ins

The signed-in family account can configure automated Hindi/Hinglish or English phone check-ins from **Children** view using the top-right toggle.

## What the child configures

- Country code defaults to India (+91); the only other choices are USA (+1), Australia (+61), and Dubai / UAE (+971). Enter the national phone number beside it; Saath saves the combined international number.
- Parent timezone, days of the week, and up to four daily call times.
- Whether to ask for blood pressure, blood sugar, and the daily walk.
- Blood sugar unit (`mg/dL` or `mmol/L`) and fasting/after-meal/random context.
- Exact times for each selected saved prescribed medicine, up to four per medicine.
- Parent agreement and whether automatic calling is enabled. Plans start paused.

BP, sugar and walk questions are asked at each configured call. Medicine questions cover the doses due since the previous configured call time. A morning call can therefore ask separately about a late dose yesterday and a morning dose today; each question includes its precise local date/time. Saath records reports, not prescribing decisions or medical interpretations.

New users add existing prescribed medicines under **Care details & saved medicines** first. The shared `testuer` account can preview questionnaires but cannot enable or place live calls.

## Direct Twilio + OpenAI calls

Set the following server environment variables (or use the placeholders in `.env.example`):

```dotenv
CALL_PROVIDER=twilio
TWILIO_ACCOUNT_SID=your-account-sid
TWILIO_AUTH_TOKEN=your-rotated-auth-token
TWILIO_PHONE_NUMBER=your-Twilio-voice-number-in-E164
OPENAI_API_KEY=your-OpenAI-api-key
OPENAI_MODEL=gpt-4.1-mini
APP_ORIGIN=https://your-public-app-domain
```

Use a real account and save the parent name in **Care details & saved medicines**. Set Hindi / Hinglish as the spoken language, choose the questions and medicine times, and confirm the parent agreed. **Call parent now** asks for a final confirmation and dials the saved number. Automatic schedules remain optional and paused until explicitly enabled. The shared dummy account cannot dial.

The call starts with “Namaste [saved parent name] ji.” It confirms identity and agreement before asking health questions. Twilio speaks and transcribes Hindi; OpenAI extracts a structured answer. Every answer is read back before saving: say yes / press 1 to confirm, no / press 2 to correct, or press 3 to skip. Questions time out after three unclear attempts and stay unconfirmed. Confirmed reports use the same app records and KPIs as Vapi. This is a turn-based IVR, with pauses between questions, rather than a realtime voice stream.

Saath supplies `/api/twilio/voice/...` and `/api/twilio/status/...` URLs automatically when it creates the call; do not use the static Twilio auto-response template URL from a sample curl command. A manually placed call to that template does not attach to a Saath questionnaire. Twilio must be able to reach the app over public HTTPS. For a full account, use a voice-capable owned or verified caller number and a permitted destination. For the current free-trial experience, use the shared trial number and verified recipient shown in **Communications → Voice → Overview → Try out Voice**; the trial number may not appear in the owned-number API. Trial calls are limited to verified recipients in your country. Custom TwiML has a five-second fetch timeout and a ten-hop limit, so extra corrections or multiple medicine doses may exceed the trial flow. OpenAI extraction is bounded to four seconds; unsuccessful recognition stays unconfirmed. See [Twilio’s trial Voice guide](https://www.twilio.com/docs/usage/trials/try-out-voice).

Callbacks validate the Twilio signature, account, caller and destination, per-call nonce, call SID, and turn sequence. Retries do not duplicate confirmed reports. There is no automatic redial after an uncertain dispatch. Audio is not recorded; speech text is sent to OpenAI for extraction with `store=false`. Recognition, pronunciation and real carrier delivery still require a live test with configured credentials. Rotate any auth token shared in chat; do not commit secrets.

References: [Twilio Gather](https://www.twilio.com/docs/voice/twiml/gather), [Twilio webhook validation](https://www.twilio.com/docs/usage/security), [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs).

## Connect your Twilio number to Vapi

1. In Vapi, open **Phone Numbers → Create Phone Number → Import Twilio**.
2. Enter the voice-capable Twilio number (with country code), Twilio Account SID and Twilio Auth Token. Enter these only in the provider dashboard, not source code or chat. Import it with SMS disabled if SMS is not needed.
3. Copy the imported phone number's Vapi ID into Railway as `VAPI_PHONE_NUMBER_ID`. This is the Vapi ID, not the phone number itself.
4. Twilio trial accounts can only call verified destination numbers. Confirm the parent's destination country is enabled in Twilio Voice geographic permissions. See [Vapi's Twilio import guide](https://docs.vapi.ai/phone-numbers/import-twilio/) and [connection troubleshooting](https://docs.vapi.ai/calls/troubleshoot-call-connection-errors).

Saath calls Vapi; Vapi uses your imported Twilio number. Saath does not need to store Twilio's Auth Token.

## Provision the saved check-in assistant

Use a separate saved assistant for the outbound questionnaire, so browser refill conversations remain independent. Required Railway runtime settings:

```dotenv
VAPI_PRIVATE_API_KEY=
VAPI_ORG_ID=
VAPI_SERVER_SECRET=
VAPI_CHECKIN_ASSISTANT_ID=
VAPI_PHONE_NUMBER_ID=
APP_ORIGIN=https://saath-app-production.up.railway.app
IVR_SCHEDULER_ENABLED=true
```

For provisioning, also set `VAPI_CREDENTIAL_ID` and `VAPI_VOICE_ID` in the ignored local `.env`. The saved bearer credential in Vapi must contain exactly the same secret as Railway's `VAPI_SERVER_SECRET`, use the `Authorization` header, and include the Bearer prefix.

```sh
python config/voice/setup_vapi.py --kind checkin --create-assistant
```

Set `VAPI_CHECKIN_ASSISTANT_ID` to the returned saved assistant ID. Validate it with:

```sh
python config/voice/setup_vapi.py --kind checkin
```

The secret-free configuration generator is `config/voice/build_checkin_assistant.py`. It configures `tool-calls`, `status-update`, and `end-of-call-report` on the saved HTTPS webhook. Do not pass a transient webhook URL when creating calls; provider credentials attach to the saved server configuration.

## Call flow and records

1. The child saves and enables the plan; **Next check-in** shows the local scheduled time.
2. The scheduler claims a durable daily slot in PostgreSQL, saves the questionnaire and plan version, and dispatches one outbound Vapi call.
3. Saath announces it is automated, confirms the intended parent's identity and asks permission to continue. Health questions remain hidden from the assistant's context until these are confirmed. A refusal or wrong person ends the questionnaire.
4. For each answer, Saath prepares a structured draft, reads it back, and saves only the confirmed version. Corrections replace that question's draft and require confirmation again.
5. The family sees each call and its confirmed answers in **Children** view. BP keeps upper/lower values in mmHg. Sugar retains its explicit unit and reading context. Medicine reports retain dose date/time. Walk reports retain yes/no/unsure and minutes when supplied.

Unknown answers are never filled from transcripts or call summaries. No answer, busy, errors, refusal and partial calls remain visible. Unanswered medicines are not marked missed. This implementation stores confirmed structured reports; Vapi and Twilio audio recording are disabled in the supplied assistant config.

## Preview and calling now

**Preview questionnaire** uses the same preparation/confirmation rules without placing a phone call. Its typed answers are labelled preview and do not become health or medicine records. This works without provider credentials.

**Call parent now** requires your own account, completed provider configuration, parent agreement, and a final confirmation of the saved number. Calls to the same profile are limited to one attempt per five minutes. Provider charges apply. Repeated submission with the same idempotency key returns the existing call.

## Scheduling and failure behavior

- The application runs a background scheduler every 20 seconds; the process must remain running (do not enable Railway application sleeping).
- PostgreSQL locks and a unique `(session_id, slot_key)` prevent duplicate scheduled dispatch across replicas. Plan state and next due time persist across deployment/restart.
- Calls more than 15 minutes late are skipped. The app does not ring the parent repeatedly to catch up after downtime.
- Changing or pausing a plan prevents an already-claimed but not dispatched scheduled call. It cannot recall a phone call already sent to the provider.
- A timeout while creating a call is recorded as uncertain, with no automatic redial. Check Vapi history before trying again. A verified early webhook can recover the binding.
- Webhooks bind calls to server-owned records. The model cannot select another family. Early binding additionally verifies the nonce, organization, saved assistant, caller number ID and destination against Vapi's own Call API.
- Status polling reconciles active calls if end-of-call webhooks are lost. Late ringing events cannot overwrite an ended result.
- Daylight-saving gaps are skipped; an ambiguous local clock time fires once at the first occurrence.

## Validation

Automated checks mock provider requests; they never dial phone numbers. Live acceptance requires an authorized test to your own phone, checking Hindi/Hinglish recognition, numerical corrections, sugar units, interruptions, medicine dates, no-answer and second-device results. Do not claim a passing preview proves phone connectivity or recognition quality.
