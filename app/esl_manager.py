from __future__ import annotations

import asyncio

from genesis import Outbound

from app.call_flows.core.models import SessionContext
from app.call_flows.router import match_route
from app.config.settings import settings
from app.logger import logger
from app.utils.esl_commands import hangup


async def callflow_entrypoint(fs) -> None:
    context = getattr(fs, "context", {}) or {}
    route_context = SessionContext(
        fs_uuid=context.get("Channel-Call-UUID"),
        destination=(context.get("Caller-Destination-Number") or "").strip(),
        caller=(context.get("Caller-ANI") or "").strip(),
        caller_name=(context.get("Caller-Caller-ID-Name") or "").strip(),
        header_type=(context.get("variable_sip_h_X-type") or "").strip() or None,
        raw=context,
    )

    logger.info(
        "Inbound ESL socket session connected uuid=%s destination=%s caller=%s",
        route_context.fs_uuid,
        route_context.destination,
        route_context.caller,
    )

    route = match_route(route_context)
    if not route:
        logger.warning(
            "No call flow matched uuid=%s destination=%s",
            route_context.fs_uuid,
            route_context.destination,
        )
        await hangup(fs, "NO_ROUTE_DESTINATION")
        return

    await route.session(fs).run()


class ESLManager:
    """Owns the outbound ESL listener used by FreeSWITCH socket dialplan actions."""

    def __init__(self, *, events: bool = True, linger: bool = True) -> None:
        self.host = settings.esl_host
        self.port = settings.esl_port
        self.events_enabled = events
        self.linger_enabled = linger
        self.running = False
        self.last_error: Exception | None = None
        self._task: asyncio.Task | None = None
        self.esl = Outbound(
            callflow_entrypoint,
            self.host,
            self.port,
            events=events,
            linger=linger,
        )

    async def start(self) -> None:
        logger.info("Starting ESL listener host=%s port=%s", self.host, self.port)
        self.running = True
        self.last_error = None
        try:
            await self.esl.start()
        except Exception as exc:
            self.last_error = exc
            logger.exception("ESL listener failed host=%s port=%s", self.host, self.port)
            raise
        finally:
            self.running = False

    def start_background(self) -> None:
        self._task = asyncio.create_task(self.start())
        self._task.add_done_callback(self._log_task_result)

    def is_healthy(self) -> bool:
        return self.running and (self._task is None or not self._task.done())

    @staticmethod
    def _log_task_result(task: asyncio.Task) -> None:
        try:
            task.result()
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("ESL listener task stopped unexpectedly")
