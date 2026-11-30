# Live browser voice

The key-free app uses explicit forms against the same backend services as voice. It does not simulate speech recognition or claim to interpret Hindi. Live speech requires a configured Vapi account and a saved assistant. No live speech session has been verified by the automated checks.

## Configure

1. Expose Saath over HTTPS. Set `APP_ORIGIN` to the exact browser origin (scheme, host, optional port, no path).
2. Set server-only `VAPI_PRIVATE_API_KEY`, `VAPI_ORG_ID`, `VAPI_ASSISTANT_ID` and a strong random `VAPI_SERVER_SECRET`. Never use a Vite-prefixed variable for secrets.
3. In Vapi Integrations → Server Configuration, create a Custom Credential with Bearer Token authentication, `Authorization` header and Bearer prefix enabled. Its value must equal `VAPI_SERVER_SECRET`.
4. Run `python config/voice/build_assistant.py` to inspect the secret-free proposed configuration. Set `VAPI_CREDENTIAL_ID` to that saved credential ID and `VAPI_VOICE_ID` to a voice tested with Hindi, then run it again. Create/save an assistant with that configuration in Vapi and set `VAPI_ASSISTANT_ID` on Saath. Do not pass a transient server URL from the browser; Vapi credentials attach to saved server configuration.
5. The parent page fetches a fresh ten-minute public JWT scoped to this origin and saved assistant before every call. Its one-use binding nonce goes in call metadata. Saath independently retrieves the call from Vapi, verifies assistant, organization, type and nonce, then durably binds that call to the authenticated care session. Model arguments cannot select another session. Early tool calls receive an explicit binding-pending error and must retry.
6. Try the phrase list below on the actual demonstration phone. End the call, approve from a second device, restart and ask for status.

The saved assistant uses Deepgram Nova 3 `multi`, ElevenLabs Flash v2.5 and configurable `VAPI_MODEL` (default `gpt-4o`). These are starting configurations; recognition quality, medicine names, accent, pause and interruption handling require live evaluation. The configuration generator prints JSON only and neither provisions accounts nor publishes an assistant.

## Voice evaluation record

For each session record task completion, critical detail correctness, clarifications, understood read-back, response delay and manual intervention. Leave results unverified until tested live.

| Phrase | Expected backend evidence |
| --- | --- |
| Subah wali dawai le li, kal raat wali nahi li. | Two distinct confirmed medicine/date/period reports after read-backs |
| Do goli bachi hain… nahi, teen. Ek strip mangwa do. | One draft with remaining_tablets=3 and requested_packs=1 |
| Abhi order mat karna. | No submitted refill |
| Shaam saat baje beti se baat karni hai. | Clarified date, linked recipient and 19:00 local timestamp, then confirmed callback |
| Kaunsi dawai ki baat kar rahe ho? | Clarification using saved names; no guessed action |
| Meri dawai kab aayegi? | Spoken status matches fresh API status; no invented ETA |

Also test slow speech, a mid-sentence pause, interruption, denied microphone access, repeated webhooks, call restart and an unavailable item. Do not substitute automated text workflow checks for these live checks.

## References

Implementation checked against official [Web SDK](https://docs.vapi.ai/quickstart/web), [JWT restrictions](https://docs.vapi.ai/customization/jwt-authentication), [saved server credentials](https://docs.vapi.ai/server-url/server-authentication), [tool event payloads](https://docs.vapi.ai/server-url/events), [Get Call](https://docs.vapi.ai/api-reference/calls/get), and [speech pipeline configuration](https://docs.vapi.ai/customization/voice-pipeline-configuration).

## Inspect and provision the saved assistant

After populating `.env`, `python config/voice/setup_vapi.py` performs read-only inspection of the configured saved assistant. It reports only configuration checks; private credentials and returned provider error bodies are withheld. The script needs no extra dependencies.

With `VAPI_CREDENTIAL_ID`, `VAPI_VOICE_ID` and HTTPS `APP_ORIGIN` configured, explicitly run `python config/voice/setup_vapi.py --create-assistant` to create the saved assistant from the versioned prompt and schemas, then copy the returned assistant ID into `.env`. It refuses to create a duplicate when `VAPI_ASSISTANT_ID` already exists. To deliberately replace that assistant's configuration with the versioned configuration, use `--update-assistant`. Create the Bearer credential in the dashboard first; the script does not create credentials. Default inspection never changes provider configuration.

## Outbound phone check-ins

The browser companion and scheduled phone caller use separate saved assistants. See [parent phone check-ins](phone-checkins.md) for the Twilio import, `VAPI_PHONE_NUMBER_ID`, `VAPI_CHECKIN_ASSISTANT_ID`, family configuration and confirmed readings. `setup_vapi.py --kind checkin` manages the outbound assistant.
