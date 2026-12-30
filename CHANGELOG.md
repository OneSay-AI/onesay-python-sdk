# Changelog

[English](CHANGELOG.md) | [简体中文](CHANGELOG.zh-CN.md)

## 0.2.2 (preview)

### Changed

- **The Quickstart's Consent example runs only when the visitor presses.** In `examples/voice_agent_quickstart.py` and `docs/QUICKSTART.md`, `g` and Enter grants content Consent and `w` and Enter withdraws it: one press sends one request, and a failure or missing answer is shown as not confirmed and never repeated by code. Without a terminal, no Consent request is sent.
- **Contract Protocols 9, 10, and 11 are listed as served.** `SERVED_CONTRACT_PROTOCOLS` is `(5, 6, 7, 8, 9, 10, 11)` and `CURRENT_CONTRACT_PROTOCOL` is `11` (the SDK default stays `5`); `listDevices` and `getDevice` now admit the protocol declaration header.
- **`DeviceSummary` adds optional `call_setup` and `last_firmware_update`.** Callers declaring Contract Protocol 11 can read `call_setup` on `listDevices` and `getDevice`.

### Fixed

- **Cancelling a join is safe.** With `livekit` below 1.4.0, cancelling `connect_livekit_room()` during the join, also through `asyncio.wait_for`, left the visitor in the Room and ended the whole process about 15 seconds later. The call now returns to you at once, the join finishes in the background and the Room is then left. Use a new `Room` for the next attempt.
- **The install hint for LiveKit's Python SDK works.** When `livekit` is missing, `create_livekit_e2ee_options()` and the quickstart script gave a command that does not work. They now say `pip install 'livekit>=1.1.6'`, the package the `[rtc]` extra installs.
- **The E2EE sample type-checks.** `last_admission` and its IDs are optional, so the Quickstart now checks them before it builds the media-key controller.

## 0.2.1 (preview)

### Changed

- **E2EE media keys without polling.** `OneSayMediaKeyController` replaces `OneSayE2EEKeyPoller`. Keys are fetched once when the call joins (`await refresh()`), then refreshed only on a server rotation notice (reliable LiveKit data on topic `onesay.e2ee.rotate` with no sender participant), a Room reconnect, or bounded self-healing after an encryption failure or a track from an unknown publisher. `attach_media_key_controller(room, controller)` feeds these from the upstream `livekit.rtc.Room` events, and `is_media_key_rotation_packet` is the server-origin filter. Attach it right after the Room connects and before the first `refresh()`: notices and tracks that arrive during that read are kept, and events before it start no read of their own. The 15-second poll loop, `start()` and `stop()`, `DEFAULT_E2EE_POLL_INTERVAL_SECONDS`, `OneSayE2EEKeyPollErrorEvent`, time-scheduled sender activation and the HKDF re-derivation option are removed: keys are installed as issued, and LiveKit derives its frame keys itself.
- **The `[rtc]` extra needs `livekit>=1.1.6`**, the first upstream release whose `KeyProviderOptions` can select the key-derivation function. `create_livekit_e2ee_options()` refuses an older `livekit` with `sdk.rtc_encryption`.
- **Media-only encryption.** The samples pass the E2EE options as `livekit.rtc.RoomOptions(e2ee=...)`, which encrypts audio and video only, like the JavaScript SDK. Upstream's `encryption` option also encrypts data packets, which not every OneSay participant can read; upstream marks `e2ee` deprecated, so `Room.connect` emits a `DeprecationWarning`.

### Fixed

- **E2EE frame keys match the other OneSay SDKs.** `create_livekit_e2ee_options()` selects HKDF (`KeyProviderOptions(key_derivation_function=KeyDerivationFunction.HKDF)`) with upstream's default ratchet salt, so each media key yields the same frame key as in the JavaScript, Swift, Go and C++ SDKs. Earlier builds left LiveKit's native default, PBKDF2, so in a mixed E2EE call this SDK and the others could not decrypt each other's media. A 0.2.1 client and a 0.2.0 client of this SDK cannot decrypt each other either: update every Python participant of an E2EE call together.
- **A failed sender activation is retried.** The sender's keys count as installed only after its key index is activated, so the next refresh after a failed activation installs and activates them again instead of skipping them.
- **Generation media keys are installed.** For contract protocol 7 and later, `getRTCMediaKeys` returns one `current_key` per publisher (`key_model: "generation"`) and no `keys` list. The SDK installed nothing from such a response and still reported success. It now installs each receiver's and the sender's `current_key` at ring slot `key_generation % 16`, activates the sender's slot, and raises `sdk.rtc_encryption` without installing anything when an entry has no `current_key` or does not validate. The epoch keys of contract protocols 5 and 6 are still accepted.

