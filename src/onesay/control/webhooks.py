"""Constant-time HMAC-SHA256 webhook signature verification and replay-window helpers."""

from __future__ import annotations

import base64
from collections.abc import Callable, Mapping, Sequence
import hashlib
import hmac
import json
import math
import time
from typing import Any, Final

from .errors import OneSayError
from .generated.generated_spec import OneSayErrorCode

DEFAULT_WEBHOOK_TOLERANCE_SECONDS: Final[int] = 300
SIGNATURE_HEX_PREFIX: Final[str] = "sha256="
STANDARD_WEBHOOK_SECRET_PREFIX: Final[str] = "whsec_"
STANDARD_WEBHOOK_SIG_PREFIX: Final[str] = "v1,"

_REQUIRED_EVENT_FIELDS: Final[tuple[str, ...]] = (
    "event_id",
    "event_type",
    "schema_version",
    "occurred_at",
    "data",
)


def _to_bytes(data: bytes | bytearray | memoryview | str) -> bytes:
    if isinstance(data, str):
        return data.encode("utf-8")
    return bytes(data)


def _resolve_now(now: float | int | Callable[[], float] | None) -> float:
    if now is None:
        return time.time()
    val = now() if callable(now) else float(now)
    if not math.isfinite(val):
        raise OneSayError.invalid_input("Webhook verification reference time must be finite.")
    return float(val)


def _parse_timestamp_seconds(timestamp: int | str) -> int | None:
    if isinstance(timestamp, bool):
        return None
    if isinstance(timestamp, int):
        return timestamp if timestamp >= 0 else None
    if isinstance(timestamp, str):
        trimmed = timestamp.strip()
        if not trimmed or not trimmed.isascii() or not trimmed.isdigit():
            return None
        return int(trimmed)
    return None


def _within_replay_window(
    timestamp_sec: int,
    *,
    tolerance_seconds: int | None,
    now: float | int | Callable[[], float] | None,
) -> bool:
    if tolerance_seconds is None:
        return True
    if isinstance(tolerance_seconds, bool) or not isinstance(tolerance_seconds, int) or tolerance_seconds < 0:
        return False
    current = _resolve_now(now)
    return abs(current - float(timestamp_sec)) <= float(tolerance_seconds)


def _normalize_secrets(secret: str | bytes | Sequence[str | bytes]) -> list[bytes]:
    if isinstance(secret, (str, bytes, bytearray)):
        items: Sequence[str | bytes | bytearray] = [secret]
    elif isinstance(secret, Sequence):
        items = secret
    else:
        return []
    out: list[bytes] = []
    for item in items:
        if isinstance(item, str):
            raw = item.encode("utf-8")
        elif isinstance(item, (bytes, bytearray)):
            raw = bytes(item)
        else:
            continue
        if raw:
            out.append(raw)
    return out


HEADER_SIGNATURE: Final[str] = "X-OneSay-Signature"
HEADER_TIMESTAMP: Final[str] = "X-OneSay-Timestamp"
HEADER_LEGACY_SIGNATURE: Final[str] = "OneSay-Signature"
HEADER_LEGACY_TIMESTAMP: Final[str] = "OneSay-Timestamp"

def _is_hex_sha256(value: str) -> bool:
    if len(value) != 64:
        return False
    return all(ch in "0123456789abcdefABCDEF" for ch in value)


def sign_webhook_payload(
    payload: bytes | bytearray | memoryview | str,
    secret: str | bytes,
    *,
    timestamp: int | str | None = None,
) -> str:
    """Compute a ``sha256=<hex>`` HMAC-SHA256 webhook signature.

    When ``timestamp`` is provided, signs ``"<timestamp>." + payload`` so receivers can
    enforce replay-window checks deterministically.
    """
    secret_bytes = _to_bytes(secret)
    if not secret_bytes:
        raise OneSayError.invalid_input("Webhook signing secret must not be empty.")
    payload_bytes = _to_bytes(payload)
    if timestamp is not None:
        ts = _parse_timestamp_seconds(timestamp)
        if ts is None:
            raise OneSayError.invalid_input("Webhook timestamp must be a non-negative Unix integer (seconds).")
        signed_bytes = f"{ts}.".encode("ascii") + payload_bytes
    else:
        signed_bytes = payload_bytes
    digest = hmac.new(secret_bytes, signed_bytes, hashlib.sha256).hexdigest()
    return f"{SIGNATURE_HEX_PREFIX}{digest}"


