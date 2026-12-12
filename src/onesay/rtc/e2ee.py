"""Opt-in 15-second E2EE media-key poller and RFC 5869 HKDF-SHA256 helper."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import inspect
import re
from typing import Any, Final, Protocol, runtime_checkable

from ..control.client import _BaseOneSayControlClient
from ..control.errors import OneSayError
from ..control.generated.generated_models import RTCMediaKeyEntry, RTCMediaKeysResource

DEFAULT_E2EE_POLL_INTERVAL_SECONDS: Final[float] = 15.0
E2EE_MEDIA_KEY_BYTE_LENGTH: Final[int] = 32
E2EE_KEYRING_SIZE: Final[int] = 16


def derive_hkdf_sha256(
    ikm: bytes | bytearray | memoryview,
    *,
    length: int = E2EE_MEDIA_KEY_BYTE_LENGTH,
    salt: bytes | bytearray | memoryview | None = None,
    info: bytes | bytearray | memoryview = b"",
) -> bytes:
    """Derive key material using RFC 5869 HKDF-SHA256 (Python stdlib ``hmac`` + ``hashlib.sha256``)."""
    if isinstance(length, bool) or not isinstance(length, int) or length < 1 or length > 255 * 32:
        raise OneSayError.invalid_input("HKDF-SHA256 output length must be between 1 and 8160 bytes.")
    ikm_bytes = bytes(ikm)
    if not ikm_bytes:
        raise OneSayError.invalid_input("HKDF input keying material must not be empty.")
    salt_bytes = bytes(salt) if salt is not None and len(salt) > 0 else (b"\x00" * 32)
    info_bytes = bytes(info)

    prk = hmac.new(salt_bytes, ikm_bytes, hashlib.sha256).digest()
    okm = bytearray()
    prev = b""
    counter = 1
    while len(okm) < length:
        prev = hmac.new(prk, prev + info_bytes + bytes([counter]), hashlib.sha256).digest()
        okm.extend(prev)
        counter += 1
    return bytes(okm[:length])


def _zeroize_bytearray(buf: bytearray) -> None:
    for idx in range(len(buf)):
        buf[idx] = 0
    buf.clear()


_ISO8601_RE: Final[re.Pattern[str]] = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[Tt ](\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|z|[+-]\d{2}:\d{2})$"
)


def _parse_iso8601_utc(raw: str) -> datetime | None:
    """Parse RFC 3339 / ISO 8601 timestamp with timezone into UTC (Python 3.10+ compatible)."""
    if not isinstance(raw, str) or not raw:
        return None
    match = _ISO8601_RE.match(raw)
    if match is None:
        return None
    date_part, time_part, frac_part, tz_part = match.groups()
    if frac_part is not None:
        frac6 = frac_part[:6].ljust(6, "0")
        iso_body = f"{date_part}T{time_part}.{frac6}"
    else:
        iso_body = f"{date_part}T{time_part}"
    tz_norm = "+00:00" if tz_part in ("Z", "z") else tz_part
    try:
        dt = datetime.fromisoformat(f"{iso_body}{tz_norm}")
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


@runtime_checkable
class OneSayMediaKeySink(Protocol):
    """Sink installing per-participant 32-byte media keys into upstream LiveKit's key provider."""

    def install_media_key(
        self,
        key_data: bytes,
        *,
        participant_identity: str,
        key_index: int,
    ) -> None | Awaitable[None]:
        ...

    def activate_sender_key_index(
        self,
        key_index: int,
        *,
        participant_identity: str,
    ) -> None | Awaitable[None]:
        ...


@dataclass(frozen=True, slots=True)
class OneSayE2EEKeyPollErrorEvent:
    """Non-fatal polling error reported while existing installed keys remain active."""

    error: OneSayError
    retained_existing_keys: bool = True


@dataclass(frozen=True, slots=True)
class _ValidatedKeyEntry:
    identity: str
    epoch: int
    key_index: int
    starts_at: datetime
    encoded_key: str


