#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.secure_dtmf.redaction import luhn_valid

CARD_CANDIDATE_RE = re.compile(r"\d{13,19}")


def _card_like_sequences(text: str) -> list[str]:
    return [
        match.group(0)
        for match in CARD_CANDIDATE_RE.finditer(text)
        if luhn_valid(match.group(0))
    ]


def _load_text(args: argparse.Namespace) -> str:
    if args.log_file:
        return Path(args.log_file).read_text(encoding="utf-8", errors="replace")

    result = subprocess.run(
        ["docker", "compose", "logs", "--no-color", *args.services],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "docker compose logs failed")
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Verify secure DTMF demo logs after a manual run. The check expects "
            "masked secure_dtmf events and fails on Luhn-valid 13-19 digit leaks."
        )
    )
    parser.add_argument("--log-file", help="Read a captured log file instead of docker compose logs.")
    parser.add_argument(
        "--services",
        nargs="*",
        default=["web", "freeswitch"],
        help="Docker Compose services to inspect when --log-file is not provided.",
    )
    args = parser.parse_args()

    text = _load_text(args)
    failures: list[str] = []

    leaked = _card_like_sequences(text)
    if leaked:
        failures.append(
            f"found Luhn-valid 13-19 digit sequence(s): {', '.join(sorted(set(leaked)))}"
        )

    if "secure_dtmf" not in text:
        failures.append("missing secure_dtmf log lines")
    if "digit_captured" not in text:
        failures.append("missing digit_captured evidence")
    if "sip_info_dtmf_received" not in text and "fs_event_monitor_dtmf_seen session=" not in text:
        failures.append("missing server-side FreeSWITCH/ESL DTMF evidence")
    if "bridge_filter_dtmf" not in text:
        failures.append("missing bridge_filter_dtmf bridge evidence")
    if "masked" not in text or "digitCount" not in text:
        failures.append("missing masked digit-count log evidence")
    if "source=non_caller" in text or "sip_info_dtmf_ignored" in text:
        failures.append("found non-caller or ignored receiver-side DTMF evidence")

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}", file=sys.stderr)
        return 1

    print("Secure DTMF demo logs contain masked capture evidence and no Luhn-valid raw sequence.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
