# Quickstart: AI Agent calls, webhooks, and hardware pairing in Python

[English](QUICKSTART.md) | [简体中文](QUICKSTART.zh-CN.md)

Connect a Python 3.10+ application or backend worker to a OneSay AI Agent call using unmodified `livekit.rtc.Room`, observe and update visitor content consent, verify inbound HMAC-SHA256 webhooks, and pair OneSay hardware via RFC 8628 QR codes.

## Prerequisites

- Python 3.10 or later.
- A OneSay account and project. Defaults to `OneSayEnvironment.PRODUCTION` (`https://api.onesay.com`); pass `OneSayEnvironment.custom(url)` for another regional node.
- For guest AI Agent calls: a 43-character `join_secret` minted by your backend or Agent Call Link.
- For authenticated Room calls and hardware pairing: a short-lived user bearer token returned by your `token_provider` (never an `osp_*` server API key in client apps).
- For trusted backend server automation: a server `osp_*` API key passed to `OneSayServerClient`.

## 1. Install the SDK

```bash
# Core Control API, webhooks, hardware pairing, and TokenSource (zero external dependencies):
pip install "onesay-sdk @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.2.1"

# With upstream LiveKit Python SDK for live WebRTC Room connections:
pip install "onesay-sdk[rtc] @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.2.1"
```

## 2. Join a guest AI Agent call with stock `livekit.rtc.Room`

Create a stock `livekit.rtc.Room()` directly and connect it with `connect_livekit_room`:

```python
import asyncio
from livekit import rtc as livekit_rtc
from onesay.control import OneSayEnvironment
from onesay.rtc import (
    OneSayConsentStateMachine,
    OneSayTokenSource,
    attach_consent_observer,
    connect_livekit_room,
    grant_visitor_consent,
    withdraw_visitor_consent,
)

async def run_call(join_secret: str) -> None:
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

        # Grant or withdraw visitor content consent via in-memory seat secrets:
        await grant_visitor_consent(token_source, notice_version="v1", state_machine=consent)
        await withdraw_visitor_consent(token_source, state_machine=consent)
    finally:
        observer.detach()
        await room.disconnect()
        token_source.clear_secrets()
```

`OneSayTokenSource` requests pre-join credentials from `POST /v1/agent-calls/join`, caches `rejoin_secret` solely in memory for reconnects, and `connect_livekit_room` passes `(server_url, participant_token)` directly to `room.connect(...)` before clearing the token reference. All upstream audio tracks, video tracks, data tracks, streams, and RPC APIs on `room` remain directly accessible.

## 3. Authenticated Room admission (with HTTP 202 polling)

```python
from livekit import rtc as livekit_rtc
from onesay.control import OneSayControlClient, OneSayEnvironment
from onesay.rtc import OneSayTokenSource, connect_livekit_room, fetch_call_end_reason

control = OneSayControlClient(
    environment=OneSayEnvironment.PRODUCTION,
    token_provider=fetch_short_lived_user_token,
)
token_source = OneSayTokenSource.authenticated(
    control,
    room_id=room_id,
    app_session_id=app_session_id,
)

room = livekit_rtc.Room()
await connect_livekit_room(room, token_source)

# After room disconnects, diagnose the OneSay business end_reason:
end_info = await fetch_call_end_reason(token_source=token_source)
```

`OneSayTokenSource` automatically retries HTTP `202 Accepted` Room preparation responses with bounded `<idempotency_key>:ready-<n>` keys.

## 4. Trusted backend calls and HMAC-SHA256 webhook verification

```python
from onesay.control import (
    OneSayEnvironment,
    OneSayServerClient,
    assert_valid_webhook_signature,
    parse_webhook_event,
)

server = OneSayServerClient(
    environment=OneSayEnvironment.PRODUCTION,
    api_key=server_api_key,
)

assert_valid_webhook_signature(
    raw_body_bytes,
    signature=request_headers["X-OneSay-Signature"],
    secret=webhook_signing_secret,
    timestamp=request_headers["X-OneSay-Timestamp"],
    tolerance_seconds=300,
)
event = parse_webhook_event(raw_body_bytes)
```

For Standard Webhooks headers (`webhook-id`, `webhook-timestamp`, `webhook-signature`), call `verify_webhook_headers(raw_body_bytes, request_headers, webhook_signing_secret)`.

## 5. Hardware companion QR pairing (RFC 8628)

```python
from onesay.control import (
    DevicePairingConfirmRequest,
    OneSayControlClient,
    OneSayEnvironment,
    parse_pairing_qr_url,
)

parsed = parse_pairing_qr_url(scanned_url)
control = OneSayControlClient(
    environment=OneSayEnvironment.PRODUCTION,
    token_provider=fetch_short_lived_user_token,
)
preview = control.lookup_device_pairing(parsed.user_code)
claimed = control.claim_device_pairing(
    DevicePairingConfirmRequest(
        user_code=parsed.user_code,
        workspace_mode="personal_default",
    )
)
devices = control.list_my_devices()
```

