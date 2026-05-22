from __future__ import annotations

from dataclasses import asdict, dataclass

from app.call_flows.core.base import BaseSession
from app.call_flows.core.models import SessionContext
from app.call_flows.router import register_route
from app.call_types import DIAGNOSTICS
from app.config.settings import settings
from app.logger import logger
from app.utils.esl_commands import answer, execute_app, hangup


@dataclass(frozen=True)
class DiagnosticCode:
    number: str
    action: str
    description: str
    sip_response: str | None = None
    hangup_cause: str = "NORMAL_CLEARING"


_CODE_DEFINITIONS = (
    DiagnosticCode(
        number=settings.diagnostics_echo_number,
        action="echo",
        description="Answer the call and run FreeSWITCH echo for media-loop testing.",
    ),
    DiagnosticCode(
        number=settings.diagnostics_auto_error_number,
        action="auto_error",
        description="Reject the call with a forced 503 response.",
        sip_response="503 Service Unavailable",
        hangup_cause="SERVICE_UNAVAILABLE",
    ),
    DiagnosticCode(
        number=settings.diagnostics_temp_error_number,
        action="temporary_error",
        description="Reject the call with a forced 480 response.",
        sip_response="480 Temporarily Unavailable",
        hangup_cause="TEMPORARY_FAILURE",
    ),
)

DIAGNOSTIC_CODES = {
    code.number: code for code in _CODE_DEFINITIONS if code.number
}


def diagnostics_manifest() -> dict[str, object]:
    return {
        "name": DIAGNOSTICS,
        "description": "Local FreeSWITCH diagnostics handled by the segregated ESL app.",
        "codes": [asdict(code) for code in DIAGNOSTIC_CODES.values()],
    }


def _matches_diagnostics(ctx: SessionContext) -> bool:
    return ctx.header_type == DIAGNOSTICS or ctx.destination in DIAGNOSTIC_CODES


@register_route(DIAGNOSTICS, priority=10, predicate=_matches_diagnostics)
class DiagnosticsSession(BaseSession):
    """Local diagnostics flow with no external service dependencies."""

    async def run(self) -> None:
        code = DIAGNOSTIC_CODES.get(self.ctx.destination)
        logger.info(
            "Diagnostics flow selected uuid=%s destination=%s action=%s",
            self.ctx.fs_uuid,
            self.ctx.destination,
            code.action if code else "unknown",
        )

        if not code:
            await execute_app(self.fs, "respond", "404 Not Found")
            await hangup(self.fs, "NO_ROUTE_DESTINATION")
            return

        if code.action == "echo":
            await self._run_echo()
            return

        if code.sip_response:
            await execute_app(self.fs, "respond", code.sip_response)
        await hangup(self.fs, code.hangup_cause)

    async def _run_echo(self) -> None:
        await answer(self.fs)
        await execute_app(self.fs, "sleep", "500")
        logger.info("Starting diagnostics echo uuid=%s", self.ctx.fs_uuid)
        await execute_app(self.fs, "echo", "")
