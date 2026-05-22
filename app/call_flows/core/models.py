from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SessionContext:
    fs_uuid: str | None
    destination: str
    caller: str
    caller_name: str
    header_type: str | None
    raw: dict[str, Any]
