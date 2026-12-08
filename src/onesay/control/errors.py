"""Structured error types and RFC 9110 Retry-After parsing for the OneSay Python SDK."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
from typing import Any

from .generated.generated_models import JsonObject, OneSayErrorEnvelope
from .generated.generated_spec import OneSayErrorCode

MAX_RETRY_AFTER_SECONDS = 86_400.0


def parse_retry_after_ms(
    header_value: str | None,
    *,
    reference_time: float | None = None,
) -> int | None:
    """Parse an RFC 9110 ``Retry-After`` header (delta-seconds or IMF-fixdate) into milliseconds."""
    if not isinstance(header_value, str):
        return None
    raw = header_value.strip()
    if not raw:
        return None
    try:
        seconds = float(raw)
    except ValueError:
        seconds = math.nan
    if math.isfinite(seconds) and seconds >= 0.0:
        clamped = min(seconds, MAX_RETRY_AFTER_SECONDS)
        return int(round(clamped * 1000.0))

    try:
        parsed_dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed_dt is None:
        return None
    if parsed_dt.tzinfo is None:
        parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
    ref_ts = (
        float(reference_time)
        if reference_time is not None
        else datetime.now(timezone.utc).timestamp()
    )
    delta = max(0.0, parsed_dt.timestamp() - ref_ts)
    clamped = min(delta, MAX_RETRY_AFTER_SECONDS)
    return int(round(clamped * 1000.0))


class OneSayError(Exception):
    """Structured error returned by the OneSay Control API or client-side validation layers."""

    code: OneSayErrorCode | None
    raw_code: str
    message: str
    error_type: str
    request_id: str | None
    status: int | None
    retry_after_ms: int | None
    retryable: bool
    details: JsonObject | None

    def __init__(
        self,
        code: OneSayErrorCode | None,
        message: str,
        *,
        raw_code: str | None = None,
        error_type: str = "sdk",
        request_id: str | None = None,
        status: int | None = None,
        retry_after_ms: int | None = None,
        retryable: bool | None = None,
        details: JsonObject | None = None,
    ) -> None:
        self.code = code
        self.raw_code = raw_code if raw_code is not None else (code.value if code is not None else "message_invalid")
        self.message = message
        self.error_type = error_type
        self.request_id = request_id if request_id else None
        self.status = status
        self.retry_after_ms = retry_after_ms
        self.retryable = bool(retryable) if retryable is not None else (code.retryable if code is not None else False)
        self.details = dict(details) if details is not None else None
        super().__init__(self._format_description())

    @property
    def type(self) -> str:
        return self.error_type

    @property
    def http_status(self) -> int | None:
        return self.status

    @property
    def is_retryable(self) -> bool:
        return self.retryable

    def _format_description(self) -> str:
        parts = [f"OneSayError({self.raw_code}): {self.message}"]
        if self.status is not None:
            parts.append(f"status={self.status}")
        if self.request_id:
            parts.append(f"request_id={self.request_id}")
        if self.retry_after_ms is not None:
            parts.append(f"retry_after_ms={self.retry_after_ms}")
        return " ".join(parts)

    def __str__(self) -> str:
        return self._format_description()

    @classmethod
    def from_envelope(
        cls,
        envelope: OneSayErrorEnvelope,
        *,
        status: int | None = None,
        header_request_id: str | None = None,
        retry_after_ms: int | None = None,
    ) -> OneSayError:
        detail = envelope.error
        resolved_request_id = detail.request_id if detail.request_id else header_request_id
        detail_retry_after_ms: int | None = None
        if detail.details and "retry_after_ms" in detail.details:
            raw_delay = detail.details["retry_after_ms"]
            if not isinstance(raw_delay, bool) and isinstance(raw_delay, (int, float)):
                if math.isfinite(float(raw_delay)) and 0 <= raw_delay <= 2**63 - 1:
                    detail_retry_after_ms = int(raw_delay)
        return cls(
            code=OneSayErrorCode.from_wire_code(detail.code),
            raw_code=detail.code,
            message=detail.message,
            error_type=detail.type_,
            request_id=resolved_request_id,
            status=status,
            retry_after_ms=retry_after_ms if retry_after_ms is not None else detail_retry_after_ms,
            retryable=detail.retryable,
            details=detail.details,
        )

    @classmethod
    def decode(
        cls,
        data: bytes,
        *,
        status: int,
        header_request_id: str | None = None,
        retry_after_ms: int | None = None,
    ) -> OneSayError:
        if data:
            try:
                parsed = json.loads(data.decode("utf-8"), parse_constant=_reject_json_constant)
                envelope = OneSayErrorEnvelope.from_dict(parsed)
                return cls.from_envelope(
                    envelope,
                    status=status,
                    header_request_id=header_request_id,
                    retry_after_ms=retry_after_ms,
                )
            except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
                pass
        if status == 429:
            return cls(
                code=OneSayErrorCode.RATE_LIMITED,
                message="OneSay API returned HTTP 429 rate limited.",
                error_type="sdk.http_rate_limited",
                request_id=header_request_id,
                status=status,
                retry_after_ms=retry_after_ms,
                retryable=True,
            )
        if status >= 500:
            return cls(
                code=OneSayErrorCode.SERVICE_UNAVAILABLE,
                message=f"OneSay API returned transient HTTP {status}.",
                error_type="sdk.http_transient",
                request_id=header_request_id,
                status=status,
                retry_after_ms=retry_after_ms,
                retryable=True,
            )
        return cls(
            code=OneSayErrorCode.MESSAGE_INVALID,
            message="OneSay API error response is not a canonical error envelope.",
            error_type="sdk.response_invalid",
            request_id=header_request_id,
            status=status,
            retry_after_ms=retry_after_ms,
            retryable=False,
        )

    @classmethod
    def invalid_input(
        cls,
        message: str,
        *,
        code: OneSayErrorCode = OneSayErrorCode.MESSAGE_INVALID,
    ) -> OneSayError:
        return cls(
            code=code,
            message=message,
            error_type="sdk.invalid_input",
            retryable=False,
        )

    @classmethod
    def response_invalid(
        cls,
        message: str,
        *,
        status: int | None = None,
        request_id: str | None = None,
        error_type: str = "sdk.response_invalid",
    ) -> OneSayError:
        return cls(
            code=OneSayErrorCode.MESSAGE_INVALID,
            message=message,
            error_type=error_type,
            request_id=request_id,
            status=status,
            retryable=False,
        )

    @classmethod
    def forbidden_server_credential(
        cls,
        message: str = (
            "Server API keys (osp_*) are forbidden in OneSayControlClient. "
            "Supply a short-lived user or device bearer token, or use OneSayServerClient on trusted backends."
        ),
    ) -> OneSayError:
        return cls(
            code=OneSayErrorCode.TOKEN_INVALID,
            message=message,
            error_type="sdk.forbidden_server_credential",
            retryable=False,
        )

    @classmethod
    def network_unavailable(
        cls,
        message: str,
        *,
        status: int | None = None,
        request_id: str | None = None,
        retryable: bool = True,
    ) -> OneSayError:
        return cls(
            code=OneSayErrorCode.CLIENT_NETWORK_UNAVAILABLE,
            message=message,
            error_type="sdk.network",
            request_id=request_id,
            status=status,
            retryable=retryable,
        )

    @classmethod
    def response_too_large(
        cls,
        limit_bytes: int,
        *,
        status: int | None = None,
        request_id: str | None = None,
    ) -> OneSayError:
        return cls(
            code=OneSayErrorCode.MESSAGE_INVALID,
            message=f"OneSay API response exceeded the configured {limit_bytes}-byte limit.",
            error_type="sdk.response_too_large",
            request_id=request_id,
            status=status,
            retryable=False,
        )

    @classmethod
    def cancelled(cls, *, request_id: str | None = None) -> OneSayError:
        return cls(
            code=OneSayErrorCode.CLIENT_NETWORK_UNAVAILABLE,
            message="OneSay request was cancelled.",
            error_type="sdk.request_cancelled",
            request_id=request_id,
            retryable=False,
        )


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant {token!r} is not permitted.")


__all__ = [
    "MAX_RETRY_AFTER_SECONDS",
    "OneSayError",
    "parse_retry_after_ms",
]
