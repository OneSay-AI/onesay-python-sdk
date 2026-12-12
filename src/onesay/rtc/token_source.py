"""Model-2 pre-join RTC token source (Guest, Authenticated Room, Device) and post-disconnect diagnostics."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import threading
from typing import Any, Final
from urllib.parse import urlsplit

from ..control.client import OneSayControlClient, TokenProvider, _BaseOneSayControlClient
from ..control.errors import OneSayError
from ..control.generated.generated_models import (
    AgentCallJoinRequest,
    DeviceAgentCallStartRequest,
    DeviceAgentCallState,
    RTCConnectionAgentOptions,
    RTCConnectionCapabilities,
    RTCConnectionCreateRequest,
    RTCConnectionMaterial,
    VisitorConsentRequest,
    VisitorConsentWithdrawRequest,
    VisitorContentConsentDecisionInput,
    VisitorContentConsentResource,
)
from ..control.generated.generated_spec import OneSayEnvironment, OneSayErrorCode
from ..control.idempotency import (
    derive_room_preparation_key,
    generate_idempotency_key,
    validate_idempotency_key,
)
from ..control.transport import OneSayHTTPTransport, UrllibOneSayTransport
from .consent import OneSayConsentReducer, OneSayVisitorConsentSnapshot

SleepFn = Callable[[float], Awaitable[None]]
KeyGeneratorFn = Callable[[], str]

MAX_ROOM_PREPARATION_ATTEMPTS: Final[int] = 20
MAX_ROOM_PREPARATION_RETRY_DELAY_MS: Final[int] = 5_000
# The default agent profile for Mode C device-initiated calls: "call", the Environment's realtime Agent, the one
# profile OneSay offers. The service refuses any other profile with resource_not_found.
DEFAULT_DEVICE_AGENT_PROFILE: Final[str] = "call"
_GUEST_SECRET_LENGTH: Final[int] = 43
_URL_SAFE_BYTES: Final[frozenset[int]] = frozenset(
    list(range(0x30, 0x3A))
    + list(range(0x41, 0x5B))
    + list(range(0x61, 0x7B))
    + [0x2D, 0x5F]
)


def _zeroize_bytearray(buf: bytearray) -> None:
    for idx in range(len(buf)):
        buf[idx] = 0
    buf.clear()


def _is_valid_guest_secret(value: str) -> bool:
    if not isinstance(value, str):
        return False
    raw = value.encode("utf-8", errors="surrogatepass")
    if len(raw) != _GUEST_SECRET_LENGTH:
        return False
    return all(b in _URL_SAFE_BYTES for b in raw)


def _validate_display_name(display_name: str) -> str:
    if not isinstance(display_name, str):
        raise OneSayError.invalid_input("display_name must be a non-empty string.")
    trimmed = display_name.strip()
    if not trimmed or len(display_name) > 64:
        raise OneSayError.invalid_input("display_name must be 1 to 64 printable characters.")
    for ch in display_name:
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            raise OneSayError.invalid_input("display_name must not contain control characters.")
    return display_name


def _is_admitted_connection_state(state: str) -> bool:
    return state in ("prepared", "active")


def _is_valid_three_segment_jwt(token: str) -> bool:
    if not isinstance(token, str):
        return False
    raw = token.encode("utf-8", errors="surrogatepass")
    if not raw or len(raw) > 8192:
        return False
    segments = token.split(".")
    if len(segments) != 3:
        return False
    for segment in segments:
        seg_bytes = segment.encode("utf-8", errors="surrogatepass")
        if not seg_bytes or not all(b in _URL_SAFE_BYTES for b in seg_bytes):
            return False
    return True


def _validate_connection_material(
    material: RTCConnectionMaterial,
    *,
    status: int | None,
    request_id: str | None,
) -> tuple[str, str]:
    if material.type_ != "livekit.v1":
        raise OneSayError.response_invalid(
            f"Unsupported RTC connection material type {material.type_!r}.",
            status=status,
            request_id=request_id,
        )
    trimmed_url = material.server_url.strip() if isinstance(material.server_url, str) else ""
    if not trimmed_url or len(trimmed_url) > 2048 or "?" in trimmed_url or "#" in trimmed_url:
        raise OneSayError.response_invalid(
            "RTC connection material server_url is invalid.",
            status=status,
            request_id=request_id,
        )
    try:
        parts = urlsplit(trimmed_url)
        _ = parts.port
    except ValueError:
        raise OneSayError.response_invalid(
            "RTC connection material server_url is invalid.",
            status=status,
            request_id=request_id,
        ) from None
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if (
        not scheme
        or not host
        or not parts.netloc
        or parts.username is not None
        or parts.password is not None
        or "@" in parts.netloc
        or parts.query
        or parts.fragment
    ):
        raise OneSayError.response_invalid(
            "RTC connection material server_url is invalid.",
            status=status,
            request_id=request_id,
        )
    is_loopback = host in ("localhost", "127.0.0.1", "::1")
    if not (scheme == "wss" or (scheme == "ws" and is_loopback)):
        raise OneSayError.response_invalid(
            "RTC connection material server_url must use wss:// (or loopback ws://).",
            status=status,
            request_id=request_id,
        )

    # Deliberately never checks JWT expiry against local device wall clock:
    # livekit-server validates token expiry authoritatively.
    token = material.access_token.strip() if isinstance(material.access_token, str) else ""
    if not _is_valid_three_segment_jwt(token):
        raise OneSayError.response_invalid(
            "RTC connection material access_token is not a valid 3-segment JWT.",
            status=status,
            request_id=request_id,
        )
    return trimmed_url, token


@dataclass(frozen=True, slots=True)
class OneSayAdmissionSnapshot:
    """Non-secret metadata captured from the latest successful pre-join admission."""

    room_id: str | None
    connection_id: str | None
    participant_id: str | None
    agent_call_link_id: str | None = None
    connection_generation: int | None = None
    consent: OneSayVisitorConsentSnapshot | None = None
    capabilities: RTCConnectionCapabilities | None = None
    microphone_publication_id: str | None = None


@dataclass(slots=True)
class OneSayConnectionMaterial:
    """Pre-join connection material handed directly to stock ``livekit.rtc.Room.connect()``."""

    server_url: str
    participant_token: str
    participant_name: str | None = None
    room_name: str | None = None
    admission: OneSayAdmissionSnapshot | None = None

    def clear_token(self) -> None:
        """Drop the in-memory participant token reference immediately after Room.connect consumes it."""
        self.participant_token = ""


@dataclass(frozen=True, slots=True)
class OneSayCallEndInfo:
    """Post-disconnect diagnostic summary read from OneSay Control after Room disconnection."""

    connection_id: str | None
    room_id: str | None
    state: str
    end_reason: str | None
    revoked_at: str | None = None


class OneSayTokenSource:
    """Pre-join OneSay RTC token source supporting Guest, Authenticated Room, and Device modes.

    Architectural guarantees:
    - Zero local wall-clock JWT expiry validation.
    - Zero post-join Control mutation calls and zero client-side call-expiry timers.
    - In-memory ``join_secret`` and ``rejoin_secret`` buffers are zeroized immediately on
      ``clear_secrets()``, cancelling in-flight tasks and preventing late responses from
      writing back secrets or returning credentials.
    """

    def __init__(
        self,
        *,
        mode: str,
        environment: OneSayEnvironment = OneSayEnvironment.PRODUCTION,
        transport: OneSayHTTPTransport | None = None,
        sleep_fn: SleepFn | None = None,
        idempotency_key_generator: KeyGeneratorFn | None = None,
        # Guest fields
        join_secret: str | None = None,
        display_name: str | None = None,
        rejoin_secret: str | None = None,
        visitor_content_consent: VisitorContentConsentDecisionInput | None = None,
        protocol_digest: str | None = None,
        # Authenticated fields
        control: _BaseOneSayControlClient | None = None,
        room_id: str | None = None,
        app_session_id: str | None = None,
        delegation_id: str | None = None,
        media_encryption: str | None = None,
        microphone_source_id: str | None = None,
        agent: RTCConnectionAgentOptions | None = None,
        # Device fields
        device_id: str | None = None,
        agent_profile: str = DEFAULT_DEVICE_AGENT_PROFILE,
        source_id: str | None = None,
        device_access_token_provider: TokenProvider | None = None,
        # Shared optional initial idempotency key
        idempotency_key: str | None = None,
    ) -> None:
        if mode not in ("guest", "authenticated", "device"):
            raise OneSayError.invalid_input(f"Unsupported OneSayTokenSource mode {mode!r}.")
        self._mode = mode
        self._environment = environment
        self._transport: OneSayHTTPTransport = transport if transport is not None else UrllibOneSayTransport()
        self._sleep_fn: SleepFn = sleep_fn if sleep_fn is not None else asyncio.sleep
        self._idempotency_key_generator: KeyGeneratorFn = (
            idempotency_key_generator if idempotency_key_generator is not None else generate_idempotency_key
        )

        self._display_name = display_name
        self._visitor_content_consent = visitor_content_consent
        self._protocol_digest = protocol_digest

        self._control = control
        self._room_id = room_id
        self._app_session_id = app_session_id
        self._delegation_id = delegation_id
        self._media_encryption = media_encryption
        self._microphone_source_id = microphone_source_id
        self._agent = agent

        self._device_id = device_id
        self._agent_profile = agent_profile
        self._source_id = source_id
        self._device_access_token_provider = device_access_token_provider
        self._initial_idempotency_key = idempotency_key

        self._lock = threading.Lock()
        self._cleared = False
        self._clear_epoch = 0
        self._used_initial_key = False
        self._join_secret_buf = bytearray(join_secret.encode("utf-8")) if join_secret is not None else bytearray()
        self._rejoin_secret_buf = (
            bytearray(rejoin_secret.encode("utf-8")) if rejoin_secret is not None else bytearray()
        )
        self._last_admission: OneSayAdmissionSnapshot | None = None
        self._active_tasks: set[asyncio.Task[Any]] = set()

    @classmethod
    def guest(
        cls,
        join_secret: str,
        display_name: str,
        *,
        environment: OneSayEnvironment = OneSayEnvironment.PRODUCTION,
        rejoin_secret: str | None = None,
        visitor_content_consent: VisitorContentConsentDecisionInput | None = None,
        protocol_digest: str | None = None,
        idempotency_key: str | None = None,
        transport: OneSayHTTPTransport | None = None,
        sleep_fn: SleepFn | None = None,
        idempotency_key_generator: KeyGeneratorFn | None = None,
    ) -> OneSayTokenSource:
        """Mode A: Anonymous shareable Agent Call Link (``POST /v1/agent-calls/join``)."""
        return cls(
            mode="guest",
            environment=environment,
            join_secret=join_secret,
            display_name=display_name,
            rejoin_secret=rejoin_secret,
            visitor_content_consent=visitor_content_consent,
            protocol_digest=protocol_digest,
            idempotency_key=idempotency_key,
            transport=transport,
            sleep_fn=sleep_fn,
            idempotency_key_generator=idempotency_key_generator,
        )

    @classmethod
    def authenticated(
        cls,
        control: _BaseOneSayControlClient,
        room_id: str,
        app_session_id: str,
        *,
        delegation_id: str | None = None,
        media_encryption: str | None = None,
        microphone_source_id: str | None = None,
        agent: RTCConnectionAgentOptions | None = None,
        idempotency_key: str | None = None,
        sleep_fn: SleepFn | None = None,
        idempotency_key_generator: KeyGeneratorFn | None = None,
    ) -> OneSayTokenSource:
        """Mode B: Authenticated Room admission (``POST /v1/rtc/connections`` with HTTP 202 polling)."""
        return cls(
            mode="authenticated",
            environment=control.environment,
            control=control,
            room_id=room_id,
            app_session_id=app_session_id,
            delegation_id=delegation_id,
            media_encryption=media_encryption,
            microphone_source_id=microphone_source_id,
            agent=agent,
            idempotency_key=idempotency_key,
            transport=control.transport,
            sleep_fn=sleep_fn,
            idempotency_key_generator=idempotency_key_generator,
        )

    @classmethod
    def device(
        cls,
        device_id: str,
        device_access_token_provider: TokenProvider,
        *,
        environment: OneSayEnvironment = OneSayEnvironment.PRODUCTION,
        agent_profile: str = DEFAULT_DEVICE_AGENT_PROFILE,
        source_id: str | None = None,
        idempotency_key: str | None = None,
        transport: OneSayHTTPTransport | None = None,
        sleep_fn: SleepFn | None = None,
        idempotency_key_generator: KeyGeneratorFn | None = None,
    ) -> OneSayTokenSource:
        """Mode C: Device-initiated Agent Call (``POST /v1/devices/{device_id}/agent-calls``; zero registry digest)."""
        return cls(
            mode="device",
            environment=environment,
            device_id=device_id,
            agent_profile=agent_profile,
            source_id=source_id,
            device_access_token_provider=device_access_token_provider,
            idempotency_key=idempotency_key,
            transport=transport,
            sleep_fn=sleep_fn,
            idempotency_key_generator=idempotency_key_generator,
        )

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def is_cleared(self) -> bool:
        with self._lock:
            return self._cleared

    @property
    def has_cached_rejoin_secret(self) -> bool:
        with self._lock:
            return not self._cleared and len(self._rejoin_secret_buf) > 0

    @property
    def last_admission(self) -> OneSayAdmissionSnapshot | None:
        with self._lock:
            return self._last_admission

    def clear_secrets(self) -> None:
        """Immediately zeroize in-memory secrets, cancel in-flight requests, and block late write-backs."""
        with self._lock:
            self._cleared = True
            self._clear_epoch += 1
            _zeroize_bytearray(self._join_secret_buf)
            _zeroize_bytearray(self._rejoin_secret_buf)
            self._last_admission = None
            tasks = list(self._active_tasks)
            self._active_tasks.clear()
        for task in tasks:
            try:
                loop = task.get_loop()
                loop.call_soon_threadsafe(task.cancel)
            except Exception:
                task.cancel()

    def _assert_not_cleared(self, expected_epoch: int | None = None) -> int:
        with self._lock:
            if self._cleared or (expected_epoch is not None and self._clear_epoch != expected_epoch):
                raise OneSayError.cancelled()
            return self._clear_epoch

    async def _run_tracked(self, coro: Awaitable[Any], epoch: int) -> Any:
        self._assert_not_cleared(epoch)
        task: asyncio.Task[Any] = asyncio.ensure_future(coro)
        with self._lock:
            if self._cleared or self._clear_epoch != epoch:
                task.cancel()
                raise OneSayError.cancelled()
            self._active_tasks.add(task)
        try:
            result = await task
        except asyncio.CancelledError as exc:
            with self._lock:
                cleared_cancel = self._cleared or self._clear_epoch != epoch
            if cleared_cancel:
                raise OneSayError.cancelled() from exc
            if not task.done():
                task.cancel()
            raise
        finally:
            with self._lock:
                self._active_tasks.discard(task)
        self._assert_not_cleared(epoch)
        return result

    def _next_idempotency_key(self, *, is_delegated: bool) -> str:
        with self._lock:
            if not self._used_initial_key:
                initial_key = self._initial_idempotency_key
                validated = (
                    validate_idempotency_key(initial_key)
                    if initial_key is not None
                    else validate_idempotency_key(self._idempotency_key_generator())
                )
                self._used_initial_key = True
                return validated
            initial_key = self._initial_idempotency_key
        if is_delegated and initial_key is not None:
            return validate_idempotency_key(initial_key)
        return validate_idempotency_key(self._idempotency_key_generator())

    def _resolve_request_key(self, explicit: str | None) -> str:
        if explicit is not None:
            return validate_idempotency_key(explicit)
        return validate_idempotency_key(self._idempotency_key_generator())

    async def fetch(self, *, participant_name: str | None = None) -> OneSayConnectionMaterial:
        """Fetch fresh pre-join RTC credentials for stock ``livekit.rtc.Room.connect()``."""
        epoch = self._assert_not_cleared()
        if self._mode == "guest":
            return await self._fetch_guest(epoch=epoch, participant_name_override=participant_name)
        if self._mode == "authenticated":
            return await self._fetch_authenticated(epoch=epoch, participant_name_override=participant_name)
        return await self._fetch_device(epoch=epoch, participant_name_override=participant_name)

    async def _fetch_guest(
        self,
        *,
        epoch: int,
        participant_name_override: str | None,
    ) -> OneSayConnectionMaterial:
        self._assert_not_cleared(epoch)
        resolved_display_name = _validate_display_name(
            participant_name_override if participant_name_override is not None else (self._display_name or "")
        )
        with self._lock:
            if self._cleared or self._clear_epoch != epoch:
                raise OneSayError.cancelled()
            join_secret = bytes(self._join_secret_buf).decode("utf-8")
            current_rejoin: str | None = (
                bytes(self._rejoin_secret_buf).decode("utf-8") if len(self._rejoin_secret_buf) > 0 else None
            )

        if not _is_valid_guest_secret(join_secret):
            raise OneSayError.invalid_input("join_secret must be a 43-character URL-safe token ([A-Za-z0-9_-]).")
        if current_rejoin is not None and not _is_valid_guest_secret(current_rejoin):
            raise OneSayError.invalid_input("rejoin_secret must be a 43-character URL-safe token ([A-Za-z0-9_-]).")

        # Only omit initial visitor_content_consent once a rejoin_secret is present,
        # so retrying after a transient first-join failure still submits initial consent.
        is_reconnect = current_rejoin is not None
        request_key = self._next_idempotency_key(is_delegated=False)
        join_req = AgentCallJoinRequest(
            join_secret=join_secret,
            display_name=resolved_display_name,
            rejoin_secret=current_rejoin,
            visitor_content_consent=None if is_reconnect else self._visitor_content_consent,
        )
        client = OneSayControlClient(environment=self._environment, transport=self._transport)
        resp = await self._run_tracked(
            client.ajoin_agent_call(
                join_req,
                idempotency_key=request_key,
                protocol_digest=self._protocol_digest,
            ),
            epoch,
        )

        # Re-check cleared immediately after network I/O before caching any secret.
        self._assert_not_cleared(epoch)

        resource = resp.value
        if not resource.room_id:
            raise OneSayError.response_invalid(
                "Guest admission response is missing room_id.",
                status=resp.status_code,
                request_id=resp.request_id,
            )
        if not _is_admitted_connection_state(resource.state) or resource.revoked_at is not None:
            raise OneSayError.response_invalid(
                f"Guest admission returned non-connectable connection state {resource.state!r}.",
                status=resp.status_code,
                request_id=resp.request_id,
            )
        server_url, participant_token = _validate_connection_material(
            resource.connection_material,
            status=resp.status_code,
            request_id=resp.request_id,
        )

        if resource.rejoin_secret is not None:
            if not _is_valid_guest_secret(resource.rejoin_secret):
                raise OneSayError.response_invalid(
                    "Guest admission returned a malformed rejoin_secret.",
                    status=resp.status_code,
                    request_id=resp.request_id,
                )

        consent_snapshot = OneSayVisitorConsentSnapshot.parse(
            resource.content_consent_state,
            resource.content_consent_epoch,
        ) or OneSayVisitorConsentSnapshot.parse_from_jwt_claims(participant_token)

        admission = OneSayAdmissionSnapshot(
            room_id=resource.room_id,
            connection_id=resource.connection_id,
            participant_id=resource.participant_id,
            agent_call_link_id=resource.agent_call_link_id,
            connection_generation=resource.connection_generation,
            consent=consent_snapshot,
            capabilities=resource.capabilities,
            microphone_publication_id=resource.microphone_publication.publication_id,
        )

        with self._lock:
            if self._cleared or self._clear_epoch != epoch:
                raise OneSayError.cancelled()
            if resource.rejoin_secret is not None:
                _zeroize_bytearray(self._rejoin_secret_buf)
                self._rejoin_secret_buf.extend(resource.rejoin_secret.encode("utf-8"))
            self._last_admission = admission

        return OneSayConnectionMaterial(
            server_url=server_url,
            participant_token=participant_token,
            participant_name=resolved_display_name,
            room_name=resource.room_id,
            admission=admission,
        )

    async def _fetch_authenticated(
        self,
        *,
        epoch: int,
        participant_name_override: str | None,
    ) -> OneSayConnectionMaterial:
        self._assert_not_cleared(epoch)
        control = self._control
        room_id = self._room_id or ""
        app_session_id = self._app_session_id or ""
        if control is None or not room_id or not app_session_id:
            raise OneSayError.invalid_input("control, room_id, and app_session_id must be provided.")

        is_delegated = self._delegation_id is not None
        if is_delegated and self._initial_idempotency_key is None:
            raise OneSayError.invalid_input(
                "Delegated RTC connections require an explicit Consent-bound idempotency_key."
            )

        base_key = self._next_idempotency_key(is_delegated=is_delegated)
        payload = RTCConnectionCreateRequest(
            room_id=room_id,
            app_session_id=app_session_id,
            media_encryption=self._media_encryption,
            microphone_source_id=self._microphone_source_id,
            agent=self._agent,
        )

        current_key = base_key
        for attempt in range(MAX_ROOM_PREPARATION_ATTEMPTS + 1):
            self._assert_not_cleared(epoch)
            resp = await self._run_tracked(
                control.acreate_rtc_connection(
                    payload,
                    idempotency_key=current_key,
                    delegation_id=self._delegation_id,
                ),
                epoch,
            )
            self._assert_not_cleared(epoch)

            result = resp.value
            if result.admitted is not None:
                resource = result.admitted
                if resource.room_id != room_id:
                    raise OneSayError.response_invalid(
                        "RTC connection admission targeted a different room.",
                        status=resp.status_code,
                        request_id=resp.request_id,
                    )
                if resource.app_session_id != app_session_id:
                    raise OneSayError.response_invalid(
                        "RTC connection admission targeted a different application session.",
                        status=resp.status_code,
                        request_id=resp.request_id,
                    )
                if not _is_admitted_connection_state(resource.state) or resource.revoked_at is not None:
                    raise OneSayError.response_invalid(
                        f"RTC connection admission returned non-connectable state {resource.state!r}.",
                        status=resp.status_code,
                        request_id=resp.request_id,
                    )
                server_url, participant_token = _validate_connection_material(
                    resource.connection_material,
                    status=resp.status_code,
                    request_id=resp.request_id,
                )
                admission = OneSayAdmissionSnapshot(
                    room_id=resource.room_id,
                    connection_id=resource.connection_id,
                    participant_id=resource.participant_id,
                    connection_generation=resource.connection_generation,
                    consent=OneSayVisitorConsentSnapshot.parse_from_jwt_claims(participant_token),
                    capabilities=resource.capabilities,
                    microphone_publication_id=(
                        resource.microphone_publication.publication_id
                        if resource.microphone_publication is not None
                        else None
                    ),
                )
                with self._lock:
                    if self._cleared or self._clear_epoch != epoch:
                        raise OneSayError.cancelled()
                    self._last_admission = admission
                return OneSayConnectionMaterial(
                    server_url=server_url,
                    participant_token=participant_token,
                    participant_name=participant_name_override,
                    room_name=resource.room_id,
                    admission=admission,
                )

            prep = result.preparing
            assert prep is not None
            if prep.room_id != room_id:
                raise OneSayError.response_invalid(
                    "RTC room preparation response targeted a different room.",
                    status=resp.status_code,
                    request_id=resp.request_id,
                )
            if prep.state != "preparing" or prep.retry_after_ms < 1:
                raise OneSayError.response_invalid(
                    "RTC room preparation response has invalid state or retry_after_ms.",
                    status=resp.status_code,
                    request_id=resp.request_id,
                )
            clamped_ms = min(prep.retry_after_ms, MAX_ROOM_PREPARATION_RETRY_DELAY_MS)
            if is_delegated or attempt >= MAX_ROOM_PREPARATION_ATTEMPTS:
                raise OneSayError(
                    code=OneSayErrorCode.SERVICE_UNAVAILABLE,
                    message=(
                        "Room is preparing; delegated connection requires a fresh Consent-bound retry."
                        if is_delegated
                        else "Room preparation did not complete within maximum retry attempts."
                    ),
                    error_type="sdk.rtc_room_preparing",
                    request_id=resp.request_id,
                    status=resp.status_code,
                    retry_after_ms=clamped_ms,
                    retryable=True,
                )
            try:
                next_key = derive_room_preparation_key(base_key, attempt + 1)
            except OneSayError as exc:
                raise OneSayError(
                    code=OneSayErrorCode.SERVICE_UNAVAILABLE,
                    message="Room is preparing; retry with a shorter idempotency key.",
                    error_type="sdk.rtc_room_preparing",
                    request_id=resp.request_id,
                    status=resp.status_code,
                    retry_after_ms=clamped_ms,
                    retryable=True,
                ) from exc
            current_key = next_key
            retry_delay_seconds = clamped_ms / 1000.0
            await self._run_tracked(self._sleep_fn(retry_delay_seconds), epoch)
            self._assert_not_cleared(epoch)

        raise OneSayError(
            code=OneSayErrorCode.SERVICE_UNAVAILABLE,
            message="Room preparation did not complete.",
            error_type="sdk.rtc_room_preparing",
            retryable=True,
        )

    async def _fetch_device(
        self,
        *,
        epoch: int,
        participant_name_override: str | None,
    ) -> OneSayConnectionMaterial:
        self._assert_not_cleared(epoch)
        device_id = self._device_id or ""
        agent_profile = self._agent_profile.strip() if isinstance(self._agent_profile, str) else ""
        if not device_id:
            raise OneSayError.invalid_input("device_id must not be empty.")
        if not agent_profile:
            raise OneSayError.invalid_input("agent_profile must not be empty.")
        if self._device_access_token_provider is None:
            raise OneSayError.invalid_input("device_access_token_provider must be provided.")

        base_key = self._next_idempotency_key(is_delegated=False)
        # Device client intentionally has zero contract_protocol/registry_digest, and
        # OneSayControlClient enforces zero OneSay-Registry-Digest on device-principal ops.
        client = OneSayControlClient(
            environment=self._environment,
            token_provider=self._device_access_token_provider,
            transport=self._transport,
        )
        req = DeviceAgentCallStartRequest(agent_profile=agent_profile, source_id=self._source_id)

        current_key = base_key
        preparing_room_id: str | None = None
        for attempt in range(MAX_ROOM_PREPARATION_ATTEMPTS + 1):
            self._assert_not_cleared(epoch)
            resp = await self._run_tracked(
                client.astart_device_agent_call(
                    device_id,
                    req,
                    idempotency_key=current_key,
                ),
                epoch,
            )
            self._assert_not_cleared(epoch)

            result = resp.value
            if result.started is not None:
                resource = result.started
                if not resource.room_id:
                    raise OneSayError.response_invalid(
                        "Device agent call response is missing room_id.",
                        status=resp.status_code,
                        request_id=resp.request_id,
                    )
                if resource.connection.room_id != resource.room_id:
                    raise OneSayError.response_invalid(
                        "Device agent call connection.room_id does not match room_id.",
                        status=resp.status_code,
                        request_id=resp.request_id,
                    )
                if preparing_room_id is not None and resource.room_id != preparing_room_id:
                    raise OneSayError.response_invalid(
                        "Device agent call admission targeted a different room than preparation.",
                        status=resp.status_code,
                        request_id=resp.request_id,
                    )
                if not _is_admitted_connection_state(resource.connection.state) or resource.connection.revoked_at is not None:
                    raise OneSayError.response_invalid(
                        f"Device agent call returned non-connectable state {resource.connection.state!r}.",
                        status=resp.status_code,
                        request_id=resp.request_id,
                    )
                server_url, participant_token = _validate_connection_material(
                    resource.connection.connection_material,
                    status=resp.status_code,
                    request_id=resp.request_id,
                )
                admission = OneSayAdmissionSnapshot(
                    room_id=resource.room_id,
                    connection_id=resource.connection.connection_id,
                    participant_id=resource.connection.participant_id,
                    connection_generation=resource.connection.connection_generation,
                    consent=OneSayVisitorConsentSnapshot.parse_from_jwt_claims(participant_token),
                    capabilities=resource.connection.capabilities,
                    microphone_publication_id=resource.publication.publication_id,
                )
                with self._lock:
                    if self._cleared or self._clear_epoch != epoch:
                        raise OneSayError.cancelled()
                    self._last_admission = admission
                return OneSayConnectionMaterial(
                    server_url=server_url,
                    participant_token=participant_token,
                    participant_name=participant_name_override,
                    room_name=resource.room_id,
                    admission=admission,
                )

            prep = result.preparing
            assert prep is not None
            if not prep.room_id:
                raise OneSayError.response_invalid(
                    "Device room preparation response is missing room_id.",
                    status=resp.status_code,
                    request_id=resp.request_id,
                )
            if preparing_room_id is not None and prep.room_id != preparing_room_id:
                raise OneSayError.response_invalid(
                    "Device room preparation response changed room_id across retries.",
                    status=resp.status_code,
                    request_id=resp.request_id,
                )
            if prep.state != "preparing" or prep.retry_after_ms < 1:
                raise OneSayError.response_invalid(
                    "Device room preparation response has invalid state or retry_after_ms.",
                    status=resp.status_code,
                    request_id=resp.request_id,
                )
            preparing_room_id = prep.room_id
            clamped_ms = min(prep.retry_after_ms, MAX_ROOM_PREPARATION_RETRY_DELAY_MS)
            if attempt >= MAX_ROOM_PREPARATION_ATTEMPTS:
                raise OneSayError(
                    code=OneSayErrorCode.SERVICE_UNAVAILABLE,
                    message="Device room preparation did not complete within maximum retry attempts.",
                    error_type="sdk.rtc_room_preparing",
                    request_id=resp.request_id,
                    status=resp.status_code,
                    retry_after_ms=clamped_ms,
                    retryable=True,
                )
            try:
                next_key = derive_room_preparation_key(base_key, attempt + 1)
            except OneSayError as exc:
                raise OneSayError(
                    code=OneSayErrorCode.SERVICE_UNAVAILABLE,
                    message="Device room is preparing; retry with a shorter idempotency key.",
                    error_type="sdk.rtc_room_preparing",
                    request_id=resp.request_id,
                    status=resp.status_code,
                    retry_after_ms=clamped_ms,
                    retryable=True,
                ) from exc
            current_key = next_key
            retry_delay_seconds = clamped_ms / 1000.0
            await self._run_tracked(self._sleep_fn(retry_delay_seconds), epoch)
            self._assert_not_cleared(epoch)

        raise OneSayError(
            code=OneSayErrorCode.SERVICE_UNAVAILABLE,
            message="Device room preparation did not complete.",
            error_type="sdk.rtc_room_preparing",
            retryable=True,
        )

    async def grant_visitor_content_consent(
        self,
        *,
        notice_version: str | None = None,
        idempotency_key: str | None = None,
    ) -> VisitorContentConsentResource:
        """Grant visitor content consent using the guest token source's in-memory seat secrets."""
        epoch = self._assert_not_cleared()
        if self._mode != "guest":
            raise OneSayError.invalid_input("grant_visitor_content_consent is only available in guest mode.")
        with self._lock:
            if self._cleared or self._clear_epoch != epoch:
                raise OneSayError.cancelled()
            if not self._join_secret_buf or not self._rejoin_secret_buf:
                raise OneSayError(
                    code=OneSayErrorCode.RESOURCE_STATE_INVALID,
                    message="Guest seat secrets are unavailable; join the call before mutating visitor consent.",
                    error_type="sdk.guest_secrets_unavailable",
                    retryable=False,
                )
            join_secret = bytes(self._join_secret_buf).decode("utf-8")
            rejoin_secret = bytes(self._rejoin_secret_buf).decode("utf-8")

        client = OneSayControlClient(environment=self._environment, transport=self._transport)
        key = self._resolve_request_key(idempotency_key)
        req = VisitorConsentRequest(
            join_secret=join_secret,
            rejoin_secret=rejoin_secret,
            notice_version=notice_version,
        )
        resp = await self._run_tracked(
            client.agrant_visitor_content_consent(
                req,
                idempotency_key=key,
                protocol_digest=self._protocol_digest,
            ),
            epoch,
        )
        self._assert_not_cleared(epoch)
        self._update_admission_consent(resp.value, epoch)
        return resp.value

    async def withdraw_visitor_content_consent(
        self,
        *,
        idempotency_key: str | None = None,
    ) -> VisitorContentConsentResource:
        """Withdraw visitor content consent immediately using in-memory seat secrets (zero notice_version)."""
        epoch = self._assert_not_cleared()
        if self._mode != "guest":
            raise OneSayError.invalid_input("withdraw_visitor_content_consent is only available in guest mode.")
        with self._lock:
            if self._cleared or self._clear_epoch != epoch:
                raise OneSayError.cancelled()
            if not self._join_secret_buf or not self._rejoin_secret_buf:
                raise OneSayError(
                    code=OneSayErrorCode.RESOURCE_STATE_INVALID,
                    message="Guest seat secrets are unavailable; join the call before withdrawing visitor consent.",
                    error_type="sdk.guest_secrets_unavailable",
                    retryable=False,
                )
            join_secret = bytes(self._join_secret_buf).decode("utf-8")
            rejoin_secret = bytes(self._rejoin_secret_buf).decode("utf-8")

        client = OneSayControlClient(environment=self._environment, transport=self._transport)
        key = self._resolve_request_key(idempotency_key)
        req = VisitorConsentWithdrawRequest(
            join_secret=join_secret,
            rejoin_secret=rejoin_secret,
        )
        resp = await self._run_tracked(
            client.awithdraw_visitor_content_consent(
                req,
                idempotency_key=key,
                protocol_digest=self._protocol_digest,
            ),
            epoch,
        )
        self._assert_not_cleared(epoch)
        self._update_admission_consent(resp.value, epoch)
        return resp.value

    async def fetch_post_disconnect_device_call_state(
        self,
        *,
        room_id: str | None = None,
    ) -> DeviceAgentCallState | None:
        """Read the latest device call state and ``end_reason`` AFTER stock Room disconnects."""
        if self._mode != "device":
            raise OneSayError.invalid_input(
                "fetch_post_disconnect_device_call_state is only available in device mode."
            )
        if not self._device_id or self._device_access_token_provider is None:
            raise OneSayError.invalid_input("device_id and device_access_token_provider are required.")
        client = OneSayControlClient(
            environment=self._environment,
            token_provider=self._device_access_token_provider,
            transport=self._transport,
        )
        target_room_id = room_id or (self.last_admission.room_id if self.last_admission is not None else None)
        resp = await client.aget_device_agent_call(self._device_id)
        if target_room_id:
            for item in resp.value:
                if item.room_id == target_room_id:
                    return item
        return resp.value[0] if resp.value else None

    def _update_admission_consent(self, resource: VisitorContentConsentResource, epoch: int) -> None:
        next_consent = OneSayVisitorConsentSnapshot.parse(resource.state, resource.consent_epoch)
        if next_consent is None:
            return
        with self._lock:
            if self._cleared or self._clear_epoch != epoch or self._last_admission is None:
                return
            existing = self._last_admission
            reducer = OneSayConsentReducer(initial=existing.consent)
            if reducer.apply(next_consent):
                self._last_admission = OneSayAdmissionSnapshot(
                    room_id=existing.room_id,
                    connection_id=existing.connection_id,
                    participant_id=existing.participant_id,
                    agent_call_link_id=existing.agent_call_link_id,
                    connection_generation=existing.connection_generation,
                    consent=reducer.current,
                    capabilities=existing.capabilities,
                    microphone_publication_id=existing.microphone_publication_id,
                )


