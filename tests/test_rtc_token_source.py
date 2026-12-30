"""Unit tests for OneSayTokenSource (Guest, Authenticated 202, Device 202), connect_livekit_room, and fetch_call_end_reason."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import asyncio
import base64
import gc
import json
import logging
from pathlib import Path
import unittest
import weakref

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from onesay.control import (  # noqa: E402
    IDEMPOTENCY_KEY_HEADER,
    REGISTRY_DIGEST_HEADER,
    REQUEST_ID_HEADER,
    OneSayControlClient,
    OneSayEnvironment,
    OneSayError,
    OneSayErrorCode,
    OneSayHTTPRequest,
    OneSayHTTPResponse,
    VisitorContentConsentDecisionInput,
    VisitorContentConsentState,
)
from onesay.rtc import (  # noqa: E402
    OneSayConsentStateMachine,
    OneSayTokenSource,
    connect_livekit_room,
    fetch_call_end_reason,
)
from onesay.rtc import room as room_module  # noqa: E402


def _make_jwt(payload: dict) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode("ascii").rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii").rstrip("=")
    sig = base64.urlsafe_b64encode(b"test-signature-bytes").decode("ascii").rstrip("=")
    return f"{header}.{body}.{sig}"


class _AsyncMockTransport:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.requests: list[OneSayHTTPRequest] = []

    async def send(self, request: OneSayHTTPRequest) -> OneSayHTTPResponse:
        self.requests.append(request)
        return await self._handler(request)


class _FakeUpstreamRoom:
    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self.connect_calls: list[tuple[str, str, object]] = []
        self._fail_with = fail_with

    async def connect(self, url: str, token: str, *, options=None) -> None:
        self.connect_calls.append((url, token, options))
        if self._fail_with is not None:
            raise self._fail_with


class _SlowUpstreamRoom(_FakeUpstreamRoom):
    """A Room whose join waits for the test, as a join on a slow network; disconnect() does nothing before the join, as upstream's."""

    def __init__(self, *, fail_with: Exception | None = None) -> None:
        super().__init__(fail_with=fail_with)
        self.joining, self.release, self.left = asyncio.Event(), asyncio.Event(), asyncio.Event()
        self.events: list[str] = []

    async def connect(self, url: str, token: str, *, options=None) -> None:
        self.joining.set()
        try:
            await self.release.wait()
            await super().connect(url, token, options=options)
        except asyncio.CancelledError:
            self.events.append("join cancelled")
            raise
        self.events.append("joined")

    async def disconnect(self) -> None:
        await asyncio.sleep(0)
        self.events.append("left" if "joined" in self.events else "left before the join")
        self.left.set()


async def _all_left() -> None:
    """Wait until no Room is left to be left: the SDK keeps nothing of a cancelled join after that."""

    async def empty() -> None:
        while room_module._LEAVING:
            await asyncio.sleep(0)

    await asyncio.wait_for(empty(), 5)


def _guest_source() -> OneSayTokenSource:
    body = _guest_join_payload(rejoin_secret="Q" * 43, access_token=_make_jwt({"sub": "part_00000000000000000000000000"}))
    return OneSayTokenSource.guest(
        join_secret="J" * 43,
        display_name="Visitor",
        environment=OneSayEnvironment.PRODUCTION,
        transport=_AsyncMockTransport(lambda _req: asyncio.sleep(0, result=OneSayHTTPResponse(status_code=200, body=body))),
    )


