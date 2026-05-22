#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.secure_dtmf.redaction import luhn_valid

CARD_RE = re.compile(r"\b\d{13,19}\b")


def scan_log(path: Path) -> list[str]:
    findings: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        for match in CARD_RE.finditer(line):
            candidate = match.group(0)
            if luhn_valid(candidate):
                findings.append(f"{path}:{line_number}: Luhn-valid sequence found")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check secure DTMF demo logs for raw Luhn-valid digit sequences."
    )
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()

    findings: list[str] = []
    for path in args.paths:
        if path.exists() and path.is_file():
            findings.extend(scan_log(path))

    if findings:
        for finding in findings:
            print(finding)
        return 1

    print("No Luhn-valid 13-19 digit sequences found in scanned logs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
