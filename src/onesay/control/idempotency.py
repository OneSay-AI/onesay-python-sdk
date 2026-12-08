"""Canonical HTTP Idempotency-Key validation and generation helpers."""

from __future__ import annotations

from typing import Final
import uuid

from .errors import OneSayError
from .generated.generated_spec import IDEMPOTENCY_KEY_HEADER

IDEMPOTENCY_KEY_MIN_LENGTH: Final[int] = 8
IDEMPOTENCY_KEY_MAX_LENGTH: Final[int] = 255

_ALLOWED_BYTES: Final[frozenset[int]] = frozenset(
    list(range(0x30, 0x3A))  # 0-9
    + list(range(0x41, 0x5B))  # A-Z
    + list(range(0x61, 0x7B))  # a-z
    + [0x2E, 0x5F, 0x3A, 0x2D]  # . _ : -
)

_PREFIX_BYTES: Final[frozenset[int]] = frozenset(
    list(range(0x30, 0x3A))
    + list(range(0x41, 0x5B))
    + list(range(0x61, 0x7B))
    + [0x2D, 0x5F]
)


def is_valid_idempotency_key(key: object) -> bool:
    """Return True when ``key`` strictly satisfies OpenAPI IdempotencyKey schema (8..255 ASCII [A-Za-z0-9._:-])."""
    if not isinstance(key, str):
        return False
    raw = key.encode("utf-8", errors="surrogatepass")
    length = len(raw)
    if length < IDEMPOTENCY_KEY_MIN_LENGTH or length > IDEMPOTENCY_KEY_MAX_LENGTH:
        return False
    return all(byte in _ALLOWED_BYTES for byte in raw)


def validate_idempotency_key(key: object) -> str:
    """Validate an Idempotency-Key or raise a non-retryable ``OneSayError``."""
    if not isinstance(key, str) or not is_valid_idempotency_key(key):
        raise OneSayError.invalid_input(
            f"{IDEMPOTENCY_KEY_HEADER} must be {IDEMPOTENCY_KEY_MIN_LENGTH}..{IDEMPOTENCY_KEY_MAX_LENGTH} "
            "ASCII characters matching [A-Za-z0-9._:-]+."
        )
    return key


def generate_idempotency_key(prefix: str = "onesay") -> str:
    """Generate a fresh RFC 4122 UUID-backed idempotency key that satisfies canonical validation."""
    raw_prefix = prefix.encode("ascii", errors="ignore") if isinstance(prefix, str) else b""
    sanitized = bytes(b for b in raw_prefix if b in _PREFIX_BYTES).decode("ascii")[:32]
    resolved_prefix = sanitized or "onesay"
    return f"{resolved_prefix}-{uuid.uuid4()}"


def derive_room_preparation_key(base_key: str, attempt: int) -> str:
    """Derive the deterministic room-preparation retry key ``<base_key>:ready-<attempt>`` for HTTP 202 polling."""
    valid_base = validate_idempotency_key(base_key)
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        raise OneSayError.invalid_input("Room preparation attempt number must be an integer >= 1.")
    derived = f"{valid_base}:ready-{attempt}"
    return validate_idempotency_key(derived)


__all__ = [
    "IDEMPOTENCY_KEY_MAX_LENGTH",
    "IDEMPOTENCY_KEY_MIN_LENGTH",
    "derive_room_preparation_key",
    "generate_idempotency_key",
    "is_valid_idempotency_key",
    "validate_idempotency_key",
]
