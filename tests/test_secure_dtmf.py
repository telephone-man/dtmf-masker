from __future__ import annotations

import asyncio
import unittest

from app.secure_dtmf.redaction import (
    contains_luhn_valid_card_candidate,
    mask_digit_count,
    sanitize_event,
)
from app.secure_dtmf.session_store import CARD_WARNING, SecureDtmfStore
from app.secure_dtmf.sip_info import parse_sip_info_dtmf


def luhn_complete(prefix: str) -> str:
    for check_digit in "0123456789":
        candidate = f"{prefix}{check_digit}"
        if contains_luhn_valid_card_candidate(candidate):
            return candidate
    raise AssertionError("prefix cannot be completed to a Luhn-valid candidate")


def luhn_invalid_same_length(prefix: str) -> str:
    valid = luhn_complete(prefix)
    replacement = "0" if valid[-1] != "0" else "1"
    return f"{valid[:-1]}{replacement}"


class SecureDtmfRedactionTest(unittest.TestCase):
    def test_mask_digit_count_groups_progress(self) -> None:
        self.assertEqual(mask_digit_count(0), "")
        self.assertEqual(mask_digit_count(3), "\u25cf\u25cf\u25cf")
        self.assertEqual(mask_digit_count(8), "\u25cf\u25cf\u25cf\u25cf \u25cf\u25cf\u25cf\u25cf")

    def test_luhn_valid_candidate_detection(self) -> None:
        prefix = "4" + "0" * 14
        self.assertTrue(contains_luhn_valid_card_candidate(luhn_complete(prefix)))
        self.assertFalse(
            contains_luhn_valid_card_candidate(luhn_invalid_same_length(prefix))
        )

    def test_sanitize_event_hides_demo_digit_by_default(self) -> None:
        event = {
            "type": "digit_captured",
            "sessionId": "abc",
            "demoDigit": "7",
            "digits": "7777",
            "masked": "\u25cf",
        }

        self.assertNotIn("demoDigit", sanitize_event(event))
        self.assertNotIn("digits", sanitize_event(event))
        self.assertEqual(sanitize_event(event, include_demo_digit=True)["demoDigit"], "7")

    def test_parse_sip_info_dtmf_extracts_one_digit_without_buffer(self) -> None:
        class Event(dict):
            body = "Signal=7\r\nDuration=160"

        self.assertEqual(
            parse_sip_info_dtmf(Event({"Content-Type": "application/dtmf-relay"})),
            ("7", "160"),
        )

    def test_parse_sip_info_dtmf_rejects_unrelated_info(self) -> None:
        class Event(dict):
            body = "Record: on"

        self.assertIsNone(parse_sip_info_dtmf(Event({"Content-Type": "text/plain"})))


