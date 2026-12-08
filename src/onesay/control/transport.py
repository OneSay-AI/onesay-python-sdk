"""Bounded zero-dependency HTTP transport built on Python stdlib urllib.request."""

from __future__ import annotations

from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, field
import http.client
import math
import ssl
from typing import Final, Protocol, runtime_checkable
import urllib.error
from urllib.parse import urlsplit
import urllib.request

from .errors import OneSayError, parse_retry_after_ms
from .generated.generated_spec import OneSayHttpMethod, REQUEST_ID_HEADER


class OneSayResponseLimits:
    """Bounded HTTP limits enforced across Control API, RTC admission, and Guest calls."""

    CONTROL_DEFAULT_MAX_BYTES: Final[int] = 1_048_576  # 1 MiB
    RTC_AND_GUEST_MAX_BYTES: Final[int] = 65_536  # 64 KiB
    DEFAULT_HTTP_TIMEOUT_SECONDS: Final[float] = 15.0
    MAX_HTTP_TIMEOUT_SECONDS: Final[float] = 60.0
    READ_CHUNK_BYTES: Final[int] = 16_384


@dataclass(frozen=True, slots=True)
class OneSayHTTPRequest:
    """Immutable HTTP request passed to a ``OneSayHTTPTransport``."""

    method: OneSayHttpMethod
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes | None = None
    timeout_seconds: float = OneSayResponseLimits.DEFAULT_HTTP_TIMEOUT_SECONDS
    max_response_bytes: int = OneSayResponseLimits.CONTROL_DEFAULT_MAX_BYTES


@dataclass(frozen=True, slots=True)
class OneSayHTTPResponse:
    """Immutable HTTP response returned by a ``OneSayHTTPTransport``."""

    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    def header_value(self, name: str) -> str | None:
        if name in self.headers:
            return self.headers[name]
        target = name.lower()
        for key, value in self.headers.items():
            if key.lower() == target:
                return value
        return None

    @property
    def request_id(self) -> str | None:
        return self.header_value(REQUEST_ID_HEADER)

    @property
    def retry_after_ms(self) -> int | None:
        return parse_retry_after_ms(self.header_value("Retry-After"))


@runtime_checkable
class OneSayHTTPTransport(Protocol):
    """Injectable HTTP transport protocol supporting sync or async ``send()``."""

    def send(self, request: OneSayHTTPRequest) -> OneSayHTTPResponse | Awaitable[OneSayHTTPResponse]:
        ...


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuses all HTTP 3xx redirects so bearer tokens and guest secrets never cross origins."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None

    def http_error_301(self, req, fp, code, msg, headers):  # type: ignore[override]
        return fp

    def http_error_302(self, req, fp, code, msg, headers):  # type: ignore[override]
        return fp

    def http_error_303(self, req, fp, code, msg, headers):  # type: ignore[override]
        return fp

    def http_error_307(self, req, fp, code, msg, headers):  # type: ignore[override]
        return fp

    def http_error_308(self, req, fp, code, msg, headers):  # type: ignore[override]
        return fp


def _headers_to_dict(raw_headers: Mapping[str, str] | Any) -> dict[str, str]:
    if raw_headers is None:
        return {}
    if hasattr(raw_headers, "items"):
        return {str(k): str(v) for k, v in raw_headers.items()}
    return {}


def _find_header_ci(headers: Mapping[str, str], target: str) -> str | None:
    lowered = target.lower()
    for key, value in headers.items():
        if key.lower() == lowered:
            return value
    return None


def _read_bounded_body(
    fp: Any,
    *,
    max_bytes: int,
    status_code: int,
    headers: Mapping[str, str],
) -> bytes:
    request_id = _find_header_ci(headers, REQUEST_ID_HEADER)
    raw_content_length = _find_header_ci(headers, "Content-Length")
    if raw_content_length is not None:
        trimmed_cl = raw_content_length.strip()
        try:
            declared = int(trimmed_cl)
        except ValueError:
            raise OneSayError.response_too_large(
                max_bytes,
                status=status_code,
                request_id=request_id,
            ) from None
        if declared < 0 or declared > max_bytes:
            raise OneSayError.response_too_large(
                max_bytes,
                status=status_code,
                request_id=request_id,
            )

    buf = bytearray()
    chunk_limit = OneSayResponseLimits.READ_CHUNK_BYTES
    while True:
        remaining = max_bytes - len(buf)
        to_read = min(chunk_limit, remaining + 1)
        chunk = fp.read(to_read)
        if not chunk:
            break
        if len(buf) + len(chunk) > max_bytes:
            raise OneSayError.response_too_large(
                max_bytes,
                status=status_code,
                request_id=request_id,
            )
        buf.extend(chunk)
    return bytes(buf)