def verify_webhook_signature(
    payload: bytes | bytearray | memoryview | str,
    signature: str,
    secret: str | bytes | Sequence[str | bytes],
    *,
    timestamp: int | str | None = None,
    tolerance_seconds: int | None = DEFAULT_WEBHOOK_TOLERANCE_SECONDS,
    now: float | int | Callable[[], float] | None = None,
) -> bool:
    """Verify a ``sha256=<hex>`` HMAC-SHA256 webhook signature using constant-time ``hmac.compare_digest``.

    Supports:
    - Single or comma/space-separated signatures (including dual-secret key rotation lists).
    - Optional Unix timestamp replay-window check (inject ``now`` for deterministic tests).
    """
    if not isinstance(signature, str) or not signature.strip():
        return False
    secrets = _normalize_secrets(secret)
    if not secrets:
        return False

    payload_bytes = _to_bytes(payload)
    if timestamp is not None:
        ts = _parse_timestamp_seconds(timestamp)
        if ts is None:
            return False
        if not _within_replay_window(ts, tolerance_seconds=tolerance_seconds, now=now):
            return False
        signed_bytes = f"{ts}.".encode("ascii") + payload_bytes
    else:
        signed_bytes = payload_bytes

    provided_digests: list[str] = []
    for token in signature.replace(",", " ").split():
        stripped = token.strip()
        if not stripped.startswith(SIGNATURE_HEX_PREFIX):
            continue
        hex_part = stripped[len(SIGNATURE_HEX_PREFIX) :]
        if _is_hex_sha256(hex_part):
            provided_digests.append(hex_part.lower())

    if not provided_digests:
        return False

    for secret_bytes in secrets:
        expected = hmac.new(secret_bytes, signed_bytes, hashlib.sha256).hexdigest().lower()
        for item in provided_digests:
            if hmac.compare_digest(expected, item):
                return True
    return False


def _decode_standard_webhook_secret(secret: object) -> bytes:
    if isinstance(secret, (bytes, bytearray)):
        return bytes(secret)
    if not isinstance(secret, str) or not secret:
        return b""
    if secret.startswith(STANDARD_WEBHOOK_SECRET_PREFIX):
        raw = secret[len(STANDARD_WEBHOOK_SECRET_PREFIX) :]
        if not raw:
            return b""
        try:
            return base64.b64decode(raw.encode("ascii"), validate=True)
        except Exception:
            # Fail closed on malformed Base64 whsec_* secrets; never fall back to plaintext.
            return b""
    return secret.encode("utf-8")


def sign_standard_webhook(
    payload: bytes | bytearray | memoryview | str,
    secret: str | bytes,
    *,
    webhook_id: str,
    timestamp: int | str,
) -> str:
    """Compute a Standard Webhooks ``v1,<base64>`` HMAC-SHA256 signature over ``<id>.<timestamp>.<payload>``."""
    if not isinstance(webhook_id, str) or not webhook_id.strip():
        raise OneSayError.invalid_input("webhook_id must not be empty.")
    ts = _parse_timestamp_seconds(timestamp)
    if ts is None:
        raise OneSayError.invalid_input("timestamp must be a non-negative Unix integer (seconds).")
    key_bytes = _decode_standard_webhook_secret(secret)
    if not key_bytes:
        raise OneSayError.invalid_input("Webhook signing secret must not be empty.")
    signed_bytes = f"{webhook_id}.{ts}.".encode("utf-8") + _to_bytes(payload)
    digest = hmac.new(key_bytes, signed_bytes, hashlib.sha256).digest()
    encoded = base64.b64encode(digest).decode("ascii")
    return f"{STANDARD_WEBHOOK_SIG_PREFIX}{encoded}"


def verify_standard_webhook_signature(
    payload: bytes | bytearray | memoryview | str,
    *,
    webhook_id: str,
    timestamp: int | str,
    signature: str,
    secret: str | bytes | Sequence[str | bytes],
    tolerance_seconds: int | None = DEFAULT_WEBHOOK_TOLERANCE_SECONDS,
    now: float | int | Callable[[], float] | None = None,
) -> bool:
    """Verify a Standard Webhooks ``v1,<base64>`` signature header with replay-window protection."""
    if not isinstance(webhook_id, str) or not webhook_id.strip():
        return False
    if not isinstance(signature, str) or not signature.strip():
        return False
    ts = _parse_timestamp_seconds(timestamp)
    if ts is None or not _within_replay_window(ts, tolerance_seconds=tolerance_seconds, now=now):
        return False

    if isinstance(secret, (str, bytes, bytearray)):
        secret_items: Sequence[Any] = [secret]
    elif isinstance(secret, Sequence):
        secret_items = secret
    else:
        return False
    key_list = [_decode_standard_webhook_secret(item) for item in secret_items]
    key_list = [k for k in key_list if k]
    if not key_list:
        return False

    provided_sigs: list[str] = []
    for token in signature.split():
        if token.startswith(STANDARD_WEBHOOK_SIG_PREFIX):
            val = token[len(STANDARD_WEBHOOK_SIG_PREFIX) :]
            if val:
                provided_sigs.append(val)
    if not provided_sigs:
        return False

    signed_bytes = f"{webhook_id}.{ts}.".encode("utf-8") + _to_bytes(payload)
    for key_bytes in key_list:
        expected = base64.b64encode(hmac.new(key_bytes, signed_bytes, hashlib.sha256).digest()).decode("ascii")
        for item in provided_sigs:
            if hmac.compare_digest(expected, item):
                return True
    return False


