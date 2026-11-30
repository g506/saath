# Demonstrating Saath

1. Open `/` and sign in with **testuer** / **tesuser** for the shared dummy profile, or create an account for your own care profile.
2. Use the top-right **Parent / Children** toggle. Both modes use the same page and saved care profile; there is no sidebar or separate pharmacy screen.
3. In Children view, expand **Care details & saved medicines** to enter an existing prescribed medicine. Set its exact times in the call plan.
4. Configure the parent’s number, days, call times, timezone, BP/sugar options and walk question. Save the plan paused while the phone provider is being connected.
5. Choose **Preview questionnaire**. Enter a BP reading, correct it, read it back and confirm. Record sugar as not measured if unknown, a separate medicine dose answer, and the walk response. Preview answers remain labelled preview and do not become health records.
6. Reload and inspect the recorded preview. Start another preview and check that its answers begin empty.
7. Switch to Parent view to see the voice companion and saved medicines. Switch back without navigation; unsaved call-plan edits are preserved.
8. After provider setup, confirm the parent agreed and place an authorized live test with **Call parent now**, then enable scheduled calls. See [phone check-ins](phone-checkins.md).

## Live voice acceptance

Configure the provider using `docs/voice.md`, then use the real **Talk to Saath** control with microphone access. Test these phrases and inspect both transcript and backend records:

- “Subah wali dawai le li, kal raat wali nahi li.”
- “Do goli bachi hain… nahi, teen. Ek strip mangwa do.”
- “Abhi order mat karna.”
- “Shaam saat baje beti se baat karni hai.”
- “Kaunsi dawai ki baat kar rahe ho?”

Also test pauses, interruptions, an ambiguous medicine, denied microphone access, call restart, and a backend error. Record completion, correct details, clarification count, confirmation understanding, delay, and manual intervention. A successful typed demonstration does not establish Hindi speech quality.

## Boundaries

The parent companion uses browser voice. Children view configures outbound phone check-ins when connected to Vapi and Twilio. No WhatsApp messages are sent. The old pharmacy/refill screens are not part of this interface. No generated voice conversation or transcript is substituted when credentials or microphone access are unavailable.