def _guest_join_payload(
    *,
    rejoin_secret: str,
    access_token: str,
    state: str = "active",
    revoked_at: str | None = None,
    consent_state: str | None = "granted",
    consent_epoch: int | None = 1,
) -> bytes:
    data: dict = {
        "agent_call_link_id": "aclink_00000000000000000000000000",
        "connection_id": "conn_00000000000000000000000000",
        "room_id": "room_00000000000000000000000000",
        "participant_id": "part_00000000000000000000000000",
        "service_kind": "rtc",
        "connection_generation": 1,
        "state": state,
        "expires_at": "1970-01-01T00:00:01Z",
        "connection_material": {
            "type": "livekit.v1",
            "server_url": "wss://realtime.onesay.com",
            "access_token": access_token,
            "expires_at": "1970-01-01T00:00:01Z",
        },
        "capabilities": {
            "audio": True,
            "data_packets": True,
            "data_tracks": True,
            "e2ee": False,
        },
        "microphone_publication": {
            "publication_id": "pub_00000000000000000000000000",
            "binding_material": {
                "type": "rtc.publication.v1",
                "bind_handle": "a" * 64,
                "expires_at": "1970-01-01T00:00:01Z",
            },
        },
        "rejoin_secret": rejoin_secret,
    }
    if revoked_at is not None:
        data["revoked_at"] = revoked_at
    if consent_state is not None:
        data["content_consent_state"] = consent_state
    if consent_epoch is not None:
        data["content_consent_epoch"] = consent_epoch
    return json.dumps({"data": data}).encode("utf-8")