## 6. End-to-end encrypted media (E2EE)

For a Room connection created with `media_encryption="e2ee"`, OneSay issues a 32-byte media key for each participant, and `OneSayMediaKeyController` installs them into upstream LiveKit through `room.e2ee_manager.key_provider.set_key(...)`:

```python
from livekit import rtc as livekit_rtc
from onesay.control import OneSayError
from onesay.rtc import (
    LiveKitKeyProviderSink,
    OneSayMediaKeyController,
    OneSayTokenSource,
    attach_media_key_controller,
    connect_livekit_room,
    create_livekit_e2ee_options,
)

token_source = OneSayTokenSource.authenticated(
    control,
    room_id=room_id,
    app_session_id=app_session_id,
    media_encryption="e2ee",
)
room = livekit_rtc.Room()
await connect_livekit_room(
    room,
    token_source,
    options=livekit_rtc.RoomOptions(e2ee=create_livekit_e2ee_options()),  # media only
)
admission = token_source.last_admission
keys = OneSayMediaKeyController.from_control(
    control=control,
    connection_id=admission.connection_id,
    room_id=admission.room_id,
    connection_generation=admission.connection_generation,
    sink=LiveKitKeyProviderSink.from_e2ee_manager(room.e2ee_manager),
    local_identity=lambda: room.local_participant.identity,
    failed=lambda error: print("media keys unavailable:", error.raw_code),
)
media_keys = attach_media_key_controller(room, keys)  # listen before the first read, no await in between
try:
    await keys.refresh()  # install keys before publishing any local track
except OneSayError:
    media_keys.detach()
    keys.dispose()
    await room.disconnect()  # no keys: leave the call
    raise
# Publish the microphone with the stock livekit.rtc API from here.
```

`create_livekit_e2ee_options()` selects HKDF frame-key derivation (`KeyDerivationFunction.HKDF`, `livekit>=1.1.6`) with upstream's default ratchet salt, so every participant derives the same frame keys as the JavaScript, Swift, Go and C++ SDKs. `RoomOptions(e2ee=...)` encrypts audio and video only, like the JavaScript SDK; upstream marks it deprecated (`Room.connect` emits a `DeprecationWarning`), and its replacement `encryption` also encrypts data packets, which not every OneSay participant can read.

How the keys stay current:

- Attach the controller right after `connect_livekit_room` returns, with no `await` in between, and only then call `refresh()`. Rotation notices and tracks that arrive during that first read then reach the controller instead of being lost.
- Keys are fetched once when the call joins. The SDK never polls, and keys never expire on the client.
- When a member leaves, loses subscribe permission or a new publisher joins, the LiveKit server sends a rotation notice as reliable data on topic `onesay.e2ee.rotate`. It has no sender participant and carries no key bytes. The controller then makes one `getRTCMediaKeys` call; the same topic sent by another participant is ignored.
- An encryption failure (`e2ee_state_changed`), a track from an unknown publisher (`track_subscribed`) or a reconnect (`reconnected`) also triggers one refresh. When it brings no new key, later attempts wait 1, 2, 4, 8 and 16 seconds and then stop.
- A failed background refresh keeps the installed keys and never drops the call; after the retries it calls `failed` once.
- Keys of other publishers are installed before the local sender's key, and local tracks published later use the sender's active key index. The sender's key counts as installed only after its key index is activated, so a refresh after a failed activation installs and activates it again.

## Troubleshooting

| Error / symptom | Meaning and action |
| --- | --- |
| `sdk.forbidden_server_credential` | An `osp_*` key was passed to `OneSayControlClient` — supply a short-lived user/device token, or switch to `OneSayServerClient` on trusted backends |
| `grant_missing` (403) or `room_closed` (409) | Admission was refused or the Room closed — obtain fresh authorization instead of retrying |
| `pairing_code_invalid` (400) or `pairing_session_expired` (410) | The 6-character pairing code is malformed or expired — restart pairing on the device |
| `sdk.webhook_signature_invalid` | HMAC-SHA256 mismatch or timestamp fell outside `tolerance_seconds` — verify raw unparsed body bytes and signing secret |
| `sdk.request_cancelled` after `clear_secrets()` | Expected — allocate a fresh `OneSayTokenSource` for each new call |
| `sdk.rtc_encryption` from `refresh()` | The media key response was refused or did not validate — disconnect and join again; no key was installed from it |

## Next

- [Quickstart example script](../examples/voice_agent_quickstart.py)
- [OneSay Developer Portal & API Reference](https://developers.onesay.com)
- [OneSay Swift SDK](https://github.com/OneSay-AI/onesay-swift-sdk)
- [OneSay Android SDK](https://github.com/OneSay-AI/onesay-android-sdk)