class SecureDtmfStoreTest(unittest.IsolatedAsyncioTestCase):
    async def test_capture_never_emits_full_digit_buffer(self) -> None:
        store = SecureDtmfStore(capture_timeout_seconds=0)
        call = await store.register_call(
            call_id="call-1",
            caller_extension="1001",
            receiver_extension="1002",
            fs_uuid="fs-1",
        )
        await store.start_capture(
            call_id="call-1",
            caller_extension="1001",
            receiver_extension="1002",
        )

        event = await store.capture_digit(
            fs_uuid="fs-1",
            session_id=call["sessionId"],
            digit="7",
            duration="160",
        )

        assert event is not None
        self.assertEqual(event["demoDigit"], "7")
        self.assertEqual(event["masked"], "\u25cf")
        self.assertNotIn("digits", event)
        self.assertNotIn("digitBuffer", event)

    async def test_luhn_valid_entry_purges_buffer(self) -> None:
        store = SecureDtmfStore(capture_timeout_seconds=0)
        call = await store.register_call(
            call_id="call-2",
            caller_extension="1001",
            receiver_extension="1002",
            fs_uuid="fs-2",
        )
        await store.start_capture(
            call_id="call-2",
            caller_extension="1001",
            receiver_extension="1002",
        )

        event = None
        for digit in luhn_complete("4" + "0" * 14):
            event = await store.capture_digit(
                fs_uuid="fs-2",
                session_id=call["sessionId"],
                digit=digit,
            )

        assert event is not None
        self.assertEqual(event["type"], "card_like_number_detected")
        self.assertEqual(event["warning"], CARD_WARNING)
        self.assertEqual(event["digitCount"], 0)
        self.assertEqual(event["masked"], "")

    async def test_finish_clears_raw_buffer_but_reports_masked_count(self) -> None:
        store = SecureDtmfStore(capture_timeout_seconds=0)
        call = await store.register_call(
            call_id="call-3",
            caller_extension="1001",
            receiver_extension="1002",
            fs_uuid="fs-3",
        )
        await store.start_capture(
            call_id="call-3",
            caller_extension="1001",
            receiver_extension="1002",
        )
        for digit in "1234":
            await store.capture_digit(
                fs_uuid="fs-3",
                session_id=call["sessionId"],
                digit=digit,
            )

        event = await store.finish_capture(session_id=call["sessionId"])
        snapshot = await store.get_snapshot(call["sessionId"])

        self.assertEqual(event["digitCount"], 4)
        self.assertEqual(event["masked"], "\u25cf\u25cf\u25cf\u25cf")
        self.assertEqual(snapshot["digitCount"], 4)
        self.assertEqual(snapshot["masked"], "\u25cf\u25cf\u25cf\u25cf")

        await store.clear_on_hangup(fs_uuid="fs-3", session_id=call["sessionId"])
        after_hangup = await store.get_snapshot(call["sessionId"])
        self.assertEqual(after_hangup["digitCount"], 4)
        self.assertEqual(after_hangup["masked"], "\u25cf\u25cf\u25cf\u25cf")

    async def test_timeout_clears_raw_buffer_and_emits_masked_state(self) -> None:
        store = SecureDtmfStore(capture_timeout_seconds=0.01)
        call = await store.register_call(
            call_id="call-4",
            caller_extension="1001",
            receiver_extension="1002",
            fs_uuid="fs-4",
        )
        await store.start_capture(
            call_id="call-4",
            caller_extension="1001",
            receiver_extension="1002",
        )
        await store.capture_digit(
            fs_uuid="fs-4",
            session_id=call["sessionId"],
            digit="7",
        )

        await asyncio.sleep(0.05)
        snapshot = await store.get_snapshot(call["sessionId"])
        ignored = await store.capture_digit(
            fs_uuid="fs-4",
            session_id=call["sessionId"],
            digit="8",
        )

        self.assertEqual(snapshot["type"], "snapshot")
        self.assertEqual(snapshot["state"], "capture_timeout")
        self.assertEqual(snapshot["latestEvent"], "snapshot")
        self.assertEqual(snapshot["digitCount"], 1)
        self.assertEqual(snapshot["masked"], "\u25cf")
        self.assertIsNone(ignored)

    async def test_finish_cancels_capture_timeout(self) -> None:
        store = SecureDtmfStore(capture_timeout_seconds=0.01)
        call = await store.register_call(
            call_id="call-5",
            caller_extension="1001",
            receiver_extension="1002",
            fs_uuid="fs-5",
        )
        await store.start_capture(
            call_id="call-5",
            caller_extension="1001",
            receiver_extension="1002",
        )
        await store.finish_capture(session_id=call["sessionId"])

        await asyncio.sleep(0.05)
        snapshot = await store.get_snapshot(call["sessionId"])

        self.assertEqual(snapshot["state"], "capture_finished")

    async def test_snapshot_by_fs_uuid_is_safe_metadata_only(self) -> None:
        store = SecureDtmfStore(capture_timeout_seconds=0)
        call = await store.register_call(
            call_id="call-6",
            caller_extension="1001",
            receiver_extension="1002",
            fs_uuid="fs-6",
        )

        snapshot = await store.get_snapshot_by_fs_uuid("fs-6")

        assert snapshot is not None
        self.assertEqual(snapshot["sessionId"], call["sessionId"])
        self.assertNotIn("digits", snapshot)
        self.assertNotIn("digitBuffer", snapshot)
