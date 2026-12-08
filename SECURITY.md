# Security

## Reporting a vulnerability

Report it privately to `security@onesay.com`. Please do not open a public issue.

Include the SDK version, your Python version and OS, the steps to reproduce, and the impact. Do not send credentials, API keys, join secrets, or access tokens. OneSay acknowledges receipt within 3 working days.

## Supported versions

During the preview, security fixes go to the latest published version only.

| Version | Security fixes |
| --- | --- |
| Latest published version | Yes |
| Earlier versions | No |

## What this SDK assumes

- **Separate client and server credentials.** Use `OneSayControlClient` with short-lived user or device bearer tokens in distributed client applications (it rejects `osp_*` server API keys at initialization and on every `token_provider` call). Use `OneSayServerClient` strictly on trusted backend servers.
- **Server-side authority.** All authorization, consent, delegation, and quota checks are enforced on OneSay's servers, also for clients that bypass this SDK.
- **Zeroize call secrets on hangup.** Call `token_source.clear_secrets()` when a call ends and allocate a fresh `OneSayTokenSource` for the next call.
- **Verify inbound webhooks with constant-time comparison.** Use `verify_webhook_signature` or `verify_webhook_headers` with an explicit replay-window tolerance rather than plain string equality.
- **Treat logs with care.** Do not log API keys, bearer tokens, join secrets, rejoin secrets, connection material, or user content.

## Dependencies

Core modules (`onesay.control` and core `onesay.rtc`) use only the Python 3.10+ standard library. When you install the optional `[rtc]` extra, pip installs upstream `livekit` (`>= 1.0.0`, `livekit/python-sdks`), listed in `THIRD_PARTY_NOTICES.md`. If you find a problem that you believe lies in a dependency, report it to OneSay as above; you may also report it to its maintainers.

## Your responsibilities

Your backend's credential storage and issuance, secret rotation, webhook endpoint TLS/network hardening, and your users' data are yours.
