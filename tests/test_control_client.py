"""Unit and loopback HTTP tests for OneSayControlClient, OneSayServerClient, UrllibOneSayTransport, and errors."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import unittest
import urllib.request

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from onesay.control import (  # noqa: E402
    DELEGATION_ID_HEADER,
    IDEMPOTENCY_KEY_HEADER,
    REGISTRY_DIGEST_HEADER,
    REQUEST_ID_HEADER,
    DeviceAgentCallStartRequest,
    OneSayContractProtocol,
    OneSayControlClient,
    OneSayEnvironment,
    OneSayError,
    OneSayErrorCode,
    OneSayHTTPRequest,
    OneSayHTTPResponse,
    OneSayHttpMethod,
    OneSayOperationId,
    OneSayResponseLimits,
    OneSayServerClient,
    UrllibOneSayTransport,
    VisitorConsentWithdrawRequest,
    is_forbidden_client_credential,
    parse_retry_after_ms,
)


class _RecordingTransport:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.requests: list[OneSayHTTPRequest] = []

    def send(self, request: OneSayHTTPRequest) -> OneSayHTTPResponse:
        self.requests.append(request)
        return self._handler(request)


class _LoopbackHandler(BaseHTTPRequestHandler):
    visited_paths: list[str] = []

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:  # noqa: N802
        type(self).visited_paths.append(self.path)
        if self.path == "/v1/ok":
            payload = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header(REQUEST_ID_HEADER, "req_loopback_01")
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path == "/v1/oversized-cl":
            self.send_response(200)
            self.send_header("Content-Length", "4096")
            self.send_header(REQUEST_ID_HEADER, "req_oversized_cl")
            self.end_headers()
            self.wfile.write(b"tiny")
            return
        if self.path == "/v1/oversized-chunked":
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header(REQUEST_ID_HEADER, "req_oversized_chunked")
            self.end_headers()
            for chunk in (b"A" * 40, b"B" * 40):
                self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii") + chunk + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
            return
        if self.path == "/v1/redirect":
            self.send_response(302)
            self.send_header("Location", "/v1/redirect-target")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/v1/redirect-target":
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"no")
            return
        if self.path == "/v1/rtc/connections/conn_00000000000000000000000000":
            auth = self.headers.get("Authorization", "")
            body = json.dumps(
                {
                    "data": {
                        "connection_id": "conn_00000000000000000000000000",
                        "room_id": "room_00000000000000000000000000",
                        "participant_id": "part_00000000000000000000000000",
                        "app_session_id": "appsess_00000000000000000000000000",
                        "service_kind": "rtc",
                        "connection_generation": 1,
                        "state": "active",
                        "expires_at": "2026-12-08T14:00:00Z",
                    }
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header(REQUEST_ID_HEADER, f"req_auth_{len(auth)}")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()


class ControlClientTests(unittest.IsolatedAsyncioTestCase):
    def test_error_decoding_request_id_and_retry_after(self) -> None:
        envelope_bytes = json.dumps(
            {
                "error": {
                    "code": "rate_limited",
                    "message": "Too many requests",
                    "type": "rate_limit_error",
                    "request_id": "req_00000000000000000000000000",
                    "retryable": True,
                    "details": {"retry_after_ms": 2500},
                }
            }
        ).encode("utf-8")
        err = OneSayError.decode(
            envelope_bytes,
            status=429,
            header_request_id="req_header_fallback",
            retry_after_ms=parse_retry_after_ms("4"),
        )
        self.assertEqual(err.code, OneSayErrorCode.RATE_LIMITED)
        self.assertEqual(err.raw_code, "rate_limited")
        self.assertEqual(err.status, 429)
        self.assertEqual(err.request_id, "req_00000000000000000000000000")
        self.assertEqual(err.retry_after_ms, 4000)
        self.assertTrue(err.retryable)

        # IMF-fixdate Retry-After parsing with injected reference timestamp.
        ref_ts = 1_796_731_200.0  # 2026-12-08T12:00:00Z
        self.assertEqual(
            parse_retry_after_ms("Tue, 08 Dec 2026 12:00:05 GMT", reference_time=ref_ts),
            5000,
        )

        # Fallback request_id from header and retry_after_ms from details.
        fallback_bytes = json.dumps(
            {
                "error": {
                    "code": "service_unavailable",
                    "message": "Try again shortly",
                    "type": "server_error",
                    "request_id": "",
                    "retryable": True,
                    "details": {"retry_after_ms": 1200},
                }
            }
        ).encode("utf-8")
        fallback_err = OneSayError.decode(
            fallback_bytes,
            status=503,
            header_request_id="req_from_header_01",
        )
        self.assertEqual(fallback_err.request_id, "req_from_header_01")
        self.assertEqual(fallback_err.retry_after_ms, 1200)
        self.assertTrue(fallback_err.retryable)

        # Non-JSON 502 stays retryable; non-JSON 400 is non-retryable message_invalid.
        plain_502 = OneSayError.decode(b"Bad Gateway", status=502, header_request_id="req_502", retry_after_ms=3000)
        self.assertEqual(plain_502.code, OneSayErrorCode.SERVICE_UNAVAILABLE)
        self.assertTrue(plain_502.retryable)
        plain_400 = OneSayError.decode(b"nope", status=400, header_request_id="req_400")
        self.assertEqual(plain_400.code, OneSayErrorCode.MESSAGE_INVALID)
        self.assertFalse(plain_400.retryable)

    async def test_client_rejects_osp_server_keys_and_server_client_permits_them(self) -> None:
        # Build test keys dynamically to avoid embedding secret-shaped literals.
        prefixes = ("osp_" + "live_", "osp_" + "dev_", "osp_" + "test_", "osp_")
        bypass_variants = [
            "OSP_" + "live_123",
            "Osp_" + "test_123",
            "  osp_" + "live_padded  ",
            "Bearer " + "osp_" + "live_123",
            "bearer " + "OSP_" + "live_123",
            "  Bearer   Bearer   Osp_" + "dev_123  ",
        ]
        for fake_key in [p + "sampletoken123456" for p in prefixes] + bypass_variants:
            self.assertTrue(is_forbidden_client_credential(fake_key), f"Should reject {fake_key!r}")
            with self.assertRaises(OneSayError) as ctx:
                OneSayControlClient(bearer_token=fake_key)
            self.assertEqual(ctx.exception.code, OneSayErrorCode.TOKEN_INVALID)
            self.assertEqual(ctx.exception.error_type, "sdk.forbidden_server_credential")

        # Malformed bearer token containing internal whitespace must be rejected.
        with self.assertRaises(OneSayError) as ws_ctx:
            OneSayControlClient(bearer_token="short lived token")
        self.assertEqual(ws_ctx.exception.code, OneSayErrorCode.TOKEN_INVALID)
        self.assertEqual(ws_ctx.exception.error_type, "sdk.invalid_input")

        # Dynamic token_provider returning osp_* (including case/Bearer bypasses) must fail BEFORE network.
        transport = _RecordingTransport(lambda _req: OneSayHTTPResponse(status_code=200, body=b"{}"))
        runtime_secret = "osp_" + "live_" + "runtimesecret123"
        for runtime_variant in (runtime_secret, "OSP_" + "live_123", "Bearer " + "osp_" + "live_123", "bearer " + "OSP_" + "live_123"):
            client_sync = OneSayControlClient(token_provider=lambda v=runtime_variant: v, transport=transport)
            with self.assertRaises(OneSayError) as ctx_sync:
                client_sync.get_rtc_connection("conn_00000000000000000000000000")
            self.assertEqual(ctx_sync.exception.error_type, "sdk.forbidden_server_credential")

            async def _async_provider(v: str = runtime_variant) -> str:
                return v

            client_async = OneSayControlClient(token_provider=_async_provider, transport=transport)
            with self.assertRaises(OneSayError) as ctx_async:
                await client_async.aget_rtc_connection("conn_00000000000000000000000000")
            self.assertEqual(ctx_async.exception.error_type, "sdk.forbidden_server_credential")
        self.assertEqual(len(transport.requests), 0)

        # OneSayServerClient explicitly permits osp_* API keys for trusted backends.
        server_transport = _RecordingTransport(
            lambda _req: OneSayHTTPResponse(
                status_code=200,
                headers={REQUEST_ID_HEADER: "req_srv_01"},
                body=json.dumps(
                    {
                        "data": {
                            "connection_id": "conn_00000000000000000000000000",
                            "room_id": "room_00000000000000000000000000",
                            "participant_id": "part_00000000000000000000000000",
                            "app_session_id": "appsess_00000000000000000000000000",
                            "service_kind": "rtc",
                            "connection_generation": 1,
                            "state": "active",
                            "expires_at": "2026-12-08T14:00:00Z",
                        }
                    }
                ).encode("utf-8"),
            )
        )
        server_client = OneSayServerClient(api_key=runtime_secret, transport=server_transport)
        resp = server_client.get_rtc_connection("conn_00000000000000000000000000")
        self.assertEqual(resp.value.connection_id, "conn_00000000000000000000000000")
        self.assertEqual(server_transport.requests[0].headers["Authorization"], f"Bearer {runtime_secret}")

    async def test_canonical_headers_protocol_declaration_and_device_isolation(self) -> None:
        self.assertEqual(OneSayEnvironment.DEFAULT, OneSayEnvironment.PRODUCTION)
        self.assertEqual(OneSayEnvironment.PRODUCTION.base_url, "https://api.onesay.com")

        # Reject non-loopback HTTP and legacy forbidden domain.
        with self.assertRaises(ValueError):
            OneSayEnvironment.custom("http://api.example.invalid")
        legacy_url = "https://api." + "onesay" + "." + "io"
        with self.assertRaises(ValueError):
            OneSayEnvironment.custom(legacy_url)
        # Accept loopback HTTP for local development.
        loopback_env = OneSayEnvironment.custom("http://127.0.0.1:4410/v1/")
        self.assertEqual(loopback_env.base_url, "http://127.0.0.1:4410")

        # Reject unserved contract protocols at client init.
        for proto in OneSayContractProtocol:
            if not proto.served:
                with self.assertRaises(OneSayError) as ctx:
                    OneSayControlClient(contract_protocol=proto)
                self.assertEqual(ctx.exception.error_type, "sdk.invalid_input")

        transport = _RecordingTransport(lambda _req: OneSayHTTPResponse(status_code=200, body=b'{"data":{}}'))
        client_v6 = OneSayControlClient(
            bearer_token="short-lived-user-token",
            transport=transport,
            contract_protocol=OneSayContractProtocol.V6,
        )

        # 1. Non-declaration operations NEVER send OneSay-Registry-Digest.
        client_v6.execute_raw(
            OneSayOperationId.GET_RTC_CONNECTION,
            path_params={"connection_id": "conn_00000000000000000000000000"},
        )
        client_v6.execute_raw(
            OneSayOperationId.REVOKE_RTC_CONNECTION,
            path_params={"connection_id": "conn_00000000000000000000000000"},
            body_data=b"{}",
        )
        client_v6.execute_raw(OneSayOperationId.GET_CURRENT_USER)

        # 2. Pairing operations are defined in contract protocol 7. While protocol 7 is unserved they NEVER auto-attach
        #    OneSay-Registry-Digest; once it is served they carry the client's declared digest, as every served operation
        #    that admits the declaration does.
        pairing_start = len(transport.requests)
        client_v6.execute_raw(OneSayOperationId.LOOKUP_DEVICE_PAIRING_SESSION, query={"user_code": "AB0119"})
        client_v6.execute_raw(OneSayOperationId.CLAIM_DEVICE_PAIRING_SESSION, body_data=b'{"user_code":"AB0119"}')
        client_v6.execute_raw(OneSayOperationId.LIST_MY_DEVICES)
        pairing_requests = transport.requests[pairing_start:]
        expected_pairing_digest = OneSayContractProtocol.V6.digest if OneSayContractProtocol.V7.served else None
        for req in pairing_requests:
            self.assertEqual(req.headers.get(REGISTRY_DIGEST_HEADER), expected_pairing_digest, f"Pairing digest on {req.url}")

        # 3. Device-principal operations NEVER send OneSay-Registry-Digest.
        client_v6.execute_raw(
            OneSayOperationId.GET_OWN_DEVICE_CONFIGURATION,
            path_params={"device_id": "dev_00000000000000000000000000"},
        )
        client_v6.execute_raw(
            OneSayOperationId.PUBLISH_DEVICE_RPC_METHODS,
            path_params={"device_id": "dev_00000000000000000000000000"},
            body_data=b"{}",
        )
        client_v6.execute_raw(
            OneSayOperationId.START_DEVICE_AGENT_CALL,
            path_params={"device_id": "dev_00000000000000000000000000"},
            body_data=json.dumps(DeviceAgentCallStartRequest(agent_profile="call").to_dict()).encode("utf-8"),
        )

        # 4. Anonymous joinAgentCall NEVER sends Authorization and does not auto-attach digest without consent.
        client_v6.execute_raw(OneSayOperationId.JOIN_AGENT_CALL, body_data=b"{}")

        self.assertEqual(len(transport.requests), 10)
        for req in transport.requests[:pairing_start] + transport.requests[pairing_start + len(pairing_requests):]:
            self.assertNotIn(REGISTRY_DIGEST_HEADER, req.headers, f"Unexpected digest header on {req.url}")
        self.assertNotIn("Authorization", transport.requests[-1].headers)

        # 4b. getRTCMediaKeys admits OneSay-Registry-Digest (Protocol 7 generation view declaration).
        client_v6.execute_raw(
            OneSayOperationId.GET_RTC_MEDIA_KEYS,
            path_params={"connection_id": "conn_00000000000000000000000000"},
        )
        self.assertEqual(
            transport.requests[-1].headers.get(REGISTRY_DIGEST_HEADER),
            OneSayContractProtocol.V6.digest,
        )

        # 5. Explicit registry_digest override fails fast on non-declaration & device-principal ops.
        with self.assertRaises(OneSayError):
            client_v6.execute_raw(
                OneSayOperationId.GET_RTC_CONNECTION,
                path_params={"connection_id": "conn_00000000000000000000000000"},
                registry_digest=OneSayContractProtocol.V6.digest,
            )
        with self.assertRaises(OneSayError):
            client_v6.execute_raw(
                OneSayOperationId.START_DEVICE_AGENT_CALL,
                path_params={"device_id": "dev_00000000000000000000000000"},
                body_data=b"{}",
                registry_digest=OneSayContractProtocol.V6.digest,
            )

        # 5b. Per-call explicit registry_digest / protocol_digest MUST reject unserved protocols (e.g. V1..V4, V7).
        for unserved_proto in (p for p in OneSayContractProtocol if not p.served):
            with self.assertRaises(OneSayError) as unserved_err:
                client_v6.execute_raw(
                    OneSayOperationId.CREATE_RTC_CONNECTION,
                    body_data=b"{}",
                    registry_digest=unserved_proto.digest,
                )
            self.assertEqual(unserved_err.exception.error_type, "sdk.invalid_input")
            with self.assertRaises(OneSayError) as unserved_consent_err:
                client_v6.withdraw_visitor_content_consent(
                    VisitorConsentWithdrawRequest(join_secret="j" * 43, rejoin_secret="k" * 43),
                    protocol_digest=unserved_proto.digest,
                )
            self.assertEqual(unserved_consent_err.exception.error_type, "sdk.invalid_input")

        # 5c. HTTP 204 No Content empty body returns None cleanly when response_model is None.
        no_content_transport = _RecordingTransport(lambda _req: OneSayHTTPResponse(status_code=204, body=b""))
        no_content_client = OneSayControlClient(bearer_token="short-lived-user-token", transport=no_content_transport)
        sync_204 = no_content_client.execute(OneSayOperationId.GET_CURRENT_USER)
        self.assertEqual(sync_204.status_code, 204)
        self.assertIsNone(sync_204.value)
        async_204 = await no_content_client.aexecute(OneSayOperationId.GET_CURRENT_USER)
        self.assertEqual(async_204.status_code, 204)
        self.assertIsNone(async_204.value)

        # 6. Served declaration-accepting non-anonymous operation attaches digest, delegation, and idempotency key.
        client_v6.execute_raw(
            OneSayOperationId.CREATE_RTC_CONNECTION,
            body_data=b"{}",
            delegation_id="dlg_00000000000000000000000000",
        )
        rtc_req = transport.requests[-1]
        self.assertEqual(rtc_req.headers[REGISTRY_DIGEST_HEADER], OneSayContractProtocol.V6.digest)
        self.assertEqual(rtc_req.headers[DELEGATION_ID_HEADER], "dlg_00000000000000000000000000")
        self.assertIn(IDEMPOTENCY_KEY_HEADER, rtc_req.headers)
        self.assertEqual(rtc_req.headers["Authorization"], "Bearer short-lived-user-token")

        # 7. Anonymous visitor consent withdraw sends zero Authorization and zero notice_version.
        consent_transport = _RecordingTransport(
            lambda _req: OneSayHTTPResponse(
                status_code=200,
                headers={REQUEST_ID_HEADER: "req_withdraw_01"},
                body=json.dumps(
                    {
                        "data": {
                            "visitor_content_consent_id": "vcc_00000000000000000000000000",
                            "room_id": "room_00000000000000000000000000",
                            "purpose": "conversation.content_delivery",
                            "state": "withdrawn",
                            "consent_epoch": 2,
                            "updated_at": "2026-12-08T13:00:00Z",
                        }
                    }
                ).encode("utf-8"),
            )
        )
        guest_client = OneSayControlClient(transport=consent_transport)
        withdraw_resp = await guest_client.awithdraw_visitor_content_consent(
            VisitorConsentWithdrawRequest(join_secret="j" * 43, rejoin_secret="k" * 43),
            idempotency_key="withdraw0001",
        )
        self.assertEqual(withdraw_resp.value.consent_epoch, 2)
        sent = consent_transport.requests[0]
        self.assertNotIn("Authorization", sent.headers)
        self.assertEqual(sent.headers[REGISTRY_DIGEST_HEADER], OneSayContractProtocol.V6.digest)
        self.assertNotIn(b"notice_version", sent.body or b"")

    async def test_urllib_transport_loopback_streaming_caps_and_redirect_refusal(self) -> None:
        _LoopbackHandler.visited_paths = []
        # Blocking work runs off the event loop, as the async client runs send(): IsolatedAsyncioTestCase runs in asyncio
        # debug mode, which logs any loop step over 100 ms. The server's bind looks its host name up, the transport's
        # construction loads the system certificate store (ssl.create_default_context(), 0.1-0.5 s on Windows) and send()
        # waits on the network.
        server = await asyncio.to_thread(ThreadingHTTPServer, ("127.0.0.1", 0), _LoopbackHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            transport = await asyncio.to_thread(UrllibOneSayTransport, proxies={})
            base = f"http://127.0.0.1:{port}"

            async def send(request: OneSayHTTPRequest) -> OneSayHTTPResponse:
                return await asyncio.to_thread(transport.send, request)

            # 0. Transport opener MUST NOT register FileHandler, FTPHandler, DataHandler, or HTTPCookieProcessor,
            #    and send() MUST reject non-HTTP/HTTPS schemes such as file://, ftp://, and data:.
            forbidden_handlers = (
                urllib.request.FileHandler,
                urllib.request.FTPHandler,
                urllib.request.DataHandler,
                urllib.request.HTTPCookieProcessor,
            )
            for handler in transport._opener.handlers:
                self.assertNotIsInstance(handler, forbidden_handlers)
            for bad_scheme_url in ("file:///etc/passwd", "ftp://api.example.invalid/x", "data:text/plain,hello"):
                with self.assertRaises(OneSayError) as scheme_ctx:
                    await send(OneSayHTTPRequest(method=OneSayHttpMethod.GET, url=bad_scheme_url))
                self.assertEqual(scheme_ctx.exception.error_type, "sdk.invalid_input")

            # 1. Valid response with X-OneSay-Request-ID.
            ok_resp = await send(
                OneSayHTTPRequest(
                    method=OneSayHttpMethod.GET,
                    url=f"{base}/v1/ok",
                    max_response_bytes=64,
                )
            )
            self.assertEqual(ok_resp.status_code, 200)
            self.assertEqual(ok_resp.request_id, "req_loopback_01")
            self.assertEqual(ok_resp.body, b'{"ok":true}')

            # 2. Oversized declared Content-Length fails with sdk.response_too_large.
            with self.assertRaises(OneSayError) as ctx_cl:
                await send(
                    OneSayHTTPRequest(
                        method=OneSayHttpMethod.GET,
                        url=f"{base}/v1/oversized-cl",
                        max_response_bytes=64,
                    )
                )
            self.assertEqual(ctx_cl.exception.error_type, "sdk.response_too_large")
            self.assertEqual(ctx_cl.exception.request_id, "req_oversized_cl")

            # 3. Oversized chunked stream without Content-Length fails at chunk boundary.
            with self.assertRaises(OneSayError) as ctx_chunk:
                await send(
                    OneSayHTTPRequest(
                        method=OneSayHttpMethod.GET,
                        url=f"{base}/v1/oversized-chunked",
                        max_response_bytes=64,
                    )
                )
            self.assertEqual(ctx_chunk.exception.error_type, "sdk.response_too_large")
            self.assertEqual(ctx_chunk.exception.request_id, "req_oversized_chunked")

            # 4. HTTP 302 redirect is refused and Location target is NEVER visited.
            redirect_resp = await send(
                OneSayHTTPRequest(
                    method=OneSayHttpMethod.GET,
                    url=f"{base}/v1/redirect",
                    max_response_bytes=64,
                )
            )
            self.assertEqual(redirect_resp.status_code, 302)
            self.assertNotIn("/v1/redirect-target", _LoopbackHandler.visited_paths)

            # 5. End-to-end async OneSayControlClient over real loopback HTTP server.
            env = OneSayEnvironment.custom(base)
            client = OneSayControlClient(
                environment=env,
                bearer_token="short-lived-loopback-jwt",
                transport=transport,
            )
            conn = await client.aget_rtc_connection("conn_00000000000000000000000000")
            self.assertEqual(conn.value.connection_id, "conn_00000000000000000000000000")
            self.assertEqual(conn.value.state, "active")
            self.assertEqual(conn.status_code, 200)
        finally:
            await asyncio.to_thread(server.shutdown)
            server.server_close()
            thread.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
