# Changelog

[English](CHANGELOG.md) | [简体中文](CHANGELOG.zh-CN.md)

## 0.1.0 (preview)

The initial preview release of OneSay Python SDK (`onesay-sdk`, import `onesay`). APIs may change during 0.x.

### Added

- **`onesay.control` (Python 3.10+ stdlib only):** Deterministic OpenAPI-generated operation descriptors and frozen `dataclass` DTOs, `OneSayControlClient` (rejecting `osp_*` server keys at construction and on every `token_provider` call), `OneSayServerClient` (for trusted backends using `osp_*` API keys or bearer tokens), bounded streaming `UrllibOneSayTransport` (`1 MiB` Control / `64 KiB` RTC & Guest, redirect refusal), canonical JSON and SHA-256 Consent digest helpers, `Idempotency-Key` validation, Authority Revision helpers, structured `OneSayError`, RFC 8628 hardware companion QR pairing (`parse_pairing_qr_url`, `lookup_device_pairing`, `claim_device_pairing`, `list_my_devices`), and constant-time HMAC-SHA256 webhook verification with replay-window checks (`verify_webhook_signature`, `verify_webhook_headers`).
- **`onesay.rtc` (Model-2 LiveKit-native composition):** `OneSayTokenSource` supporting guest call links (with in-memory `rejoin_secret` rotation and race-safe `clear_secrets()`), authenticated Room admission (with HTTP 202 preparation polling), and device-initiated calls; thin transparent `connect_livekit_room(room, token_source)` helper working directly on caller-owned unmodified `livekit.rtc.Room()` instances; monotonic `(state, epoch)` `OneSayConsentStateMachine` and non-intrusive `attach_consent_observer`; opt-in `OneSayE2EEKeyPoller` with RFC 5869 HKDF-SHA256 helper and transient-error key retention; and post-disconnect `fetch_call_end_reason` diagnostics.
- **Quickstart example (`examples/voice_agent_quickstart.py`):** End-to-end script combining unmodified `livekit.rtc.Room`, `OneSayTokenSource`, `connect_livekit_room`, `attach_consent_observer`, and RFC 8628 hardware companion QR pairing.

### Known limits

- Live WebRTC media transport requires installing the optional `[rtc]` extra (`livekit>=1.0.0`).
- Legacy non-LiveKit Task WebSocket binary dictation is intentionally excluded from the SDK core.
