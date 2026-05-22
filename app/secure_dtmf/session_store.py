from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.config.settings import settings
from app.logger import logger
from app.secure_dtmf.redaction import (
    contains_luhn_valid_card_candidate,
    mask_digit_count,
    safe_log_fields,
)

CARD_WARNING = "Real card-like number detected. Buffer purged. Use test digits only."
TEST_RESULT = "TEST_PAYMENT_CAPTURE_COMPLETE"


def _now() -> datetime:
    return datetime.now(tz=UTC)


def _session_id() -> str:
    return f"sdtmf_{uuid4().hex[:12]}"


@dataclass
class SecureDtmfSession:
    session_id: str
    caller_extension: str
    receiver_extension: str
    call_id: str | None = None
    fs_uuid: str | None = None
    state: str = "created"
    transaction_state: str = "No real payment processed"
    result: str | None = None
    warning: str | None = None
    created_at: datetime = field(default_factory=_now)
    updated_at: datetime = field(default_factory=_now)
    _digits: list[str] = field(default_factory=list)
    last_digit_count: int = 0
    last_masked: str = ""

    @property
    def digit_count(self) -> int:
        return len(self._digits) if self._digits else self.last_digit_count

    @property
    def masked(self) -> str:
        return mask_digit_count(len(self._digits)) if self._digits else self.last_masked

    def clear_digits(self) -> None:
        if self._digits:
            self.last_digit_count = len(self._digits)
            self.last_masked = mask_digit_count(self.last_digit_count)
        self._digits.clear()
        self.updated_at = _now()

    def reset_digits(self) -> None:
        self._digits.clear()
        self.last_digit_count = 0
        self.last_masked = ""
        self.updated_at = _now()


