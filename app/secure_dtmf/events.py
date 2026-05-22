from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from app.secure_dtmf.redaction import sanitize_event
from app.secure_dtmf.session_store import secure_dtmf_store


async def secure_dtmf_sse(
    session_id: str,
    *,
    include_demo_digits: bool = False,
) -> AsyncIterator[str]:
    queue = await secure_dtmf_store.subscribe(session_id)
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15)
            except TimeoutError:
                yield ": heartbeat\n\n"
                continue
            safe_event = sanitize_event(event, include_demo_digit=include_demo_digits)
            yield f"event: {safe_event['type']}\ndata: {json.dumps(safe_event)}\n\n"
    finally:
        await secure_dtmf_store.unsubscribe(session_id, queue)
