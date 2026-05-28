# DTMF Masker

A local voice-platform lab that shows how a browser call can travel through a
real SIP and media stack, while sensitive keypad entry is captured by the
backend and hidden from the receiver.

The main demo is the **Secure DTMF Masking Lab**. It is a safe,
non-production, payment-adjacent walkthrough. It does not process payments,
does not connect to a payment gateway, and should only be used with demo digits.

![Secure DTMF Masking Lab](docs/assets/secure-dtmf-lab-screenshot.png)

## What This Shows

This project makes a voice-payment pattern visible in a local browser demo:

- A caller and an agent are both WebRTC browser clients.
- The call is routed through Kamailio, RTPEngine, FreeSWITCH, and a Python app.
- The caller presses keypad digits during a call.
- The backend receives the digits through the voice path.
- The agent sees only masked progress, such as `Captured: ●●●● ●●`.
- Logs and normal UI state avoid raw digit sequences.
- The demo ends with a fake result: `TEST_PAYMENT_CAPTURE_COMPLETE`.

The key idea is simple: **the backend can briefly see demo digits so it can
process them, but the agent-facing side gets masked progress by default.**

## Why It Exists

Contact-centre payment flows often need to reduce who can hear, see, record, or
log sensitive keypad entry. This lab demonstrates that idea without handling
real payment data.

It is useful as a portfolio demo because it shows several platform concerns in
one small environment:

- Browser calling with WebRTC
- SIP routing
- Media anchoring
- FreeSWITCH call control
- Python ESL event handling
- DTMF capture and masking
- Safe logging and reset behaviour

## Safe Demo Rules

Do not enter real card details.

This lab intentionally:

- does not process real payments
- does not store raw digit sequences
- does not integrate a payment gateway
- purges Luhn-valid 13-19 digit card-like sequences
- clears capture buffers on finish, reset, hangup, and timeout
- keeps FreeSWITCH ESL credentials server-side

## How It Works

```mermaid
flowchart LR
  Caller[Caller browser] -->|SIP/WebRTC call + keypad input| Kamailio[Kamailio]
  Kamailio --> RTPEngine[RTPEngine]
  Kamailio --> FreeSWITCH[FreeSWITCH]
  FreeSWITCH -->|call audio bridge| Agent[Receiver / Agent browser]
  FreeSWITCH -->|DTMF events| Python[Python backend]
  Python -->|masked updates| AgentUI[Agent-safe UI]
  Python -->|masked logs| Logs[Logs]
```

Kamailio acts as the local SIP front door. RTPEngine anchors the media path.
FreeSWITCH owns the call leg and DTMF handling. The Python app receives
FreeSWITCH events, keeps short-lived in-memory capture state, and sends masked
updates to the browser.

## What Happens When A Digit Is Pressed

```mermaid
sequenceDiagram
  participant C as Caller
  participant K as Kamailio
  participant F as FreeSWITCH
  participant B as Python backend
  participant A as Agent UI

  C->>K: Call secure demo number 7100
  K->>F: Route call to FreeSWITCH
  F->>A: Bridge receiver leg
  B->>F: Enable DTMF filtering
  C->>F: Press demo digit
  F-->>B: Server-side DTMF event
  F--xA: DTMF not forwarded to agent leg
  B->>A: Masked progress event
```

The digit is briefly available to the backend as a single raw demo digit. That
is what lets the platform process keypad input. The agent view receives masked
progress by default, and raw full digit sequences are not written to normal
logs.

The `Show demo digits` toggle exists only for the lab. It proves that backend
capture is real by showing individual test digits after the toggle is enabled.
A real payment flow would remove or tightly restrict that debug view.

## Quick Start

Run the stack:

```bash
docker compose up --build
```

Open the secure DTMF lab:

```text
http://127.0.0.1:8001/secure-dtmf-lab
```

If those ports are already in use, run with alternate local ports:

```bash
WEB_HTTP_PORT=8011 \
KAMAILIO_HOST_SIP_PORT=15160 \
KAMAILIO_HOST_WS_PORT=15166 \
RTPENGINE_RTP_PORT_START=31210 \
RTPENGINE_RTP_PORT_END=31410 \
docker compose up --build
```

Then open:

```text
http://127.0.0.1:8011/secure-dtmf-lab
```

## Demo Walkthrough