class LiveKitKeyProviderSink:
    """Adapter bridging ``OneSayE2EEKeyPoller`` into stock ``livekit.rtc.KeyProvider`` and ``E2EEManager``.

    Matches upstream ``livekit/python-sdks`` (``livekit-rtc``):
    - ``KeyProvider.set_key(participant_identity: str, key: bytes, key_index: int)``
    - ``E2EEManager.frame_cryptors()`` -> ``FrameCryptor.set_key_index(key_index: int)``
    """

    def __init__(self, key_provider: Any, *, e2ee_manager: Any | None = None) -> None:
        if key_provider is None or not callable(getattr(key_provider, "set_key", None)):
            raise OneSayError.invalid_input("key_provider must expose set_key(participant_identity, key, key_index).")
        self.key_provider = key_provider
        self.e2ee_manager = e2ee_manager

    @classmethod
    def from_e2ee_manager(cls, e2ee_manager: Any) -> LiveKitKeyProviderSink:
        """Create a sink directly from an upstream ``room.e2ee_manager`` instance."""
        if e2ee_manager is None:
            raise OneSayError.invalid_input("e2ee_manager must not be None.")
        key_provider = getattr(e2ee_manager, "key_provider", None)
        if key_provider is None:
            raise OneSayError.invalid_input("e2ee_manager does not expose key_provider.")
        return cls(key_provider, e2ee_manager=e2ee_manager)

    def install_media_key(
        self,
        key_data: bytes,
        *,
        participant_identity: str,
        key_index: int,
    ) -> None:
        self.key_provider.set_key(participant_identity, key_data, key_index)

    def activate_sender_key_index(
        self,
        key_index: int,
        *,
        participant_identity: str,
    ) -> None:
        if self.e2ee_manager is None:
            return
        raw_cryptors = getattr(self.e2ee_manager, "frame_cryptors", None)
        if raw_cryptors is None:
            return
        cryptors = raw_cryptors() if callable(raw_cryptors) else raw_cryptors
        for cryptor in cryptors:
            if getattr(cryptor, "participant_identity", None) == participant_identity:
                set_index = getattr(cryptor, "set_key_index", None)
                if callable(set_index):
                    set_index(key_index)


def create_livekit_e2ee_options(
    *,
    shared_key: bytes | None = None,
    ratchet_window_size: int = 0,
    key_ring_size: int = E2EE_KEYRING_SIZE,
    failure_tolerance: int = -1,
) -> Any:
    """Create unmodified upstream ``livekit.rtc.E2EEOptions`` (requires optional ``[rtc]`` extra).

    Pass the returned options to ``livekit.rtc.RoomOptions(encryption=e2ee_options)``.
    Matches upstream ``livekit/python-sdks`` ``KeyProviderOptions(shared_key: bytes | None, ...)``.
    """
    if shared_key is not None:
        if not isinstance(shared_key, (bytes, bytearray)):
            raise OneSayError.invalid_input("shared_key must be bytes or None (per livekit.rtc.KeyProviderOptions).")
        resolved_shared_key: bytes | None = bytes(shared_key)
    else:
        resolved_shared_key = None

    if isinstance(ratchet_window_size, bool) or not isinstance(ratchet_window_size, int) or ratchet_window_size < 0:
        raise OneSayError.invalid_input("ratchet_window_size must be a non-negative integer.")
    if isinstance(key_ring_size, bool) or not isinstance(key_ring_size, int) or key_ring_size < 1:
        raise OneSayError.invalid_input("key_ring_size must be a positive integer.")
    if isinstance(failure_tolerance, bool) or not isinstance(failure_tolerance, int):
        raise OneSayError.invalid_input("failure_tolerance must be an integer.")

    try:
        from livekit import rtc as livekit_rtc  # type: ignore[import-not-found]
    except ImportError as exc:
        raise OneSayError.invalid_input(
            "Optional livekit dependency is not installed. Install with: pip install onesay-sdk[rtc]"
        ) from exc
    key_opts = livekit_rtc.KeyProviderOptions(
        shared_key=resolved_shared_key,
        ratchet_window_size=ratchet_window_size,
        key_ring_size=key_ring_size,
        failure_tolerance=failure_tolerance,
    )
    return livekit_rtc.E2EEOptions(key_provider_options=key_opts)


