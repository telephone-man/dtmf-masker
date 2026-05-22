# Secure DTMF Masking Lab

This lab demonstrates backend-side DTMF capture in a browser-to-SIP call while
suppressing DTMF forwarding to the receiver/agent leg. It is a safe portfolio
demo, not a payment system. Do not enter real card data.

## 1. What the demo proves

- A browser caller sends DTMF through the live WebRTC/SIP/FreeSWITCH call path.
- FreeSWITCH emits server-side `DTMF` or `RECV_INFO` DTMF events to the Python
  ESL controller/monitor.
- The receiver/agent leg is bridged, but caller DTMF is filtered before it is
  forwarded to that leg.
- The agent UI receives backend events only. Its default view is masked.
- Raw digit buffers are in-memory only and are cleared on finish, reset,
  hangup, timeout, or card-like safety detection.

## 2. Architecture

```mermaid
flowchart LR
  Caller[Caller WebRTC Client] -->|SIP over WebSocket + DTMF| Kamailio
  Kamailio -->|offer/answer control| RTP[RTPEngine]
  Kamailio -->|7100 secure lab route| FS[FreeSWITCH]
  FS -->|bridge with bridge_filter_dtmf=true| Receiver[Receiver WebRTC Client]
  FS -->|DTMF / RECV_INFO events| ESL[Python ESL Controller + Event Monitor]
  ESL --> Store[In-memory Secure DTMF Store]
  Store --> API[FastAPI SSE/API]
  API -->|masked event stream| AgentUI[Receiver / Agent UI]
  ESL --> Logs[Masked logs]
```

## 3. Call flow

```mermaid
sequenceDiagram
  participant C as Caller UI
  participant K as Kamailio
  participant R as RTPEngine
  participant F as FreeSWITCH
  participant E as Python ESL
  participant A as Receiver/Agent UI

  C->>K: REGISTER 1001 over WebSocket
  A->>K: REGISTER 1002 over WebSocket
  C->>K: INVITE sip:7100
  K->>R: Anchor WebRTC media
  K->>F: Route secure_dtmf_lab call
  F->>E: Outbound ESL socket
  E->>F: set bridge_filter_dtmf=true
  F->>K: INVITE 1002 with X-type: to_registered
  K->>A: Bridge receiver leg
  A->>E: POST start capture
  C->>F: RTP telephone-event or SIP INFO DTMF
  F-->>E: DTMF / RECV_INFO event
  F--xA: DTMF not forwarded to receiver leg
  E->>A: Masked SSE event
  A->>A: Update masked/default view
```

## 4. Trust boundaries

- Caller browser: allowed to send demo DTMF; must not be trusted with payment
  processing.
- Receiver browser: default view shows masked progress only; debug digits are
  explicitly toggled and labelled demo-only.
- Kamailio and RTPEngine: route and anchor signalling/media. They do not make
  payment decisions.
- FreeSWITCH: authoritative call leg and DTMF event source for this lab.
- Python ESL/FastAPI: owns in-memory capture state and redacted event emission.
- Logs, recordings, browser console, and SSE streams are treated as exposed.

## 5. DTMF handling path

The lab page uses SIP.js with `sessionDescriptionHandler.sendDtmf()`, which uses
the browser `RTCRtpSender.dtmf.insertDTMF()` path for RTP telephone-event DTMF
(RFC 4733 style). If the browser cannot expose an RTP DTMF sender, the page falls
back to SIP INFO `application/dtmf-relay`. In headless or browser environments
where RTP DTMF reports success but no backend FreeSWITCH `DTMF` event arrives,
the page also falls back to SIP INFO after a short backend acknowledgement wait.
Both paths still travel through the SIP/WebRTC call session; the caller UI never
passes digit state directly to the receiver UI.

FreeSWITCH receives the DTMF and emits server-side ESL events. RTP
telephone-event DTMF is handled on the outbound ESL session attached to the
caller/A-leg. SIP INFO fallback is handled by an internal inbound ESL event
monitor that subscribes to `RECV_INFO` and correlates the event `Unique-ID` back
to the same caller/A-leg UUID. The Python capture path publishes only masked
progress plus optional one-digit demo events for an explicitly enabled debug
stream.

## 6. Why the agent does not hear tones

The secure lab flow sets `bridge_filter_dtmf=true` on the caller/A-leg before
bridging to the receiver. The local FreeSWITCH docs state that this prevents
DTMF digits received on a bridged channel from being sent to the other channel.

The receiver audio element is also muted by default in the browser to keep the
prototype quiet. Muting is not the security control; FreeSWITCH DTMF filtering is
the control under test.

## 7. Backend capture

`app/secure_dtmf/session_store.py` stores active capture sessions in memory.
Only the private `_digits` list contains raw demo digits. It is cleared on:

