from __future__ import annotations

from app.call_flows.core.models import SessionContext


class BaseSession:
    """Small shared scaffold for local ESL call flows."""

    def __init__(self, fs_session) -> None:
        self.fs = fs_session
        self.ctx = self.load_context()

    async def run(self) -> None:
        raise NotImplementedError

    def load_context(self) -> SessionContext:
        context = getattr(self.fs, "context", {}) or {}
        return SessionContext(
            fs_uuid=context.get("Channel-Call-UUID"),
            destination=(context.get("Caller-Destination-Number") or "").strip(),
            caller=(context.get("Caller-ANI") or "").strip(),
            caller_name=(context.get("Caller-Caller-ID-Name") or "").strip(),
            header_type=(context.get("variable_sip_h_X-type") or "").strip() or None,
            raw=context,
        )