class OneSayE2EEKeyPoller:
    """Opt-in 15-second E2EE media-key poller (``GET /v1/rtc/connections/{id}/media-keys``).

    - Installs receiver keys before preloading sender keys.
    - Enforces ``key_index == epoch % 16`` and exact 32-byte key decoding, zeroizing temporary buffers.
    - Optionally derives sub-keys via HKDF-SHA256 when ``hkdf_info`` is provided.
    - Stages future sender epochs without premature activation and schedules activation at ``starts_at``.
    - Retains all previously installed keys on transient HTTP / 429 / network errors and never drops the call.
    """

    def __init__(
        self,
        *,
        connection_id: str,
        connection_generation: int,
        fetch_keys: Callable[[], Awaitable[RTCMediaKeysResource]],
        sink: OneSayMediaKeySink,
        poll_interval_seconds: float = DEFAULT_E2EE_POLL_INTERVAL_SECONDS,
        on_error: Callable[[OneSayE2EEKeyPollErrorEvent], None] | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
        now_fn: Callable[[], datetime] | None = None,
        hkdf_salt: bytes | None = None,
        hkdf_info: bytes | None = None,
    ) -> None:
        self._connection_id = connection_id
        self._connection_generation = connection_generation
        self._fetch_keys = fetch_keys
        self._sink = sink
        self._poll_interval_seconds = max(float(poll_interval_seconds), 0.05)
        self._on_error = on_error
        self._sleep_fn = sleep_fn if sleep_fn is not None else asyncio.sleep
        self._now_fn = now_fn if now_fn is not None else (lambda: datetime.now(timezone.utc))
        self._hkdf_salt = hkdf_salt
        self._hkdf_info = hkdf_info

        self._installed_keys: set[tuple[str, int]] = set()
        self._poll_task: asyncio.Task[None] | None = None
        self._pending_activation_task: asyncio.Task[None] | None = None
        self._pending_activation_epoch: int | None = None
        self._stopped = False

        self.consecutive_failure_count: int = 0
        self.successful_poll_count: int = 0
        self.active_sender_epoch: int | None = None
        self.active_sender_key_index: int | None = None

    @classmethod
    def from_control(
        cls,
        *,
        control: _BaseOneSayControlClient,
        connection_id: str,
        connection_generation: int,
        sink: OneSayMediaKeySink,
        poll_interval_seconds: float = DEFAULT_E2EE_POLL_INTERVAL_SECONDS,
        on_error: Callable[[OneSayE2EEKeyPollErrorEvent], None] | None = None,
        hkdf_salt: bytes | None = None,
        hkdf_info: bytes | None = None,
    ) -> OneSayE2EEKeyPoller:
        async def _fetch() -> RTCMediaKeysResource:
            resp = await control.aget_rtc_media_keys(connection_id)
            return resp.value

        return cls(
            connection_id=connection_id,
            connection_generation=connection_generation,
            fetch_keys=_fetch,
            sink=sink,
            poll_interval_seconds=poll_interval_seconds,
            on_error=on_error,
            hkdf_salt=hkdf_salt,
            hkdf_info=hkdf_info,
        )

    @property
    def installed_key_count(self) -> int:
        return len(self._installed_keys)

    @property
    def is_stopped(self) -> bool:
        return self._stopped

    async def refresh_once(self) -> bool:
        """Perform one media-key fetch; on failure retain installed keys, notify ``on_error``, and return False."""
        if self._stopped:
            return False
        try:
            resource = await self._fetch_keys()
            if self._stopped:
                return False
            await self._apply_resource(resource)
            self.consecutive_failure_count = 0
            self.successful_poll_count += 1
            return True
        except Exception as exc:
            if self._stopped:
                return False
            self.consecutive_failure_count += 1
            err = (
                exc
                if isinstance(exc, OneSayError)
                else OneSayError.network_unavailable(
                    f"E2EE media key refresh failed: {exc}",
                    retryable=True,
                )
            )
            if self._on_error is not None:
                self._on_error(OneSayE2EEKeyPollErrorEvent(error=err, retained_existing_keys=True))
            return False

    def start(self, *, immediate_refresh: bool = True) -> None:
        """Start background polling every ``poll_interval_seconds`` (default 15 s)."""
        if self._stopped or self._poll_task is not None:
            return

        async def _loop() -> None:
            if immediate_refresh:
                await self.refresh_once()
            while not self._stopped:
                try:
                    await self._sleep_fn(self._poll_interval_seconds)
                except asyncio.CancelledError:
                    break
                if self._stopped:
                    break
                await self.refresh_once()

        self._poll_task = asyncio.ensure_future(_loop())

    def stop(self) -> None:
        """Stop polling, cancel any scheduled sender rotation, and clear internal tracking state."""
        self._stopped = True
        if self._poll_task is not None:
            self._poll_task.cancel()
            self._poll_task = None
        if self._pending_activation_task is not None:
            self._pending_activation_task.cancel()
            self._pending_activation_task = None
        self._pending_activation_epoch = None
        self.active_sender_epoch = None
        self.active_sender_key_index = None
        self._installed_keys.clear()

    async def _call_sink_install(self, key_bytes: bytes, identity: str, key_index: int) -> None:
        res = self._sink.install_media_key(key_bytes, participant_identity=identity, key_index=key_index)
        if inspect.isawaitable(res):
            await res

    async def _call_sink_activate(self, key_index: int, identity: str) -> None:
        fn = getattr(self._sink, "activate_sender_key_index", None)
        if callable(fn):
            res = fn(key_index, participant_identity=identity)
            if inspect.isawaitable(res):
                await res

    async def _apply_resource(self, resource: RTCMediaKeysResource) -> None:
        if (
            resource.connection_id != self._connection_id
            or resource.connection_generation != self._connection_generation
            or resource.media_encryption != "e2ee"
        ):
            raise OneSayError.response_invalid(
                "RTC media key response does not match the active E2EE connection.",
                error_type="sdk.rtc_encryption",
            )

        validated_receivers: list[_ValidatedKeyEntry] = []
        for receiver in resource.receivers:
            validated_receivers.extend(self._validate_entries(receiver.keys or (), receiver.publisher_identity))

        validated_sender: list[_ValidatedKeyEntry] = []
        if resource.sender is not None:
            validated_sender = sorted(
                self._validate_entries(resource.sender.keys or (), resource.sender.publisher_identity),
                key=lambda item: item.epoch,
            )

        # 1. Install receiver keys first so decryption is ready before sender rotation.
        for entry in validated_receivers:
            await self._install_if_needed(entry)

        if not validated_sender:
            return

        # 2. Stage all sender keys in the keyring, activate only the active epoch, and schedule future epoch.
        for entry in validated_sender:
            await self._install_if_needed(entry)

        current_time = self._now_fn()
        eligible = [entry for entry in validated_sender if entry.starts_at <= current_time]
        chosen_active: _ValidatedKeyEntry | None
        if eligible:
            chosen_active = eligible[-1]
        elif self.active_sender_epoch is None:
            chosen_active = validated_sender[0]
        else:
            chosen_active = None

        if chosen_active is not None and (
            self.active_sender_epoch is None or chosen_active.epoch > self.active_sender_epoch
        ):
            await self._call_sink_activate(chosen_active.key_index, chosen_active.identity)
            self.active_sender_epoch = chosen_active.epoch
            self.active_sender_key_index = chosen_active.key_index

        next_future = next(
            (
                entry
                for entry in validated_sender
                if entry.starts_at > current_time
                and (self.active_sender_epoch is None or entry.epoch > self.active_sender_epoch)
            ),
            None,
        )
        if next_future is not None:
            self._schedule_sender_activation(next_future, current_time)
        else:
            if self._pending_activation_task is not None:
                self._pending_activation_task.cancel()
                self._pending_activation_task = None
            self._pending_activation_epoch = None

    def _schedule_sender_activation(self, entry: _ValidatedKeyEntry, current_time: datetime) -> None:
        if self._pending_activation_epoch == entry.epoch and self._pending_activation_task is not None:
            return
        if self._pending_activation_task is not None:
            self._pending_activation_task.cancel()
        self._pending_activation_epoch = entry.epoch

        delay_seconds = min(max((entry.starts_at - current_time).total_seconds(), 0.0), 3_600.0)

        async def _activate_later() -> None:
            try:
                if delay_seconds > 0.0:
                    await self._sleep_fn(delay_seconds)
            except asyncio.CancelledError:
                return
            if self._stopped:
                return
            await self._activate_scheduled_sender_key(entry.epoch, entry.key_index, entry.identity)

        self._pending_activation_task = asyncio.ensure_future(_activate_later())

    async def _activate_scheduled_sender_key(self, epoch: int, key_index: int, identity: str) -> None:
        if self._stopped:
            return
        if (identity, epoch) not in self._installed_keys:
            return
        if self.active_sender_epoch is not None and epoch <= self.active_sender_epoch:
            return
        try:
            await self._call_sink_activate(key_index, identity)
            self.active_sender_epoch = epoch
            self.active_sender_key_index = key_index
            if self._pending_activation_epoch == epoch:
                self._pending_activation_epoch = None
                self._pending_activation_task = None
        except Exception as exc:
            if self._stopped:
                return
            err = (
                exc
                if isinstance(exc, OneSayError)
                else OneSayError.response_invalid(
                    f"Failed to activate scheduled E2EE sender key index {key_index}: {exc}",
                    error_type="sdk.rtc_encryption",
                )
            )
            if self._on_error is not None:
                self._on_error(OneSayE2EEKeyPollErrorEvent(error=err, retained_existing_keys=True))

    def _validate_entries(
        self,
        entries: tuple[RTCMediaKeyEntry, ...],
        identity: str,
    ) -> list[_ValidatedKeyEntry]:
        if not identity:
            raise OneSayError.response_invalid(
                "RTC media key publisher identity must not be empty.",
                error_type="sdk.rtc_encryption",
            )
        validated: list[_ValidatedKeyEntry] = []
        for entry in entries:
            if entry.epoch < 0:
                raise OneSayError.response_invalid(
                    f"RTC media key epoch {entry.epoch} must be non-negative.",
                    error_type="sdk.rtc_encryption",
                )
            if entry.key_index < 0 or entry.key_index >= E2EE_KEYRING_SIZE:
                raise OneSayError.response_invalid(
                    f"RTC media key index {entry.key_index} is outside 0..<{E2EE_KEYRING_SIZE}.",
                    error_type="sdk.rtc_encryption",
                )
            expected_index = entry.epoch % E2EE_KEYRING_SIZE
            if entry.key_index != expected_index:
                raise OneSayError.response_invalid(
                    f"RTC media key index {entry.key_index} does not match epoch % {E2EE_KEYRING_SIZE} ({expected_index}).",
                    error_type="sdk.rtc_encryption",
                )
            starts_at = _parse_iso8601_utc(entry.starts_at)
            ends_at = _parse_iso8601_utc(entry.ends_at)
            if starts_at is None or ends_at is None or ends_at <= starts_at:
                raise OneSayError.response_invalid(
                    "RTC media key entry has an invalid starts_at / ends_at schedule window.",
                    error_type="sdk.rtc_encryption",
                )
            try:
                decoded = bytearray(base64.b64decode(entry.key.encode("ascii"), validate=True))
            except Exception as exc:
                raise OneSayError.response_invalid(
                    "RTC media key material is not valid Base64.",
                    error_type="sdk.rtc_encryption",
                ) from exc
            byte_len = len(decoded)
            _zeroize_bytearray(decoded)
            if byte_len != E2EE_MEDIA_KEY_BYTE_LENGTH:
                raise OneSayError.response_invalid(
                    f"RTC media key material must decode to {E2EE_MEDIA_KEY_BYTE_LENGTH} bytes.",
                    error_type="sdk.rtc_encryption",
                )
            validated.append(
                _ValidatedKeyEntry(
                    identity=identity,
                    epoch=entry.epoch,
                    key_index=entry.key_index,
                    starts_at=starts_at,
                    encoded_key=entry.key,
                )
            )
        return validated

    async def _install_if_needed(self, entry: _ValidatedKeyEntry) -> None:
        key_id = (entry.identity, entry.epoch)
        if key_id in self._installed_keys:
            return
        decoded = bytearray(base64.b64decode(entry.encoded_key.encode("ascii"), validate=True))
        derived_buf = bytearray()
        try:
            if len(decoded) != E2EE_MEDIA_KEY_BYTE_LENGTH:
                raise OneSayError.response_invalid(
                    f"RTC media key material must decode to {E2EE_MEDIA_KEY_BYTE_LENGTH} bytes.",
                    error_type="sdk.rtc_encryption",
                )
            if self._hkdf_info is not None:
                derived_buf.extend(
                    derive_hkdf_sha256(
                        decoded,
                        length=E2EE_MEDIA_KEY_BYTE_LENGTH,
                        salt=self._hkdf_salt,
                        info=self._hkdf_info,
                    )
                )
                install_bytes = bytes(derived_buf)
            else:
                install_bytes = bytes(decoded)
            await self._call_sink_install(install_bytes, entry.identity, entry.key_index)
            self._installed_keys.add(key_id)
        finally:
            _zeroize_bytearray(decoded)
            _zeroize_bytearray(derived_buf)


__all__ = [
    "DEFAULT_E2EE_POLL_INTERVAL_SECONDS",
    "E2EE_KEYRING_SIZE",
    "E2EE_MEDIA_KEY_BYTE_LENGTH",
    "LiveKitKeyProviderSink",
    "OneSayE2EEKeyPollErrorEvent",
    "OneSayE2EEKeyPoller",
    "OneSayMediaKeySink",
    "create_livekit_e2ee_options",
    "derive_hkdf_sha256",
]
