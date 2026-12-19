<picture><source media="(prefers-color-scheme: dark) and (max-width: 600px)" srcset="assets/banner-dark-640.png"><source media="(prefers-color-scheme: light) and (max-width: 600px)" srcset="assets/banner-light-640.png"><source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark-1280.png"><img alt="OneSay Python SDK: realtime voice and Control API for Python apps and backends" src="assets/banner-light-1280.png" width="100%"></picture>

# OneSay Python SDK

Add OneSay Control API workflows, constant-time webhook verification, RFC 8628 hardware pairing, and LiveKit-native realtime voice calls to Python 3.10+ applications and backend services: OpenAPI-generated Control contracts with zero external runtime dependencies in core, plus transparent pre-join `OneSayTokenSource` composition with unmodified upstream [`livekit/python-sdks`](https://github.com/livekit/python-sdks) (`livekit.rtc.Room`).

**Preview** · Python 3.10+ · Zero-dependency core + optional `[rtc]` extra (`livekit>=1.1.6`) · [English](README.md) | [简体中文](README.zh-CN.md)

> APIs may change while this SDK is in preview.

## Features

| Capability | Summary |
| --- | --- |
| LiveKit-native composition | `OneSayTokenSource` and `connect_livekit_room(room, token_source)` work directly with caller-owned upstream `livekit.rtc.Room()` instances without wrapping or hiding native media, text stream, byte stream, or RPC APIs |
| Pre-join admission modes | Guest call links (`POST /v1/agent-calls/join` with in-memory `rejoin_secret` rotation), authenticated Room admission (`POST /v1/rtc/connections` with HTTP 202 preparation retry), and device-initiated calls (`POST /v1/devices/{device_id}/agent-calls`) |
| Client & server isolation | `OneSayControlClient` rejects `osp_*` server API keys at initialization and on every `token_provider` call; `OneSayServerClient` explicitly supports backend `osp_*` API keys and Bearer tokens |
| Zero-dependency core | `onesay.control` and core `onesay.rtc` run strictly on Python 3.10+ standard library with bounded streaming HTTP (`1 MiB` Control / `64 KiB` RTC & Guest) and redirect refusal |
| Visitor content consent | Monotonic `(state, epoch)` `OneSayConsentStateMachine` and non-intrusive `attach_consent_observer(room, ...)` plus direct-seat `grant_visitor_consent` and `withdraw_visitor_consent` helpers |
| End-to-end encrypted media | `OneSayMediaKeyController` installs OneSay-issued per-participant media keys into upstream LiveKit's key provider when the call joins, refreshes them only on server rotation notices, reconnects or bounded self-healing (no polling), and keeps installed keys on transient errors without dropping the call |
| Hardware pairing & webhooks | RFC 8628 QR URL parser and Crockford Base32 normalization (`parse_pairing_qr_url`, `lookup_device_pairing`, `claim_device_pairing`, `list_my_devices`) plus constant-time HMAC-SHA256 webhook signature and replay-window verification (`verify_webhook_signature`, `verify_webhook_headers`) |

## Architecture

| Module | Dependencies | Purpose |
| --- | --- | --- |
| `onesay.control` | Python 3.10+ stdlib only | Generated OpenAPI operation descriptors and immutable `dataclass` DTOs, `OneSayControlClient`, `OneSayServerClient`, bounded `UrllibOneSayTransport`, canonical JSON + Consent SHA-256 helpers, `Idempotency-Key` validation, `OneSayError`, RFC 8628 hardware pairing, and HMAC-SHA256 webhook verification |
| `onesay.rtc` | Python 3.10+ stdlib + optional `livekit>=1.1.6` (`[rtc]` extra) | `OneSayTokenSource`, thin `connect_livekit_room(room, token_source)` helper, monotonic `OneSayConsentStateMachine` + `attach_consent_observer`, E2EE media keys (`OneSayMediaKeyController` + `attach_media_key_controller`), and post-disconnect `fetch_call_end_reason` diagnostics |

## Requirements

- **Python 3.10 or later** (tested on Python 3.10–3.14; zero external dependencies required for `onesay.control` and unit/conformance tests).
- **Optional upstream LiveKit Python SDK:** install the `[rtc]` extra (`livekit>=1.1.6`) when joining live WebRTC rooms via `livekit.rtc.Room`.
- **OneSay account and project.** Defaults to `OneSayEnvironment.PRODUCTION` (`https://api.onesay.com`). Pass `OneSayEnvironment.custom(url)` to target another regional node; realtime media URLs come dynamically from pre-join admission.

## Installation

Install directly from GitHub over HTTPS:

```bash
# Core Control API, webhooks, hardware pairing, and TokenSource (zero external dependencies):
pip install "onesay-sdk @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.2.1"

# With upstream LiveKit Python SDK for live WebRTC Room connections:
pip install "onesay-sdk[rtc] @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.2.1"
```

Import the package as `onesay`.

## Quick start

### Guest AI Agent call with unmodified `livekit.rtc.Room`

```python
import asyncio
from livekit import rtc as livekit_rtc
from onesay.control import OneSayEnvironment
from onesay.rtc import (
    OneSayConsentStateMachine,
    OneSayTokenSource,
    attach_consent_observer,
    connect_livekit_room,
)

async def main(join_secret: str) -> None:
    token_source = OneSayTokenSource.guest(
        join_secret=join_secret,
        display_name="Visitor",
        environment=OneSayEnvironment.PRODUCTION,
    )
    room = livekit_rtc.Room()
    consent = OneSayConsentStateMachine()
    observer = attach_consent_observer(room, state_machine=consent, token_source=token_source)
    try:
        await connect_livekit_room(room, token_source, consent_state_machine=consent)
        # All stock livekit.rtc.Room audio/video/data tracks, streams, and RPC stay directly accessible.
    finally:
        observer.detach()
        await room.disconnect()
        token_source.clear_secrets()

asyncio.run(main(join_secret))
```

### Backend Control API & Webhook verification

```python
from onesay.control import (
    OneSayEnvironment,
    OneSayServerClient,
    assert_valid_webhook_signature,
    parse_webhook_event,
)

# Trusted backend services use OneSayServerClient with a server API key:
server = OneSayServerClient(
    environment=OneSayEnvironment.PRODUCTION,
    api_key=server_api_key,
)

# Verify inbound webhook HMAC-SHA256 signatures in constant time with replay-window protection:
assert_valid_webhook_signature(
    raw_body_bytes,
    signature=request_headers["X-OneSay-Signature"],
    secret=webhook_signing_secret,
    timestamp=request_headers["X-OneSay-Timestamp"],
    tolerance_seconds=300,
)
event = parse_webhook_event(raw_body_bytes)
```

### Hardware companion QR pairing (RFC 8628)

```python
from onesay.control import (
    DevicePairingConfirmRequest,
    OneSayControlClient,
    OneSayEnvironment,
    parse_pairing_qr_url,
)

parsed = parse_pairing_qr_url(scanned_url)
client = OneSayControlClient(
    environment=OneSayEnvironment.PRODUCTION,
    token_provider=fetch_short_lived_user_token,
)

lookup = client.lookup_device_pairing(parsed.user_code)
claimed = client.claim_device_pairing(
    DevicePairingConfirmRequest(
        user_code=parsed.user_code,
        workspace_mode="personal_default",
    )
)
devices = client.list_my_devices()
```

Key notes:

- **Default environment:** Omitting `environment` (or passing `OneSayEnvironment.PRODUCTION`) targets `https://api.onesay.com`. Use `OneSayEnvironment.custom(url)` for another regional node.
- **Strict client vs server credential boundary:** Public client apps must use `OneSayControlClient` with short-lived user/device bearer tokens (`osp_*` keys are rejected at init and on every `token_provider` call). Trusted backend servers use `OneSayServerClient`.
- **Server-authoritative JWT expiry:** The SDK never compares JWT `exp` claims against the local system clock, avoiding false failures under clock skew.
- **Audio & WebRTC ownership:** OneSay never wraps `livekit.rtc.Room`, never injects outer connect timeouts over WebRTC negotiation, and never hijacks host audio libraries.

For a full walkthrough including authenticated Room admission, visitor content consent, and end-to-end encrypted media, see the [Quickstart](docs/QUICKSTART.md).

## Examples

| Example | Shows |
| --- | --- |
| [`examples/voice_agent_quickstart.py`](examples/voice_agent_quickstart.py) | Guest AI Agent call composing unmodified `livekit.rtc.Room`, `OneSayTokenSource`, `connect_livekit_room`, `attach_consent_observer`, and RFC 8628 hardware companion QR pairing |

## Documentation

- [Quickstart: AI Agent calls, webhooks, and hardware pairing in Python](docs/QUICKSTART.md)
- [Quickstart script](examples/voice_agent_quickstart.py)
- [OneSay Developer Portal & API Reference](https://developers.onesay.com)
- [Changelog](CHANGELOG.md)

## Security

Assume client code, protocols, and any connection material handled outside trusted servers can be inspected and reproduced by untrusted clients. Client-side checks grant no authority; OneSay enforces all authorization, consent, delegation, and quota checks on the server.

Never embed `osp_*` server API keys in distributed client apps, and never log real credentials, join secrets, or rejoin secrets.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Contact

- SDK questions: `sdk@onesay.com`
- Security reports: `security@onesay.com` (see [SECURITY.md](SECURITY.md))

## License

OneSay's own source code is licensed under the Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Third-party packages retain their own licenses (including `livekit/python-sdks`) and are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