class SecureDtmfStore:
    """In-memory secure DTMF lab state.

    Raw digits live only in SecureDtmfSession._digits and are cleared on finish,
    reset, hangup, timeout, and card-like safety detection.
    """

    def __init__(self, *, capture_timeout_seconds: float | None = None) -> None:
        self._sessions: dict[str, SecureDtmfSession] = {}
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._timeout_tasks: dict[str, asyncio.Task[None]] = {}
        self.capture_timeout_seconds = (
            settings.secure_dtmf_capture_timeout_seconds
            if capture_timeout_seconds is None
            else capture_timeout_seconds
        )
        self._lock = asyncio.Lock()

    async def register_call(
        self,
        *,
        call_id: str | None,
        caller_extension: str,
        receiver_extension: str,
        fs_uuid: str | None,
    ) -> dict[str, Any]:
        async with self._lock:
            session = self._find_session(
                call_id=call_id,
                caller_extension=caller_extension,
                receiver_extension=receiver_extension,
            )
            if session is None:
                session = SecureDtmfSession(
                    session_id=_session_id(),
                    caller_extension=caller_extension,
                    receiver_extension=receiver_extension,
                    call_id=call_id,
                    fs_uuid=fs_uuid,
                    state="call_connected",
                )
                self._sessions[session.session_id] = session
            else:
                session.call_id = call_id or session.call_id
                session.fs_uuid = fs_uuid or session.fs_uuid
                if session.state not in {"capture_started", "capture_finished"}:
                    session.state = "call_connected"
                session.updated_at = _now()

            event = self._event(session, "call_connected")
            self._publish_locked(event)
            return event

    async def start_capture(
        self,
        *,
        call_id: str | None,
        caller_extension: str,
        receiver_extension: str,
    ) -> dict[str, Any]:
        async with self._lock:
            session = self._find_session(
                call_id=call_id,
                caller_extension=caller_extension,
                receiver_extension=receiver_extension,
            )
            if session is None:
                session = SecureDtmfSession(
                    session_id=_session_id(),
                    caller_extension=caller_extension,
                    receiver_extension=receiver_extension,
                    call_id=call_id,
                    state="waiting_for_call",
                )
                self._sessions[session.session_id] = session

            session.reset_digits()
            session.state = "capture_started"
            session.transaction_state = "Secure capture active"
            session.result = None
            session.warning = None
            session.updated_at = _now()
            event = self._event(session, "capture_started")
            self._schedule_timeout_locked(session)
            self._publish_locked(event)
            self._safe_log(event)
            return event

    async def finish_capture(self, *, session_id: str) -> dict[str, Any]:
        async with self._lock:
            session = self._require_session(session_id)
            self._cancel_timeout_locked(session.session_id)
            final_count = len(session._digits)
            final_masked = mask_digit_count(final_count)
            session.clear_digits()
            session.last_digit_count = final_count
            session.last_masked = final_masked
            session.state = "capture_finished"
            session.transaction_state = "Digits discarded"
            session.result = TEST_RESULT
            session.warning = None
            session.updated_at = _now()
            event = self._event(
                session,
                "capture_finished",
                result=TEST_RESULT,
                realPaymentProcessed=False,
                message="No real payment processed. Digits discarded.",
            )
            self._publish_locked(event)
            self._safe_log(event)
            return event

    async def reset_capture(self, *, session_id: str | None = None) -> dict[str, Any]:
        async with self._lock:
            if session_id:
                session = self._require_session(session_id)
                sessions = [session]
            else:
                sessions = list(self._sessions.values())

            event: dict[str, Any] = {
                "type": "reset",
                "state": "reset",
                "sessionId": session_id or "all",
                "masked": "",
                "digitCount": 0,
                "agentSafe": True,
            }
            for session in sessions:
                self._cancel_timeout_locked(session.session_id)
                session.reset_digits()
                session.state = "reset"
                session.transaction_state = "No real payment processed"
                session.result = None
                session.warning = None
                session.updated_at = _now()
                event = self._event(session, "reset")
                self._publish_locked(event)
            self._safe_log(event)
            return event

    async def clear_on_hangup(self, *, fs_uuid: str | None = None, session_id: str | None = None) -> None:
        async with self._lock:
            session = self._find_by_fs_uuid(fs_uuid) if fs_uuid else None
            if session is None and session_id:
                session = self._sessions.get(session_id)
            if session is None:
                return
            self._cancel_timeout_locked(session.session_id)
            session.clear_digits()
            session.state = "call_ended"
            session.transaction_state = "Call ended. Digits discarded."
            session.updated_at = _now()
            event = self._event(session, "capture_cleared_on_hangup")
            self._publish_locked(event)
            self._safe_log(event)

    async def capture_digit(
        self,
        *,
        fs_uuid: str | None,
        session_id: str | None,
        digit: str,
        duration: str | None = None,
    ) -> dict[str, Any] | None:
        async with self._lock:
            session = self._sessions.get(session_id or "") if session_id else None
            if session is None and fs_uuid:
                session = self._find_by_fs_uuid(fs_uuid)
            if session is None or session.state != "capture_started":
                return None

            if digit not in "0123456789*#ABCD":
                return None

            session._digits.append(digit)
            session.updated_at = _now()
            joined = "".join(session._digits)
            if contains_luhn_valid_card_candidate(joined):
                self._cancel_timeout_locked(session.session_id)
                session.reset_digits()
                session.state = "safety_warning"
                session.transaction_state = "Buffer purged"
                session.warning = CARD_WARNING
                event = self._event(session, "card_like_number_detected", message=CARD_WARNING)
                self._publish_locked(event)
                self._safe_log(event)
                return event

            event = self._event(
                session,
                "digit_captured",
                demoDigit=digit,
                duration=duration,
            )
            self._publish_locked(event)
            self._safe_log(event)
            return event

    async def timeout_capture(self, *, session_id: str) -> dict[str, Any]:
        async with self._lock:
            session = self._require_session(session_id)
            self._cancel_timeout_locked(session.session_id)
            if session.state != "capture_started":
                return self._event(session, "snapshot")
            session.clear_digits()
            session.state = "capture_timeout"
            session.transaction_state = "Timed out. Digits discarded."
            session.updated_at = _now()
            event = self._event(session, "capture_timeout")
            self._publish_locked(event)
            self._safe_log(event)
            return event

    async def get_snapshot(self, session_id: str) -> dict[str, Any]:
        async with self._lock:
            return self._event(self._require_session(session_id), "snapshot")

    async def get_snapshot_by_fs_uuid(self, fs_uuid: str | None) -> dict[str, Any] | None:
        async with self._lock:
            session = self._find_by_fs_uuid(fs_uuid)
            if session is None:
                return None
            return self._event(session, "snapshot")

    async def subscribe(self, session_id: str) -> asyncio.Queue[dict[str, Any]]:
        async with self._lock:
            session = self._require_session(session_id)
            queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
            self._subscribers.setdefault(session.session_id, set()).add(queue)
            queue.put_nowait(self._event(session, "snapshot"))
            return queue

    async def unsubscribe(
        self, session_id: str, queue: asyncio.Queue[dict[str, Any]]
    ) -> None:
        async with self._lock:
            subscribers = self._subscribers.get(session_id)
            if not subscribers:
                return
            subscribers.discard(queue)
            if not subscribers:
                self._subscribers.pop(session_id, None)

    def _find_session(
        self,
        *,
        call_id: str | None,
        caller_extension: str,
        receiver_extension: str,
    ) -> SecureDtmfSession | None:
        if call_id:
            for session in self._sessions.values():
                if session.call_id == call_id or session.fs_uuid == call_id:
                    return session

        matching = [
            session
            for session in self._sessions.values()
            if session.caller_extension == caller_extension
            and session.receiver_extension == receiver_extension
            and session.state not in {"capture_finished", "call_ended"}
        ]
        if not matching:
            return None
        return max(matching, key=lambda item: item.updated_at)

    def _find_by_fs_uuid(self, fs_uuid: str | None) -> SecureDtmfSession | None:
        if not fs_uuid:
            return None
        for session in self._sessions.values():
            if session.fs_uuid == fs_uuid:
                return session
        return None

    def _require_session(self, session_id: str) -> SecureDtmfSession:
        session = self._sessions.get(session_id)
        if session is None:
            raise KeyError(session_id)
        return session

    def _event(
        self,
        session: SecureDtmfSession,
        event_type: str,
        **extra: Any,
    ) -> dict[str, Any]:
        event = {
            "type": event_type,
            "sessionId": session.session_id,
            "callId": session.call_id,
            "fsUuid": session.fs_uuid,
            "state": session.state,
            "callerExtension": session.caller_extension,
            "receiverExtension": session.receiver_extension,
            "masked": session.masked,
            "digitCount": session.digit_count,
            "latestEvent": event_type,
            "transactionState": session.transaction_state,
            "result": session.result,
            "warning": session.warning,
            "agentSafe": True,
        }
        event.update({key: value for key, value in extra.items() if value is not None})
        return event

    def _publish_locked(self, event: dict[str, Any]) -> None:
        for queue in self._subscribers.get(event["sessionId"], set()).copy():
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(event)

    def _schedule_timeout_locked(self, session: SecureDtmfSession) -> None:
        self._cancel_timeout_locked(session.session_id)
        if self.capture_timeout_seconds <= 0:
            return

        async def expire_capture() -> None:
            try:
                await asyncio.sleep(self.capture_timeout_seconds)
                await self.timeout_capture(session_id=session.session_id)
            except asyncio.CancelledError:
                return

        self._timeout_tasks[session.session_id] = asyncio.create_task(expire_capture())

    def _cancel_timeout_locked(self, session_id: str) -> None:
        task = self._timeout_tasks.pop(session_id, None)
        if task is None or task.done() or task is asyncio.current_task():
            return
        task.cancel()

    @staticmethod
    def _safe_log(event: dict[str, Any]) -> None:
        logger.info("secure_dtmf %s", safe_log_fields(event))


secure_dtmf_store = SecureDtmfStore()