class UrllibOneSayTransport:
    """Zero-dependency stdlib ``urllib.request`` HTTP transport.

    Security and safety guarantees:
    - Zero cookie jar and zero HTTP cache.
    - Refuses all HTTP 3xx redirects to prevent credential forwarding across origins.
    - Enforces ``Content-Length`` pre-checks and streaming chunk bounds (``1 MiB`` Control /
      ``64 KiB`` RTC & Guest) before buffering payloads in memory.
    - Applies bounded per-request HTTP timeouts strictly to Control HTTP requests (never WebRTC).
    """

    def __init__(
        self,
        *,
        ssl_context: ssl.SSLContext | None = None,
        proxies: dict[str, str] | None = None,
    ) -> None:
        self._ssl_context = ssl_context if ssl_context is not None else ssl.create_default_context()
        # Construct OpenerDirector explicitly with HTTP/HTTPS handlers only (zero FileHandler,
        # FTPHandler, DataHandler, or HTTPCookieProcessor).
        opener = urllib.request.OpenerDirector()
        if proxies is not None:
            opener.add_handler(urllib.request.ProxyHandler(dict(proxies)))
        else:
            opener.add_handler(urllib.request.ProxyHandler())
        opener.add_handler(urllib.request.UnknownHandler())
        opener.add_handler(urllib.request.HTTPHandler())
        opener.add_handler(urllib.request.HTTPSHandler(context=self._ssl_context))
        opener.add_handler(urllib.request.HTTPDefaultErrorHandler())
        opener.add_handler(urllib.request.HTTPErrorProcessor())
        opener.add_handler(_NoRedirectHandler())
        self._opener = opener

    def send(self, request: OneSayHTTPRequest) -> OneSayHTTPResponse:
        if not isinstance(request.url, str) or not request.url.strip():
            raise OneSayError.invalid_input("OneSay HTTP request URL must be a non-empty string.")
        try:
            parts = urlsplit(request.url)
            _ = parts.port
        except ValueError as exc:
            raise OneSayError.invalid_input("OneSay HTTP request URL is malformed.") from exc
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            raise OneSayError.invalid_input("UrllibOneSayTransport only supports http:// and https:// URLs.")
        if isinstance(request.max_response_bytes, bool) or request.max_response_bytes < 1:
            raise OneSayError.invalid_input("max_response_bytes must be >= 1.")
        if (
            isinstance(request.timeout_seconds, bool)
            or not math.isfinite(request.timeout_seconds)
            or request.timeout_seconds <= 0.0
        ):
            raise OneSayError.invalid_input("timeout_seconds must be > 0.")

        timeout = min(max(float(request.timeout_seconds), 0.1), OneSayResponseLimits.MAX_HTTP_TIMEOUT_SECONDS)
        url_req = urllib.request.Request(
            url=request.url,
            data=request.body,
            headers=dict(request.headers),
            method=request.method.value,
        )

        response_obj: Any = None
        try:
            try:
                response_obj = self._opener.open(url_req, timeout=timeout)
                status_code = int(getattr(response_obj, "status", response_obj.getcode()))
                headers = _headers_to_dict(response_obj.headers)
                body = _read_bounded_body(
                    response_obj,
                    max_bytes=request.max_response_bytes,
                    status_code=status_code,
                    headers=headers,
                )
                return OneSayHTTPResponse(status_code=status_code, headers=headers, body=body)
            except urllib.error.HTTPError as http_err:
                response_obj = http_err
                status_code = int(http_err.code)
                headers = _headers_to_dict(http_err.headers)
                body = _read_bounded_body(
                    http_err,
                    max_bytes=request.max_response_bytes,
                    status_code=status_code,
                    headers=headers,
                )
                return OneSayHTTPResponse(status_code=status_code, headers=headers, body=body)
        except OneSayError:
            raise
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException, OSError) as exc:
            raise OneSayError.network_unavailable(
                f"OneSay HTTP request failed: {exc}",
                retryable=True,
            ) from exc
        finally:
            if response_obj is not None:
                try:
                    response_obj.close()
                except Exception:
                    pass


__all__ = [
    "OneSayHTTPRequest",
    "OneSayHTTPResponse",
    "OneSayHTTPTransport",
    "OneSayResponseLimits",
    "UrllibOneSayTransport",
]