- finish
- reset
- hangup
- timeout
- Luhn-valid 13-19 digit safety detection

Capture timeout is enforced by the in-process session store. The default lab
timeout is 120 seconds and can be changed with:

```env
SECURE_DTMF_CAPTURE_TIMEOUT_SECONDS=120
```

Timeout emits a `capture_timeout` event with masked count state only. It does
not expose or retain raw digits.

The frontend starts capture with:

```http
POST /api/secure-dtmf/session/start
```

The receiver subscribes to:

```http
GET /api/secure-dtmf/events?sessionId=...
```

Adding `debug=true` exposes individual test digits only for future digit events.
The API never emits a raw full digit buffer.

## 8. Masked logging

Normal logs use `safe_log_fields()` and may include session ID, call ID, state,
masked value, digit count, event type, and fake result. They must not include a
full digit sequence.

Use the scriptable log check against captured logs:

```bash
python3 scripts/check_secure_dtmf_logs.py /path/to/app.log
```

The check fails if it sees a Luhn-valid 13-19 digit sequence.

After a live demo run, use the demo verifier to confirm that masked secure DTMF
events and the bridge filtering evidence are present in Docker logs:

```bash
python3 scripts/verify_secure_dtmf_demo_logs.py
```

## 9. Not a payment system

This lab does not process payments, tokenize cards, contact a payment gateway,
store PANs, or claim PCI compliance. The fake result is always:

```text
TEST_PAYMENT_CAPTURE_COMPLETE
No real payment processed
Digits discarded
```

## 10. PCI scope-reduction explanation

In a payment-adjacent voice platform, agent exposure is reduced when sensitive
DTMF is captured by a controlled backend component instead of being heard by the
agent, shown in the agent UI, written to ordinary logs, or stored in recordings.
This demo shows that pattern: FreeSWITCH remains the source of truth for DTMF,
the agent receives masked backend state, and raw buffers are short-lived memory.

Real PCI scope reduction needs formal architecture, segmentation, access
controls, encryption, logging policy, monitoring, recording controls, vendor
attestation, and assessment. This lab is only a technical demonstration.

## 11. Threat model

| Area | Risk | Lab mitigation |
| --- | --- | --- |
| Caller browser | Real card entry or browser console exposure | Test digits only, no console logging of full sequences, Luhn-valid purge |
| Receiver browser | Agent sees sensitive digits | Default masked view, explicit demo-only toggle |
| WebRTC/SIP path | DTMF could bypass backend control | DTMF sent through SIP/WebRTC call path and captured by FreeSWITCH ESL |
| Kamailio | Wrong route exposes call flow | Dedicated `7100` route with `X-type: secure_dtmf_lab` |
| RTPEngine | Media anchoring assumptions | Existing WebRTC/SRTP/RTP flags retained; no demo-specific global media change |
| FreeSWITCH | DTMF forwarded to B-leg | `bridge_filter_dtmf=true` on A-leg before bridge |
| ESL backend | Raw digits logged or retained | masked logs, in-memory buffer, clear on terminal states |
| Logs | PAN-like data written | redaction utility and log scan script |
| Recordings | Tones captured | no recording is enabled in this baseline; checklist documents future recording controls |
| Browser console | Debug leakage | no raw full sequence logging |
| SSE events | Unauthorized or stale subscription | session-scoped stream; production would require auth and HTTPS/WSS |
| Accidental real card entry | Card-like sequence captured | Luhn-valid 13-19 digit detection purges buffer |
| Replay/stale events | Old event stream reused | session IDs and reset/finish state; production would add expiry and auth |
| ESL credentials | Secret exposure to browser | ESL details remain server-side only |

This demo intentionally does not add production authentication because the
baseline app does not have an existing auth convention. A production version
would require HTTPS/WSS, authenticated event subscriptions, per-session
authorization checks, short-lived session IDs, CSRF protection for POST
endpoints, and strict browser access control. FreeSWITCH ESL credentials must
remain server-side.

## 12. Audit checklist

- [ ] DTMF travels through call path, not direct frontend state
- [ ] Receiver/agent cannot hear DTMF tones
- [ ] Receiver/agent default view is masked
- [ ] Raw digits are not written to logs
- [ ] Raw digits are not persisted
- [ ] Capture buffer clears on finish
- [ ] Capture buffer clears on hangup
- [ ] Capture buffer clears on reset
- [ ] Capture buffer clears on timeout
- [ ] Browser console does not expose raw full sequence
- [ ] WebSocket/SSE event stream is session-scoped
- [ ] README states this is not a real payment system
- [ ] Real card-like sequences are detected and purged
- [ ] Architecture and call flow are documented

## 13. How to run locally

```bash
docker compose up --build
```

Open:

