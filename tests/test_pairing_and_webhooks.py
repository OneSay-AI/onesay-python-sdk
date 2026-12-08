"""Unit tests for RFC 8628 hardware companion pairing and HMAC-SHA256 webhook verification."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import base64
import json
from pathlib import Path
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from onesay.control import (  # noqa: E402
    DevicePairingConfirmRequest,
    OneSayControlClient,
    OneSayError,
    OneSayErrorCode,
    OneSayHTTPRequest,
    OneSayHTTPResponse,
    REQUEST_ID_HEADER,
    aclaim_device_pairing,
    alist_my_devices,
    alookup_device_pairing,
    assert_no_forbidden_secret_fields,
    assert_valid_webhook_signature,
    claim_device_pairing,
    format_pairing_user_code,
    list_my_devices,
    lookup_device_pairing,
    normalize_pairing_user_code,
    parse_pairing_qr_url,
    parse_webhook_event,
    sign_standard_webhook,
    sign_webhook_payload,
    verify_standard_webhook_signature,
    verify_webhook_headers,
    verify_webhook_signature,
)


class _RecordingTransport:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.requests: list[OneSayHTTPRequest] = []

    def send(self, request: OneSayHTTPRequest) -> OneSayHTTPResponse:
        self.requests.append(request)
        return self._handler(request)


class PairingAndWebhookTests(unittest.IsolatedAsyncioTestCase):
    def test_crockford_base32_and_qr_url_parsing(self) -> None:
        self.assertEqual(normalize_pairing_user_code("ab-o i\u00b7l9"), "AB0119")
        self.assertEqual(format_pairing_user_code("ab0119"), "AB0-119")

        for bad_code in ("ABU123", "abu123", "ABC12", "ABC1234", "ABC12!", "AB\u4e2d123"):
            with self.assertRaises(OneSayError) as ctx:
                normalize_pairing_user_code(bad_code)
            self.assertEqual(ctx.exception.code, OneSayErrorCode.PAIRING_CODE_INVALID)

        qr_pair = parse_pairing_qr_url("https://portal.example.invalid/pair?code=ab-o1l9")
        self.assertEqual(qr_pair.host, "portal.example.invalid")
        self.assertEqual(qr_pair.path, "/pair")
        self.assertEqual(qr_pair.user_code, "AB0119")
        self.assertEqual(qr_pair.formatted_user_code, "AB0-119")

        qr_cloud = parse_pairing_qr_url("https://portal.example.invalid/cloud/pair/?user_code=ab-o1l9")
        self.assertEqual(qr_cloud.path, "/cloud/pair")
        self.assertEqual(qr_cloud.user_code, "AB0119")

        qr_loopback = parse_pairing_qr_url("http://127.0.0.1:4410/pair?code=AB0119")
        self.assertEqual(qr_loopback.host, "127.0.0.1")

        # Trailing-dot FQDN normalization works consistently for loopback and allowed_hosts.
        qr_loopback_dot = parse_pairing_qr_url("http://localhost.:4410/pair?code=AB0119")
        self.assertEqual(qr_loopback_dot.host, "localhost")
        qr_allowed_dot = parse_pairing_qr_url(
            "https://portal.example.invalid./pair?code=AB0119",
            allowed_hosts=["portal.example.invalid"],
        )
        self.assertEqual(qr_allowed_dot.host, "portal.example.invalid")

        # Host pinning succeeds on match and fails on mismatch.
        parse_pairing_qr_url("https://portal.example.invalid/pair?code=AB0119", allowed_hosts=["portal.example.invalid"])
        with self.assertRaises(OneSayError):
            parse_pairing_qr_url("https://other.example.invalid/pair?code=AB0119", allowed_hosts=["portal.example.invalid"])

        # Anti-smuggling: reject duplicate code, duplicate user_code, mixed code+user_code, creds, bad scheme/path.
        legacy_qr = "https://portal." + "onesay" + "." + "io/pair?code=AB0119"
        for bad_url in (
            "https://portal.example.invalid/pair?code=AB0119&code=CD2345",
            "https://portal.example.invalid/pair?user_code=AB0119&user_code=CD2345",
            "https://portal.example.invalid/pair?code=AB0119&user_code=CD2345",
            "https://portal.example.invalid/pair?code=",
            "https://user:pass@portal.example.invalid/pair?code=AB0119",
            "http://portal.example.invalid/pair?code=AB0119",
            "https://portal.example.invalid/other?code=AB0119",
            "https://portal.example.invalid/pair?code=AB0119\n",
            legacy_qr,
        ):
            with self.assertRaises(OneSayError, msg=f"Expected rejection for {bad_url!r}") as ctx:
                parse_pairing_qr_url(bad_url)
            self.assertEqual(ctx.exception.code, OneSayErrorCode.PAIRING_CODE_INVALID)

    async def test_pairing_lookup_claim_list_and_zero_secret_guard(self) -> None:
        sample_device = {
            "id": "dev_00000000000000000000000000",
            "project_id": "prj_00000000000000000000000000",
            "environment_id": "penv_00000000000000000000000000",
            "application_id": "app_00000000000000000000000000",
            "name": "Desk Companion",
            "model": "mosaico",
            "status": "active",
            "firmware_version": "0.1.14",
            "sdk_version": "0.1.11",
            "metadata": {},
            "created_at": "2026-12-08T12:00:00Z",
            "updated_at": "2026-12-08T12:00:00Z",
        }

        lookup_body = json.dumps(
            {
                "data": {
                    "session_id": "pair_00000000000000000000000000",
                    "status": "pending",
                    "board_family": "esp32s3",
                    "hardware_short_id": "A1B2C3",
                    "model": "mosaico",
                    "ownership_state": "unclaimed",
                    "expires_at": "2026-12-08T13:00:00Z",
                    "workspaces": [
                        {
                            "organization_id": "org_00000000000000000000000000",
                            "organization_name": "Default Org",
                            "is_personal": True,
                            "project_id": "prj_00000000000000000000000000",
                            "project_name": "Default Project",
                            "environment_id": "penv_00000000000000000000000000",
                            "environment_kind": "production",
                        }
                    ],
                }
            }
        ).encode("utf-8")

        claim_body = json.dumps(
            {
                "data": {
                    "session_id": "pair_00000000000000000000000000",
                    "status": "claimed",
                    "device": sample_device,
                    "organization_id": "org_00000000000000000000000000",
                    "project_id": "prj_00000000000000000000000000",
                    "environment_id": "penv_00000000000000000000000000",
                    "application_id": "app_00000000000000000000000000",
                    "reused_existing_device": False,
                    "standing_consent_required": False,
                }
            }
        ).encode("utf-8")

        devices_body = json.dumps(
            {
                "data": [
                    {
                        "device": sample_device,
                        "organization_id": "org_00000000000000000000000000",
                        "organization_name": "Default Org",
                        "project_name": "Default Project",
                        "environment_kind": "production",
                        "is_personal_workspace": True,
                    }
                ]
            }
        ).encode("utf-8")

        def _handler(req: OneSayHTTPRequest) -> OneSayHTTPResponse:
            if "/device-pairings/lookup" in req.url:
                return OneSayHTTPResponse(status_code=200, headers={REQUEST_ID_HEADER: "req_p1"}, body=lookup_body)
            if "/device-pairings/claim" in req.url:
                return OneSayHTTPResponse(status_code=200, headers={REQUEST_ID_HEADER: "req_p2"}, body=claim_body)
            if "/me/devices" in req.url:
                return OneSayHTTPResponse(status_code=200, headers={REQUEST_ID_HEADER: "req_p3"}, body=devices_body)
            return OneSayHTTPResponse(status_code=404)

        transport = _RecordingTransport(_handler)
        client = OneSayControlClient(bearer_token="short-lived-user-token", transport=transport)

        lookup_sync = lookup_device_pairing(client, "ab-o1l9")
        self.assertEqual(lookup_sync.value.hardware_short_id, "A1B2C3")
        self.assertIn("user_code=AB0119", transport.requests[0].url)

        claim_sync = claim_device_pairing(
            client,
            DevicePairingConfirmRequest(user_code="ab-o1l9", workspace_mode="personal_default"),
        )
        self.assertEqual(claim_sync.value.device.id, "dev_00000000000000000000000000")
        claim_body_sent = json.loads((transport.requests[1].body or b"{}").decode("utf-8"))
        self.assertEqual(claim_body_sent["user_code"], "AB0119")

        devices_sync = list_my_devices(client)
        self.assertEqual(len(devices_sync.value), 1)

        # Async wrappers.
        lookup_async = await alookup_device_pairing(client, "AB0-119")
        self.assertEqual(lookup_async.value.status, "pending")
        claim_async = await aclaim_device_pairing(
            client,
            DevicePairingConfirmRequest(user_code="AB0-119", workspace_mode="personal_default"),
        )
        self.assertEqual(claim_async.value.status, "claimed")
        devices_async = await alist_my_devices(client, include_revoked=True)
        self.assertEqual(len(devices_async.value), 1)
        self.assertIn("include_revoked=true", transport.requests[-1].url)

        # Zero-secret wire guard rejects forbidden secret fields anywhere in nested payload.
        for bad_field in ("device_secret", "device_code", "provisioning_code", "secret_hash"):
            bad_payload = json.dumps({"data": {"nested": {bad_field: "never-expose"}}}).encode("utf-8")
            with self.assertRaises(OneSayError) as ctx:
                assert_no_forbidden_secret_fields(bad_payload)
            self.assertEqual(ctx.exception.error_type, "sdk.pairing_secret_violation")

    def test_webhook_hmac_sha256_and_replay_window(self) -> None:
        secret = "test-webhook-signing-secret"
        old_secret = "test-webhook-old-secret"
        payload = json.dumps(
            {
                "event_id": "evt_00000000000000000000000000",
                "event_type": "agent.session.ended",
                "schema_version": "1",
                "occurred_at": "2026-12-08T12:00:00Z",
                "data": {"end_reason": "client_closed", "duration_ms": 12000},
            }
        ).encode("utf-8")

        # 1. Payload-only sha256=<hex> signature.
        sig_no_ts = sign_webhook_payload(payload, secret)
        self.assertTrue(sig_no_ts.startswith("sha256="))
        self.assertTrue(verify_webhook_signature(payload, sig_no_ts, secret))
        self.assertFalse(verify_webhook_signature(payload + b" ", sig_no_ts, secret))
        self.assertFalse(verify_webhook_signature(payload, "sha256=" + ("0" * 64), secret))
        assert_valid_webhook_signature(payload, sig_no_ts, secret)

        # 2. Timestamped sha256=<hex> signature with deterministic injected `now` replay window.
        ts = 1_796_731_200
        sig_ts = sign_webhook_payload(payload, secret, timestamp=ts)
        self.assertTrue(
            verify_webhook_signature(payload, sig_ts, secret, timestamp=ts, tolerance_seconds=300, now=ts + 120)
        )
        self.assertTrue(
            verify_webhook_signature(payload, sig_ts, secret, timestamp=ts, tolerance_seconds=300, now=lambda: ts - 299)
        )
        # Outside replay window (past or future) must fail.
        self.assertFalse(
            verify_webhook_signature(payload, sig_ts, secret, timestamp=ts, tolerance_seconds=300, now=ts + 301)
        )
        self.assertFalse(
            verify_webhook_signature(payload, sig_ts, secret, timestamp=ts, tolerance_seconds=300, now=ts - 301)
        )
        with self.assertRaises(OneSayError) as ctx:
            assert_valid_webhook_signature(payload, sig_ts, secret, timestamp=ts, tolerance_seconds=300, now=ts + 600)
        self.assertEqual(ctx.exception.error_type, "sdk.webhook_signature_invalid")

        # 3. Dual-secret rotation list + header verification.
        sig_old = sign_webhook_payload(payload, old_secret, timestamp=ts)
        self.assertTrue(
            verify_webhook_headers(
                payload,
                {"X-OneSay-Signature": f"{sig_old}, {sig_ts}", "X-OneSay-Timestamp": str(ts)},
                [old_secret, secret],
                tolerance_seconds=300,
                now=ts + 10,
            )
        )

        # 4. Standard Webhooks (whsec_ + v1,<base64>) verification.
        wh_secret = "whsec_" + base64.b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii")
        wh_sig = sign_standard_webhook(payload, wh_secret, webhook_id="msg_001", timestamp=ts)
        self.assertTrue(
            verify_standard_webhook_signature(
                payload,
                webhook_id="msg_001",
                timestamp=ts,
                signature=wh_sig,
                secret=wh_secret,
                tolerance_seconds=300,
                now=ts + 30,
            )
        )
        self.assertTrue(
            verify_webhook_headers(
                payload,
                {"webhook-id": "msg_001", "webhook-timestamp": str(ts), "webhook-signature": wh_sig},
                wh_secret,
                tolerance_seconds=300,
                now=ts + 30,
            )
        )
        self.assertFalse(
            verify_standard_webhook_signature(
                payload,
                webhook_id="msg_001",
                timestamp=ts,
                signature=wh_sig,
                secret=wh_secret,
                tolerance_seconds=300,
                now=ts + 500,
            )
        )

        # 4b. Strict fail-closed boundaries:
        # - Empty X-OneSay-Timestamp header present MUST fail (never silently skip timestamp check).
        self.assertFalse(
            verify_webhook_headers(
                payload,
                {"X-OneSay-Signature": sig_no_ts, "X-OneSay-Timestamp": ""},
                secret,
                tolerance_seconds=300,
                now=ts,
            )
        )
        # - Incomplete Standard Webhooks header set MUST fail.
        self.assertFalse(
            verify_webhook_headers(
                payload,
                {"webhook-id": "msg_001", "webhook-signature": wh_sig},
                wh_secret,
                tolerance_seconds=300,
                now=ts,
            )
        )
        # - Invalid secret types (None, int) MUST return False without raising TypeError.
        self.assertFalse(
            verify_standard_webhook_signature(
                payload,
                webhook_id="msg_001",
                timestamp=ts,
                signature=wh_sig,
                secret=None,  # type: ignore[arg-type]
                now=ts,
            )
        )
        self.assertFalse(
            verify_standard_webhook_signature(
                payload,
                webhook_id="msg_001",
                timestamp=ts,
                signature=wh_sig,
                secret=12345,  # type: ignore[arg-type]
                now=ts,
            )
        )
        # - Malformed Base64 whsec_* secret MUST fail closed (never fall back to plaintext).
        bad_whsec = "whsec_not!valid!base64"
        with self.assertRaises(OneSayError):
            sign_standard_webhook(payload, bad_whsec, webhook_id="msg_001", timestamp=ts)
        self.assertFalse(
            verify_standard_webhook_signature(
                payload,
                webhook_id="msg_001",
                timestamp=ts,
                signature=wh_sig,
                secret=bad_whsec,
                now=ts,
            )
        )

        # 5. Event envelope parsing.
        parsed = parse_webhook_event(payload)
        self.assertEqual(parsed["event_type"], "agent.session.ended")
        with self.assertRaises(OneSayError):
            parse_webhook_event(b'{"event_type":"missing_fields"}')


if __name__ == "__main__":
    unittest.main()
