"""The guest call example sends a Consent request only for the visitor's own key press, once per press."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import asyncio
import contextlib
import importlib.util
import io
from pathlib import Path
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

_SPEC = importlib.util.spec_from_file_location("voice_agent_quickstart", ROOT / "examples" / "voice_agent_quickstart.py")
assert _SPEC is not None and _SPEC.loader is not None
example = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(example)


async def _settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


class ExampleConsentPressTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.sent: list[str] = []
        self.failing = False

        async def grant(_source, *, notice_version, state_machine) -> None:
            self.sent.append("grant")
            if self.failing:
                raise example.OneSayError.invalid_input("no answer")

        async def withdraw(_source, *, state_machine) -> None:
            self.sent.append("withdraw")
            if self.failing:
                raise example.OneSayError.invalid_input("unreachable")

        for name, double in (("grant_visitor_consent", grant), ("withdraw_visitor_consent", withdraw)):
            patcher = mock.patch.object(example, name, double)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.presses: asyncio.Queue[str] = asyncio.Queue()
        self.output = io.StringIO()
        redirect = contextlib.redirect_stdout(self.output)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        self.task = asyncio.create_task(example.handle_consent_presses(self.presses, None, None))
        await _settle()

    async def asyncTearDown(self) -> None:
        self.task.cancel()

    async def test_nothing_is_sent_without_a_press(self) -> None:
        self.assertEqual(self.sent, [])
        self.presses.put_nowait("x")
        await _settle()
        self.assertEqual(self.sent, [])

    async def test_one_press_sends_one_request(self) -> None:
        self.presses.put_nowait("g")
        await _settle()
        self.presses.put_nowait("w")
        await _settle()
        self.assertEqual(self.sent, ["grant", "withdraw"])

    async def test_a_failure_is_shown_and_not_repeated(self) -> None:
        self.failing = True
        self.presses.put_nowait("w")
        await _settle()
        self.assertEqual(self.sent, ["withdraw"])
        self.assertIn("We couldn't confirm the withdrawal. Please press again.", self.output.getvalue())
        self.failing = False
        self.presses.put_nowait("w")
        await _settle()
        self.assertEqual(self.sent, ["withdraw", "withdraw"])

    async def test_an_unconfirmed_choice_is_not_called_unsaved(self) -> None:
        self.failing = True
        self.presses.put_nowait("g")
        await _settle()
        self.assertEqual(self.sent, ["grant"])
        self.assertIn("We couldn't confirm your choice. Please press again.", self.output.getvalue())

    async def test_without_a_terminal_no_press_is_read(self) -> None:
        with mock.patch.object(example.sys, "stdin", io.StringIO("g\n")):
            self.assertFalse(example.start_key_press_reader(self.presses))
        await _settle()
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