## 0.2.0 (preview)

### Changed

- **Device mode defaults to the Agent profile `call`.** `onesay.rtc.DEFAULT_DEVICE_AGENT_PROFILE` is now `call`: the Environment's realtime AI Agent and the one Agent profile OneSay offers. The earlier default, `voice.realtime.v1`, is not an Agent profile, so no Agent joined those calls. The service refuses any other profile with 404 `resource_not_found` (`details.resource` is `agent_profile`) before it creates anything.
- **Generated OpenAPI spec and models updated for Contract Protocols 5–8.** Regenerated `generated_spec.py` and `generated_models.py` with served Contract Protocols `(5, 6, 7, 8)`, `getRTCMediaKeys` protocol declaration support, published Agent Profile error codes and grants, and generation-based `RTCMediaKeysResource` (`key_model`, `current_key`, optional `keys` and `expires_at`) DTO updates.
- **Null-safe E2EE key poller and stamped `0.2.0` package metadata.** `OneSayE2EEKeyPoller` now safely handles optional `keys` lists in generation-based `RTCMediaKeysResource` responses, and exported `pyproject.toml` and `onesay.__version__` stamp `0.2.0`.

### Fixed

- **Non-blocking loopback control client tests.** Offloaded synchronous loopback requests off the asyncio event loop in `tests/test_control_client.py`.

## 0.1.0 (preview)

The initial preview release of OneSay Python SDK (`onesay-sdk`, import `onesay`). APIs may change during 0.x.

### Added

- **`onesay.control` (Python 3.10+ stdlib only):** Deterministic OpenAPI-generated operation descriptors and frozen `dataclass` DTOs, `OneSayControlClient` (rejecting `osp_*` server keys at construction and on every `token_provider` call), `OneSayServerClient` (for trusted backends using `osp_*` API keys or bearer tokens), bounded streaming `UrllibOneSayTransport` (`1 MiB` Control / `64 KiB` RTC & Guest, redirect refusal), canonical JSON and SHA-256 Consent digest helpers, `Idempotency-Key` validation, Authority Revision helpers, structured `OneSayError`, RFC 8628 hardware companion QR pairing (`parse_pairing_qr_url`, `lookup_device_pairing`, `claim_device_pairing`, `list_my_devices`), and constant-time HMAC-SHA256 webhook verification with replay-window checks (`verify_webhook_signature`, `verify_webhook_headers`).
- **`onesay.rtc` (Model-2 LiveKit-native composition):** `OneSayTokenSource` supporting guest call links (with in-memory `rejoin_secret` rotation and race-safe `clear_secrets()`), authenticated Room admission (with HTTP 202 preparation polling), and device-initiated calls; thin transparent `connect_livekit_room(room, token_source)` helper working directly on caller-owned unmodified `livekit.rtc.Room()` instances; monotonic `(state, epoch)` `OneSayConsentStateMachine` and non-intrusive `attach_consent_observer`; opt-in `OneSayE2EEKeyPoller` with RFC 5869 HKDF-SHA256 helper and transient-error key retention; and post-disconnect `fetch_call_end_reason` diagnostics.
- **Quickstart example (`examples/voice_agent_quickstart.py`):** End-to-end script combining unmodified `livekit.rtc.Room`, `OneSayTokenSource`, `connect_livekit_room`, `attach_consent_observer`, and RFC 8628 hardware companion QR pairing.

### Known limits

- Live WebRTC media transport requires installing the optional `[rtc]` extra (`livekit>=1.0.0`).
- Legacy non-LiveKit Task WebSocket binary dictation is intentionally excluded from the SDK core.
