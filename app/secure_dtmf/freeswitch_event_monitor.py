from __future__ import annotations

import asyncio
from contextlib import suppress

from genesis import Inbound

from app.config.settings import settings
from app.logger import logger
from app.secure_dtmf.session_store import secure_dtmf_store
from app.secure_dtmf.sip_info import parse_sip_info_dtmf


def _event_uuid(event) -> str | None:
    return event.get("Unique-ID") or event.get("Caller-Unique-ID")


class FreeSwitchEventMonitor:
    """Internal inbound ESL monitor for secure DTMF proof events.

    The call-flow controller uses outbound ESL, which FreeSWITCH documents as
    UUID-scoped once `myevents` is active. This monitor stays server-side,
    subscribes only to the small event set needed by the lab, and correlates
    RECV_INFO/DTMF events back to the caller/A-leg UUID already stored by the
    secure DTMF session store.
    """

    def __init__(self) -> None:
        self.host = settings.freeswitch_event_socket_host
        self.port = settings.freeswitch_event_socket_port
        self.password = settings.freeswitch_event_socket_password
        self.reconnect_seconds = settings.freeswitch_event_socket_reconnect_seconds
        self.running = False
        self.connected = False
        self.last_error: Exception | None = None
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._connection: Inbound | None = None

    def start_background(self) -> None:
        self._task = asyncio.create_task(self.start())
        self._task.add_done_callback(self._log_task_result)

    async def start(self) -> None:
        self.running = True
        self.last_error = None
        logger.info(
            "secure_dtmf fs_event_monitor_start host=%s port=%s",
            self.host,
            self.port,
        )
        try:
            while not self._stop.is_set():
                connection: Inbound | None = None
                try:
                    connection = Inbound(self.host, self.port, self.password, timeout=5)
                    await connection.start()
                    connection.on("DTMF", self._on_dtmf)
                    connection.on("RECV_INFO", self._on_recv_info)
                    connection.on("CHANNEL_HANGUP_COMPLETE", self._on_hangup)
                    await connection.send("event plain DTMF RECV_INFO CHANNEL_HANGUP_COMPLETE")
                    self._connection = connection
                    self.connected = True
                    self.last_error = None
                    logger.info(
                        "secure_dtmf fs_event_monitor_connected host=%s port=%s events=DTMF,RECV_INFO,CHANNEL_HANGUP_COMPLETE",
                        self.host,
                        self.port,
                    )
                    while connection.is_connected and not self._stop.is_set():
                        await asyncio.sleep(1)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.connected = False
                    self.last_error = exc
                    logger.warning(
                        "secure_dtmf fs_event_monitor_reconnect host=%s port=%s error=%s",
                        self.host,
                        self.port,
                        exc.__class__.__name__,
                    )
                finally:
                    self.connected = False
                    if connection is not None:
                        with suppress(Exception):
                            await connection.stop()
                    if self._connection is connection:
                        self._connection = None

                if not self._stop.is_set():
                    await asyncio.sleep(self.reconnect_seconds)
        finally:
            self.running = False
            self.connected = False

    async def stop(self) -> None:
        self._stop.set()
        if self._connection is not None:
            with suppress(Exception):
                await self._connection.stop()
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task

    def is_healthy(self) -> bool:
        return self.running and self.connected

    async def _on_recv_info(self, event) -> None:
        parsed = parse_sip_info_dtmf(event)
        if not parsed:
            return

        event_uuid = _event_uuid(event)
        digit, duration = parsed
        captured = await secure_dtmf_store.capture_digit(
            fs_uuid=event_uuid,
            session_id=None,
            digit=digit,
            duration=duration,
        )
        if captured is None:
            logger.info(
                "secure_dtmf sip_info_dtmf_ignored source=non_caller_or_inactive event_uuid=%s",
                event_uuid,
            )
            return

        logger.info(
            "secure_dtmf sip_info_dtmf_received session=%s source=a_leg event_uuid=%s",
            captured["sessionId"],
            event_uuid,
        )

    async def _on_dtmf(self, event) -> None:
        event_uuid = _event_uuid(event)
        session = await secure_dtmf_store.get_snapshot_by_fs_uuid(event_uuid)
        if session is None:
            logger.info(
                "secure_dtmf fs_event_monitor_dtmf_seen source=non_caller event_uuid=%s",
                event_uuid,
            )
            return
        logger.info(
            "secure_dtmf fs_event_monitor_dtmf_seen session=%s source=a_leg event_uuid=%s",
            session["sessionId"],
            event_uuid,
        )

    async def _on_hangup(self, event) -> None:
        await secure_dtmf_store.clear_on_hangup(fs_uuid=_event_uuid(event))

    @staticmethod
    def _log_task_result(task: asyncio.Task) -> None:
        try:
            task.result()
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("secure_dtmf fs_event_monitor_task_stopped")
