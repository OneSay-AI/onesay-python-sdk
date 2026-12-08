"""RFC 8628 hardware companion pairing helpers (Crockford Base32 normalization, QR URL parsing, zero-secret guard)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import json
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import parse_qsl, urlsplit

from .errors import OneSayError
from .generated.generated_models import (
    DevicePairingClaimResource,
    DevicePairingConfirmRequest,
    DevicePairingLookupResource,
    MyDeviceSummary,
)
from .generated.generated_spec import OneSayErrorCode

if TYPE_CHECKING:
    from .client import OneSayResponse, _BaseOneSayControlClient

PAIRING_CODE_LENGTH: Final[int] = 6

FORBIDDEN_PAIRING_SECRET_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "device_secret",
        "device_code",
        "provisioning_code",
        "secret_hash",
    }
)

SUPPORTED_PAIRING_PATHS: Final[frozenset[str]] = frozenset(
    {
        "/pair",
        "/cloud/pair",
    }
)

_SEPARATORS: Final[frozenset[str]] = frozenset(
    {
        " ",
        "\t",
        "\r",
        "\n",
        "-",
        "_",
        "\u00b7",  # middle dot
        "\u2022",  # bullet
        "\u2027",  # hyphenation point
        "\u2219",  # mathematical bullet
        "\u2013",  # en dash
        "\u2014",  # em dash
        "\uff0d",  # fullwidth hyphen-minus
    }
)

_CROCKFORD_BASE32_CHARS: Final[frozenset[str]] = frozenset("0123456789ABCDEFGHJKMNPQRSTVWXYZ")
_LEGACY_FORBIDDEN_DOMAIN: Final[str] = ".".join(("onesay", "io"))


@dataclass(frozen=True, slots=True)
class ParsedPairingQRCode:
    """Validated result of an RFC 8628 hardware companion QR pairing URL."""

    url: str
    host: str
    path: str
    user_code: str
    formatted_user_code: str


def normalize_pairing_user_code(raw: str) -> str:
    """Normalize a 6-character Crockford Base32 hardware pairing code.

    - Strips spaces, hyphens, underscores, middle dots, bullets, and dashes.
    - Uppercases ASCII letters and maps visual lookalikes (``O -> 0``, ``I -> 1``, ``L -> 1``).
    - Strictly rejects ``U``, non-ASCII / non-Crockford characters, and lengths other than 6.
    """
    if not isinstance(raw, str):
        raise OneSayError.invalid_input(
            "Hardware pairing code must be a string.",
            code=OneSayErrorCode.PAIRING_CODE_INVALID,
        )
    normalized: list[str] = []
    for ch in raw:
        if ch in _SEPARATORS:
            continue
        code = ord(ch)
        if code >= 0x80:
            raise OneSayError.invalid_input(
                "Hardware pairing code must contain only Crockford Base32 ASCII characters.",
                code=OneSayErrorCode.PAIRING_CODE_INVALID,
            )
        upper = ch.upper()
        if upper == "O":
            upper = "0"
        elif upper in ("I", "L"):
            upper = "1"
        if upper not in _CROCKFORD_BASE32_CHARS:
            raise OneSayError.invalid_input(
                "Hardware pairing code contains an invalid character (note: 'U' is not valid in Crockford Base32).",
                code=OneSayErrorCode.PAIRING_CODE_INVALID,
            )
        normalized.append(upper)
        if len(normalized) > PAIRING_CODE_LENGTH:
            raise OneSayError.invalid_input(
                f"Hardware pairing code must be exactly {PAIRING_CODE_LENGTH} characters.",
                code=OneSayErrorCode.PAIRING_CODE_INVALID,
            )

    if len(normalized) != PAIRING_CODE_LENGTH:
        raise OneSayError.invalid_input(
            f"Hardware pairing code must be exactly {PAIRING_CODE_LENGTH} characters.",
            code=OneSayErrorCode.PAIRING_CODE_INVALID,
        )
    return "".join(normalized)


def format_pairing_user_code(raw: str) -> str:
    """Format a valid 6-character pairing code as ``XXX-XXX``."""
    normalized = normalize_pairing_user_code(raw)
    return f"{normalized[:3]}-{normalized[3:]}"


def parse_pairing_qr_url(
    raw_url: str,
    *,
    allowed_hosts: Iterable[str] | None = None,
) -> ParsedPairingQRCode:
    """Parse and validate a hardware companion QR pairing URL (``/pair?code=...`` or ``/cloud/pair/?code=...``).

    - Enforces HTTPS (or HTTP strictly on loopback hosts ``localhost``, ``127.0.0.1``, ``::1``).
    - Rejects embedded URL credentials, duplicate ``code`` / ``user_code`` query parameters,
      unsupported paths, retired legacy domains, control characters, and invalid codes.
    - Supports optional ``allowed_hosts`` pinning for multi-region or tenant-specific portals.
    """
    if not isinstance(raw_url, str):
        raise OneSayError.invalid_input("Pairing QR URL must be a string.", code=OneSayErrorCode.PAIRING_CODE_INVALID)
    for ch in raw_url:
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            raise OneSayError.invalid_input(
                "Pairing QR URL contains control characters.",
                code=OneSayErrorCode.PAIRING_CODE_INVALID,
            )
    trimmed = raw_url.strip(" ")
    if not trimmed or len(trimmed) > 2048:
        raise OneSayError.invalid_input("Pairing QR URL is empty or too long.", code=OneSayErrorCode.PAIRING_CODE_INVALID)

    try:
        parts = urlsplit(trimmed)
        _ = parts.port
    except ValueError as exc:
        raise OneSayError.invalid_input("Pairing QR URL is malformed.", code=OneSayErrorCode.PAIRING_CODE_INVALID) from exc

    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if not scheme or not host or not parts.netloc:
        raise OneSayError.invalid_input("Pairing QR URL is malformed.", code=OneSayErrorCode.PAIRING_CODE_INVALID)

    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise OneSayError.invalid_input(
            "Pairing QR URL must not contain embedded credentials.",
            code=OneSayErrorCode.PAIRING_CODE_INVALID,
        )

    normalized_host = host.rstrip(".")
    if not normalized_host:
        raise OneSayError.invalid_input("Pairing QR URL is malformed.", code=OneSayErrorCode.PAIRING_CODE_INVALID)
    if normalized_host == _LEGACY_FORBIDDEN_DOMAIN or normalized_host.endswith(f".{_LEGACY_FORBIDDEN_DOMAIN}"):
        raise OneSayError.invalid_input(
            "Pairing QR URL must not target a retired legacy domain.",
            code=OneSayErrorCode.PAIRING_CODE_INVALID,
        )

    is_loopback = normalized_host in ("localhost", "127.0.0.1", "::1")
    if not (scheme == "https" or (scheme == "http" and is_loopback)):
        raise OneSayError.invalid_input(
            "Pairing QR URL must use HTTPS (or loopback HTTP for local development).",
            code=OneSayErrorCode.PAIRING_CODE_INVALID,
        )

    if allowed_hosts is not None:
        normalized_allowed = {
            h.strip().lower().rstrip(".")
            for h in allowed_hosts
            if isinstance(h, str) and h.strip().rstrip(".")
        }
        if normalized_host not in normalized_allowed:
            raise OneSayError.invalid_input(
                f"Pairing QR URL host {normalized_host!r} is not in the configured allowed host list.",
                code=OneSayErrorCode.PAIRING_CODE_INVALID,
            )

    raw_path = parts.path
    normalized_path = raw_path.rstrip("/") or "/"
    if normalized_path not in SUPPORTED_PAIRING_PATHS:
        raise OneSayError.invalid_input(
            f"Pairing QR URL path {raw_path!r} must be '/pair' or '/cloud/pair/'.",
            code=OneSayErrorCode.PAIRING_CODE_INVALID,
        )

    query_pairs = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=False)
    code_values = [value for name, value in query_pairs if name in ("code", "user_code")]
    if len(code_values) != 1 or not code_values[0]:
        raise OneSayError.invalid_input(
            "Pairing QR URL must contain exactly one non-empty 'code' or 'user_code' query parameter.",
            code=OneSayErrorCode.PAIRING_CODE_INVALID,
        )

    normalized_code = normalize_pairing_user_code(code_values[0])
    formatted_code = f"{normalized_code[:3]}-{normalized_code[3:]}"
    return ParsedPairingQRCode(
        url=trimmed,
        host=normalized_host,
        path=normalized_path,
        user_code=normalized_code,
        formatted_user_code=formatted_code,
    )


def assert_no_forbidden_secret_fields(payload: bytes | bytearray | memoryview | Any) -> None:
    """Recursively verify that companion pairing responses contain ZERO forbidden secret fields."""
    if isinstance(payload, (bytes, bytearray, memoryview)):
        raw = bytes(payload)
        if not raw:
            return
        try:
            decoded = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise OneSayError.response_invalid("Companion pairing response is not valid JSON.") from exc
        _walk_forbidden_secrets(decoded)
        return
    _walk_forbidden_secrets(payload)


def _walk_forbidden_secrets(value: Any) -> None:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            if isinstance(key, str) and key in FORBIDDEN_PAIRING_SECRET_FIELDS:
                raise OneSayError(
                    code=OneSayErrorCode.MESSAGE_INVALID,
                    message=f"Companion pairing response unexpectedly contained forbidden secret field {key!r}.",
                    error_type="sdk.pairing_secret_violation",
                    retryable=False,
                )
            _walk_forbidden_secrets(nested)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray, memoryview)):
        for elem in value:
            _walk_forbidden_secrets(elem)


def lookup_device_pairing(
    client: _BaseOneSayControlClient,
    user_code: str,
    *,
    timeout_seconds: float | None = None,
) -> OneSayResponse[DevicePairingLookupResource]:
    """Convenience wrapper for ``client.lookup_device_pairing(user_code=...)``."""
    return client.lookup_device_pairing(user_code, timeout_seconds=timeout_seconds)


async def alookup_device_pairing(
    client: _BaseOneSayControlClient,
    user_code: str,
    *,
    timeout_seconds: float | None = None,
) -> OneSayResponse[DevicePairingLookupResource]:
    """Async convenience wrapper for ``client.alookup_device_pairing(user_code=...)``."""
    return await client.alookup_device_pairing(user_code, timeout_seconds=timeout_seconds)


def claim_device_pairing(
    client: _BaseOneSayControlClient,
    request: DevicePairingConfirmRequest,
    *,
    idempotency_key: str | None = None,
    timeout_seconds: float | None = None,
) -> OneSayResponse[DevicePairingClaimResource]:
    """Convenience wrapper for ``client.claim_device_pairing(request, ...)``."""
    return client.claim_device_pairing(request, idempotency_key=idempotency_key, timeout_seconds=timeout_seconds)


async def aclaim_device_pairing(
    client: _BaseOneSayControlClient,
    request: DevicePairingConfirmRequest,
    *,
    idempotency_key: str | None = None,
    timeout_seconds: float | None = None,
) -> OneSayResponse[DevicePairingClaimResource]:
    """Async convenience wrapper for ``client.aclaim_device_pairing(request, ...)``."""
    return await client.aclaim_device_pairing(request, idempotency_key=idempotency_key, timeout_seconds=timeout_seconds)


def list_my_devices(
    client: _BaseOneSayControlClient,
    *,
    include_revoked: bool = False,
    timeout_seconds: float | None = None,
) -> OneSayResponse[tuple[MyDeviceSummary, ...]]:
    """Convenience wrapper for ``client.list_my_devices(...)``."""
    return client.list_my_devices(include_revoked=include_revoked, timeout_seconds=timeout_seconds)


async def alist_my_devices(
    client: _BaseOneSayControlClient,
    *,
    include_revoked: bool = False,
    timeout_seconds: float | None = None,
) -> OneSayResponse[tuple[MyDeviceSummary, ...]]:
    """Async convenience wrapper for ``client.alist_my_devices(...)``."""
    return await client.alist_my_devices(include_revoked=include_revoked, timeout_seconds=timeout_seconds)


__all__ = [
    "FORBIDDEN_PAIRING_SECRET_FIELDS",
    "PAIRING_CODE_LENGTH",
    "SUPPORTED_PAIRING_PATHS",
    "ParsedPairingQRCode",
    "aclaim_device_pairing",
    "alist_my_devices",
    "alookup_device_pairing",
    "assert_no_forbidden_secret_fields",
    "claim_device_pairing",
    "format_pairing_user_code",
    "list_my_devices",
    "lookup_device_pairing",
    "normalize_pairing_user_code",
    "parse_pairing_qr_url",
]
