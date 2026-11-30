# Demonstrating Saath

1. Open `/parent` and sign in with **testuer** / **tesuser** for the shared dummy profile, or create an account for an isolated care profile. New accounts need a saved medicine added from **Care profile** in `/family`. Open the sharing controls and copy the family and pharmacy links to your second device. Treat these links as access credentials for this demo session.
2. In the key-free demo, choose a saved medicine, enter two tablets remaining and one strip, then prepare a refill. Correct remaining stock to three and prepare again. Confirm the read-back. There should be one submitted request for three remaining tablets and one requested pack.
3. In `/family`, review the exact medicine, quantity and sample quote. Approve. The parent sees that pharmacy confirmation is pending; no delivery time is invented.
4. In `/merchant`, accept the approved request and supply a delivery estimate. The console is explicitly simulated. The parent sees the saved estimate. Mark delivered only when demonstrating explicit simulated completion.
5. Create another request, approve it, and mark it unavailable at the pharmacy. An unresolved issue remains visible for family review until explicitly resolved.
6. Record today's morning dose and yesterday's evening dose as separate reports, confirming each read-back. Unreported doses stay unconfirmed.
7. Request a callback at a specific local time and confirm it. Acknowledge or propose a new time in the family view. Passing the requested time does not complete it.
8. Refresh every screen. Records remain in the database. Demo reset clears the shared dummy profile for everyone using `testuer`; registered accounts are unaffected. Reset is unavailable for registered profiles.

## Live voice acceptance

Configure the provider using `docs/voice.md`, then use the real **Talk to Saath** control with microphone access. Test these phrases and inspect both transcript and backend records:

- “Subah wali dawai le li, kal raat wali nahi li.”
- “Do goli bachi hain… nahi, teen. Ek strip mangwa do.”
- “Abhi order mat karna.”
- “Shaam saat baje beti se baat karni hai.”
- “Kaunsi dawai ki baat kar rahe ho?”

Also test pauses, interruptions, an ambiguous medicine, denied microphone access, call restart, and a backend error. Record completion, correct details, clarification count, confirmation understanding, delay, and manual intervention. A successful typed demonstration does not establish Hindi speech quality.

## Boundaries

Catalogue quotes are sample prices. The pharmacy console simulates fulfilment. Callback requests appear inside Saath only. There is no WhatsApp delivery or outbound calling. The parent companion uses browser voice. The separate Calls tab supports outbound phone check-ins when configured; see [phone check-ins](phone-checkins.md). No generated voice conversation or transcript is substituted when credentials or microphone access are unavailable.
