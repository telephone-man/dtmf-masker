from __future__ import annotations

import re
from typing import Any

MASK_CHAR = "\u25cf"
CARD_CANDIDATE_RE = re.compile(r"\d{13,19}")


def mask_digit_count(count: int) -> str:
    """Return grouped mask characters without exposing digit values."""
    if count <= 0:
        return ""
    masked = MASK_CHAR * count
    return " ".join(masked[index : index + 4] for index in range(0, len(masked), 4))


def digit_count(value: str) -> int:
    return sum(1 for char in value if char.isdigit())


def luhn_valid(value: str) -> bool:
    digits = [int(char) for char in value if char.isdigit()]
    if len(digits) < 13 or len(digits) > 19:
        return False

    total = 0
    parity = len(digits) % 2
    for index, digit in enumerate(digits):
        if index % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def contains_luhn_valid_card_candidate(value: str) -> bool:
    return any(luhn_valid(candidate.group(0)) for candidate in CARD_CANDIDATE_RE.finditer(value))


def sanitize_event(event: dict[str, Any], *, include_demo_digit: bool = False) -> dict[str, Any]:
    """Remove fields that are not safe for the default agent event stream."""
    safe = {
        key: value
        for key, value in event.items()
        if key not in {"demoDigit", "digits", "digitBuffer", "rawDigits"}
    }
    if include_demo_digit and "demoDigit" in event:
        safe["demoDigit"] = event["demoDigit"]
    safe["agentSafe"] = True
    return safe


def safe_log_fields(event: dict[str, Any]) -> dict[str, Any]:
    """Return only fields appropriate for normal application logs."""
    allowed = {
        "type",
        "sessionId",
        "callId",
        "state",
        "masked",
        "digitCount",
        "result",
    }
    return {key: value for key, value in event.items() if key in allowed}
