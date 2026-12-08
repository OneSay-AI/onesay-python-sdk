"""Deterministic canonical JSON, Consent SHA-256 digests, and Authority Revision helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
import math
from typing import Any, Final

from .errors import OneSayError
from .generated.generated_spec import OneSayErrorCode

CONSENT_DOMAIN_PREFIX: Final[str] = "onesay.consent.action.v1\n"
MAX_SAFE_INTEGER: Final[int] = 9_007_199_254_740_991
MAX_AUTHORITY_REVISION: Final[int] = 9_223_372_036_854_775_807


def sha256_hex(data: bytes | bytearray | memoryview | str) -> str:
    """Compute the lowercase 64-character hexadecimal SHA-256 digest of bytes or UTF-8 string."""
    if isinstance(data, str):
        raw = data.encode("utf-8")
    else:
        raw = bytes(data)
    return hashlib.sha256(raw).hexdigest()


def _escape_canonical_string(text: str) -> str:
    parts: list[str] = ['"']
    for ch in text:
        code = ord(ch)
        if 0xD800 <= code <= 0xDFFF:
            raise OneSayError.invalid_input(
                "Canonical JSON does not permit unpaired UTF-16 surrogate code points.",
                code=OneSayErrorCode.CONSENT_REQUEST_MISMATCH,
            )
        if code == 0x22:
            parts.append('\\"')
        elif code == 0x5C:
            parts.append("\\\\")
        elif code == 0x08:
            parts.append("\\b")
        elif code == 0x09:
            parts.append("\\t")
        elif code == 0x0A:
            parts.append("\\n")
        elif code == 0x0C:
            parts.append("\\f")
        elif code == 0x0D:
            parts.append("\\r")
        elif code == 0x3C:
            parts.append("\\u003c")
        elif code == 0x3E:
            parts.append("\\u003e")
        elif code == 0x26:
            parts.append("\\u0026")
        elif code == 0x2028:
            parts.append("\\u2028")
        elif code == 0x2029:
            parts.append("\\u2029")
        elif code < 0x20:
            parts.append(f"\\u{code:04x}")
        else:
            parts.append(ch)
    parts.append('"')
    return "".join(parts)


def _encode_canonical(
    value: Any,
    parts: list[str],
    *,
    allow_negative_or_floating: bool,
) -> None:
    if value is None:
        parts.append("null")
        return
    if isinstance(value, bool):
        parts.append("true" if value else "false")
        return
    if isinstance(value, int):
        if not allow_negative_or_floating and (value < 0 or value > MAX_SAFE_INTEGER):
            raise OneSayError.invalid_input(
                "Canonical Consent JSON requires non-negative safe integers.",
                code=OneSayErrorCode.CONSENT_REQUEST_MISMATCH,
            )
        parts.append(str(value))
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise OneSayError.invalid_input(
                "Canonical JSON does not permit NaN or infinite numbers.",
                code=OneSayErrorCode.CONSENT_REQUEST_MISMATCH,
            )
        if not allow_negative_or_floating:
            is_negative_zero = value == 0.0 and math.copysign(1.0, value) < 0.0
            if is_negative_zero or value < 0.0 or value > float(MAX_SAFE_INTEGER) or not value.is_integer():
                raise OneSayError.invalid_input(
                    "Canonical Consent JSON requires non-negative safe integers.",
                    code=OneSayErrorCode.CONSENT_REQUEST_MISMATCH,
                )
            parts.append(str(int(value)))
            return
        if value == 0.0:
            parts.append("0")
        elif value.is_integer() and abs(value) <= float(MAX_SAFE_INTEGER):
            parts.append(str(int(value)))
        else:
            parts.append(json.dumps(value, allow_nan=False))
        return
    if isinstance(value, str):
        parts.append(_escape_canonical_string(value))
        return
    if isinstance(value, Mapping):
        parts.append("{")
        encoded_keys: list[tuple[bytes, str, Any]] = []
        for raw_key, item in value.items():
            if not isinstance(raw_key, str):
                raise OneSayError.invalid_input(
                    "Canonical JSON object keys must be strings.",
                    code=OneSayErrorCode.CONSENT_REQUEST_MISMATCH,
                )
            try:
                key_bytes = raw_key.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise OneSayError.invalid_input(
                    "Canonical JSON object key contains unpaired surrogate code points.",
                    code=OneSayErrorCode.CONSENT_REQUEST_MISMATCH,
                ) from exc
            encoded_keys.append((key_bytes, raw_key, item))
        encoded_keys.sort(key=lambda entry: entry[0])
        for idx, (_, key_str, item) in enumerate(encoded_keys):
            if idx > 0:
                parts.append(",")
            parts.append(_escape_canonical_string(key_str))
            parts.append(":")
            _encode_canonical(item, parts, allow_negative_or_floating=allow_negative_or_floating)
        parts.append("}")
        return
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray, memoryview)):
        parts.append("[")
        for idx, elem in enumerate(value):
            if idx > 0:
                parts.append(",")
            _encode_canonical(elem, parts, allow_negative_or_floating=allow_negative_or_floating)
        parts.append("]")
        return
    raise OneSayError.invalid_input(
        f"Unsupported value type {type(value).__name__!r} for canonical JSON serialization.",
        code=OneSayErrorCode.CONSENT_REQUEST_MISMATCH,
    )


def canonical_json(
    value: Any,
    *,
    allow_negative_or_floating: bool = False,
) -> str:
    """Serialize a JSON value into deterministic OneSay canonical JSON.

    Rules:
    - Object keys sorted strictly by raw UTF-8 byte order.
    - Strings escaped using JSON control escapes plus ``<``, ``>``, ``&``, U+2028, and U+2029.
    - Zero extraneous whitespace; non-negative safe integer enforcement by default.
    """
    parts: list[str] = []
    _encode_canonical(value, parts, allow_negative_or_floating=allow_negative_or_floating)
    return "".join(parts)


def _strict_object_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in pairs:
        if key in out:
            raise ValueError(f"Duplicate JSON object key {key!r}.")
        out[key] = val
    return out


def _reject_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant {token!r}.")


def canonical_json_from_str(
    raw_json: str,
    *,
    allow_negative_or_floating: bool = False,
) -> str:
    """Strictly parse a JSON string and emit its canonical JSON representation."""
    if not isinstance(raw_json, str):
        raise OneSayError.invalid_input("Input must be a JSON string.")

    def _parse_int(token: str) -> int:
        if token == "-0":
            if not allow_negative_or_floating:
                raise ValueError("Negative zero is not permitted in canonical Consent JSON.")
            return 0
        return int(token)

    def _parse_float(token: str) -> float:
        if not allow_negative_or_floating:
            raise ValueError("Floating-point or exponential numbers are not permitted in canonical Consent JSON.")
        return float(token)

    try:
        parsed = json.loads(
            raw_json,
            object_pairs_hook=_strict_object_pairs_hook,
            parse_int=_parse_int,
            parse_float=_parse_float,
            parse_constant=_reject_constant,
        )
    except (json.JSONDecodeError, ValueError) as exc:
        raise OneSayError.invalid_input(
            f"Input is not valid strict JSON for canonical serialization: {exc}",
            code=OneSayErrorCode.CONSENT_REQUEST_MISMATCH,
        ) from exc
    return canonical_json(parsed, allow_negative_or_floating=allow_negative_or_floating)


def consent_digest(
    value: Any,
    *,
    domain_prefix: str = CONSENT_DOMAIN_PREFIX,
) -> str:
    """Compute ``sha256(utf8(domain_prefix + canonical_json(value)))``."""
    canonical = canonical_json(value, allow_negative_or_floating=False)
    return consent_digest_from_canonical_json(canonical, domain_prefix=domain_prefix)


def consent_digest_from_canonical_json(
    canonical: str,
    *,
    domain_prefix: str = CONSENT_DOMAIN_PREFIX,
) -> str:
    """Compute ``sha256(utf8(domain_prefix + canonical))`` from a canonical JSON string."""
    return sha256_hex(f"{domain_prefix}{canonical}")


def parse_authority_revision(value: object) -> int:
    """Parse and validate a canonical positive int64 string Authority Revision (``"1"`` .. ``"9223372036854775807"``)."""
    if not isinstance(value, str) or not value:
        raise OneSayError.invalid_input("Authority revision must be a non-empty decimal string.")
    if len(value) > 19:
        raise OneSayError.invalid_input("Authority revision exceeds 64-bit signed integer range.")
    first = ord(value[0])
    if not (0x31 <= first <= 0x39):
        raise OneSayError.invalid_input("Authority revision must start with ASCII digit 1..9 with no leading zeros.")
    for ch in value[1:]:
        code = ord(ch)
        if not (0x30 <= code <= 0x39):
            raise OneSayError.invalid_input("Authority revision must contain ASCII digits 0..9 only.")
    parsed = int(value)
    if parsed < 1 or parsed > MAX_AUTHORITY_REVISION:
        raise OneSayError.invalid_input("Authority revision exceeds 64-bit signed integer maximum.")
    return parsed


def is_valid_authority_revision(value: object) -> bool:
    """Return True if ``value`` is a valid canonical string Authority Revision."""
    try:
        parse_authority_revision(value)
        return True
    except OneSayError:
        return False


def compare_authority_revisions(left: object, right: object) -> int:
    """Compare two canonical Authority Revisions numerically, returning -1, 0, or 1."""
    lhs = parse_authority_revision(left)
    rhs = parse_authority_revision(right)
    if lhs < rhs:
        return -1
    if lhs > rhs:
        return 1
    return 0


def parse_authority_revision_json(raw_json: str) -> str:
    """Strictly decode a single JSON string Authority Revision wire payload and return its canonical string."""
    if not isinstance(raw_json, str):
        raise OneSayError.invalid_input("Authority revision JSON wire payload must be a string.")
    try:
        decoded = json.loads(raw_json, parse_constant=_reject_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        raise OneSayError.invalid_input(f"Authority revision wire payload is not valid JSON: {exc}") from exc
    if not isinstance(decoded, str):
        raise OneSayError.invalid_input("Authority revision wire payload must decode to a JSON string.")
    for ch in decoded:
        if 0xD800 <= ord(ch) <= 0xDFFF:
            raise OneSayError.invalid_input("Authority revision wire string contains an unpaired surrogate.")
    parsed = parse_authority_revision(decoded)
    return str(parsed)


__all__ = [
    "CONSENT_DOMAIN_PREFIX",
    "MAX_AUTHORITY_REVISION",
    "MAX_SAFE_INTEGER",
    "canonical_json",
    "canonical_json_from_str",
    "compare_authority_revisions",
    "consent_digest",
    "consent_digest_from_canonical_json",
    "is_valid_authority_revision",
    "parse_authority_revision",
    "parse_authority_revision_json",
    "sha256_hex",
]