1. Click `Register clients`.
2. Click `Start demo call`.
3. Wait for caller and receiver to show an established call.
4. Click `Start secure capture`.
5. Press demo digits on the caller keypad.
6. Confirm the agent-safe view shows masked progress only.
7. Optionally enable `Show demo digits` to see individual test digits.
8. Click `Finish secure capture`.
9. Confirm the result says no real payment was processed and digits were
   discarded.
10. Click `Reset demo`.

Browser audio playback is muted by default to avoid local echo during the demo.

## What To Look For

In the browser:

- caller and receiver are shown side by side
- the keypad is on the caller side
- the receiver's default view stays masked
- demo digits only appear after the explicit debug toggle
- the fake transaction result is clearly marked as not a real payment

In the logs:

- captured digit events show masked values and counts
- no raw full digit buffer should appear
- receiver/B-leg DTMF evidence should not appear

Run the log verifier after a demo:

```bash
python3 scripts/verify_secure_dtmf_demo_logs.py
```

You can also scan a saved log file for card-like leakage:

```bash
python3 scripts/check_secure_dtmf_logs.py /path/to/captured-demo.log
```

## Extra Diagnostics

The repository also includes a simpler browser WebRTC diagnostics page:

```text
http://127.0.0.1:8001/webrtc-client
```

It has three test calls:

| Number | Button | What It Shows |
| --- | --- | --- |
| `7000` | Echo test | Browser audio can travel through the platform and come back. |
| `7001` | Service error | The platform can return a deliberate `503 Service Unavailable`. |
| `7002` | Temporary error | The platform can return a deliberate `480 Temporarily Unavailable`. |

## Local Architecture

```mermaid
flowchart TB
  subgraph Browser
    Lab[Secure DTMF Lab page]
    Diagnostics[Diagnostics client]
  end

  subgraph Voice Stack
    K[Kamailio SIP edge]
    R[RTPEngine media anchor]
    F[FreeSWITCH call server]
  end

  subgraph App
    API[FastAPI web app]
    ESL[Python ESL controller]
    Store[In-memory capture state]
  end

  Lab --> K
  Diagnostics --> K
  K --> R
  K --> F
  F --> ESL
  ESL --> Store
  Store --> API
  API --> Lab
```

Everything runs locally in Docker. No public SIP provider, carrier account, or
payment service is required.

## Useful URLs

| Surface | URL or Address |
| --- | --- |
| Secure DTMF lab | `http://127.0.0.1:8001/secure-dtmf-lab` |
| Diagnostics client | `http://127.0.0.1:8001/webrtc-client` |
| Health check | `http://127.0.0.1:8001/health` |
| Call-flow list | `http://127.0.0.1:8001/call-flows` |
| SIP over WebSocket | `ws://127.0.0.1:15066` |
| SIP UDP/TCP | `127.0.0.1:15060` |
| RTP media range | `127.0.0.1:31000-31200/udp` |

## Useful Commands

```bash
docker compose ps
docker compose logs -f web kamailio freeswitch rtpengine
curl http://127.0.0.1:8001/health
python3 -m unittest discover -s tests -p 'test*.py'
python3 scripts/verify_secure_dtmf_demo_logs.py
```

## Project Map

| Path | Purpose |
| --- | --- |
| `app/` | Web app, browser pages, Python call flows, and secure DTMF backend. |
| `app/static/secure-dtmf-lab.html` | Main two-party secure DTMF browser demo. |
| `app/secure_dtmf/` | In-memory capture state, redaction, API, SSE, and ESL event monitor. |
| `app/call_flows/` | Python call-flow routing for diagnostics and secure DTMF. |
| `kamailio/` | Local SIP/WebSocket routing edge. |
| `rtpengine/` | RTP/SRTP/WebRTC media anchoring. |
| `freeswitch/` | FreeSWITCH SIP profile, dialplan, and event socket config. |
| `docs/secure-dtmf-masking-lab.md` | Deeper technical notes, threat model, and audit checklist. |
| `scripts/` | Log scanners and live demo verification helpers. |
| `tests/` | Focused Python tests for secure DTMF and call-flow behaviour. |

## More Detail

For the technical deep dive, see:

```text
docs/secure-dtmf-masking-lab.md
```

## Note 
This project is an educational, non-production lab.

It does not process real payments, is not PCI DSS certified, does not connect to a payment gateway or PSP, and must not be used with real cardholder data.

No affiliation with, endorsement by, or licence to any third-party payment product, patented system, or commercial secure-payment platform is implied.
