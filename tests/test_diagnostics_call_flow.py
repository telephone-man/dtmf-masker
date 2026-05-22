from __future__ import annotations

import unittest

from app.call_flows.flows.diagnostics import DiagnosticsSession, diagnostics_manifest


class FakeSession:
    def __init__(self, destination: str) -> None:
        self.context = {
            "Channel-Call-UUID": "uuid-1",
            "Caller-Destination-Number": destination,
            "Caller-ANI": "1001",
        }
        self.commands: list[tuple[str, str]] = []
        self.hangups: list[str] = []
        self.answered = False

    async def answer(self) -> None:
        self.answered = True

    async def sendmsg(self, _command: str, application: str, data: str = "", **_kwargs) -> None:
        self.commands.append((application, data))

    async def hangup(self, cause: str) -> None:
        self.hangups.append(cause)


class DiagnosticsCallFlowTest(unittest.IsolatedAsyncioTestCase):
    def test_diagnostics_manifest_reveals_codes(self) -> None:
        manifest = diagnostics_manifest()

        self.assertEqual(manifest["name"], "diagnostics")
        self.assertEqual(
            {code["action"] for code in manifest["codes"]},
            {"echo", "auto_error", "temporary_error"},
        )

    async def test_echo_diagnostic_runs_echo(self) -> None:
        session = FakeSession("7000")

        await DiagnosticsSession(session).run()

        self.assertTrue(session.answered)
        self.assertEqual(session.commands, [("sleep", "500"), ("echo", "")])

    async def test_auto_error_diagnostic_responds_and_hangs_up(self) -> None:
        session = FakeSession("7001")

        await DiagnosticsSession(session).run()

        self.assertFalse(session.answered)
        self.assertEqual(session.commands, [("respond", "503 Service Unavailable")])
        self.assertEqual(session.hangups, ["SERVICE_UNAVAILABLE"])
