from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.config.settings import settings
from app.secure_dtmf.events import secure_dtmf_sse
from app.secure_dtmf.redaction import sanitize_event
from app.secure_dtmf.session_store import TEST_RESULT, secure_dtmf_store

router = APIRouter(prefix="/api/secure-dtmf", tags=["secure-dtmf"])


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:
        body = {}
    return body if isinstance(body, dict) else {}


@router.post("/session/start")
async def start_secure_dtmf_session(request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    event = await secure_dtmf_store.start_capture(
        call_id=(body.get("callId") or "").strip() or None,
        caller_extension=(body.get("callerExtension") or settings.secure_dtmf_caller_extension).strip(),
        receiver_extension=(body.get("receiverExtension") or settings.secure_dtmf_receiver_extension).strip(),
    )
    safe_event = sanitize_event(event)
    return {
        "sessionId": safe_event["sessionId"],
        "state": "capture_started",
        "masked": safe_event["masked"],
        "digitCount": safe_event["digitCount"],
    }


@router.post("/session/finish")
async def finish_secure_dtmf_session(request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    session_id = (body.get("sessionId") or "").strip()
    if not session_id:
        raise HTTPException(status_code=400, detail="sessionId is required")
    try:
        event = await secure_dtmf_store.finish_capture(session_id=session_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="capture session not found") from None
    safe_event = sanitize_event(event)
    return {
        "sessionId": safe_event["sessionId"],
        "state": "capture_finished",
        "result": TEST_RESULT,
        "realPaymentProcessed": False,
        "masked": safe_event["masked"],
        "digitCount": safe_event["digitCount"],
        "transactionState": safe_event.get("transactionState", "Digits discarded"),
        "message": "No real payment processed. Digits discarded.",
    }


@router.post("/session/reset")
async def reset_secure_dtmf_session(request: Request) -> dict[str, Any]:
    body = await _json_body(request)
    session_id = (body.get("sessionId") or "").strip() or None
    try:
        event = await secure_dtmf_store.reset_capture(session_id=session_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="capture session not found") from None
    return sanitize_event(event)


@router.get("/events")
async def secure_dtmf_events(
    session_id: str = Query(..., alias="sessionId"),
    debug: bool = Query(False),
) -> StreamingResponse:
    try:
        await secure_dtmf_store.get_snapshot(session_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="capture session not found") from None
    return StreamingResponse(
        secure_dtmf_sse(session_id, include_demo_digits=debug),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
        },
    )
