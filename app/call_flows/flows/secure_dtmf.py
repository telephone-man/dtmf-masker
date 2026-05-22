from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass

from app.call_flows.core.base import BaseSession
from app.call_flows.core.models import SessionContext
from app.call_flows.router import register_route
from app.call_types import SECURE_DTMF_LAB
from app.config.settings import settings
from app.logger import logger
from app.secure_dtmf.session_store import secure_dtmf_store
from app.utils.esl_commands import answer, execute_app, hangup


@dataclass(frozen=True)
class SecureDtmfCode:
    number: str
    action: str
    description: str
    receiver_extension: str


SECURE_DTMF_CODE = SecureDtmfCode(
    number=settings.secure_dtmf_demo_number,
    action="bridge_secure_payment_demo",
    description=(
        "Bridge caller to the registered receiver leg while FreeSWITCH "
        "filters DTMF forwarding and the ESL app captures masked events."
    ),
    receiver_extension=settings.secure_dtmf_receiver_extension,
)


def secure_dtmf_manifest() -> dict[str, object]:
    return {
        "name": SECURE_DTMF_LAB,
        "description": "Secure DTMF masking lab handled by the Python ESL app.",
        "codes": [asdict(SECURE_DTMF_CODE)],
    }


def _matches_secure_dtmf(ctx: SessionContext) -> bool:
    return (
        ctx.header_type == SECURE_DTMF_LAB
        or ctx.destination == settings.secure_dtmf_demo_number
    )


def _event_uuid(event) -> str | None:
    return event.get("Unique-ID") or event.get("Caller-Unique-ID")


@register_route(SECURE_DTMF_LAB, priority=20, predicate=_matches_secure_dtmf)
class SecureDtmfLabSession(BaseSession):
    """FreeSWITCH-controlled secure DTMF masking demo call flow."""

    async def run(self) -> None:
        caller = self.ctx.caller or settings.secure_dtmf_caller_extension
        receiver = settings.secure_dtmf_receiver_extension
        call = await secure_dtmf_store.register_call(
            call_id=self.ctx.fs_uuid,
            caller_extension=caller,
            receiver_extension=receiver,
            fs_uuid=self.ctx.fs_uuid,
        )
        session_id = call["sessionId"]
        logger.info(
            "secure_dtmf call_connected session=%s call=%s caller=%s receiver=%s",
            session_id,
            self.ctx.fs_uuid,
            caller,
            receiver,
        )

        await answer(self.fs)
        await self._set_secure_bridge_variables()
        await self._bridge_to_receiver(session_id=session_id, receiver=receiver)

    async def _set_secure_bridge_variables(self) -> None:
        # FreeSWITCH docs for bridge_filter_dtmf say this prevents DTMF
        # received on this bridged channel from being sent to the other leg.
        await execute_app(self.fs, "set", "bridge_filter_dtmf=true")
        # mod_event_socket documents divert_events for events that would
        # otherwise go to input callbacks. The app also runs a separate inbound
        # event monitor because outbound sockets are UUID-scoped by myevents.
        await self.fs.send("divert_events on")
        await execute_app(self.fs, "set", "hangup_after_bridge=true")
        await execute_app(self.fs, "set", "continue_on_fail=false")

    async def _bridge_to_receiver(self, *, session_id: str, receiver: str) -> None:
        bridge_done = asyncio.Event()

        async def on_dtmf(event) -> None:
            # Outbound ESL is attached to the caller/A-leg. If FreeSWITCH ever
            # surfaces a DTMF event for another UUID here, do not treat it as
            # caller-entered secure capture input.
            event_uuid = _event_uuid(event)
            if event_uuid and self.ctx.fs_uuid and event_uuid != self.ctx.fs_uuid:
                logger.info(
                    "secure_dtmf non_caller_dtmf_ignored session=%s event_uuid=%s caller_uuid=%s",
                    session_id,
                    event_uuid,
                    self.ctx.fs_uuid,
                )
                return
            digit = event.get("DTMF-Digit")
            if not digit:
                return
            await secure_dtmf_store.capture_digit(
                fs_uuid=self.ctx.fs_uuid,
                session_id=session_id,
                digit=digit,
                duration=event.get("DTMF-Duration"),
            )

        async def on_bridge_complete(event) -> None:
            if event.get("Application") == "bridge":
                bridge_done.set()

        async def on_hangup(event) -> None:
            await secure_dtmf_store.clear_on_hangup(
                fs_uuid=self.ctx.fs_uuid,
                session_id=session_id,
            )
            bridge_done.set()

        self.fs.on("DTMF", on_dtmf)
        self.fs.on("CHANNEL_EXECUTE_COMPLETE", on_bridge_complete)
        self.fs.on("CHANNEL_HANGUP_COMPLETE", on_hangup)

        dialstring = self._receiver_dialstring(receiver)
        logger.info(
            "secure_dtmf bridge_start session=%s receiver=%s filter=bridge_filter_dtmf",
            session_id,
            receiver,
        )
        try:
            await execute_app(self.fs, "bridge", dialstring, lock=False)
            await bridge_done.wait()
        finally:
            self.fs.remove("DTMF", on_dtmf)
            self.fs.remove("CHANNEL_EXECUTE_COMPLETE", on_bridge_complete)
            self.fs.remove("CHANNEL_HANGUP_COMPLETE", on_hangup)
            await secure_dtmf_store.clear_on_hangup(
                fs_uuid=self.ctx.fs_uuid,
                session_id=session_id,
            )

    @staticmethod
    def _receiver_dialstring(receiver: str) -> str:
        # The B-leg is intentionally originated back through Kamailio with the
        # existing to_registered route. bridge_filter_dtmf stays on the A-leg,
        # where FreeSWITCH docs define it as filtering bridged DTMF from the
        # other leg.
        return (
            "{"
            "sip_h_X-type=to_registered,"
            "origination_caller_id_name=Secure DTMF Lab,"
            f"origination_caller_id_number={settings.secure_dtmf_caller_extension}"
            "}"
            f"sofia/external/{receiver}@kamailio:5060"
        )