```text
http://127.0.0.1:8001/secure-dtmf-lab
```

If another local stack already owns the default ports, run with explicit
overrides and open the matching web port:

```bash
WEB_HTTP_PORT=8011 \
KAMAILIO_HOST_SIP_PORT=15160 \
KAMAILIO_HOST_WS_PORT=15166 \
RTPENGINE_RTP_PORT_START=31210 \
RTPENGINE_RTP_PORT_END=31410 \
docker compose up --build
```

## 14. Manual test steps

1. Click `Register clients`.
2. Click `Start demo call`.
3. Wait for caller and receiver call states to become established.
4. Click `Start secure capture`.
5. Press demo digits on the caller keypad, such as `12345678`.
6. Confirm the agent-safe view shows masked progress only.
7. Toggle `Show demo digits` and press more test digits to see individual
   backend-sourced demo digits.
8. Click `Finish secure capture`.
9. Confirm the fake result says no real payment was processed and digits were
   discarded.
10. Enter a Luhn-valid 13-19 digit test sequence from your internal test plan in
    a fresh capture and confirm the warning purges the buffer.
11. Capture or inspect Docker logs and run
    `python3 scripts/verify_secure_dtmf_demo_logs.py`.

### Live validation result

Last live proof pass: `May 22, 2026`, using alternate local ports:

```bash
WEB_HTTP_PORT=8011 \
KAMAILIO_HOST_SIP_PORT=15160 \
KAMAILIO_HOST_WS_PORT=15166 \
RTPENGINE_RTP_PORT_START=31210 \
RTPENGINE_RTP_PORT_END=31410 \
docker compose up --build
```

Validated URL:

```text
http://127.0.0.1:8011/secure-dtmf-lab
```

Observed browser proof:

- Page loaded and showed caller `1001` plus receiver/agent `1002`.
- Both SIP.js clients registered through Kamailio WebSocket port `15166`.
- Caller dialled `7100`; receiver auto-answered; both call states reached
  `Established`.
- Browser remote audio elements remained muted by default.
- Secure capture started and enabled the keypad.
- Headless Chrome used the SIP INFO DTMF fallback path for six demo digits.
- Agent-safe view ended in `capture_finished` with masked count
  `Captured: ●●●● ●●`.
- `Show demo digits` revealed only the two digits sent after the toggle was
  enabled.
- Finish state showed `TEST_PAYMENT_CAPTURE_COMPLETE`,
  `No real payment processed`, and `Digits discarded`.
- Reset cleared the UI/backend state back to idle.

Observed backend/media evidence:

- Health endpoint returned `200` with `freeswitchEventMonitor: ok`.
- Web logs showed `secure_dtmf bridge_start ... filter=bridge_filter_dtmf`.
- Web logs showed six `secure_dtmf sip_info_dtmf_received ... source=a_leg`
  lines with the same caller/A-leg FreeSWITCH UUID.
- Web logs showed six masked `digit_captured` events ending at
  `digitCount: 6`; no full digit buffer was logged.
- RTPEngine logs showed `offer`, `answer`, ICE negotiation, and DTLS-SRTP
  negotiation for the browser media legs.
- `python3 scripts/verify_secure_dtmf_demo_logs.py --log-file
  /tmp/secure-dtmf-live.log` passed.
- `python3 scripts/check_secure_dtmf_logs.py /tmp/secure-dtmf-live.log` passed.

### Receiver DTMF suppression proof

The secure flow attaches outbound ESL to the caller/A-leg UUID reported by
FreeSWITCH. The receiver/B-leg is originated through the existing Kamailio
`to_registered` route using this dialstring shape:

```text
{sip_h_X-type=to_registered,...}sofia/external/1002@kamailio:5060
```

The DTMF handler accepts only events for the A-leg UUID. The internal event
monitor also logs any server-side DTMF event whose UUID does not match an active
secure capture session as `source=non_caller`.

In the live proof above, receiver/B-leg suppression was proven by practical
negative evidence:

- `bridge_filter_dtmf=true` was set before the bridge.
- All six captured SIP INFO DTMF events carried the caller/A-leg UUID.
- The browser-side receiver SIP INFO callback counter stayed at `0`.
- The proof log contained no `source=non_caller`, `sip_info_dtmf_ignored`, or
  receiver/B-leg DTMF evidence.

For a manual proof run:

1. Start the stack with `docker compose up --build`.
2. Run the browser demo and press caller DTMF digits during secure capture.
3. Confirm web logs contain `secure_dtmf ... digit_captured` with masked values
   and `bridge_start ... filter=bridge_filter_dtmf`.
4. Confirm there are no receiver/browser DTMF callbacks and no B-leg or
   `source=non_caller` DTMF log evidence.
5. Run `python3 scripts/verify_secure_dtmf_demo_logs.py`.