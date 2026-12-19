"""Unit tests for OneSayMediaKeyController, the rotation-notice packet filter, and attach_media_key_controller."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from onesay.control import OneSayError, OneSayErrorCode, RTCMediaKeysResource  # noqa: E402
from onesay.control.generated.generated_models import (  # noqa: E402
    RTCMediaKeyGeneration,
    RTCMediaKeyReceiver,
    RTCMediaKeySender,
)
from onesay.rtc import (  # noqa: E402
    MEDIA_KEY_BACKOFF_SECONDS,
    MEDIA_KEY_MAX_BACKOFF_RETRIES,
    MEDIA_KEY_MAX_RECEIVERS,
    MEDIA_KEY_MAX_ROTATION_NOTICE_BYTES,
    MEDIA_KEY_RING_SIZE,
    MEDIA_KEY_ROTATION_TOPIC,
    OneSayMediaKeyController,
    attach_media_key_controller,
    is_media_key_rotation_packet,
)

CONN = "conn_" + "0" * 26
ROOM = "room_" + "1" * 26
LOCAL = "a" * 32
PEER_A = "b" * 32
PEER_B = "c" * 32
PEER_C = "d" * 32
ISSUED = "2026-12-14T08:00:10Z"


def _material(identity: str, serial: int) -> bytes:
    return bytes([(ord(identity[0]) * 7 + serial) % 256]) * 32


def _key_b64(identity: str, serial: int) -> str:
    return base64.b64encode(_material(identity, serial)).decode("ascii")


def _current_key(identity: str, generation: int, *, key_index: int | None = None) -> dict[str, Any]:
    return {
        "key_generation": generation,
        "key_index": generation % 16 if key_index is None else key_index,
        "key": _key_b64(identity, generation),
    }


def _generation_payload(
    *,
    sender_generation: int | None = 2,
    receivers: tuple[tuple[str, int], ...] = ((PEER_A, 0), (PEER_B, 5)),
) -> dict[str, Any]:
    return {
        "connection_id": CONN,
        "connection_generation": 3,
        "media_encryption": "e2ee",
        "key_model": "generation",
        "root_version": "v2",
        "issued_at": ISSUED,
        "sender": None
        if sender_generation is None
        else {"publisher_identity": LOCAL, "current_key": _current_key(LOCAL, sender_generation)},
        "receivers": [
            {"publisher_identity": identity, "current_key": _current_key(identity, generation)}
            for identity, generation in receivers
        ],
    }


def _generation_resource(**kwargs: Any) -> RTCMediaKeysResource:
    return RTCMediaKeysResource.from_dict(_generation_payload(**kwargs))


async def _drain() -> None:
    for _ in range(25):
        await asyncio.sleep(0)


class _Reader:
    """Fake getRTCMediaKeys: returns queued results in order and repeats the last one."""

    def __init__(self, *results: Any) -> None:
        self.results = list(results)
        self.calls = 0
        self.gate: asyncio.Event | None = None

    def push(self, *results: Any) -> None:
        self.results.extend(results)

    async def __call__(self) -> Any:
        self.calls += 1
        if self.gate is not None:
            await self.gate.wait()
        item = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(item, BaseException):
            raise item
        return item


class _Sink:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def install_media_key(self, key_data: bytes, *, participant_identity: str, key_index: int) -> None:
        self.calls.append(("install", participant_identity, key_index, key_data))

    def activate_sender_key_index(self, key_index: int, *, participant_identity: str) -> None:
        self.calls.append(("activate", participant_identity, key_index))


class _FlakyActivationSink(_Sink):
    """Sink whose sender activation raises a retryable OneSayError for the next ``failures`` calls."""

    def __init__(self, *, failures: int) -> None:
        super().__init__()
        self.failures = failures
        self.errors: list[OneSayError] = []

    def activate_sender_key_index(self, key_index: int, *, participant_identity: str) -> None:
        super().activate_sender_key_index(key_index, participant_identity=participant_identity)
        if self.failures > 0:
            self.failures -= 1
            error = OneSayError(
                OneSayErrorCode.SERVICE_UNAVAILABLE,
                "frame cryptor unavailable",
                error_type="sdk.rtc_encryption",
                retryable=True,
            )
            self.errors.append(error)
            raise error


class _OneShotScheduler:
    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    def __call__(self, delay: float, callback: Callable[[], None]) -> Callable[[], None]:
        entry: dict[str, Any] = {"delay": delay, "callback": callback, "cancelled": False}
        self.entries.append(entry)

        def _cancel() -> None:
            entry["cancelled"] = True

        return _cancel

    @property
    def delays(self) -> list[float]:
        return [entry["delay"] for entry in self.entries]

    def fire_last(self) -> None:
        entry = self.entries[-1]
        assert not entry["cancelled"], "fired a cancelled one-shot"
        entry["callback"]()


def _controller(
    reader: _Reader,
    sink: _Sink,
    scheduler: _OneShotScheduler,
    *,
    failed: Callable[[OneSayError], None] | None = None,
    local_identity: Callable[[], str] | None = None,
) -> OneSayMediaKeyController:
    return OneSayMediaKeyController(
        connection_id=CONN,
        room_id=ROOM,
        connection_generation=3,
        read=reader,
        sink=sink,
        local_identity=local_identity,
        failed=failed,
        schedule_once=scheduler,
    )


def _notice(**overrides: Any) -> bytes:
    body: dict[str, Any] = {
        "v": 1,
        "room_id": ROOM,
        "publisher_identity": PEER_B,
        "key_generation": 6,
        "reason": "member_revoked",
    }
    body.update(overrides)
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


class MediaKeyControllerTests(unittest.IsolatedAsyncioTestCase):
    def test_constants(self) -> None:
        self.assertEqual(MEDIA_KEY_RING_SIZE, 16)
        self.assertEqual(MEDIA_KEY_ROTATION_TOPIC, "onesay.e2ee.rotate")
        self.assertEqual(MEDIA_KEY_BACKOFF_SECONDS, (1.0, 2.0, 4.0, 8.0, 16.0, 30.0))
        self.assertEqual(MEDIA_KEY_MAX_BACKOFF_RETRIES, 5)
        self.assertEqual(MEDIA_KEY_MAX_RECEIVERS, 64)
        self.assertEqual(MEDIA_KEY_MAX_ROTATION_NOTICE_BYTES, 512)

    async def test_generation_keys_install_receivers_first_then_sender_and_activate_once(self) -> None:
        reader = _Reader(_generation_resource())
        sink = _Sink()
        scheduler = _OneShotScheduler()
        controller = _controller(reader, sink, scheduler)

        await controller.refresh()

        self.assertEqual(
            sink.calls,
            [
                ("install", PEER_A, 0, _material(PEER_A, 0)),
                ("install", PEER_B, 5, _material(PEER_B, 5)),
                ("install", LOCAL, 2, _material(LOCAL, 2)),
                ("activate", LOCAL, 2),
            ],
        )
        for call in sink.calls:
            if call[0] == "install":
                self.assertIsInstance(call[3], bytes)
                self.assertEqual(len(call[3]), 32)
        self.assertEqual(controller.active_sender_key_index, 2)
        self.assertEqual(reader.calls, 1)
        self.assertEqual(scheduler.entries, [])

    async def test_generation_ring_slot_wraps_at_sixteen(self) -> None:
        reader = _Reader(_generation_resource(sender_generation=18, receivers=((PEER_A, 37),)))
        sink = _Sink()
        await _controller(reader, sink, _OneShotScheduler()).refresh()
        self.assertEqual(
            sink.calls,
            [
                ("install", PEER_A, 5, _material(PEER_A, 37)),
                ("install", LOCAL, 2, _material(LOCAL, 18)),
                ("activate", LOCAL, 2),
            ],
        )

    async def test_fail_closed_on_invalid_generation_responses(self) -> None:
        cases: list[tuple[str, Any]] = []

        only_epoch_keys = _generation_payload()
        legacy_entry = {
            "epoch": 0,
            "key_index": 0,
            "starts_at": "2026-12-14T08:00:00Z",
            "ends_at": "2026-12-14T08:00:30Z",
            "key": _key_b64(PEER_A, 0),
        }
        for receiver in only_epoch_keys["receivers"]:
            receiver.pop("current_key")
            receiver["keys"] = [legacy_entry]
        only_epoch_keys["sender"].pop("current_key")
        only_epoch_keys["sender"]["keys"] = [legacy_entry]
        cases.append(("generation entries with only keys", RTCMediaKeysResource.from_dict(only_epoch_keys)))

        no_key_at_all = _generation_payload(receivers=())
        no_key_at_all["sender"].pop("current_key")
        cases.append(("sender without any key", RTCMediaKeysResource.from_dict(no_key_at_all)))

        bad_index = _generation_payload()
        bad_index["receivers"][1]["current_key"]["key_index"] = 4
        cases.append(("key_index != key_generation % 16", RTCMediaKeysResource.from_dict(bad_index)))

        unknown_model = _generation_payload()
        unknown_model["key_model"] = "epoch"
        cases.append(("unknown key_model", RTCMediaKeysResource.from_dict(unknown_model)))

        duplicate = _generation_payload(receivers=((PEER_A, 0), (PEER_A, 1)))
        cases.append(("duplicate receiver", RTCMediaKeysResource.from_dict(duplicate)))

        collision = _generation_payload(receivers=((PEER_A, 0), (LOCAL, 1)))
        cases.append(("sender collides with receiver", RTCMediaKeysResource.from_dict(collision)))

        wrong_connection = _generation_payload()
        wrong_connection["connection_id"] = "conn_" + "9" * 26
        cases.append(("other connection", RTCMediaKeysResource.from_dict(wrong_connection)))

        wrong_generation = _generation_payload()
        wrong_generation["connection_generation"] = 4
        cases.append(("other connection generation", RTCMediaKeysResource.from_dict(wrong_generation)))

        not_e2ee = _generation_payload()
        not_e2ee["media_encryption"] = "none"
        cases.append(("media_encryption is not e2ee", RTCMediaKeysResource.from_dict(not_e2ee)))

        bad_issued = _generation_payload()
        bad_issued["issued_at"] = "2026-12-14 not a time"
        cases.append(("issued_at is not RFC 3339", RTCMediaKeysResource.from_dict(bad_issued)))

        too_many = _generation_payload(
            receivers=tuple((f"{index:032x}", 0) for index in range(1, MEDIA_KEY_MAX_RECEIVERS + 2))
        )
        cases.append(("more than 64 receivers", RTCMediaKeysResource.from_dict(too_many)))

        short_key = _generation_payload()
        short_key["receivers"][0]["current_key"]["key"] = base64.b64encode(b"\x01" * 16).decode("ascii")
        cases.append(("key is not 32 bytes", RTCMediaKeysResource.from_dict(short_key)))

        bad_identity = _generation_payload(receivers=(("B" * 32, 0),))
        cases.append(("identity is not 32 lowercase hex", RTCMediaKeysResource.from_dict(bad_identity)))

        negative = _generation_payload(receivers=((PEER_A, -16),))
        cases.append(("negative key_generation", RTCMediaKeysResource.from_dict(negative)))

        unsafe = _generation_payload(receivers=((PEER_A, 2**53),))
        cases.append(("key_generation above 2^53-1", RTCMediaKeysResource.from_dict(unsafe)))

        bool_generation = RTCMediaKeysResource(
            connection_id=CONN,
            connection_generation=3,
            media_encryption="e2ee",
            root_version="v2",
            issued_at=ISSUED,
            key_model="generation",
            receivers=(
                RTCMediaKeyReceiver(
                    publisher_identity=PEER_A,
                    current_key=RTCMediaKeyGeneration(key_generation=True, key_index=1, key=_key_b64(PEER_A, 1)),
                ),
            ),
            sender=RTCMediaKeySender(
                publisher_identity=LOCAL,
                current_key=RTCMediaKeyGeneration(key_generation=2, key_index=2, key=_key_b64(LOCAL, 2)),
            ),
        )
        cases.append(("bool key_generation", bool_generation))

        for label, resource in cases:
            with self.subTest(label):
                sink = _Sink()
                failed: list[OneSayError] = []
                controller = _controller(_Reader(resource), sink, _OneShotScheduler(), failed=failed.append)
                with self.assertRaises(OneSayError) as raised:
                    await controller.refresh()
                self.assertEqual(raised.exception.error_type, "sdk.rtc_encryption")
                self.assertEqual(raised.exception.code, OneSayErrorCode.RESOURCE_STATE_INVALID)
                self.assertFalse(raised.exception.retryable)
                self.assertNotIn(_key_b64(PEER_A, 0), str(raised.exception))
                self.assertEqual(sink.calls, [])
                self.assertEqual(failed, [])  # refresh() raises; only background refreshes report through failed

    async def test_repeat_refresh_is_idempotent_and_generation_bump_reinstalls_and_reactivates_sender(self) -> None:
        reader = _Reader(_generation_resource())
        sink = _Sink()
        scheduler = _OneShotScheduler()
        controller = _controller(reader, sink, scheduler)
        await controller.refresh()
        sink.calls.clear()

        await controller.refresh()
        self.assertEqual(sink.calls, [])
        self.assertEqual(reader.calls, 2)

        reader.results = [_generation_resource(receivers=((PEER_A, 0), (PEER_B, 21)))]
        await controller.refresh()
        self.assertEqual(
            sink.calls,
            [
                ("install", PEER_B, 5, _material(PEER_B, 21)),
                ("install", LOCAL, 2, _material(LOCAL, 2)),
                ("activate", LOCAL, 2),
            ],
        )
        sink.calls.clear()

        reader.results = [_generation_resource(sender_generation=3, receivers=((PEER_A, 0), (PEER_B, 21)))]
        await controller.refresh()
        self.assertEqual(sink.calls, [("install", LOCAL, 3, _material(LOCAL, 3)), ("activate", LOCAL, 3)])
        self.assertEqual(controller.active_sender_key_index, 3)
        self.assertEqual(scheduler.entries, [])

    async def test_failed_sender_activation_is_not_recorded_so_the_next_refresh_installs_and_activates_again(
        self,
    ) -> None:
        reader = _Reader(_generation_resource())
        sink = _FlakyActivationSink(failures=1)
        scheduler = _OneShotScheduler()
        controller = _controller(reader, sink, scheduler)

        with self.assertRaises(OneSayError) as raised:
            await controller.refresh()
        self.assertIs(raised.exception, sink.errors[0])
        self.assertEqual(
            sink.calls,
            [
                ("install", PEER_A, 0, _material(PEER_A, 0)),
                ("install", PEER_B, 5, _material(PEER_B, 5)),
                ("install", LOCAL, 2, _material(LOCAL, 2)),
                ("activate", LOCAL, 2),
            ],
        )
        self.assertIsNone(controller.active_sender_key_index)
        sink.calls.clear()

        await controller.refresh()
        self.assertEqual(sink.calls, [("install", LOCAL, 2, _material(LOCAL, 2)), ("activate", LOCAL, 2)])
        self.assertEqual(controller.active_sender_key_index, 2)
        sink.calls.clear()

        await controller.refresh()
        self.assertEqual(sink.calls, [])
        self.assertEqual(reader.calls, 3)
        self.assertEqual(scheduler.entries, [])

    async def test_failed_sender_activation_in_a_background_refresh_retries_the_install_and_activation(self) -> None:
        reader = _Reader(_generation_resource())
        sink = _FlakyActivationSink(failures=0)
        scheduler = _OneShotScheduler()
        failed: list[OneSayError] = []
        controller = _controller(reader, sink, scheduler, failed=failed.append)
        await controller.refresh()
        sink.calls.clear()

        sink.failures = 1
        reader.results = [_generation_resource(sender_generation=3)]
        controller.on_rotation_notice(_notice(publisher_identity=LOCAL, key_generation=3))
        await _drain()
        self.assertEqual(sink.calls, [("install", LOCAL, 3, _material(LOCAL, 3)), ("activate", LOCAL, 3)])
        self.assertEqual(controller.active_sender_key_index, 2)
        self.assertEqual(scheduler.delays, [1.0])
        self.assertEqual(failed, [])
        sink.calls.clear()

        scheduler.fire_last()
        await _drain()
        self.assertEqual(sink.calls, [("install", LOCAL, 3, _material(LOCAL, 3)), ("activate", LOCAL, 3)])
        self.assertEqual(controller.active_sender_key_index, 3)
        self.assertEqual(reader.calls, 3)
        self.assertEqual(len(scheduler.entries), 1)
        self.assertEqual(failed, [])

    async def test_concurrent_refresh_calls_share_one_read(self) -> None:
        reader = _Reader(_generation_resource())
        reader.gate = asyncio.Event()
        sink = _Sink()
        controller = _controller(reader, sink, _OneShotScheduler())
        first = asyncio.ensure_future(controller.refresh())
        second = asyncio.ensure_future(controller.refresh())
        await _drain()
        reader.gate.set()
        await asyncio.gather(first, second)
        self.assertEqual(reader.calls, 1)
        self.assertEqual(len([call for call in sink.calls if call[0] == "install"]), 3)

    async def test_rotation_notice_reads_once_for_a_newer_generation_and_ignores_everything_else(self) -> None:
        reader = _Reader(_generation_resource())
        sink = _Sink()
        scheduler = _OneShotScheduler()
        controller = _controller(reader, sink, scheduler)
        await controller.refresh()
        self.assertEqual(reader.calls, 1)
        sink.calls.clear()

        reader.results = [_generation_resource(receivers=((PEER_A, 0), (PEER_B, 6)))]
        controller.on_rotation_notice(_notice())
        await _drain()
        self.assertEqual(reader.calls, 2)
        self.assertEqual(
            sink.calls,
            [
                ("install", PEER_B, 6, _material(PEER_B, 6)),
                ("install", LOCAL, 2, _material(LOCAL, 2)),
                ("activate", LOCAL, 2),
            ],
        )

        missing_reason = json.loads(_notice(key_generation=7))
        missing_reason.pop("reason")
        ignored: list[tuple[str, Any]] = [
            ("duplicate generation", _notice()),
            ("stale generation", _notice(key_generation=3)),
            ("other room", _notice(room_id="room_" + "2" * 26, key_generation=7)),
            ("bad JSON", b"{not-json"),
            ("extra key", json.dumps({**json.loads(_notice(key_generation=7)), "extra": 1}).encode("utf-8")),
            ("missing key", json.dumps(missing_reason).encode("utf-8")),
            ("bool generation", _notice(key_generation=True)),
            ("float generation", _notice(key_generation=7.0)),
            ("string generation", _notice(key_generation="7")),
            ("negative generation", _notice(key_generation=-1)),
            ("unsafe generation", _notice(key_generation=2**53)),
            ("bad reason", _notice(key_generation=7, reason="rotated")),
            ("v is 2", _notice(key_generation=7, v=2)),
            ("v is true", _notice(key_generation=7, v=True)),
            ("uppercase identity", _notice(key_generation=7, publisher_identity="C" * 32)),
            ("duplicate JSON key", _notice(key_generation=7).replace(b'"v":1,', b'"v":1,"v":1,', 1)),
            ("NaN generation", _notice(key_generation=7).replace(b'"key_generation":7', b'"key_generation":NaN')),
            ("byte order mark", b"\xef\xbb\xbf" + _notice(key_generation=7)),
            ("array", b"[1,2,3]"),
            ("empty", b""),
            ("too large", _notice(key_generation=7) + b" " * MEDIA_KEY_MAX_ROTATION_NOTICE_BYTES),
            ("not bytes", "{}"),
        ]
        for label, payload in ignored:
            with self.subTest(label):
                controller.on_rotation_notice(payload)
                await _drain()
                self.assertEqual(reader.calls, 2)
        self.assertEqual(scheduler.entries, [])

    async def test_notices_during_a_refresh_coalesce_into_at_most_one_trailing_read(self) -> None:
        reader = _Reader(_generation_resource())
        sink = _Sink()
        controller = _controller(reader, sink, _OneShotScheduler())
        await controller.refresh()

        reader.results = [_generation_resource(receivers=((PEER_A, 0), (PEER_B, 6)))]
        reader.gate = asyncio.Event()
        controller.on_reconnected()
        await _drain()
        self.assertEqual(reader.calls, 2)
        controller.on_rotation_notice(_notice(key_generation=6))
        controller.on_rotation_notice(_notice(key_generation=6))
        reader.gate.set()
        await _drain()
        self.assertEqual(reader.calls, 2)  # the in-flight response already carried generation 6

        reader.gate = asyncio.Event()
        reader.results = [_generation_resource(receivers=((PEER_A, 0), (PEER_B, 6)))]
        controller.on_reconnected()
        await _drain()
        controller.on_rotation_notice(_notice(key_generation=8))
        reader.results = [
            _generation_resource(receivers=((PEER_A, 0), (PEER_B, 6))),
            _generation_resource(receivers=((PEER_A, 0), (PEER_B, 8))),
        ]
        reader.gate.set()
        await _drain()
        self.assertEqual(reader.calls, 4)  # one trailing read for the unsatisfied generation 8

    async def test_subscribe_only_connection_ignores_its_own_identity_notice(self) -> None:
        reader = _Reader(_generation_resource(sender_generation=None))
        controller = _controller(reader, _Sink(), _OneShotScheduler(), local_identity=lambda: LOCAL)
        await controller.refresh()
        controller.on_rotation_notice(_notice(publisher_identity=LOCAL, key_generation=9))
        await _drain()
        self.assertEqual(reader.calls, 1)

    async def test_legacy_epoch_keys_install_receivers_then_sender_epochs_reversed(self) -> None:
        issued = datetime(2026, 12, 14, 8, 0, 10, tzinfo=timezone.utc)
        epoch_zero = datetime(1970, 1, 1, tzinfo=timezone.utc)
        current = ((issued - epoch_zero) // timedelta(milliseconds=1)) // 30_000

        def _iso(epoch_ms: int) -> str:
            return (epoch_zero + timedelta(milliseconds=epoch_ms)).strftime("%Y-%m-%dT%H:%M:%SZ")

        def _entries(identity: str, epochs: tuple[int, ...]) -> list[dict[str, Any]]:
            return [
                {
                    "epoch": epoch,
                    "key_index": epoch % 16,
                    "starts_at": _iso(epoch * 30_000),
                    "ends_at": _iso((epoch + 1) * 30_000),
                    "key": _key_b64(identity, epoch),
                }
                for epoch in epochs
            ]

        def _legacy_payload(window_seconds: int = 50, sender_epochs: tuple[int, ...] | None = None) -> dict[str, Any]:
            epochs = (current, current + 1)
            return {
                "connection_id": CONN,
                "connection_generation": 3,
                "media_encryption": "e2ee",
                "root_version": "v1",
                "issued_at": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "expires_at": (issued + timedelta(seconds=window_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "sender": {"publisher_identity": LOCAL, "keys": _entries(LOCAL, sender_epochs or epochs)},
                "receivers": [{"publisher_identity": PEER_A, "keys": _entries(PEER_A, epochs)}],
            }

        reader = _Reader(RTCMediaKeysResource.from_dict(_legacy_payload()))
        sink = _Sink()
        controller = _controller(reader, sink, _OneShotScheduler())
        await controller.refresh()
        self.assertEqual(
            sink.calls,
            [
                ("install", PEER_A, current % 16, _material(PEER_A, current)),
                ("install", PEER_A, (current + 1) % 16, _material(PEER_A, current + 1)),
                ("install", LOCAL, (current + 1) % 16, _material(LOCAL, current + 1)),
                ("install", LOCAL, current % 16, _material(LOCAL, current)),
                ("activate", LOCAL, current % 16),
            ],
        )
        self.assertEqual(controller.active_sender_key_index, current % 16)

        sink.calls.clear()
        await controller.refresh()
        self.assertEqual(sink.calls, [])

        for label, payload in [
            ("window longer than 60 s", _legacy_payload(window_seconds=61)),
            ("window not after issued_at", _legacy_payload(window_seconds=0)),
            ("epoch not current", _legacy_payload(sender_epochs=(current + 1,))),
            ("three epochs", _legacy_payload(sender_epochs=(current, current + 1, current + 2))),
        ]:
            with self.subTest(label):
                refused_sink = _Sink()
                with self.assertRaises(OneSayError):
                    await _controller(
                        _Reader(RTCMediaKeysResource.from_dict(payload)), refused_sink, _OneShotScheduler()
                    ).refresh()
                self.assertEqual(refused_sink.calls, [])

    async def test_retryable_background_failure_backs_off_1_2_4_8_16_then_reports_once(self) -> None:
        reader = _Reader(_generation_resource())
        scheduler = _OneShotScheduler()
        failed: list[OneSayError] = []
        controller = _controller(reader, _Sink(), scheduler, failed=failed.append)
        await controller.refresh()

        rate_limited = OneSayError(OneSayErrorCode.RATE_LIMITED, "Rate limited", status=429, retryable=True)
        reader.results = [rate_limited]
        controller.on_reconnected()
        await _drain()
        for expected_delays in ([1.0], [1.0, 2.0], [1.0, 2.0, 4.0], [1.0, 2.0, 4.0, 8.0], [1.0, 2.0, 4.0, 8.0, 16.0]):
            self.assertEqual(scheduler.delays, expected_delays)
            self.assertEqual(failed, [])
            scheduler.fire_last()
            await _drain()
        self.assertEqual(scheduler.delays, [1.0, 2.0, 4.0, 8.0, 16.0])
        self.assertEqual(failed, [rate_limited])
        self.assertEqual(reader.calls, 1 + 1 + 5)
        self.assertFalse(controller.is_disposed)

        # A later encryption error does not start more retries after the backoff is exhausted.
        controller.on_encryption_error(PEER_A)
        await _drain()
        self.assertEqual(reader.calls, 7)
        self.assertEqual(len(scheduler.entries), 5)

    async def test_non_retryable_background_failure_reports_once_without_retry(self) -> None:
        reader = _Reader(_generation_resource())
        scheduler = _OneShotScheduler()
        failed: list[OneSayError] = []
        controller = _controller(reader, _Sink(), scheduler, failed=failed.append)
        await controller.refresh()

        denied = OneSayError(OneSayErrorCode.RESOURCE_STATE_INVALID, "denied", retryable=False)
        reader.results = [denied]
        controller.on_reconnected()
        await _drain()
        self.assertEqual(failed, [denied])
        self.assertEqual(scheduler.entries, [])

        invalid = _generation_payload()
        invalid["receivers"][0]["current_key"]["key_index"] = 9
        reader.results = [RTCMediaKeysResource.from_dict(invalid)]
        controller.on_reconnected()
        await _drain()
        self.assertEqual(len(failed), 2)
        self.assertEqual(failed[1].error_type, "sdk.rtc_encryption")
        self.assertEqual(scheduler.entries, [])

    async def test_successful_refresh_schedules_nothing_and_dispose_cancels_a_pending_retry(self) -> None:
        reader = _Reader(_generation_resource())
        scheduler = _OneShotScheduler()
        controller = _controller(reader, _Sink(), scheduler)
        await controller.refresh()
        await _drain()
        self.assertEqual(scheduler.entries, [])
        self.assertEqual(reader.calls, 1)

        reader.results = [OneSayError(OneSayErrorCode.SERVICE_UNAVAILABLE, "unavailable", retryable=True)]
        controller.on_reconnected()
        await _drain()
        self.assertEqual(scheduler.delays, [1.0])
        controller.dispose()
        self.assertTrue(scheduler.entries[0]["cancelled"])
        self.assertTrue(controller.is_disposed)
        with self.assertRaises(OneSayError):
            await controller.refresh()

    async def test_default_one_shot_scheduler_is_cancelled_by_progress(self) -> None:
        reader = _Reader(_generation_resource())
        controller = OneSayMediaKeyController(
            connection_id=CONN,
            room_id=ROOM,
            connection_generation=3,
            read=reader,
            sink=_Sink(),
        )
        await controller.refresh()
        reader.results = [OneSayError(OneSayErrorCode.SERVICE_UNAVAILABLE, "unavailable", retryable=True)]
        controller.on_reconnected()
        await _drain()
        self.assertEqual(reader.calls, 2)
        pending_timer = controller._retry_cancel  # the loop's one-shot handle
        self.assertIsNotNone(pending_timer)
        reader.results = [_generation_resource(receivers=((PEER_A, 0), (PEER_B, 7)))]
        controller.on_rotation_notice(_notice(key_generation=7))
        self.assertIsNone(controller._retry_cancel)
        self.assertTrue(pending_timer.__self__.cancelled())  # type: ignore[union-attr]
        await _drain()
        self.assertEqual(reader.calls, 3)
        controller.dispose()

    async def test_self_heal_on_unknown_track_and_encryption_error_is_bounded(self) -> None:
        reader = _Reader(_generation_resource())
        scheduler = _OneShotScheduler()
        controller = _controller(reader, _Sink(), scheduler)
        await controller.refresh()

        controller.on_track_subscribed(PEER_A)  # known peer: no read
        controller.on_track_subscribed("not-an-identity")
        await _drain()
        self.assertEqual(reader.calls, 1)

        controller.on_track_subscribed(PEER_C)  # unknown peer: one immediate self-heal read
        await _drain()
        self.assertEqual(reader.calls, 2)
        for attempt in range(1, MEDIA_KEY_MAX_BACKOFF_RETRIES):
            controller.on_encryption_error(PEER_C)
            await _drain()
            self.assertEqual(scheduler.delays[-1], MEDIA_KEY_BACKOFF_SECONDS[attempt - 1])
            scheduler.fire_last()
            await _drain()
        self.assertEqual(reader.calls, 1 + MEDIA_KEY_MAX_BACKOFF_RETRIES)
        controller.on_encryption_error(PEER_C)
        await _drain()
        self.assertEqual(reader.calls, 1 + MEDIA_KEY_MAX_BACKOFF_RETRIES)
        self.assertEqual(len(scheduler.entries), MEDIA_KEY_MAX_BACKOFF_RETRIES - 1)

    async def test_sink_exceptions_map_to_non_retryable_rtc_encryption_without_leaking_text(self) -> None:
        sample_b64 = base64.b64encode(_material(LOCAL, 2)).decode("ascii")

        class _FailingInstallSink:
            def install_media_key(
                self,
                key_data: bytes,
                *,
                participant_identity: str,
                key_index: int,
            ) -> None:
                raise RuntimeError(f"upstream failed with {sample_b64}")

            def activate_sender_key_index(self, key_index: int, *, participant_identity: str) -> None:
                return None

        reader = _Reader(_generation_resource())
        scheduler = _OneShotScheduler()
        failed: list[OneSayError] = []
        controller = _controller(reader, _FailingInstallSink(), scheduler, failed=failed.append)
        with self.assertRaises(OneSayError) as ctx:
            await controller.refresh()
        self.assertEqual(ctx.exception.error_type, "sdk.rtc_encryption")
        self.assertEqual(ctx.exception.code, OneSayErrorCode.RESOURCE_STATE_INVALID)
        self.assertFalse(ctx.exception.retryable)
        self.assertIsNone(ctx.exception.__cause__)
        self.assertNotIn(sample_b64[:8], ctx.exception.message)

        # In the background a raw sink exception fails closed immediately with zero retries.
        controller.on_reconnected()
        await _drain()
        self.assertEqual(reader.calls, 2)
        self.assertEqual(scheduler.entries, [])
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0].error_type, "sdk.rtc_encryption")
        self.assertFalse(failed[0].retryable)
        self.assertNotIn(sample_b64[:8], failed[0].message)
        controller.dispose()

        # Raw activation failure also maps to non-retryable sdk.rtc_encryption and leaves sender unrecorded.
        class _FailActivateOnceSink(_Sink):
            def __init__(self) -> None:
                super().__init__()
                self.failed_once = False

            def activate_sender_key_index(self, key_index: int, *, participant_identity: str) -> None:
                if not self.failed_once:
                    self.failed_once = True
                    raise RuntimeError(f"cryptor rejected {sample_b64}")
                super().activate_sender_key_index(key_index, participant_identity=participant_identity)

        act_sink = _FailActivateOnceSink()
        act_controller = _controller(_Reader(_generation_resource()), act_sink, _OneShotScheduler())
        with self.assertRaises(OneSayError) as act_ctx:
            await act_controller.refresh()
        self.assertEqual(act_ctx.exception.error_type, "sdk.rtc_encryption")
        self.assertFalse(act_ctx.exception.retryable)
        self.assertNotIn(sample_b64[:8], act_ctx.exception.message)
        self.assertIsNone(act_controller.active_sender_key_index)

        await act_controller.refresh()
        self.assertEqual(act_controller.active_sender_key_index, 2)
        self.assertEqual(act_sink.calls[-1], ("activate", LOCAL, 2))
        act_controller.dispose()

    async def test_on_local_track_published_reports_sync_and_async_sink_errors_without_raising(self) -> None:
        sample_b64 = base64.b64encode(_material(LOCAL, 2)).decode("ascii")
        for mode in ("sync", "async"):
            with self.subTest(mode=mode):
                class _PublishFailSink(_Sink):
                    def __init__(self) -> None:
                        super().__init__()
                        self.fail_now = False

                    def activate_sender_key_index(self, key_index: int, *, participant_identity: str) -> Any:
                        if self.fail_now:
                            if mode == "sync":
                                raise RuntimeError(f"sync activate boom {sample_b64}")

                            async def _boom() -> None:
                                raise RuntimeError(f"async activate boom {sample_b64}")

                            return _boom()
                        return super().activate_sender_key_index(key_index, participant_identity=participant_identity)

                sink = _PublishFailSink()
                failed: list[OneSayError] = []
                controller = _controller(_Reader(_generation_resource()), sink, _OneShotScheduler(), failed=failed.append)
                await controller.refresh()
                sink.fail_now = True
                # Must never raise into LiveKit's event callback.
                controller.on_local_track_published()
                await _drain()
                self.assertEqual(len(failed), 1)
                self.assertEqual(failed[0].error_type, "sdk.rtc_encryption")
                self.assertEqual(failed[0].code, OneSayErrorCode.RESOURCE_STATE_INVALID)
                self.assertFalse(failed[0].retryable)
                self.assertNotIn(sample_b64[:8], failed[0].message)
                controller.dispose()

    def test_rotation_packet_filter_accepts_only_server_origin_reliable_topic_packets(self) -> None:
        def _packet(**overrides: Any) -> SimpleNamespace:
            fields: dict[str, Any] = {
                "participant": None,
                "kind": 1,
                "topic": MEDIA_KEY_ROTATION_TOPIC,
                "data": _notice(),
            }
            fields.update(overrides)
            return SimpleNamespace(**fields)

        self.assertTrue(is_media_key_rotation_packet(_packet()))
        self.assertTrue(is_media_key_rotation_packet(_packet(data=b"x" * MEDIA_KEY_MAX_ROTATION_NOTICE_BYTES)))
        for label, packet in [
            ("peer participant present", _packet(participant=SimpleNamespace(identity=PEER_A))),
            ("lossy", _packet(kind=0)),
            ("bool kind", _packet(kind=True)),
            ("other topic", _packet(topic="chat")),
            ("no topic", _packet(topic=None)),
            ("empty", _packet(data=b"")),
            ("too large", _packet(data=b"x" * (MEDIA_KEY_MAX_ROTATION_NOTICE_BYTES + 1))),
            ("text data", _packet(data="{}")),
            ("none", None),
        ]:
            with self.subTest(label):
                self.assertFalse(is_media_key_rotation_packet(packet))

    def test_controller_source_has_no_clock_reads_or_periodic_loop(self) -> None:
        source = (SRC_DIR / "onesay" / "rtc" / "e2ee.py").read_text(encoding="utf-8")
        for forbidden in (
            "datetime.now",
            "datetime.utcnow",
            "time.time",
            "time.monotonic",
            "loop.time",
            "while True",
            "asyncio.sleep",
            "def start(",
            "OneSayE2EEKeyPoller",
            "POLL_INTERVAL",
        ):
            with self.subTest(forbidden):
                self.assertNotIn(forbidden, source)


class _FakeRoom:
    def __init__(self) -> None:
        self.listeners: dict[str, list[Callable[..., Any]]] = {}
        self.remote_participants: dict[str, Any] = {}

    def on(self, event: str, callback: Callable[..., Any]) -> Callable[..., Any]:
        self.listeners.setdefault(event, []).append(callback)
        return callback

    def off(self, event: str, callback: Callable[..., Any]) -> None:
        if callback in self.listeners.get(event, []):
            self.listeners[event].remove(callback)

    def emit(self, event: str, *args: Any) -> None:
        for callback in list(self.listeners.get(event, [])):
            callback(*args)


class AttachMediaKeyControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_upstream_room_events_feed_the_controller(self) -> None:
        reader = _Reader(_generation_resource())
        sink = _Sink()
        scheduler = _OneShotScheduler()
        controller = _controller(reader, sink, scheduler)
        await controller.refresh()
        sink.calls.clear()

        room = _FakeRoom()
        known = SimpleNamespace(identity=PEER_A, track_publications={"TR_a": SimpleNamespace(subscribed=True)})
        room.remote_participants[PEER_A] = known
        handle = attach_media_key_controller(room, controller)
        await _drain()
        self.assertEqual(reader.calls, 1)  # the subscribed track is from a known publisher
        self.assertEqual(sink.calls, [("activate", LOCAL, 2)])  # active slot re-applied for already published tracks
        self.assertEqual(
            sorted(room.listeners),
            sorted(
                [
                    "data_received",
                    "disconnected",
                    "e2ee_state_changed",
                    "local_track_published",
                    "local_track_republished",
                    "reconnected",
                    "track_subscribed",
                ]
            ),
        )
        self.assertNotIn("reconnecting", room.listeners)
        sink.calls.clear()

        room.emit(
            "data_received",
            SimpleNamespace(participant=known, kind=1, topic=MEDIA_KEY_ROTATION_TOPIC, data=_notice()),
        )
        room.emit("data_received", SimpleNamespace(participant=None, kind=0, topic=MEDIA_KEY_ROTATION_TOPIC, data=_notice()))
        await _drain()
        self.assertEqual(reader.calls, 1)

        reader.results = [_generation_resource(receivers=((PEER_A, 0), (PEER_B, 6)))]
        room.emit("data_received", SimpleNamespace(participant=None, kind=1, topic=MEDIA_KEY_ROTATION_TOPIC, data=_notice()))
        await _drain()
        self.assertEqual(reader.calls, 2)
        self.assertEqual(sink.calls[-1], ("activate", LOCAL, 2))
        sink.calls.clear()

        room.emit("local_track_published", SimpleNamespace(sid="TR_local"), SimpleNamespace())
        self.assertEqual(sink.calls, [("activate", LOCAL, 2)])

        room.emit("e2ee_state_changed", known, 1)  # OK
        await _drain()
        self.assertEqual(reader.calls, 2)
        room.emit("e2ee_state_changed", known, 3)  # DECRYPTION_FAILED
        await _drain()
        self.assertEqual(reader.calls, 3)

        stranger = SimpleNamespace(identity=PEER_C, track_publications={})
        room.emit("track_subscribed", SimpleNamespace(), SimpleNamespace(), stranger)  # not in remote_participants
        await _drain()
        self.assertEqual(scheduler.entries, [])
        room.remote_participants[PEER_C] = stranger
        room.emit("track_subscribed", SimpleNamespace(), SimpleNamespace(), stranger)
        await _drain()
        self.assertEqual(scheduler.delays, [1.0])  # second self-heal without progress waits for the backoff

        room.emit("reconnected")
        await _drain()
        self.assertTrue(scheduler.entries[0]["cancelled"])
        self.assertEqual(reader.calls, 4)

        room.emit("disconnected", 1)
        self.assertTrue(controller.is_disposed)
        self.assertTrue(handle.is_detached)
        self.assertTrue(all(not callbacks for callbacks in room.listeners.values()))

    async def test_attach_before_the_first_refresh_keeps_events_delivered_during_the_join_read(self) -> None:
        reader = _Reader(_generation_resource())
        sink = _Sink()
        scheduler = _OneShotScheduler()
        failed: list[OneSayError] = []
        controller = _controller(reader, sink, scheduler, failed=failed.append)
        room = _FakeRoom()
        room.remote_participants[PEER_A] = SimpleNamespace(
            identity=PEER_A, track_publications={"TR_a": SimpleNamespace(subscribed=True)}
        )

        attach_media_key_controller(room, controller)  # right after connect, before any key is installed
        await _drain()
        self.assertEqual(reader.calls, 0)  # the already subscribed track waits for the first refresh()
        self.assertEqual(sink.calls, [])  # no sender slot to apply yet
        self.assertEqual(scheduler.entries, [])

        reader.gate = asyncio.Event()
        join = asyncio.ensure_future(controller.refresh())
        await _drain()
        self.assertEqual(reader.calls, 1)
        stranger = SimpleNamespace(identity=PEER_C, track_publications={})
        room.remote_participants[PEER_C] = stranger
        # A rotation notice for PEER_B generation 6 and a track of an unknown publisher arrive during the join read.
        room.emit("data_received", SimpleNamespace(participant=None, kind=1, topic=MEDIA_KEY_ROTATION_TOPIC, data=_notice()))
        room.emit("track_subscribed", SimpleNamespace(), SimpleNamespace(), stranger)
        reader.push(_generation_resource(receivers=((PEER_A, 0), (PEER_B, 6), (PEER_C, 1))))
        reader.gate.set()
        await join
        await _drain()

        self.assertEqual(reader.calls, 2)  # one trailing read covers both events
        self.assertEqual(
            [call[:3] for call in sink.calls],
            [
                ("install", PEER_A, 0),
                ("install", PEER_B, 5),
                ("install", LOCAL, 2),
                ("activate", LOCAL, 2),
                ("install", PEER_B, 6),
                ("install", PEER_C, 1),
                ("install", LOCAL, 2),
                ("activate", LOCAL, 2),
            ],
        )
        self.assertEqual(failed, [])
        self.assertEqual(scheduler.entries, [])
        controller.dispose()

    async def test_failed_join_refresh_after_an_early_attach_raises_without_a_background_retry(self) -> None:
        for label, error in [
            ("retryable", OneSayError(OneSayErrorCode.SERVICE_UNAVAILABLE, "unavailable", retryable=True)),
            ("final", OneSayError(OneSayErrorCode.RESOURCE_STATE_INVALID, "denied", retryable=False)),
        ]:
            with self.subTest(label):
                reader = _Reader(error)
                scheduler = _OneShotScheduler()
                failed: list[OneSayError] = []
                controller = _controller(reader, _Sink(), scheduler, failed=failed.append)
                room = _FakeRoom()
                room.remote_participants[PEER_A] = SimpleNamespace(
                    identity=PEER_A, track_publications={"TR_a": SimpleNamespace(subscribed=True)}
                )
                handle = attach_media_key_controller(room, controller)
                with self.assertRaises(OneSayError):
                    await controller.refresh()
                await _drain()
                self.assertEqual(reader.calls, 1)
                self.assertEqual(failed, [])  # refresh() raised; failed reports background reads only
                self.assertEqual(scheduler.entries, [])

                handle.detach()
                controller.dispose()
                room.emit("reconnected")
                await _drain()
                self.assertEqual(reader.calls, 1)
                self.assertTrue(all(not callbacks for callbacks in room.listeners.values()))

    async def test_from_control_reads_get_rtc_media_keys_once_per_refresh(self) -> None:
        requested: list[str] = []

        class _Control:
            async def aget_rtc_media_keys(self, connection_id: str) -> SimpleNamespace:
                requested.append(connection_id)
                return SimpleNamespace(value=_generation_resource())

        sink = _Sink()
        controller = OneSayMediaKeyController.from_control(
            control=_Control(),  # type: ignore[arg-type]
            connection_id=CONN,
            room_id=ROOM,
            connection_generation=3,
            sink=sink,
            schedule_once=_OneShotScheduler(),
        )
        await controller.refresh()
        self.assertEqual(requested, [CONN])
        self.assertEqual(sink.calls[-1], ("activate", LOCAL, 2))

    async def test_upstream_key_provider_sink_and_later_local_frame_cryptor_get_the_active_index(self) -> None:
        from onesay.rtc import LiveKitKeyProviderSink

        set_key_calls: list[tuple[str, bytes, int]] = []
        index_calls: list[tuple[str, str, int]] = []

        class _KeyProvider:
            def set_key(self, participant_identity: str, key: bytes, key_index: int) -> None:
                set_key_calls.append((participant_identity, key, key_index))

        class _FrameCryptor:
            def __init__(self, identity: str, track_sid: str) -> None:
                self.participant_identity = identity
                self.track_sid = track_sid

            def set_key_index(self, key_index: int) -> None:
                index_calls.append((self.participant_identity, self.track_sid, key_index))

        class _E2EEManager:
            def __init__(self) -> None:
                self.key_provider = _KeyProvider()
                self.cryptors: list[_FrameCryptor] = [_FrameCryptor(PEER_A, "TR_remote")]

            def frame_cryptors(self) -> list[_FrameCryptor]:
                return list(self.cryptors)

        manager = _E2EEManager()
        room = _FakeRoom()
        room.e2ee_manager = manager  # type: ignore[attr-defined]
        controller = OneSayMediaKeyController(
            connection_id=CONN,
            room_id=ROOM,
            connection_generation=3,
            read=_Reader(_generation_resource(sender_generation=18)),
            sink=LiveKitKeyProviderSink.from_e2ee_manager(manager),
            schedule_once=_OneShotScheduler(),
        )
        await controller.refresh()
        self.assertEqual(
            set_key_calls,
            [
                (PEER_A, _material(PEER_A, 0), 0),
                (PEER_B, _material(PEER_B, 5), 5),
                (LOCAL, _material(LOCAL, 18), 2),
            ],
        )
        self.assertEqual(index_calls, [])  # no local frame cryptor exists yet

        attach_media_key_controller(room, controller)
        manager.cryptors.append(_FrameCryptor(LOCAL, "TR_mic"))  # the microphone is published after the install
        room.emit("local_track_published", SimpleNamespace(sid="TR_mic"), SimpleNamespace())
        self.assertEqual(index_calls, [(LOCAL, "TR_mic", 2)])

    def test_attach_rejects_non_room_and_non_controller(self) -> None:
        with self.assertRaises(OneSayError):
            attach_media_key_controller(object(), None)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