class TokenSourceAndRoomTests(unittest.IsolatedAsyncioTestCase):
    async def test_guest_mode_rejoin_rotation_consent_retry_and_zero_wall_clock_jwt_check(self) -> None:
        # Deliberately set JWT exp = 1 (1970) to prove zero client-side wall-clock JWT exp rejection.
        ancient_jwt = _make_jwt(
            {
                "sub": "part_00000000000000000000000000",
                "exp": 1,
                "attributes": {
                    "onesay.consent.content_delivery": "granted",
                    "onesay.consent.epoch": "1",
                },
            }
        )
        join_secret = "J" * 43
        rejoin_1 = "R" * 43
        rejoin_2 = "S" * 43
        call_count = 0

        async def _handler(req: OneSayHTTPRequest) -> OneSayHTTPResponse:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                # Transient first-join failure; retry must STILL submit initial visitor_content_consent.
                return OneSayHTTPResponse(status_code=503, body=b"Service Unavailable")
            if call_count == 2:
                return OneSayHTTPResponse(
                    status_code=200,
                    headers={REQUEST_ID_HEADER: "req_g1"},
                    body=_guest_join_payload(rejoin_secret=rejoin_1, access_token=ancient_jwt),
                )
            return OneSayHTTPResponse(
                status_code=200,
                headers={REQUEST_ID_HEADER: "req_g2"},
                body=_guest_join_payload(rejoin_secret=rejoin_2, access_token=ancient_jwt),
            )

        transport = _AsyncMockTransport(_handler)
        source = OneSayTokenSource.guest(
            join_secret=join_secret,
            display_name="Visitor",
            visitor_content_consent=VisitorContentConsentDecisionInput(decision="grant", notice_version="v1"),
            transport=transport,
        )

        with self.assertRaises(OneSayError) as first_err:
            await source.fetch()
        self.assertTrue(first_err.exception.retryable)

        # Second attempt succeeds and STILL includes visitor_content_consent because no rejoin_secret was cached yet.
        mat1 = await source.fetch()
        self.assertEqual(mat1.server_url, "wss://realtime.onesay.com")
        self.assertEqual(mat1.participant_token, ancient_jwt)
        self.assertTrue(source.has_cached_rejoin_secret)
        body_attempt2 = json.loads((transport.requests[1].body or b"{}").decode("utf-8"))
        self.assertIn("visitor_content_consent", body_attempt2)
        self.assertNotIn("rejoin_secret", body_attempt2)
        self.assertNotIn("Authorization", transport.requests[1].headers)

        # Reconnect sends cached rejoin_secret and omits initial visitor_content_consent.
        mat2 = await source.fetch()
        self.assertEqual(mat2.room_name, "room_00000000000000000000000000")
        body_attempt3 = json.loads((transport.requests[2].body or b"{}").decode("utf-8"))
        self.assertEqual(body_attempt3["rejoin_secret"], rejoin_1)
        self.assertNotIn("visitor_content_consent", body_attempt3)

        # clear_secrets() zeroizes in-memory buffers and rejects subsequent calls.
        source.clear_secrets()
        self.assertTrue(source.is_cleared)
        self.assertFalse(source.has_cached_rejoin_secret)
        self.assertIsNone(source.last_admission)
        with self.assertRaises(OneSayError) as cleared_err:
            await source.fetch()
        self.assertEqual(cleared_err.exception.error_type, "sdk.request_cancelled")

    async def test_clear_secrets_blocks_in_flight_late_response_writeback(self) -> None:
        started = asyncio.Event()
        release = asyncio.Event()
        jwt_tok = _make_jwt({"sub": "part_00000000000000000000000000"})

        async def _slow_handler(_req: OneSayHTTPRequest) -> OneSayHTTPResponse:
            started.set()
            await release.wait()
            return OneSayHTTPResponse(
                status_code=200,
                body=_guest_join_payload(rejoin_secret="L" * 43, access_token=jwt_tok),
            )

        transport = _AsyncMockTransport(_slow_handler)
        source = OneSayTokenSource.guest(join_secret="J" * 43, display_name="Visitor", transport=transport)
        task = asyncio.create_task(source.fetch())
        await started.wait()

        source.clear_secrets()
        release.set()

        with self.assertRaises(OneSayError) as ctx:
            await task
        self.assertEqual(ctx.exception.error_type, "sdk.request_cancelled")
        self.assertFalse(source.has_cached_rejoin_secret)
        self.assertIsNone(source.last_admission)

    async def test_external_task_cancellation_propagates_cancelled_error_and_initial_key_is_atomic(self) -> None:
        started = asyncio.Event()
        never_finish = asyncio.Event()

        async def _blocking_handler(_req: OneSayHTTPRequest) -> OneSayHTTPResponse:
            started.set()
            await never_finish.wait()
            return OneSayHTTPResponse(status_code=200, body=b"{}")

        transport = _AsyncMockTransport(_blocking_handler)
        source = OneSayTokenSource.guest(join_secret="J" * 43, display_name="Visitor", transport=transport)
        task = asyncio.create_task(source.fetch())
        await started.wait()

        # External cancellation (without clear_secrets) MUST propagate asyncio.CancelledError verbatim.
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(source.is_cleared)

        # Concurrent first fetch calls consume initial idempotency_key atomically exactly once.
        jwt_tok = _make_jwt({"sub": "part_00000000000000000000000000"})
        key_counter = 0

        def _gen_key() -> str:
            nonlocal key_counter
            key_counter += 1
            return f"generated-key-{key_counter:04d}"

        async def _fast_handler(_req: OneSayHTTPRequest) -> OneSayHTTPResponse:
            await asyncio.sleep(0)
            return OneSayHTTPResponse(
                status_code=200,
                body=_guest_join_payload(rejoin_secret="K" * 43, access_token=jwt_tok),
            )

        conc_transport = _AsyncMockTransport(_fast_handler)
        conc_source = OneSayTokenSource.guest(
            join_secret="J" * 43,
            display_name="Visitor",
            idempotency_key="initial-key-0001",
            transport=conc_transport,
            idempotency_key_generator=_gen_key,
        )
        await asyncio.gather(conc_source.fetch(), conc_source.fetch())
        sent_keys = [req.headers[IDEMPOTENCY_KEY_HEADER] for req in conc_transport.requests]
        self.assertEqual(len(sent_keys), 2)
        self.assertEqual(sent_keys.count("initial-key-0001"), 1)
        self.assertEqual(len(set(sent_keys)), 2)

    async def test_authenticated_mode_202_polling_and_delegation_guards(self) -> None:
        jwt_tok = _make_jwt({"sub": "part_00000000000000000000000000"})
        sleeps: list[float] = []

        async def _fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)

        attempt_num = 0

        async def _handler(_req: OneSayHTTPRequest) -> OneSayHTTPResponse:
            nonlocal attempt_num
            attempt_num += 1
            if attempt_num <= 2:
                return OneSayHTTPResponse(
                    status_code=202,
                    headers={REQUEST_ID_HEADER: f"req_prep_{attempt_num}"},
                    body=json.dumps(
                        {
                            "data": {
                                "room_id": "room_00000000000000000000000000",
                                "state": "preparing",
                                "retry_after_ms": 99_000 if attempt_num == 1 else 250,
                            }
                        }
                    ).encode("utf-8"),
                )
            return OneSayHTTPResponse(
                status_code=201,
                headers={REQUEST_ID_HEADER: "req_admit"},
                body=json.dumps(
                    {
                        "data": {
                            "connection_id": "conn_00000000000000000000000000",
                            "room_id": "room_00000000000000000000000000",
                            "participant_id": "part_00000000000000000000000000",
                            "app_session_id": "appsess_00000000000000000000000000",
                            "service_kind": "rtc",
                            "connection_generation": 3,
                            "state": "active",
                            "expires_at": "2026-12-08T14:00:00Z",
                            "connection_material": {
                                "type": "livekit.v1",
                                "server_url": "wss://realtime.onesay.com",
                                "access_token": jwt_tok,
                                "expires_at": "2026-12-08T14:00:00Z",
                            },
                            "capabilities": {
                                "audio": True,
                                "data_packets": True,
                                "data_tracks": True,
                                "e2ee": False,
                            },
                        }
                    }
                ).encode("utf-8"),
            )

        transport = _AsyncMockTransport(_handler)
        control = OneSayControlClient(bearer_token="short-lived-user-token", transport=transport)
        source = OneSayTokenSource.authenticated(
            control,
            room_id="room_00000000000000000000000000",
            app_session_id="appsess_00000000000000000000000000",
            idempotency_key="auth-base-key",
            sleep_fn=_fake_sleep,
        )

        mat = await source.fetch()
        self.assertEqual(mat.server_url, "wss://realtime.onesay.com")
        self.assertEqual(mat.participant_token, jwt_tok)
        self.assertEqual(len(transport.requests), 3)
        self.assertEqual(transport.requests[0].headers[IDEMPOTENCY_KEY_HEADER], "auth-base-key")
        self.assertEqual(transport.requests[1].headers[IDEMPOTENCY_KEY_HEADER], "auth-base-key:ready-1")
        self.assertEqual(transport.requests[2].headers[IDEMPOTENCY_KEY_HEADER], "auth-base-key:ready-2")
        # 99_000 ms clamped to 5.0 s, 250 ms -> 0.25 s.
        self.assertEqual(sleeps, [5.0, 0.25])

        # Delegated mode requires explicit idempotency_key.
        delegated_no_key = OneSayTokenSource.authenticated(
            control,
            room_id="room_00000000000000000000000000",
            app_session_id="appsess_00000000000000000000000000",
            delegation_id="dlg_00000000000000000000000000",
        )
        with self.assertRaises(OneSayError) as del_err:
            await delegated_no_key.fetch()
        self.assertEqual(del_err.exception.error_type, "sdk.invalid_input")

        # 255-byte overflow check happens BEFORE sleeping.
        sleep_called = False

        async def _fail_if_slept(_sec: float) -> None:
            nonlocal sleep_called
            sleep_called = True

        prep_only_transport = _AsyncMockTransport(
            lambda _req: asyncio.sleep(
                0,
                result=OneSayHTTPResponse(
                    status_code=202,
                    body=json.dumps(
                        {
                            "data": {
                                "room_id": "room_00000000000000000000000000",
                                "state": "preparing",
                                "retry_after_ms": 100,
                            }
                        }
                    ).encode("utf-8"),
                ),
            )
        )
        ctrl_long = OneSayControlClient(bearer_token="short-lived-user-token", transport=prep_only_transport)
        long_key_src = OneSayTokenSource.authenticated(
            ctrl_long,
            room_id="room_00000000000000000000000000",
            app_session_id="appsess_00000000000000000000000000",
            idempotency_key="x" * 252,
            sleep_fn=_fail_if_slept,
        )
        with self.assertRaises(OneSayError) as overflow_err:
            await long_key_src.fetch()
        self.assertEqual(overflow_err.exception.error_type, "sdk.rtc_room_preparing")
        self.assertTrue(overflow_err.exception.retryable)
        self.assertFalse(sleep_called)

    async def test_device_mode_zero_digest_202_retry_and_fetch_call_end_reason(self) -> None:
        jwt_tok = _make_jwt({"sub": "part_00000000000000000000000000"})
        post_calls = 0

        async def _handler(req: OneSayHTTPRequest) -> OneSayHTTPResponse:
            nonlocal post_calls
            if req.method.value == "POST":
                post_calls += 1
                if post_calls == 1:
                    return OneSayHTTPResponse(
                        status_code=202,
                        body=json.dumps(
                            {
                                "data": {
                                    "room_id": "room_00000000000000000000000000",
                                    "state": "preparing",
                                    "retry_after_ms": 50,
                                }
                            }
                        ).encode("utf-8"),
                    )
                return OneSayHTTPResponse(
                    status_code=200,
                    body=json.dumps(
                        {
                            "data": {
                                "room_id": "room_00000000000000000000000000",
                                "app_session_id": "appsess_00000000000000000000000000",
                                "connection": {
                                    "connection_id": "conn_00000000000000000000000000",
                                    "room_id": "room_00000000000000000000000000",
                                    "participant_id": "part_00000000000000000000000000",
                                    "app_session_id": "appsess_00000000000000000000000000",
                                    "service_kind": "rtc",
                                    "connection_generation": 1,
                                    "state": "active",
                                    "expires_at": "2026-12-08T14:00:00Z",
                                    "connection_material": {
                                        "type": "livekit.v1",
                                        "server_url": "wss://realtime.onesay.com",
                                        "access_token": jwt_tok,
                                        "expires_at": "2026-12-08T14:00:00Z",
                                    },
                                    "capabilities": {
                                        "audio": True,
                                        "data_packets": True,
                                        "data_tracks": True,
                                        "e2ee": False,
                                    },
                                },
                                "publication": {
                                    "publication_id": "pub_00000000000000000000000000",
                                    "signal_id": "sig_00000000000000000000000000",
                                    "room_id": "room_00000000000000000000000000",
                                    "participant_id": "part_00000000000000000000000000",
                                    "source_id": "src_00000000000000000000000000",
                                    "connection_id": "conn_00000000000000000000000000",
                                    "connection_generation": 1,
                                    "publication_generation": 1,
                                    "profile": "audio.pcm16",
                                    "media_direction": "publish",
                                    "desired_state": "active",
                                    "state": "active",
                                    "authority_expires_at": "2026-12-08T14:00:00Z",
                                    "binding_material": {
                                        "type": "rtc.publication.v1",
                                        "bind_handle": "a" * 64,
                                        "expires_at": "2026-12-08T14:00:00Z",
                                    },
                                },
                            }
                        }
                    ).encode("utf-8"),
                )
            return OneSayHTTPResponse(
                status_code=200,
                body=json.dumps(
                    {
                        "data": [
                            {
                                "id": "call_00000000000000000000000000",
                                "state": "ended",
                                "room_id": "room_00000000000000000000000000",
                                "end_reason": "budget_exceeded",
                            }
                        ]
                    }
                ).encode("utf-8"),
            )

        transport = _AsyncMockTransport(_handler)

        async def _no_sleep(_sec: float) -> None:
            return

        source = OneSayTokenSource.device(
            device_id="dev_00000000000000000000000000",
            device_access_token_provider=lambda: "short-lived-device-jwt",
            idempotency_key="dev-base-key",
            transport=transport,
            sleep_fn=_no_sleep,
        )

        material = await source.fetch()
        self.assertEqual(material.server_url, "wss://realtime.onesay.com")
        for req in transport.requests:
            self.assertNotIn(REGISTRY_DIGEST_HEADER, req.headers)
        self.assertEqual(transport.requests[0].headers[IDEMPOTENCY_KEY_HEADER], "dev-base-key")
        self.assertEqual(transport.requests[1].headers[IDEMPOTENCY_KEY_HEADER], "dev-base-key:ready-1")

        # Post-disconnect end_reason diagnostic helper.
        end_info = await fetch_call_end_reason(token_source=source)
        self.assertIsNotNone(end_info)
        assert end_info is not None
        self.assertEqual(end_info.end_reason, "budget_exceeded")
        self.assertEqual(end_info.state, "ended")

    async def test_connect_livekit_room_transparent_composition_and_error_propagation(self) -> None:
        jwt_tok = _make_jwt(
            {
                "sub": "part_00000000000000000000000000",
                "attributes": {
                    "onesay.consent.content_delivery": "granted",
                    "onesay.consent.epoch": "3",
                },
            }
        )
        transport = _AsyncMockTransport(
            lambda _req: asyncio.sleep(
                0,
                result=OneSayHTTPResponse(
                    status_code=200,
                    body=_guest_join_payload(
                        rejoin_secret="Q" * 43,
                        access_token=jwt_tok,
                        consent_state="granted",
                        consent_epoch=3,
                    ),
                ),
            )
        )
        source = OneSayTokenSource.guest(
            join_secret="J" * 43,
            display_name="Visitor",
            environment=OneSayEnvironment.PRODUCTION,
            transport=transport,
        )
        room = _FakeUpstreamRoom()
        machine = OneSayConsentStateMachine()

        returned = await connect_livekit_room(room, source, consent_state_machine=machine)
        self.assertIs(returned, room)
        self.assertEqual(room.connect_calls, [("wss://realtime.onesay.com", jwt_tok, None)])
        self.assertEqual(machine.effective_state, VisitorContentConsentState.GRANTED)
        self.assertEqual(machine.effective_epoch, 3)

        # Upstream room.connect errors MUST propagate unchanged without swallowing.
        class _UpstreamConnectError(RuntimeError):
            pass

        failing_room = _FakeUpstreamRoom(fail_with=_UpstreamConnectError("ice failed"))
        with self.assertRaises(_UpstreamConnectError):
            await connect_livekit_room(failing_room, source)

    async def test_connect_livekit_room_cancelled_during_the_join_leaves_the_room_once_joined(self) -> None:
        # livekit below 1.4.0 ends the process when its connect() is cancelled (livekit/python-sdks issue 784).
        for name in ("cancel", "wait_for"):
            with self.subTest(name):
                room = _SlowUpstreamRoom()
                if name == "cancel":
                    call = asyncio.ensure_future(connect_livekit_room(room, _guest_source()))
                    await room.joining.wait()
                    call.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await asyncio.wait_for(call, 5)
                else:
                    call = asyncio.ensure_future(asyncio.wait_for(connect_livekit_room(room, _guest_source()), 3600))
                    await room.joining.wait()
                    # The hour passes on the loop's own clock, so no real time decides when the join is given up.
                    loop = asyncio.get_running_loop()
                    clock = loop.time
                    loop.time = lambda: clock() + 3601
                    self.addCleanup(setattr, loop, "time", clock)
                    with self.assertRaises(asyncio.TimeoutError):
                        await call
                self.assertEqual(room.events, [], "the caller is let go while the join still runs, and the join is not cancelled")
                gc.collect()
                room.release.set()
                await asyncio.wait_for(room.left.wait(), 5)
                self.assertEqual(room.events, ["joined", "left"])
                await _all_left()

    async def test_connect_livekit_room_passes_the_options_on(self) -> None:
        # End-to-end encryption is set in these options: losing them would join without it.
        room, options = _FakeUpstreamRoom(), object()
        await connect_livekit_room(room, _guest_source(), options=options)
        self.assertIs(room.connect_calls[0][2], options)

    async def test_connect_livekit_room_that_fails_lets_go_of_the_room_at_once(self) -> None:
        gc.collect()
        gc.disable()
        self.addCleanup(gc.enable)
        room = _FakeUpstreamRoom(fail_with=RuntimeError("ice failed"))
        held = weakref.ref(room)
        failed = False
        try:  # not assertRaises, which clears the frames that hold the Room
            await connect_livekit_room(room, _guest_source())
        except RuntimeError:
            failed = True
        self.assertTrue(failed)
        room._fail_with = None
        del room
        await asyncio.sleep(0)
        self.assertIsNone(held(), "the Room does not wait for the garbage collector")

    async def test_connect_livekit_room_logs_a_leave_that_fails_without_its_message(self) -> None:
        reported: list[dict] = []
        asyncio.get_running_loop().set_exception_handler(lambda _loop, context: reported.append(context))

        class _Room(_SlowUpstreamRoom):
            async def disconnect(self) -> None:
                await super().disconnect()
                raise ConnectionError(f"lost {self.connect_calls[0][1]}")

        room = _Room()
        call = asyncio.ensure_future(connect_livekit_room(room, _guest_source()))
        await room.joining.wait()
        call.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await call
        with self.assertLogs("onesay.rtc.room", logging.WARNING) as logs:
            room.release.set()
            await _all_left()
        del call
        gc.collect()
        self.assertEqual(logs.output, ["WARNING:onesay.rtc.room:Leaving the Room after a cancelled join failed: ConnectionError"])
        self.assertIsNone(logs.records[0].exc_info)
        self.assertEqual(reported, [])

    async def test_connect_livekit_room_keeps_a_cancelled_join_that_nothing_else_refers_to(self) -> None:
        # asyncio keeps only a weak reference to a task: a join that is collected never ends, and its Room is never left.
        waits: list[weakref.ref] = []
        joining = asyncio.Event()

        class _Room(_FakeUpstreamRoom):
            async def connect(self, url: str, token: str, *, options=None) -> None:
                answer = asyncio.get_running_loop().create_future()
                waits.append(weakref.ref(answer))
                joining.set()
                await answer

            async def disconnect(self) -> None:
                pass

        call = asyncio.ensure_future(connect_livekit_room(_Room(), _guest_source()))
        await joining.wait()
        call.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await call
        del call
        gc.collect()
        answer = waits[0]()
        self.assertIsNotNone(answer, "the join is still held")
        assert answer is not None
        answer.set_result(None)
        await _all_left()

    async def test_connect_livekit_room_cancelled_before_a_join_that_fails_reports_nothing(self) -> None:
        reported: list[dict] = []
        asyncio.get_running_loop().set_exception_handler(lambda _loop, context: reported.append(context))
        room = _SlowUpstreamRoom(fail_with=RuntimeError("ice failed"))
        call = asyncio.ensure_future(connect_livekit_room(room, _guest_source()))
        await room.joining.wait()
        call.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await call
        room.release.set()
        await _all_left()
        del call
        gc.collect()
        self.assertEqual(len(room.connect_calls), 1, "the join ran to its end")
        self.assertEqual(room.events, [], "a Room that was not joined is not left")
        self.assertEqual(reported, [])


if __name__ == "__main__":
    unittest.main()