def verify_webhook_headers(
    payload: bytes | bytearray | memoryview | str,
    headers: Mapping[str, str],
    secret: str | bytes | Sequence[str | bytes],
    *,
    tolerance_seconds: int | None = DEFAULT_WEBHOOK_TOLERANCE_SECONDS,
    now: float | int | Callable[[], float] | None = None,
) -> bool:
    """Verify webhook headers supporting either ``X-OneSay-Signature`` (``sha256=<hex>``) or Standard Webhooks."""
    if not isinstance(headers, Mapping):
        return False
    lowered = {str(k).lower(): v for k, v in headers.items()}
    if (
        "webhook-signature" in lowered
        or "webhook-id" in lowered
        or "webhook-timestamp" in lowered
    ):
        if (
            "webhook-signature" not in lowered
            or "webhook-id" not in lowered
            or "webhook-timestamp" not in lowered
        ):
            return False
        return verify_standard_webhook_signature(
            payload,
            webhook_id=lowered["webhook-id"],
            timestamp=lowered["webhook-timestamp"],
            signature=lowered["webhook-signature"],
            secret=secret,
            tolerance_seconds=tolerance_seconds,
            now=now,
        )

    sig_key = HEADER_SIGNATURE.lower()
    legacy_sig_key = HEADER_LEGACY_SIGNATURE.lower()
    if sig_key in lowered:
        sig = lowered[sig_key]
    elif legacy_sig_key in lowered:
        sig = lowered[legacy_sig_key]
    else:
        return False
    if not isinstance(sig, str) or not sig.strip():
        return False

    ts_key = HEADER_TIMESTAMP.lower()
    legacy_ts_key = HEADER_LEGACY_TIMESTAMP.lower()
    if ts_key in lowered:
        ts: str | None = lowered[ts_key]
    elif legacy_ts_key in lowered:
        ts = lowered[legacy_ts_key]
    else:
        ts = None

    return verify_webhook_signature(
        payload,
        sig,
        secret,
        timestamp=ts,
        tolerance_seconds=tolerance_seconds,
        now=now,
    )


def assert_valid_webhook_signature(
    payload: bytes | bytearray | memoryview | str,
    signature: str,
    secret: str | bytes | Sequence[str | bytes],
    *,
    timestamp: int | str | None = None,
    tolerance_seconds: int | None = DEFAULT_WEBHOOK_TOLERANCE_SECONDS,
    now: float | int | Callable[[], float] | None = None,
) -> None:
    """Verify a ``sha256=<hex>`` webhook signature or raise ``OneSayError``."""
    if not verify_webhook_signature(
        payload,
        signature,
        secret,
        timestamp=timestamp,
        tolerance_seconds=tolerance_seconds,
        now=now,
    ):
        raise OneSayError(
            code=OneSayErrorCode.TOKEN_INVALID,
            message="Webhook HMAC-SHA256 signature verification failed or timestamp fell outside replay window.",
            error_type="sdk.webhook_signature_invalid",
            retryable=False,
        )


def parse_webhook_event(payload: bytes | bytearray | memoryview | str) -> dict[str, Any]:
    """Decode and validate a OneSay JSON webhook event envelope."""
    raw = _to_bytes(payload)
    try:
        decoded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OneSayError.invalid_input(f"Webhook payload is not valid JSON: {exc}") from exc
    if not isinstance(decoded, dict):
        raise OneSayError.invalid_input("Webhook payload must be a JSON object.")
    for field in _REQUIRED_EVENT_FIELDS:
        if field not in decoded or decoded[field] is None:
            raise OneSayError.invalid_input(f"Webhook event envelope missing required field {field!r}.")
    if not isinstance(decoded["data"], dict):
        raise OneSayError.invalid_input("Webhook event envelope 'data' field must be a JSON object.")
    return decoded


__all__ = [
    "DEFAULT_WEBHOOK_TOLERANCE_SECONDS",
    "SIGNATURE_HEX_PREFIX",
    "STANDARD_WEBHOOK_SECRET_PREFIX",
    "STANDARD_WEBHOOK_SIG_PREFIX",
    "assert_valid_webhook_signature",
    "parse_webhook_event",
    "sign_standard_webhook",
    "sign_webhook_payload",
    "verify_standard_webhook_signature",
    "verify_webhook_headers",
    "verify_webhook_signature",
]
