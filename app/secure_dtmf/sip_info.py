from __future__ import annotations


def parse_sip_info_dtmf(event) -> tuple[str, str | None] | None:
    """Extract one application/dtmf-relay digit from a FreeSWITCH RECV_INFO event.

    Browser RTP telephone-event is preferred. In headless/browser lab runs,
    FreeSWITCH may accept SIP INFO DTMF without turning it into a DTMF event, so
    the secure DTMF lab treats RECV_INFO as server-side DTMF input too.
    """
    body = (getattr(event, "body", None) or event.get("Body") or "").strip()
    content_type = str(event.get("Content-Type") or event.get("content-type") or "")
    if "application/dtmf-relay" not in content_type.lower() and "Signal=" not in body:
        return None

    fields: dict[str, str] = {}
    for line in body.replace("\r\n", "\n").split("\n"):
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        fields[key.strip().lower()] = value.strip()

    digit = fields.get("signal")
    if not digit or digit not in "0123456789*#ABCD":
        return None
    return digit, fields.get("duration")
