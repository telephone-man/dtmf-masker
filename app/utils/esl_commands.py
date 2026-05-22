from __future__ import annotations

from app.logger import logger


async def execute_app(session, application: str, data: str = "", *, lock: bool = True) -> None:
    """Execute a FreeSWITCH application on the current outbound ESL session."""
    await session.sendmsg("execute", application, data, lock=lock)


async def answer(session) -> None:
    try:
        await session.answer()
    except Exception:
        logger.info("Channel may already be answered; continuing")


async def hangup(session, cause: str = "NORMAL_CLEARING") -> None:
    try:
        await session.hangup(cause)
    except Exception:
        logger.exception("Failed to hang up channel with cause=%s", cause)
