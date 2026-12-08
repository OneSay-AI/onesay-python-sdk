"""Strict OneSay Control API clients (public ``OneSayControlClient`` and backend ``OneSayServerClient``)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
import inspect
import json
import math
import re
from typing import Any, Generic, TypeVar
from urllib.parse import quote, urlencode

from .errors import OneSayError
from .generated.generated_models import (
    AgentCallJoinRequest,
    AgentCallJoinResource,
    AgentCallJoinResponse,
    DeviceAgentCallListResponse,
    DeviceAgentCallResource,
    DeviceAgentCallResponse,
    DeviceAgentCallStartRequest,
    DeviceAgentCallState,
    DevicePairingClaimResource,
    DevicePairingConfirmRequest,
    DevicePairingConfirmResponse,
    DevicePairingLookupResource,
    DevicePairingLookupResponse,
    MyDeviceListResponse,
    MyDeviceSummary,
    RTCConnectionAdmissionResource,
    RTCConnectionCreateRequest,
    RTCConnectionCreateResponse,
    RTCConnectionResource,
    RTCConnectionResponse,
    RTCMediaKeysResource,
    RTCMediaKeysResponse,
    RTCRoomPreparationAcceptedResource,
    RTCRoomPreparationAcceptedResponse,
    VisitorConsentRequest,
    VisitorConsentResponse,
    VisitorConsentWithdrawRequest,
    VisitorContentConsentResource,
)
from .generated.generated_spec import (
    DELEGATION_ID_HEADER,
    FORBIDDEN_CLIENT_CREDENTIAL_PREFIXES,
    IDEMPOTENCY_KEY_HEADER,
    REGISTRY_DIGEST_HEADER,
    SDK_CONTRACT_PROTOCOL,
    OneSayAuthMode,
    OneSayContractProtocol,
    OneSayEnvironment,
    OneSayErrorCode,
    OneSayIdempotencyMode,
    OneSayOperationId,
    OperationSpec,
    _normalize_base_url,
    get_operation_spec,
)
from .idempotency import generate_idempotency_key, validate_idempotency_key
from .pairing import (
    ParsedPairingQRCode,
    assert_no_forbidden_secret_fields,
    normalize_pairing_user_code,
    parse_pairing_qr_url,
)
from .transport import (
    OneSayHTTPRequest,
    OneSayHTTPResponse,
    OneSayHTTPTransport,
    OneSayResponseLimits,
    UrllibOneSayTransport,
)

T = TypeVar("T")
TokenProvider = Callable[[], str | Awaitable[str]]

_LEGACY_CONSENT_PROTOCOL_DIGESTS: frozenset[str] = frozenset(
    proto.digest for proto in OneSayContractProtocol if proto.version <= 5
)


_LEADING_BEARER_RE = re.compile(r"^bearer\s+", re.IGNORECASE)


def _strip_leading_bearer(raw: str) -> str:
    value = raw.strip()
    while True:
        match = _LEADING_BEARER_RE.match(value)
        if match is None:
            break
        value = value[match.end() :].strip()
    return value


def is_forbidden_client_credential(raw: str) -> bool:
    """Return True if ``raw`` matches a server-only ``osp_*`` API key (case-insensitive, stripping ``Bearer ``)."""
    if not isinstance(raw, str):
        return False
    normalized = _strip_leading_bearer(raw).lower()
    if normalized.startswith("osp_"):
        return True
    return any(normalized.startswith(prefix.lower()) for prefix in FORBIDDEN_CLIENT_CREDENTIAL_PREFIXES)


def validate_client_bearer_token(raw: str) -> str:
    """Validate a short-lived client bearer token and reject server-only ``osp_*`` secrets or malformed whitespace."""
    if not isinstance(raw, str):
        raise OneSayError(
            code=OneSayErrorCode.AUTHENTICATION_REQUIRED,
            message="Bearer token provider returned a non-string credential.",
            error_type="sdk.auth_missing",
            retryable=False,
        )
    trimmed = raw.strip()
    if not trimmed:
        raise OneSayError(
            code=OneSayErrorCode.AUTHENTICATION_REQUIRED,
            message="Bearer token provider returned an empty credential.",
            error_type="sdk.auth_missing",
            retryable=False,
        )
    for ch in trimmed:
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            raise OneSayError.invalid_input(
                "Bearer token contains invalid control characters.",
                code=OneSayErrorCode.TOKEN_INVALID,
            )
    if is_forbidden_client_credential(trimmed):
        raise OneSayError.forbidden_server_credential()
    if any(ch.isspace() for ch in trimmed):
        raise OneSayError.invalid_input(
            "Bearer token must not contain internal whitespace.",
            code=OneSayErrorCode.TOKEN_INVALID,
        )
    return trimmed


def validate_server_credential(raw: str) -> str:
    """Validate a server API key (``osp_*``) or bearer token for ``OneSayServerClient``."""
    if not isinstance(raw, str):
        raise OneSayError(
            code=OneSayErrorCode.AUTHENTICATION_REQUIRED,
            message="Server credential must be a string.",
            error_type="sdk.auth_missing",
            retryable=False,
        )
    trimmed = raw.strip()
    if not trimmed:
        raise OneSayError(
            code=OneSayErrorCode.AUTHENTICATION_REQUIRED,
            message="Server credential must not be empty.",
            error_type="sdk.auth_missing",
            retryable=False,
        )
    for ch in trimmed:
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            raise OneSayError.invalid_input(
                "Server credential contains invalid control characters.",
                code=OneSayErrorCode.TOKEN_INVALID,
            )
    if any(ch.isspace() for ch in trimmed):
        raise OneSayError.invalid_input(
            "Server credential must not contain internal whitespace.",
            code=OneSayErrorCode.TOKEN_INVALID,
        )
    return trimmed


@dataclass(frozen=True, slots=True)
class OneSayResponse(Generic[T]):
    """Typed wrapper pairing a decoded response payload with HTTP status and ``X-OneSay-Request-ID``."""

    value: T
    status_code: int
    request_id: str | None
    headers: dict[str, str]


@dataclass(frozen=True, slots=True)
class RTCConnectionCreateResult:
    """Result of ``POST /v1/rtc/connections``: either immediate 200/201 admission or 202 preparation."""

    admitted: RTCConnectionAdmissionResource | None = None
    preparing: RTCRoomPreparationAcceptedResource | None = None

    @property
    def is_admitted(self) -> bool:
        return self.admitted is not None

    @property
    def is_preparing(self) -> bool:
        return self.preparing is not None


@dataclass(frozen=True, slots=True)
class DeviceAgentCallStartResult:
    """Result of ``POST /v1/devices/{device_id}/agent-calls``: either 200/201 active call or 202 preparation."""

    started: DeviceAgentCallResource | None = None
    preparing: RTCRoomPreparationAcceptedResource | None = None

    @property
    def is_started(self) -> bool:
        return self.started is not None

    @property
    def is_preparing(self) -> bool:
        return self.preparing is not None


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant {token!r} is not permitted.")


def _validate_registry_digest(raw: str) -> str:
    if not isinstance(raw, str) or len(raw) != 64:
        raise OneSayError.invalid_input(
            f"{REGISTRY_DIGEST_HEADER} must be a 64-character lowercase hex SHA-256 digest."
        )
    for ch in raw:
        if ch not in "0123456789abcdef":
            raise OneSayError.invalid_input(
                f"{REGISTRY_DIGEST_HEADER} must be a 64-character lowercase hex SHA-256 digest."
            )
    return raw


def _validate_served_registry_digest(raw: str) -> str:
    valid = _validate_registry_digest(raw)
    matched = OneSayContractProtocol.from_digest(valid)
    if matched is not None and not matched.served:
        raise OneSayError.invalid_input(
            f"Contract protocol v{matched.version} registry digest is not currently served."
        )
    return valid


def _resolve_protocol_digest(
    contract_protocol: OneSayContractProtocol | None,
    registry_digest: str | None,
) -> str | None:
    if contract_protocol is not None and not contract_protocol.served:
        raise OneSayError.invalid_input(
            f"Contract protocol v{contract_protocol.version} is not currently served; choose a served protocol."
        )
    if registry_digest is not None:
        valid = _validate_served_registry_digest(registry_digest)
        if contract_protocol is not None and contract_protocol.digest != valid:
            raise OneSayError.invalid_input(
                "Configured contract_protocol and registry_digest refer to different contract protocols."
            )
        return valid
    return contract_protocol.digest if contract_protocol is not None else None


def _resolve_visitor_consent_protocol_digest(explicit_digest: str | None) -> str:
    if explicit_digest is not None:
        valid = _validate_served_registry_digest(explicit_digest)
        if valid in _LEGACY_CONSENT_PROTOCOL_DIGESTS:
            raise OneSayError.invalid_input("Visitor content consent requires contract protocol 6 or newer.")
        return valid
    return OneSayContractProtocol.V6.digest


def _encode_json_body(body: Any) -> bytes:
    payload: Any
    if hasattr(body, "to_dict") and callable(body.to_dict):
        payload = body.to_dict()
    else:
        payload = body
    try:
        text = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise OneSayError.invalid_input(f"Unable to encode request body as JSON: {exc}") from exc
    return text.encode("utf-8")


def _decode_json_response(response: OneSayHTTPResponse, model_cls: type[T] | None = None) -> Any:
    if model_cls is None and response.status_code == 204 and not response.body.strip():
        return None
    try:
        parsed = json.loads(response.body.decode("utf-8"), parse_constant=_reject_json_constant)
        if model_cls is None:
            return parsed
        return model_cls.from_dict(parsed)  # type: ignore[attr-defined]
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise OneSayError.response_invalid(
            f"OneSay API response failed schema decoding: {exc}",
            status=response.status_code,
            request_id=response.request_id,
        ) from exc


class _BaseOneSayControlClient:
    """Shared Control API implementation backing ``OneSayControlClient`` and ``OneSayServerClient``."""

    _allow_server_credentials: bool = False

    def __init__(
        self,
        *,
        environment: OneSayEnvironment = OneSayEnvironment.PRODUCTION,
        bearer_token: str | None = None,
        token_provider: TokenProvider | None = None,
        transport: OneSayHTTPTransport | None = None,
        contract_protocol: OneSayContractProtocol | None = None,
        registry_digest: str | None = None,
        default_timeout_seconds: float = OneSayResponseLimits.DEFAULT_HTTP_TIMEOUT_SECONDS,
        default_max_response_bytes: int = OneSayResponseLimits.CONTROL_DEFAULT_MAX_BYTES,
    ) -> None:
        if not isinstance(environment, OneSayEnvironment):
            raise OneSayError.invalid_input("environment must be an OneSayEnvironment instance.")
        try:
            normalized_base = _normalize_base_url(environment.base_url)
        except ValueError as exc:
            raise OneSayError.invalid_input(str(exc)) from exc
        if (
            isinstance(default_timeout_seconds, bool)
            or not math.isfinite(default_timeout_seconds)
            or default_timeout_seconds <= 0.0
            or default_timeout_seconds > OneSayResponseLimits.MAX_HTTP_TIMEOUT_SECONDS
        ):
            raise OneSayError.invalid_input(
                f"default_timeout_seconds must be > 0 and <= {OneSayResponseLimits.MAX_HTTP_TIMEOUT_SECONDS}."
            )
        if isinstance(default_max_response_bytes, bool) or default_max_response_bytes < 1:
            raise OneSayError.invalid_input("default_max_response_bytes must be >= 1.")
        if bearer_token is not None and token_provider is not None:
            raise OneSayError.invalid_input("Provide either bearer_token or token_provider, not both.")

        validated_static_token: str | None = None
        if bearer_token is not None:
            validated_static_token = self._validate_credential(bearer_token)
        if token_provider is not None and not callable(token_provider):
            raise OneSayError.invalid_input("token_provider must be callable.")

        resolved_digest = _resolve_protocol_digest(contract_protocol, registry_digest)

        self.environment: OneSayEnvironment = (
            environment
            if environment.base_url == normalized_base
            else OneSayEnvironment(name=environment.name, base_url=normalized_base)
        )
        self.transport: OneSayHTTPTransport = transport if transport is not None else UrllibOneSayTransport()
        self.contract_protocol: OneSayContractProtocol | None = contract_protocol
        self.registry_digest: str | None = resolved_digest
        self.default_timeout_seconds: float = float(default_timeout_seconds)
        self.default_max_response_bytes: int = int(default_max_response_bytes)
        self._static_token: str | None = validated_static_token
        self._token_provider: TokenProvider | None = token_provider

    def _validate_credential(self, raw: str) -> str:
        if self._allow_server_credentials:
            return validate_server_credential(raw)
        return validate_client_bearer_token(raw)

    def _resolve_bearer_token_sync(self) -> str:
        if self._static_token is not None:
            return self._validate_credential(self._static_token)
        if self._token_provider is not None:
            result = self._token_provider()
            if inspect.isawaitable(result):
                if inspect.iscoroutine(result):
                    result.close()
                raise OneSayError.invalid_input(
                    "Async token_provider requires async client methods (aexecute / a*)."
                )
            return self._validate_credential(result)
        raise OneSayError(
            code=OneSayErrorCode.AUTHENTICATION_REQUIRED,
            message="This operation requires a bearer token; client was initialized in anonymous mode.",
            error_type="sdk.auth_required",
            retryable=False,
        )

    async def _resolve_bearer_token_async(self) -> str:
        if self._static_token is not None:
            return self._validate_credential(self._static_token)
        if self._token_provider is not None:
            result = self._token_provider()
            if inspect.isawaitable(result):
                result = await result
            return self._validate_credential(result)
        raise OneSayError(
            code=OneSayErrorCode.AUTHENTICATION_REQUIRED,
            message="This operation requires a bearer token; client was initialized in anonymous mode.",
            error_type="sdk.auth_required",
            retryable=False,
        )

    def _resolve_operation(self, operation: OneSayOperationId | str) -> OperationSpec:
        spec = get_operation_spec(operation)
        if spec is None:
            raise OneSayError.invalid_input(f"Unknown OneSay operation {operation!r}.")
        return spec

    def _build_url(
        self,
        spec: OperationSpec,
        path_params: Mapping[str, str] | None,
        query: Mapping[str, str] | None,
    ) -> str:
        params = path_params or {}
        resolved_path = spec.path
        for name in spec.path_params:
            raw_value = params.get(name)
            if not isinstance(raw_value, str) or not raw_value:
                raise OneSayError.invalid_input(
                    f"Missing required path parameter {name!r} for {spec.operation_id.value}."
                )
            encoded = quote(raw_value, safe="-._~")
            resolved_path = resolved_path.replace(f"{{{name}}}", encoded)
        if "{" in resolved_path or "}" in resolved_path:
            raise OneSayError.invalid_input(f"Unresolved path template parameter in {resolved_path!r}.")

        url = self.environment.resolve_url(resolved_path)
        if query:
            items = sorted((str(k), str(v)) for k, v in query.items() if v is not None)
            if items:
                url = f"{url}?{urlencode(items)}"
        return url

    def _build_headers_and_request(
        self,
        spec: OperationSpec,
        *,
        url: str,
        bearer_token: str | None,
        body_data: bytes | None,
        idempotency_key: str | None,
        delegation_id: str | None,
        registry_digest: str | None,
        max_response_bytes: int | None,
        timeout_seconds: float | None,
    ) -> OneSayHTTPRequest:
        effective_max_bytes = self.default_max_response_bytes if max_response_bytes is None else max_response_bytes
        effective_timeout = self.default_timeout_seconds if timeout_seconds is None else timeout_seconds
        if isinstance(effective_max_bytes, bool) or effective_max_bytes < 1:
            raise OneSayError.invalid_input("max_response_bytes must be >= 1.")
        if (
            isinstance(effective_timeout, bool)
            or not math.isfinite(effective_timeout)
            or effective_timeout <= 0.0
            or effective_timeout > OneSayResponseLimits.MAX_HTTP_TIMEOUT_SECONDS
        ):
            raise OneSayError.invalid_input(
                f"timeout_seconds must be > 0 and <= {OneSayResponseLimits.MAX_HTTP_TIMEOUT_SECONDS}."
            )

        headers: dict[str, str] = {"Accept": "application/json"}

        # Authorization is strictly omitted for anonymous and provisioning-code endpoints.
        if bearer_token is not None:
            headers["Authorization"] = f"Bearer {bearer_token}"

        # Canonical Idempotency-Key header.
        if spec.idempotency == OneSayIdempotencyMode.REQUIRED:
            key = idempotency_key if idempotency_key is not None else generate_idempotency_key()
            headers[IDEMPOTENCY_KEY_HEADER] = validate_idempotency_key(key)
        elif idempotency_key is not None:
            headers[IDEMPOTENCY_KEY_HEADER] = validate_idempotency_key(idempotency_key)

        # Canonical OneSay-Delegation-Id header.
        if delegation_id is not None:
            if not isinstance(delegation_id, str):
                raise OneSayError.invalid_input(f"{DELEGATION_ID_HEADER} must be a string.")
            trimmed_delegation = delegation_id.strip()
            if not trimmed_delegation:
                raise OneSayError.invalid_input(f"{DELEGATION_ID_HEADER} must not be empty.")
            for ch in trimmed_delegation:
                code = ord(ch)
                if code < 0x20 or code == 0x7F:
                    raise OneSayError.invalid_input(f"{DELEGATION_ID_HEADER} contains control characters.")
            headers[DELEGATION_ID_HEADER] = trimmed_delegation

        # Canonical OneSay-Registry-Digest header:
        # 1. NEVER sent on Device-principal operations (Devices bind protocol via capability/token exchange).
        # 2. NEVER sent on operations with admits_registry_digest == False.
        # 3. NEVER auto-attached on anonymous endpoints or unserved protocols (e.g. unserved v7 pairing ops).
        is_device_op = spec.is_device_principal or spec.auth in (
            OneSayAuthMode.DEVICE_SECRET,
            OneSayAuthMode.PROVISIONING_CODE,
        )
        if is_device_op:
            if registry_digest is not None:
                raise OneSayError.invalid_input(
                    f"Device-principal operation {spec.operation_id.value!r} must not send {REGISTRY_DIGEST_HEADER}."
                )
        elif not spec.admits_registry_digest:
            if registry_digest is not None:
                raise OneSayError.invalid_input(
                    f"Operation {spec.operation_id.value!r} does not admit {REGISTRY_DIGEST_HEADER}."
                )
        else:
            if registry_digest is not None:
                headers[REGISTRY_DIGEST_HEADER] = _validate_served_registry_digest(registry_digest)
            elif spec.auth != OneSayAuthMode.ANONYMOUS:
                min_proto = OneSayContractProtocol.from_version(spec.minimum_protocol)
                operation_protocol_served = (
                    spec.minimum_protocol <= SDK_CONTRACT_PROTOCOL
                    or (min_proto is not None and min_proto.served)
                )
                if operation_protocol_served:
                    if self.registry_digest is not None:
                        headers[REGISTRY_DIGEST_HEADER] = self.registry_digest
                    elif spec.minimum_protocol > SDK_CONTRACT_PROTOCOL and min_proto is not None and min_proto.served:
                        headers[REGISTRY_DIGEST_HEADER] = min_proto.digest

        if body_data is not None:
            headers["Content-Type"] = "application/json"

        return OneSayHTTPRequest(
            method=spec.method,
            url=url,
            headers=headers,
            body=body_data,
            timeout_seconds=float(effective_timeout),
            max_response_bytes=int(effective_max_bytes),
        )

    def _validate_http_response(
        self,
        response: OneSayHTTPResponse,
        *,
        max_response_bytes: int,
        accepted_status_codes: Iterable[int] | None,
    ) -> OneSayHTTPResponse:
        if len(response.body) > max_response_bytes:
            raise OneSayError.response_too_large(
                max_response_bytes,
                status=response.status_code,
                request_id=response.request_id,
            )
        if accepted_status_codes is not None:
            ok = response.status_code in set(accepted_status_codes)
        else:
            ok = 200 <= response.status_code <= 299
        if not ok:
            raise OneSayError.decode(
                response.body,
                status=response.status_code,
                header_request_id=response.request_id,
                retry_after_ms=response.retry_after_ms,
            )
        return response

    # ---- Generic Synchronous Execution ----

    def execute_raw(
        self,
        operation: OneSayOperationId | str,
        *,
        path_params: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
        body_data: bytes | None = None,
        idempotency_key: str | None = None,
        delegation_id: str | None = None,
        registry_digest: str | None = None,
        max_response_bytes: int | None = None,
        timeout_seconds: float | None = None,
        accepted_status_codes: Iterable[int] | None = None,
    ) -> OneSayHTTPResponse:
        spec = self._resolve_operation(operation)
        url = self._build_url(spec, path_params, query)
        bearer_token: str | None = None
        if spec.auth in (OneSayAuthMode.BEARER, OneSayAuthMode.DEVICE_SECRET):
            bearer_token = self._resolve_bearer_token_sync()

        request = self._build_headers_and_request(
            spec,
            url=url,
            bearer_token=bearer_token,
            body_data=body_data,
            idempotency_key=idempotency_key,
            delegation_id=delegation_id,
            registry_digest=registry_digest,
            max_response_bytes=max_response_bytes,
            timeout_seconds=timeout_seconds,
        )
        raw_result = self.transport.send(request)
        if inspect.isawaitable(raw_result):
            if inspect.iscoroutine(raw_result):
                raw_result.close()
            raise OneSayError.invalid_input(
                "Async transport requires async client methods (aexecute / aexecute_raw)."
            )
        return self._validate_http_response(
            raw_result,
            max_response_bytes=request.max_response_bytes,
            accepted_status_codes=accepted_status_codes,
        )

    def execute(
        self,
        operation: OneSayOperationId | str,
        *,
        path_params: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
        body: Any | None = None,
        idempotency_key: str | None = None,
        delegation_id: str | None = None,
        registry_digest: str | None = None,
        max_response_bytes: int | None = None,
        timeout_seconds: float | None = None,
        response_model: type[T] | None = None,
    ) -> OneSayResponse[Any]:
        encoded_body = _encode_json_body(body) if body is not None else None
        raw = self.execute_raw(
            operation,
            path_params=path_params,
            query=query,
            body_data=encoded_body,
            idempotency_key=idempotency_key,
            delegation_id=delegation_id,
            registry_digest=registry_digest,
            max_response_bytes=max_response_bytes,
            timeout_seconds=timeout_seconds,
        )
        decoded = _decode_json_response(raw, response_model)
        return OneSayResponse(
            value=decoded,
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )

    # ---- Generic Async Execution ----

    async def aexecute_raw(
        self,
        operation: OneSayOperationId | str,
        *,
        path_params: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
        body_data: bytes | None = None,
        idempotency_key: str | None = None,
        delegation_id: str | None = None,
        registry_digest: str | None = None,
        max_response_bytes: int | None = None,
        timeout_seconds: float | None = None,
        accepted_status_codes: Iterable[int] | None = None,
    ) -> OneSayHTTPResponse:
        spec = self._resolve_operation(operation)
        url = self._build_url(spec, path_params, query)
        bearer_token: str | None = None
        if spec.auth in (OneSayAuthMode.BEARER, OneSayAuthMode.DEVICE_SECRET):
            bearer_token = await self._resolve_bearer_token_async()

        request = self._build_headers_and_request(
            spec,
            url=url,
            bearer_token=bearer_token,
            body_data=body_data,
            idempotency_key=idempotency_key,
            delegation_id=delegation_id,
            registry_digest=registry_digest,
            max_response_bytes=max_response_bytes,
            timeout_seconds=timeout_seconds,
        )
        send_fn = self.transport.send
        if inspect.iscoroutinefunction(send_fn):
            response = await send_fn(request)
        else:
            # Offload blocking stdlib urllib I/O to worker thread so asyncio loop stays responsive.
            raw_result = await asyncio.to_thread(send_fn, request)
            response = await raw_result if inspect.isawaitable(raw_result) else raw_result
        return self._validate_http_response(
            response,
            max_response_bytes=request.max_response_bytes,
            accepted_status_codes=accepted_status_codes,
        )

    async def aexecute(
        self,
        operation: OneSayOperationId | str,
        *,
        path_params: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
        body: Any | None = None,
        idempotency_key: str | None = None,
        delegation_id: str | None = None,
        registry_digest: str | None = None,
        max_response_bytes: int | None = None,
        timeout_seconds: float | None = None,
        response_model: type[T] | None = None,
    ) -> OneSayResponse[Any]:
        encoded_body = _encode_json_body(body) if body is not None else None
        raw = await self.aexecute_raw(
            operation,
            path_params=path_params,
            query=query,
            body_data=encoded_body,
            idempotency_key=idempotency_key,
            delegation_id=delegation_id,
            registry_digest=registry_digest,
            max_response_bytes=max_response_bytes,
            timeout_seconds=timeout_seconds,
        )
        decoded = _decode_json_response(raw, response_model)
        return OneSayResponse(
            value=decoded,
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )

    # ---- Strongly-Typed RTC Operations ----

    def _parse_create_rtc_connection(self, raw: OneSayHTTPResponse) -> OneSayResponse[RTCConnectionCreateResult]:
        if raw.status_code == 202:
            prep: RTCRoomPreparationAcceptedResponse = _decode_json_response(raw, RTCRoomPreparationAcceptedResponse)
            return OneSayResponse(
                value=RTCConnectionCreateResult(preparing=prep.data),
                status_code=raw.status_code,
                request_id=raw.request_id,
                headers=raw.headers,
            )
        admitted: RTCConnectionCreateResponse = _decode_json_response(raw, RTCConnectionCreateResponse)
        return OneSayResponse(
            value=RTCConnectionCreateResult(admitted=admitted.data),
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )

    def create_rtc_connection(
        self,
        request: RTCConnectionCreateRequest,
        *,
        idempotency_key: str | None = None,
        delegation_id: str | None = None,
        registry_digest: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[RTCConnectionCreateResult]:
        raw = self.execute_raw(
            OneSayOperationId.CREATE_RTC_CONNECTION,
            body_data=_encode_json_body(request),
            idempotency_key=idempotency_key,
            delegation_id=delegation_id,
            registry_digest=registry_digest,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            accepted_status_codes=(200, 201, 202),
        )
        return self._parse_create_rtc_connection(raw)

    async def acreate_rtc_connection(
        self,
        request: RTCConnectionCreateRequest,
        *,
        idempotency_key: str | None = None,
        delegation_id: str | None = None,
        registry_digest: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[RTCConnectionCreateResult]:
        raw = await self.aexecute_raw(
            OneSayOperationId.CREATE_RTC_CONNECTION,
            body_data=_encode_json_body(request),
            idempotency_key=idempotency_key,
            delegation_id=delegation_id,
            registry_digest=registry_digest,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            accepted_status_codes=(200, 201, 202),
        )
        return self._parse_create_rtc_connection(raw)

    def _validate_rtc_connection_id(
        self,
        response: OneSayResponse[RTCConnectionResponse],
        connection_id: str,
        action: str,
    ) -> OneSayResponse[RTCConnectionResource]:
        if response.value.data.connection_id != connection_id:
            raise OneSayError(
                code=OneSayErrorCode.MESSAGE_INVALID,
                message=f"RTC {action} response targeted a different connection identifier.",
                error_type="sdk.rtc_connection_mismatch",
                request_id=response.request_id,
                status=response.status_code,
                retryable=False,
            )
        return OneSayResponse(
            value=response.value.data,
            status_code=response.status_code,
            request_id=response.request_id,
            headers=response.headers,
        )

    def get_rtc_connection(
        self,
        connection_id: str,
        *,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[RTCConnectionResource]:
        resp = self.execute(
            OneSayOperationId.GET_RTC_CONNECTION,
            path_params={"connection_id": connection_id},
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=RTCConnectionResponse,
        )
        return self._validate_rtc_connection_id(resp, connection_id, "connection")

    async def aget_rtc_connection(
        self,
        connection_id: str,
        *,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[RTCConnectionResource]:
        resp = await self.aexecute(
            OneSayOperationId.GET_RTC_CONNECTION,
            path_params={"connection_id": connection_id},
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=RTCConnectionResponse,
        )
        return self._validate_rtc_connection_id(resp, connection_id, "connection")

    def revoke_rtc_connection(
        self,
        connection_id: str,
        *,
        idempotency_key: str | None = None,
        delegation_id: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[RTCConnectionResource]:
        resp = self.execute(
            OneSayOperationId.REVOKE_RTC_CONNECTION,
            path_params={"connection_id": connection_id},
            body={},
            idempotency_key=idempotency_key,
            delegation_id=delegation_id,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=RTCConnectionResponse,
        )
        return self._validate_rtc_connection_id(resp, connection_id, "revoke")

    async def arevoke_rtc_connection(
        self,
        connection_id: str,
        *,
        idempotency_key: str | None = None,
        delegation_id: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[RTCConnectionResource]:
        resp = await self.aexecute(
            OneSayOperationId.REVOKE_RTC_CONNECTION,
            path_params={"connection_id": connection_id},
            body={},
            idempotency_key=idempotency_key,
            delegation_id=delegation_id,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=RTCConnectionResponse,
        )
        return self._validate_rtc_connection_id(resp, connection_id, "revoke")

    def get_rtc_media_keys(
        self,
        connection_id: str,
        *,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[RTCMediaKeysResource]:
        resp = self.execute(
            OneSayOperationId.GET_RTC_MEDIA_KEYS,
            path_params={"connection_id": connection_id},
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=RTCMediaKeysResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    async def aget_rtc_media_keys(
        self,
        connection_id: str,
        *,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[RTCMediaKeysResource]:
        resp = await self.aexecute(
            OneSayOperationId.GET_RTC_MEDIA_KEYS,
            path_params={"connection_id": connection_id},
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=RTCMediaKeysResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    def _parse_start_device_agent_call(self, raw: OneSayHTTPResponse) -> OneSayResponse[DeviceAgentCallStartResult]:
        if raw.status_code == 202:
            prep: RTCRoomPreparationAcceptedResponse = _decode_json_response(raw, RTCRoomPreparationAcceptedResponse)
            return OneSayResponse(
                value=DeviceAgentCallStartResult(preparing=prep.data),
                status_code=raw.status_code,
                request_id=raw.request_id,
                headers=raw.headers,
            )
        started: DeviceAgentCallResponse = _decode_json_response(raw, DeviceAgentCallResponse)
        return OneSayResponse(
            value=DeviceAgentCallStartResult(started=started.data),
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )

    def start_device_agent_call(
        self,
        device_id: str,
        request: DeviceAgentCallStartRequest,
        *,
        idempotency_key: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[DeviceAgentCallStartResult]:
        raw = self.execute_raw(
            OneSayOperationId.START_DEVICE_AGENT_CALL,
            path_params={"device_id": device_id},
            body_data=_encode_json_body(request),
            idempotency_key=idempotency_key,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            accepted_status_codes=(200, 201, 202),
        )
        return self._parse_start_device_agent_call(raw)

    async def astart_device_agent_call(
        self,
        device_id: str,
        request: DeviceAgentCallStartRequest,
        *,
        idempotency_key: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[DeviceAgentCallStartResult]:
        raw = await self.aexecute_raw(
            OneSayOperationId.START_DEVICE_AGENT_CALL,
            path_params={"device_id": device_id},
            body_data=_encode_json_body(request),
            idempotency_key=idempotency_key,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            accepted_status_codes=(200, 201, 202),
        )
        return self._parse_start_device_agent_call(raw)

    def get_device_agent_call(
        self,
        device_id: str,
        *,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[tuple[DeviceAgentCallState, ...]]:
        resp = self.execute(
            OneSayOperationId.GET_DEVICE_AGENT_CALL,
            path_params={"device_id": device_id},
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=DeviceAgentCallListResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    async def aget_device_agent_call(
        self,
        device_id: str,
        *,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[tuple[DeviceAgentCallState, ...]]:
        resp = await self.aexecute(
            OneSayOperationId.GET_DEVICE_AGENT_CALL,
            path_params={"device_id": device_id},
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=DeviceAgentCallListResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    # ---- Strongly-Typed Guest Agent Call & Visitor Consent Operations ----

    def _effective_join_digest(
        self,
        request: AgentCallJoinRequest,
        protocol_digest: str | None,
    ) -> str | None:
        if request.visitor_content_consent is not None:
            return _resolve_visitor_consent_protocol_digest(protocol_digest)
        return protocol_digest

    def join_agent_call(
        self,
        request: AgentCallJoinRequest,
        *,
        idempotency_key: str | None = None,
        protocol_digest: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[AgentCallJoinResource]:
        resp = self.execute(
            OneSayOperationId.JOIN_AGENT_CALL,
            body=request,
            idempotency_key=idempotency_key,
            registry_digest=self._effective_join_digest(request, protocol_digest),
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=AgentCallJoinResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    async def ajoin_agent_call(
        self,
        request: AgentCallJoinRequest,
        *,
        idempotency_key: str | None = None,
        protocol_digest: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[AgentCallJoinResource]:
        resp = await self.aexecute(
            OneSayOperationId.JOIN_AGENT_CALL,
            body=request,
            idempotency_key=idempotency_key,
            registry_digest=self._effective_join_digest(request, protocol_digest),
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=AgentCallJoinResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    def grant_visitor_content_consent(
        self,
        request: VisitorConsentRequest,
        *,
        idempotency_key: str | None = None,
        protocol_digest: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[VisitorContentConsentResource]:
        effective_digest = _resolve_visitor_consent_protocol_digest(protocol_digest)
        resp = self.execute(
            OneSayOperationId.GRANT_VISITOR_CONTENT_CONSENT,
            body=request,
            idempotency_key=idempotency_key,
            registry_digest=effective_digest,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=VisitorConsentResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    async def agrant_visitor_content_consent(
        self,
        request: VisitorConsentRequest,
        *,
        idempotency_key: str | None = None,
        protocol_digest: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[VisitorContentConsentResource]:
        effective_digest = _resolve_visitor_consent_protocol_digest(protocol_digest)
        resp = await self.aexecute(
            OneSayOperationId.GRANT_VISITOR_CONTENT_CONSENT,
            body=request,
            idempotency_key=idempotency_key,
            registry_digest=effective_digest,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=VisitorConsentResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    def withdraw_visitor_content_consent(
        self,
        request: VisitorConsentWithdrawRequest,
        *,
        idempotency_key: str | None = None,
        protocol_digest: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[VisitorContentConsentResource]:
        effective_digest = _resolve_visitor_consent_protocol_digest(protocol_digest)
        resp = self.execute(
            OneSayOperationId.WITHDRAW_VISITOR_CONTENT_CONSENT,
            body=request,
            idempotency_key=idempotency_key,
            registry_digest=effective_digest,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=VisitorConsentResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    async def awithdraw_visitor_content_consent(
        self,
        request: VisitorConsentWithdrawRequest,
        *,
        idempotency_key: str | None = None,
        protocol_digest: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[VisitorContentConsentResource]:
        effective_digest = _resolve_visitor_consent_protocol_digest(protocol_digest)
        resp = await self.aexecute(
            OneSayOperationId.WITHDRAW_VISITOR_CONTENT_CONSENT,
            body=request,
            idempotency_key=idempotency_key,
            registry_digest=effective_digest,
            max_response_bytes=OneSayResponseLimits.RTC_AND_GUEST_MAX_BYTES,
            timeout_seconds=timeout_seconds,
            response_model=VisitorConsentResponse,
        )
        return OneSayResponse(
            value=resp.value.data,
            status_code=resp.status_code,
            request_id=resp.request_id,
            headers=resp.headers,
        )

    # ---- Strongly-Typed Hardware Companion Pairing Operations (RFC 8628) ----

    def parse_pairing_qr_url(
        self,
        raw_url: str,
        *,
        allowed_hosts: Iterable[str] | None = None,
    ) -> ParsedPairingQRCode:
        return parse_pairing_qr_url(raw_url, allowed_hosts=allowed_hosts)

    def normalize_pairing_user_code(self, raw_code: str) -> str:
        return normalize_pairing_user_code(raw_code)

    def lookup_device_pairing(
        self,
        user_code: str,
        *,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[DevicePairingLookupResource]:
        normalized = normalize_pairing_user_code(user_code)
        raw = self.execute_raw(
            OneSayOperationId.LOOKUP_DEVICE_PAIRING_SESSION,
            query={"user_code": normalized},
            timeout_seconds=timeout_seconds,
        )
        assert_no_forbidden_secret_fields(raw.body)
        envelope: DevicePairingLookupResponse = _decode_json_response(raw, DevicePairingLookupResponse)
        return OneSayResponse(
            value=envelope.data,
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )

    async def alookup_device_pairing(
        self,
        user_code: str,
        *,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[DevicePairingLookupResource]:
        normalized = normalize_pairing_user_code(user_code)
        raw = await self.aexecute_raw(
            OneSayOperationId.LOOKUP_DEVICE_PAIRING_SESSION,
            query={"user_code": normalized},
            timeout_seconds=timeout_seconds,
        )
        assert_no_forbidden_secret_fields(raw.body)
        envelope: DevicePairingLookupResponse = _decode_json_response(raw, DevicePairingLookupResponse)
        return OneSayResponse(
            value=envelope.data,
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )

    def _normalized_claim_request(self, request: DevicePairingConfirmRequest) -> DevicePairingConfirmRequest:
        normalized_code = normalize_pairing_user_code(request.user_code)
        return DevicePairingConfirmRequest(
            user_code=normalized_code,
            workspace_mode=request.workspace_mode,
            project_id=request.project_id,
            environment_id=request.environment_id,
            device_name=request.device_name,
            transfer_confirmed=request.transfer_confirmed,
            copy_configuration=request.copy_configuration,
        )

    def claim_device_pairing(
        self,
        request: DevicePairingConfirmRequest,
        *,
        idempotency_key: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[DevicePairingClaimResource]:
        normalized_req = self._normalized_claim_request(request)
        raw = self.execute_raw(
            OneSayOperationId.CLAIM_DEVICE_PAIRING_SESSION,
            body_data=_encode_json_body(normalized_req),
            idempotency_key=idempotency_key,
            timeout_seconds=timeout_seconds,
        )
        assert_no_forbidden_secret_fields(raw.body)
        envelope: DevicePairingConfirmResponse = _decode_json_response(raw, DevicePairingConfirmResponse)
        return OneSayResponse(
            value=envelope.data,
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )

    async def aclaim_device_pairing(
        self,
        request: DevicePairingConfirmRequest,
        *,
        idempotency_key: str | None = None,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[DevicePairingClaimResource]:
        normalized_req = self._normalized_claim_request(request)
        raw = await self.aexecute_raw(
            OneSayOperationId.CLAIM_DEVICE_PAIRING_SESSION,
            body_data=_encode_json_body(normalized_req),
            idempotency_key=idempotency_key,
            timeout_seconds=timeout_seconds,
        )
        assert_no_forbidden_secret_fields(raw.body)
        envelope: DevicePairingConfirmResponse = _decode_json_response(raw, DevicePairingConfirmResponse)
        return OneSayResponse(
            value=envelope.data,
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )

    def list_my_devices(
        self,
        *,
        include_revoked: bool = False,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[tuple[MyDeviceSummary, ...]]:
        query = {"include_revoked": "true"} if include_revoked else None
        raw = self.execute_raw(
            OneSayOperationId.LIST_MY_DEVICES,
            query=query,
            timeout_seconds=timeout_seconds,
        )
        assert_no_forbidden_secret_fields(raw.body)
        envelope: MyDeviceListResponse = _decode_json_response(raw, MyDeviceListResponse)
        return OneSayResponse(
            value=envelope.data,
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )

    async def alist_my_devices(
        self,
        *,
        include_revoked: bool = False,
        timeout_seconds: float | None = None,
    ) -> OneSayResponse[tuple[MyDeviceSummary, ...]]:
        query = {"include_revoked": "true"} if include_revoked else None
        raw = await self.aexecute_raw(
            OneSayOperationId.LIST_MY_DEVICES,
            query=query,
            timeout_seconds=timeout_seconds,
        )
        assert_no_forbidden_secret_fields(raw.body)
        envelope: MyDeviceListResponse = _decode_json_response(raw, MyDeviceListResponse)
        return OneSayResponse(
            value=envelope.data,
            status_code=raw.status_code,
            request_id=raw.request_id,
            headers=raw.headers,
        )


class OneSayControlClient(_BaseOneSayControlClient):
    """Public/client-safe OneSay Control API client.

    Strictly rejects server-only ``osp_*`` API keys both at construction time and on every
    ``token_provider`` invocation. Use ``OneSayServerClient`` on trusted backend servers
    that authenticate with ``osp_*`` API keys.
    """

    _allow_server_credentials: bool = False


class OneSayServerClient(_BaseOneSayControlClient):
    """Trusted server/backend OneSay Control API client.

    Permits authenticating with a server API key (``osp_*``) via ``api_key=...`` or a
    short-lived bearer token / ``token_provider``. Never distribute ``osp_*`` credentials
    in end-user client applications.
    """

    _allow_server_credentials: bool = True

    def __init__(
        self,
        *,
        environment: OneSayEnvironment = OneSayEnvironment.PRODUCTION,
        api_key: str | None = None,
        bearer_token: str | None = None,
        token_provider: TokenProvider | None = None,
        transport: OneSayHTTPTransport | None = None,
        contract_protocol: OneSayContractProtocol | None = None,
        registry_digest: str | None = None,
        default_timeout_seconds: float = OneSayResponseLimits.DEFAULT_HTTP_TIMEOUT_SECONDS,
        default_max_response_bytes: int = OneSayResponseLimits.CONTROL_DEFAULT_MAX_BYTES,
    ) -> None:
        supplied = sum(x is not None for x in (api_key, bearer_token, token_provider))
        if supplied > 1:
            raise OneSayError.invalid_input(
                "Provide at most one of api_key, bearer_token, or token_provider."
            )
        resolved_token = api_key if api_key is not None else bearer_token
        super().__init__(
            environment=environment,
            bearer_token=resolved_token,
            token_provider=token_provider,
            transport=transport,
            contract_protocol=contract_protocol,
            registry_digest=registry_digest,
            default_timeout_seconds=default_timeout_seconds,
            default_max_response_bytes=default_max_response_bytes,
        )


__all__ = [
    "DeviceAgentCallStartResult",
    "OneSayControlClient",
    "OneSayResponse",
    "OneSayServerClient",
    "RTCConnectionCreateResult",
    "TokenProvider",
    "is_forbidden_client_credential",
    "validate_client_bearer_token",
    "validate_server_credential",
]
