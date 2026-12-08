"""Unit tests for OneSayConsentStateMachine, attach_consent_observer, HKDF-SHA256, and OneSayE2EEKeyPoller."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from onesay.control import (  # noqa: E402
    OneSayError,
    OneSayErrorCode,
    OneSayHTTPRequest,
    OneSayHTTPResponse,
    RTCMediaKeyEntry,
    RTCMediaKeyReceiver,
    RTCMediaKeySender,
    RTCMediaKeysResource,
    VisitorContentConsentState,
)
from onesay.rtc import (  # noqa: E402
    CONSENT_CONTENT_DELIVERY_ATTR,
    CONSENT_EPOCH_ATTR,
    LiveKitKeyProviderSink,
    OneSayConsentStateMachine,
    OneSayE2EEKeyPollErrorEvent,
    OneSayE2EEKeyPoller,
    OneSayTokenSource,
    OneSayVisitorConsentSnapshot,
    attach_consent_observer,
    create_livekit_e2ee_options,
    derive_hkdf_sha256,
    grant_visitor_consent,
    withdraw_visitor_consent,
)
from onesay.rtc.e2ee import _parse_iso8601_utc  # noqa: E402


class _FakeRoomEvents:
    def __init__(self, *, local_identity: str = "part_local_01", local_attrs: dict[str, str] | None = None) -> None:
        self.local_participant = SimpleNamespace(identity=local_identity, attributes=dict(local_attrs or {}))
        self.listeners: dict[str, list] = {}

    def on(self, event: str, cb) -> None:
        self.listeners.setdefault(event, []).append(cb)

    def off(self, event: str, cb) -> None:
        if event in self.listeners and cb in self.listeners[event]:
            self.listeners[event].remove(cb)

    def emit(self, event: str, *args) -> None:
        for cb in list(self.listeners.get(event, [])):
            cb(*args)


class _RecordingKeySink:
    def __init__(self) -> None:
        self.installed: list[tuple[str, int, bytes]] = []
        self.activated: list[tuple[str, int]] = []

    def install_media_key(self, key_data: bytes, *, participant_identity: str, key_index: int) -> None:
        self.installed.append((participant_identity, key_index, key_data))

    def activate_sender_key_index(self, key_index: int, *, participant_identity: str) -> None:
        self.activated.append((participant_identity, key_index))


class ConsentAndE2EETests(unittest.IsolatedAsyncioTestCase):
    async def test_monotonic_consent_state_machine_and_non_intrusive_room_observer(self) -> None:
        machine = OneSayConsentStateMachine()
        self.assertEqual(machine.effective_state, VisitorContentConsentState.DENIED)
        self.assertEqual(machine.effective_epoch, 0)

        events: list[OneSayVisitorConsentSnapshot] = []
        unsub = machine.subscribe(events.append)

        # Advance to (granted, 2).
        self.assertTrue(machine.apply(OneSayVisitorConsentSnapshot(VisitorContentConsentState.GRANTED, 2)))
        # Lower epoch (withdrawn, 1) ignored.
        self.assertFalse(machine.apply(OneSayVisitorConsentSnapshot(VisitorContentConsentState.WITHDRAWN, 1)))
        self.assertEqual(machine.effective_state, VisitorContentConsentState.GRANTED)
        self.assertEqual(machine.effective_epoch, 2)
        # Same epoch toward withdrawn succeeds.
        self.assertTrue(machine.apply(OneSayVisitorConsentSnapshot(VisitorContentConsentState.WITHDRAWN, 2)))
        # Same epoch withdrawn -> granted rejected.
        self.assertFalse(machine.apply(OneSayVisitorConsentSnapshot(VisitorContentConsentState.GRANTED, 2)))
        # Strictly higher epoch 3 advances to granted.
        self.assertTrue(machine.apply(OneSayVisitorConsentSnapshot(VisitorContentConsentState.GRANTED, 3)))
        # Invalid epoch <= 0 rejected.
        self.assertFalse(machine.apply(OneSayVisitorConsentSnapshot(VisitorContentConsentState.WITHDRAWN, 0)))

        unsub()
        self.assertEqual(len(events), 3)

        # Attach observer to upstream room event emitter.
        room = _FakeRoomEvents(
            local_identity="visitor_01",
            local_attrs={
                CONSENT_CONTENT_DELIVERY_ATTR: "granted",
                CONSENT_EPOCH_ATTR: "4",
            },
        )
        obs_machine = OneSayConsentStateMachine()
        handle = attach_consent_observer(room, state_machine=obs_machine)

        # Must NEVER register a reconnecting teardown handler.
        self.assertNotIn("reconnecting", room.listeners)
        self.assertNotIn("signal_reconnecting", room.listeners)
        self.assertEqual(obs_machine.effective_state, VisitorContentConsentState.GRANTED)
        self.assertEqual(obs_machine.effective_epoch, 4)

        # Empty-identity remote participant must NEVER falsely match empty-identity local participant.
        empty_room = _FakeRoomEvents(local_identity="", local_attrs={})
        empty_machine = OneSayConsentStateMachine()
        empty_handle = attach_consent_observer(empty_room, state_machine=empty_machine)
        other_empty = SimpleNamespace(
            identity="",
            attributes={
                CONSENT_CONTENT_DELIVERY_ATTR: "granted",
                CONSENT_EPOCH_ATTR: "9",
            },
        )
        empty_room.emit(
            "participant_attributes_changed",
            {CONSENT_CONTENT_DELIVERY_ATTR: "granted", CONSENT_EPOCH_ATTR: "9"},
            other_empty,
        )
        self.assertIsNone(empty_machine.current_snapshot)
        empty_handle.detach()

        # Partial diff update on local participant merges with full participant.attributes.
        room.local_participant.attributes[CONSENT_EPOCH_ATTR] = "5"
        room.emit(
            "participant_attributes_changed",
            {CONSENT_CONTENT_DELIVERY_ATTR: "withdrawn"},
            room.local_participant,
        )
        self.assertEqual(obs_machine.effective_state, VisitorContentConsentState.WITHDRAWN)
        self.assertEqual(obs_machine.effective_epoch, 5)

        # Remote participant updates are ignored.
        remote = SimpleNamespace(
            identity="agent_remote",
            attributes={CONSENT_CONTENT_DELIVERY_ATTR: "granted", CONSENT_EPOCH_ATTR: "99"},
        )
        room.emit(
            "participant_attributes_changed",
            {CONSENT_CONTENT_DELIVERY_ATTR: "granted", CONSENT_EPOCH_ATTR: "99"},
            remote,
        )
        self.assertEqual(obs_machine.effective_epoch, 5)

        # Reconnected re-syncs local attributes.
        room.local_participant.attributes = {
            CONSENT_CONTENT_DELIVERY_ATTR: "granted",
            CONSENT_EPOCH_ATTR: "6",
        }
        room.emit("reconnected")
        self.assertEqual(obs_machine.effective_state, VisitorContentConsentState.GRANTED)
        self.assertEqual(obs_machine.effective_epoch, 6)

        handle.detach()
        self.assertTrue(handle.is_detached)
        self.assertEqual(room.listeners["participant_attributes_changed"], [])

    async def test_grant_and_withdraw_visitor_consent_helpers(self) -> None:
        header = base64.urlsafe_b64encode(b'{"alg":"HS256"}').decode("ascii").rstrip("=")
        body = base64.urlsafe_b64encode(b'{"sub":"part_00000000000000000000000000"}').decode("ascii").rstrip("=")
        sig = base64.urlsafe_b64encode(b"sig").decode("ascii").rstrip("=")
        tok = f"{header}.{body}.{sig}"

        async def _handler(req: OneSayHTTPRequest) -> OneSayHTTPResponse:
            if req.url.endswith("/join"):
                return OneSayHTTPResponse(
                    status_code=200,
                    body=json.dumps(
                        {
                            "data": {
                                "agent_call_link_id": "aclink_00000000000000000000000000",
                                "connection_id": "conn_00000000000000000000000000",
                                "room_id": "room_00000000000000000000000000",
                                "participant_id": "part_00000000000000000000000000",
                                "service_kind": "rtc",
                                "connection_generation": 1,
                                "state": "active",
                                "expires_at": "2026-12-08T14:00:00Z",
                                "connection_material": {
                                    "type": "livekit.v1",
                                    "server_url": "wss://realtime.onesay.com",
                                    "access_token": tok,
                                    "expires_at": "2026-12-08T14:00:00Z",
                                },
                                "capabilities": {"audio": True, "data_packets": True, "data_tracks": True, "e2ee": False},
                                "microphone_publication": {
                                    "publication_id": "pub_00000000000000000000000000",
                                    "binding_material": {
                                        "type": "rtc.publication.v1",
                                        "bind_handle": "a" * 64,
                                        "expires_at": "2026-12-08T14:00:00Z",
                                    },
                                },
                                "rejoin_secret": "R" * 43,
                                "content_consent_state": "denied",
                                "content_consent_epoch": 1,
                            }
                        }
                    ).encode("utf-8"),
                )
            if req.url.endswith("/grant"):
                return OneSayHTTPResponse(
                    status_code=200,
                    body=json.dumps(
                        {
                            "data": {
                                "visitor_content_consent_id": "vcc_00000000000000000000000000",
                                "room_id": "room_00000000000000000000000000",
                                "purpose": "conversation.content_delivery",
                                "state": "granted",
                                "consent_epoch": 2,
                                "updated_at": "2026-12-08T12:01:00Z",
                            }
                        }
                    ).encode("utf-8"),
                )
            return OneSayHTTPResponse(
                status_code=200,
                body=json.dumps(
                    {
                        "data": {
                            "visitor_content_consent_id": "vcc_00000000000000000000000000",
                            "room_id": "room_00000000000000000000000000",
                            "purpose": "conversation.content_delivery",
                            "state": "withdrawn",
                            "consent_epoch": 3,
                            "updated_at": "2026-12-08T12:02:00Z",
                        }
                    }
                ).encode("utf-8"),
            )

        class _Transport:
            async def send(self, req: OneSayHTTPRequest) -> OneSayHTTPResponse:
                return await _handler(req)

        source = OneSayTokenSource.guest(join_secret="J" * 43, display_name="Visitor", transport=_Transport())
        await source.fetch()

        machine = OneSayConsentStateMachine()
        await grant_visitor_consent(source, notice_version="v1", state_machine=machine)
        self.assertEqual(machine.effective_state, VisitorContentConsentState.GRANTED)
        self.assertEqual(machine.effective_epoch, 2)

        await withdraw_visitor_consent(source, state_machine=machine)
        self.assertEqual(machine.effective_state, VisitorContentConsentState.WITHDRAWN)
        self.assertEqual(machine.effective_epoch, 3)

    def test_hkdf_sha256_rfc_5869_test_case_1(self) -> None:
        # RFC 5869 Appendix A.1 Test Case 1 (SHA-256).
        ikm = bytes.fromhex("0b" * 22)
        salt = bytes.fromhex("000102030405060708090a0b0c")
        info = bytes.fromhex("f0f1f2f3f4f5f6f7f8f9")
        expected_okm = bytes.fromhex(
            "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf"
            "34007208d5b887185865"
        )
        actual_okm = derive_hkdf_sha256(ikm, length=42, salt=salt, info=info)
        self.assertEqual(actual_okm, expected_okm)

    def test_livekit_e2ee_sink_options_and_python310_iso8601_parsing(self) -> None:
        # 1. LiveKitKeyProviderSink matches upstream livekit.rtc.KeyProvider.set_key(participant_identity, key, key_index)
        #    and activates sender key index via E2EEManager.frame_cryptors() -> FrameCryptor.set_key_index(key_index).
        set_key_calls: list[tuple[str, bytes, int]] = []
        cryptor_updates: list[tuple[str, int]] = []

        class _FakeKeyProvider:
            def set_key(self, participant_identity: str, key: bytes, key_index: int) -> None:
                self._check_types(participant_identity, key, key_index)
                set_key_calls.append((participant_identity, key, key_index))

            @staticmethod
            def _check_types(identity: str, key: bytes, index: int) -> None:
                if not isinstance(identity, str) or not isinstance(key, bytes) or not isinstance(index, int):
                    raise TypeError("Upstream KeyProvider.set_key expects (str, bytes, int)")

        class _FakeFrameCryptor:
            def __init__(self, identity: str) -> None:
                self.participant_identity = identity

            def set_key_index(self, index: int) -> None:
                cryptor_updates.append((self.participant_identity, index))

        class _FakeE2EEManager:
            def __init__(self) -> None:
                self.key_provider = _FakeKeyProvider()
                self._cryptors = [_FakeFrameCryptor("local_01"), _FakeFrameCryptor("remote_02")]

            def frame_cryptors(self):
                return list(self._cryptors)

        manager = _FakeE2EEManager()
        sink = LiveKitKeyProviderSink.from_e2ee_manager(manager)
        key_bytes = bytes([0x5A]) * 32
        sink.install_media_key(key_bytes, participant_identity="local_01", key_index=3)
        self.assertEqual(set_key_calls, [("local_01", key_bytes, 3)])

        sink.activate_sender_key_index(3, participant_identity="local_01")
        self.assertEqual(cryptor_updates, [("local_01", 3)])

        # 2. create_livekit_e2ee_options enforces shared_key: bytes | None (rejects bool!) and forwards exact kwargs.
        with self.assertRaises(OneSayError):
            create_livekit_e2ee_options(shared_key=False)  # type: ignore[arg-type]

        captured_kp_opts: dict = {}
        captured_e2ee_opts: dict = {}

        class _FakeKeyProviderOptions:
            def __init__(self, *, shared_key=None, ratchet_window_size=0, key_ring_size=16, failure_tolerance=-1):
                captured_kp_opts.update(
                    shared_key=shared_key,
                    ratchet_window_size=ratchet_window_size,
                    key_ring_size=key_ring_size,
                    failure_tolerance=failure_tolerance,
                )

        class _FakeE2EEOptions:
            def __init__(self, *, key_provider_options):
                captured_e2ee_opts["key_provider_options"] = key_provider_options

        fake_livekit = ModuleType("livekit")
        fake_rtc = ModuleType("livekit.rtc")
        fake_rtc.KeyProviderOptions = _FakeKeyProviderOptions  # type: ignore[attr-defined]
        fake_rtc.E2EEOptions = _FakeE2EEOptions  # type: ignore[attr-defined]
        fake_livekit.rtc = fake_rtc  # type: ignore[attr-defined]

        prev_livekit = sys.modules.get("livekit")
        prev_rtc = sys.modules.get("livekit.rtc")
        sys.modules["livekit"] = fake_livekit
        sys.modules["livekit.rtc"] = fake_rtc
        try:
            opts = create_livekit_e2ee_options()
            self.assertIsInstance(opts, _FakeE2EEOptions)
            self.assertEqual(
                captured_kp_opts,
                {"shared_key": None, "ratchet_window_size": 0, "key_ring_size": 16, "failure_tolerance": -1},
            )
            create_livekit_e2ee_options(shared_key=b"k" * 16, ratchet_window_size=4, key_ring_size=8, failure_tolerance=2)
            self.assertEqual(
                captured_kp_opts,
                {"shared_key": b"k" * 16, "ratchet_window_size": 4, "key_ring_size": 8, "failure_tolerance": 2},
            )
        finally:
            if prev_livekit is None:
                sys.modules.pop("livekit", None)
            else:
                sys.modules["livekit"] = prev_livekit
            if prev_rtc is None:
                sys.modules.pop("livekit.rtc", None)
            else:
                sys.modules["livekit.rtc"] = prev_rtc

        # 3. Python 3.10-compatible ISO 8601 fractional-second normalization (.5Z, .12345Z, .123456789Z, offsets).
        dt_half = _parse_iso8601_utc("2026-12-08T12:00:00.5Z")
        self.assertEqual(dt_half, datetime(2026, 12, 8, 12, 0, 0, 500_000, tzinfo=timezone.utc))
        dt_five = _parse_iso8601_utc("2026-12-08T12:00:00.12345Z")
        self.assertEqual(dt_five, datetime(2026, 12, 8, 12, 0, 0, 123_450, tzinfo=timezone.utc))
        dt_nano = _parse_iso8601_utc("2026-12-08T12:00:00.123456789+00:00")
        self.assertEqual(dt_nano, datetime(2026, 12, 8, 12, 0, 0, 123_456, tzinfo=timezone.utc))
        dt_tz = _parse_iso8601_utc("2026-12-08T20:00:00.25+08:00")
        self.assertEqual(dt_tz, datetime(2026, 12, 8, 12, 0, 0, 250_000, tzinfo=timezone.utc))
        self.assertIsNone(_parse_iso8601_utc("2026-12-08T12:00:00"))  # timezone required

    async def test_e2ee_key_poller_future_epoch_staging_and_transient_error_retention(self) -> None:
        base_now = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
        recv_key_b64 = base64.b64encode(bytes([0x11]) * 32).decode("ascii")
        send_key_0_b64 = base64.b64encode(bytes([0x22]) * 32).decode("ascii")
        send_key_1_b64 = base64.b64encode(bytes([0x33]) * 32).decode("ascii")

        def _iso(dt: datetime) -> str:
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        resource = RTCMediaKeysResource(
            connection_id="conn_00000000000000000000000000",
            connection_generation=2,
            media_encryption="e2ee",
            root_version="v1",
            issued_at=_iso(base_now),
            expires_at=_iso(base_now + timedelta(minutes=10)),
            receivers=(
                RTCMediaKeyReceiver(
                    publication_id="pub_00000000000000000000000000",
                    publisher_identity="agent_01",
                    keys=(
                        RTCMediaKeyEntry(
                            epoch=0,
                            key_index=0,
                            starts_at=_iso(base_now - timedelta(seconds=10)),
                            ends_at=_iso(base_now + timedelta(minutes=5)),
                            key=recv_key_b64,
                        ),
                    ),
                ),
            ),
            sender=RTCMediaKeySender(
                publisher_identity="local_01",
                keys=(
                    RTCMediaKeyEntry(
                        epoch=0,
                        key_index=0,
                        starts_at=_iso(base_now - timedelta(seconds=5)),
                        ends_at=_iso(base_now + timedelta(seconds=60)),
                        key=send_key_0_b64,
                    ),
                    RTCMediaKeyEntry(
                        epoch=1,
                        key_index=1,
                        starts_at=_iso(base_now + timedelta(seconds=10)),
                        ends_at=_iso(base_now + timedelta(seconds=120)),
                        key=send_key_1_b64,
                    ),
                ),
            ),
        )

        poll_attempt = 0
        errors: list[OneSayE2EEKeyPollErrorEvent] = []
        rotation_release = asyncio.Event()

        async def _fetch() -> RTCMediaKeysResource:
            nonlocal poll_attempt
            poll_attempt += 1
            if poll_attempt == 1:
                return resource
            raise OneSayError(
                code=OneSayErrorCode.RATE_LIMITED,
                message="Rate limited",
                status=429,
                retry_after_ms=2000,
                retryable=True,
            )

        async def _controlled_sleep(_sec: float) -> None:
            await rotation_release.wait()

        sink = _RecordingKeySink()
        poller = OneSayE2EEKeyPoller(
            connection_id="conn_00000000000000000000000000",
            connection_generation=2,
            fetch_keys=_fetch,
            sink=sink,
            on_error=errors.append,
            sleep_fn=_controlled_sleep,
            now_fn=lambda: base_now,
            hkdf_info=b"onesay.e2ee.v1",
        )

        # First refresh installs receiver key BEFORE sender keys, stages epoch 1 without premature activation.
        self.assertTrue(await poller.refresh_once())
        self.assertEqual([item[0] for item in sink.installed], ["agent_01", "local_01", "local_01"])
        self.assertEqual(poller.installed_key_count, 3)
        self.assertEqual(poller.active_sender_epoch, 0)
        self.assertEqual(poller.active_sender_key_index, 0)
        self.assertEqual(sink.activated, [("local_01", 0)])
        # Verify HKDF derivation transformed the raw 32-byte key material cleanly.
        self.assertEqual(len(sink.installed[0][2]), 32)
        self.assertNotEqual(sink.installed[0][2], bytes([0x11]) * 32)

        # Transient HTTP 429 error retains all 3 installed keys and emits non-fatal event.
        self.assertFalse(await poller.refresh_once())
        self.assertEqual(poller.consecutive_failure_count, 1)
        self.assertEqual(poller.installed_key_count, 3)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].retained_existing_keys)
        self.assertEqual(errors[0].error.code, OneSayErrorCode.RATE_LIMITED)

        # Release scheduled future epoch 1 activation.
        rotation_release.set()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        self.assertEqual(poller.active_sender_epoch, 1)
        self.assertEqual(poller.active_sender_key_index, 1)
        self.assertEqual(sink.activated, [("local_01", 0), ("local_01", 1)])

        poller.stop()
        self.assertTrue(poller.is_stopped)
        self.assertEqual(poller.installed_key_count, 0)

        # Reject invalid key_index != epoch % 16.
        bad_resource = RTCMediaKeysResource(
            connection_id="conn_00000000000000000000000000",
            connection_generation=2,
            media_encryption="e2ee",
            root_version="v1",
            issued_at=_iso(base_now),
            expires_at=_iso(base_now + timedelta(minutes=10)),
            receivers=(
                RTCMediaKeyReceiver(
                    publication_id="pub_00000000000000000000000000",
                    publisher_identity="agent_01",
                    keys=(
                        RTCMediaKeyEntry(
                            epoch=3,
                            key_index=2,  # mismatch: expected 3 % 16 == 3
                            starts_at=_iso(base_now),
                            ends_at=_iso(base_now + timedelta(minutes=1)),
                            key=recv_key_b64,
                        ),
                    ),
                ),
            ),
            sender=None,
        )
        bad_errors: list[OneSayE2EEKeyPollErrorEvent] = []
        bad_poller = OneSayE2EEKeyPoller(
            connection_id="conn_00000000000000000000000000",
            connection_generation=2,
            fetch_keys=lambda: asyncio.sleep(0, result=bad_resource),
            sink=_RecordingKeySink(),
            on_error=bad_errors.append,
        )
        self.assertFalse(await bad_poller.refresh_once())
        self.assertEqual(bad_errors[0].error.error_type, "sdk.rtc_encryption")


if __name__ == "__main__":
    unittest.main()