async def fetch_call_end_reason(
    *,
    control: _BaseOneSayControlClient | None = None,
    connection_id: str | None = None,
    device_id: str | None = None,
    room_id: str | None = None,
    token_source: OneSayTokenSource | None = None,
) -> OneSayCallEndInfo | None:
    """Post-disconnect diagnostic helper that surfaces OneSay business ``end_reason`` after Room disconnects.

    - In device mode (via ``token_source`` or ``control`` + ``device_id``), queries
      ``GET /v1/devices/{device_id}/agent-calls`` and returns the matching room's ``end_reason``.
    - In authenticated mode (via ``control`` + ``connection_id``, or ``token_source`` with a cached
      ``connection_id``), queries ``GET /v1/rtc/connections/{connection_id}`` and reports ``state`` / ``revoked_at``.
    """
    if token_source is not None and token_source.mode == "device":
        state = await token_source.fetch_post_disconnect_device_call_state(room_id=room_id)
        if state is None:
            return None
        return OneSayCallEndInfo(
            connection_id=token_source.last_admission.connection_id if token_source.last_admission else None,
            room_id=state.room_id,
            state=state.state,
            end_reason=state.end_reason,
        )

    if device_id is not None:
        if control is None:
            raise OneSayError.invalid_input("control client is required when querying by device_id.")
        resp = await control.aget_device_agent_call(device_id)
        chosen: DeviceAgentCallState | None = None
        if room_id:
            for item in resp.value:
                if item.room_id == room_id:
                    chosen = item
                    break
        if chosen is None and resp.value:
            chosen = resp.value[0]
        if chosen is None:
            return None
        return OneSayCallEndInfo(
            connection_id=connection_id,
            room_id=chosen.room_id,
            state=chosen.state,
            end_reason=chosen.end_reason,
        )

    resolved_control = control
    resolved_connection_id = connection_id
    if token_source is not None and token_source.mode == "authenticated":
        if resolved_control is None:
            resolved_control = token_source._control
        if resolved_connection_id is None and token_source.last_admission is not None:
            resolved_connection_id = token_source.last_admission.connection_id

    if resolved_control is None or not resolved_connection_id:
        raise OneSayError.invalid_input(
            "Provide either (control, connection_id), (control, device_id), or an authenticated/device token_source."
        )
    conn_resp = await resolved_control.aget_rtc_connection(resolved_connection_id)
    conn = conn_resp.value
    inferred_reason = "revoked" if conn.revoked_at is not None or conn.state == "revoked" else None
    return OneSayCallEndInfo(
        connection_id=conn.connection_id,
        room_id=conn.room_id,
        state=conn.state,
        end_reason=inferred_reason,
        revoked_at=conn.revoked_at,
    )


__all__ = [
    "DEFAULT_DEVICE_AGENT_PROFILE",
    "KeyGeneratorFn",
    "MAX_ROOM_PREPARATION_ATTEMPTS",
    "MAX_ROOM_PREPARATION_RETRY_DELAY_MS",
    "OneSayAdmissionSnapshot",
    "OneSayCallEndInfo",
    "OneSayConnectionMaterial",
    "OneSayTokenSource",
    "SleepFn",
    "fetch_call_end_reason",
]
