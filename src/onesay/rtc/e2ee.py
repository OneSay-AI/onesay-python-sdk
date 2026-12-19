"""OneSay E2EE media keys for upstream ``livekit.rtc`` rooms, plus an RFC 5869 HKDF-SHA256 helper.

Media keys are fetched once when the call joins and refreshed only when the LiveKit server delivers a rotation
notice (reliable data with no sender participant on topic ``onesay.e2ee.rotate``), when the Room reconnects, or
through bounded self-healing after an encryption failure or a track from an unknown publisher. There is no
periodic timer, no call-duration limit and no client-clock check: keys never expire on the client.

Keys are installed only through the upstream ``livekit.rtc.KeyProvider.set_key`` and the sender's active ring slot
is selected through the upstream ``livekit.rtc.FrameCryptor.set_key_index``.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import inspect
import json
import re
from typing import Any, Final, Literal, Protocol, runtime_checkable

from ..control.client import _BaseOneSayControlClient
from ..control.errors import OneSayError
from ..control.generated.generated_models import RTCMediaKeysResource
from ..control.generated.generated_spec import OneSayErrorCode

E2EE_MEDIA_KEY_BYTE_LENGTH: Final[int] = 32
E2EE_KEYRING_SIZE: Final[int] = 16

MEDIA_KEY_RING_SIZE: Final[int] = E2EE_KEYRING_SIZE
"""Ring slots per publisher; a key's slot is ``key_generation % 16`` (legacy epoch keys: ``epoch % 16``)."""
MEDIA_KEY_ROTATION_TOPIC: Final[str] = "onesay.e2ee.rotate"
"""LiveKit data topic of the server-origin rotation notice."""
MEDIA_KEY_BACKOFF_SECONDS: Final[tuple[float, ...]] = (1.0, 2.0, 4.0, 8.0, 16.0, 30.0)
"""One-shot retry delays; a background refresh never repeats on a timer."""
MEDIA_KEY_MAX_BACKOFF_RETRIES: Final[int] = 5
MEDIA_KEY_MAX_RECEIVERS: Final[int] = 64
MEDIA_KEY_MAX_ROTATION_NOTICE_BYTES: Final[int] = 512

_LEGACY_EPOCH_MS: Final[int] = 30_000
_MAX_SAFE_INTEGER: Final[int] = 2**53 - 1
_IDENTITY_RE: Final[re.Pattern[str]] = re.compile(r"[a-f0-9]{32}")
_NOTICE_KEYS: Final[frozenset[str]] = frozenset({"v", "room_id", "publisher_identity", "key_generation", "reason"})
_NOTICE_REASONS: Final[frozenset[str]] = frozenset({"member_revoked", "permission_downgraded", "publisher_joined"})
# Upstream livekit.rtc.DataPacketKind.KIND_RELIABLE (room.proto) and the failure members of
# livekit.rtc.EncryptionState (e2ee.proto): ENCRYPTION_FAILED, DECRYPTION_FAILED, MISSING_KEY, INTERNAL_ERROR.
_LIVEKIT_DATA_PACKET_KIND_RELIABLE: Final[int] = 1
_LIVEKIT_ENCRYPTION_FAILURE_STATES: Final[frozenset[int]] = frozenset({2, 3, 4, 6})

MediaKeyScheduleOnce = Callable[[float, Callable[[], None]], Callable[[], None]]
"""Runs ``callback`` once after ``delay`` seconds and returns a function that cancels it."""

_Trigger = Literal["notice", "reconnected", "self_heal", "retry"]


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


_ISO8601_RE: Final[re.Pattern[str]] = re.compile(
    r"(\d{4}-\d{2}-\d{2})[Tt ](\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|z|[+-]\d{2}:\d{2})"
)
_UNIX_EPOCH: Final[datetime] = datetime(1970, 1, 1, tzinfo=timezone.utc)
_ONE_MILLISECOND: Final[timedelta] = timedelta(milliseconds=1)


def _parse_iso8601_utc(raw: str) -> datetime | None:
    """Parse an RFC 3339 / ISO 8601 timestamp with a timezone into UTC (Python 3.10+ compatible)."""
    if not isinstance(raw, str) or not raw:
        return None
    match = _ISO8601_RE.fullmatch(raw)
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


def _timestamp_ms(raw: Any) -> int | None:
    """Server timestamp in Unix milliseconds; it is only parsed and compared with other server timestamps."""
    parsed = _parse_iso8601_utc(raw)
    if parsed is None:
        return None
    return (parsed - _UNIX_EPOCH) // _ONE_MILLISECOND


def _is_safe_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and -_MAX_SAFE_INTEGER <= value <= _MAX_SAFE_INTEGER


def _is_identity(value: Any) -> bool:
    return isinstance(value, str) and _IDENTITY_RE.fullmatch(value) is not None


def _media_key_error(message: str) -> OneSayError:
    return OneSayError(
        OneSayErrorCode.RESOURCE_STATE_INVALID,
        message,
        error_type="sdk.rtc_encryption",
        retryable=False,
    )


def _invalid_response() -> OneSayError:
    return _media_key_error("RTC media key response is invalid.")


def _decode_key(value: Any) -> bytearray | None:
    if not isinstance(value, str) or len(value) != 44:
        return None
    try:
        decoded = base64.b64decode(value.encode("ascii"), validate=True)
    except ValueError:
        return None
    if len(decoded) != E2EE_MEDIA_KEY_BYTE_LENGTH:
        return None
    return bytearray(decoded)


@dataclass(slots=True)
class _PlannedKey:
    identity: str
    serial: int  # key_generation (generation model) or epoch (legacy model)
    key_index: int
    material: bytearray
    legacy: bool


def _plan_generation(identity: Any, current_key: Any) -> _PlannedKey:
    if not _is_identity(identity) or current_key is None:
        raise _invalid_response()
    key_generation = getattr(current_key, "key_generation", None)
    key_index = getattr(current_key, "key_index", None)
    if (
        not _is_safe_int(key_generation)
        or key_generation < 0
        or not _is_safe_int(key_index)
        or key_index != key_generation % MEDIA_KEY_RING_SIZE
    ):
        raise _invalid_response()
    material = _decode_key(getattr(current_key, "key", None))
    if material is None:
        raise _invalid_response()
    return _PlannedKey(identity, key_generation, key_index, material, False)


def _plan_legacy(identity: Any, keys: Any, issued_at_ms: int, expires_at_ms: int) -> list[_PlannedKey]:
    if not _is_identity(identity) or not isinstance(keys, (list, tuple)) or not 1 <= len(keys) <= 2:
        raise _invalid_response()
    current = issued_at_ms // _LEGACY_EPOCH_MS
    out: list[_PlannedKey] = []
    for position, entry in enumerate(keys):
        epoch = getattr(entry, "epoch", None)
        key_index = getattr(entry, "key_index", None)
        starts_ms = _timestamp_ms(getattr(entry, "starts_at", None))
        ends_ms = _timestamp_ms(getattr(entry, "ends_at", None))
        material = _decode_key(getattr(entry, "key", None))
        if (
            not _is_safe_int(epoch)
            or epoch != current + position
            or not _is_safe_int(key_index)
            or key_index != epoch % MEDIA_KEY_RING_SIZE
            or starts_ms is None
            or starts_ms != epoch * _LEGACY_EPOCH_MS
            or ends_ms is None
            or ends_ms != starts_ms + _LEGACY_EPOCH_MS
            or starts_ms >= expires_at_ms
            or material is None
        ):
            if material is not None:
                _zeroize_bytearray(material)
            for prev in out:
                _zeroize_bytearray(prev.material)
            raise _invalid_response()
        out.append(_PlannedKey(identity, epoch, key_index, material, True))
    return out


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON object key")
        out[key] = value
    return out


def _reject_json_constant(_token: str) -> Any:
    raise ValueError("non-standard JSON constant")


def _parse_rotation_notice(payload: Any, expected_room_id: str) -> tuple[str, int] | None:
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        return None
    data = bytes(payload)
    if not 1 <= len(data) <= MEDIA_KEY_MAX_ROTATION_NOTICE_BYTES:
        return None
    try:
        parsed = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict) or set(parsed) != _NOTICE_KEYS:
        return None
    v = parsed["v"]
    room_id = parsed["room_id"]
    identity = parsed["publisher_identity"]
    key_generation = parsed["key_generation"]
    reason = parsed["reason"]
    if (
        not _is_safe_int(v)
        or v != 1
        or not isinstance(room_id, str)
        or room_id != expected_room_id
        or not _is_identity(identity)
        or not _is_safe_int(key_generation)
        or key_generation < 0
        or not isinstance(reason, str)
        or reason not in _NOTICE_REASONS
    ):
        return None
    return identity, key_generation


def is_media_key_rotation_packet(packet: Any) -> bool:
    """Whether an upstream ``livekit.rtc.DataPacket`` may carry a OneSay media-key rotation notice.

    Only the LiveKit server's ``RoomService.SendData`` delivers data with no sender participant; any peer's
    ``publish_data`` always carries one. A notice is accepted only when ``packet.participant`` is ``None``,
    ``packet.kind`` is ``DataPacketKind.KIND_RELIABLE``, ``packet.topic`` is ``onesay.e2ee.rotate`` and
    ``packet.data`` holds 1 to 512 bytes. The notice carries no key bytes.
    """
    if packet is None or getattr(packet, "participant", None) is not None:
        return False
    kind = getattr(packet, "kind", None)
    if isinstance(kind, bool) or kind != _LIVEKIT_DATA_PACKET_KIND_RELIABLE:
        return False
    if getattr(packet, "topic", None) != MEDIA_KEY_ROTATION_TOPIC:
        return False
    data = getattr(packet, "data", None)
    if not isinstance(data, (bytes, bytearray, memoryview)):
        return False
    return 1 <= len(data) <= MEDIA_KEY_MAX_ROTATION_NOTICE_BYTES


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


class LiveKitKeyProviderSink:
    """Adapter bridging ``OneSayMediaKeyController`` into stock ``livekit.rtc.KeyProvider`` and ``E2EEManager``.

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
        try:
            self.key_provider.set_key(participant_identity, key_data, key_index)
        except OneSayError:
            raise
        except Exception:
            raise _media_key_error("RTC media key could not be installed.") from None

    def activate_sender_key_index(
        self,
        key_index: int,
        *,
        participant_identity: str,
    ) -> None:
        if self.e2ee_manager is None:
            return
        try:
            raw_cryptors = getattr(self.e2ee_manager, "frame_cryptors", None)
            if raw_cryptors is None:
                return
            cryptors = raw_cryptors() if callable(raw_cryptors) else raw_cryptors
            for cryptor in cryptors:
                if getattr(cryptor, "participant_identity", None) == participant_identity:
                    set_index = getattr(cryptor, "set_key_index", None)
                    if callable(set_index):
                        set_index(key_index)
        except OneSayError:
            raise
        except Exception:
            raise _media_key_error("RTC media key index could not be activated.") from None


def create_livekit_e2ee_options(
    *,
    shared_key: bytes | None = None,
    ratchet_window_size: int = 0,
    key_ring_size: int = E2EE_KEYRING_SIZE,
    failure_tolerance: int = -1,
) -> Any:
    """Create unmodified upstream ``livekit.rtc.E2EEOptions`` (requires the optional ``[rtc]`` extra, ``livekit>=1.1.6``).

    The key provider derives each frame key with HKDF-SHA256
    (``KeyProviderOptions(key_derivation_function=KeyDerivationFunction.HKDF)``) and upstream's default ratchet salt
    ``LKFrameEncryptionKey``, so a media key yields the same frame key as in the JavaScript, Swift, Go and C++ SDKs.
    HKDF is required for interoperability and is not a parameter.

    Pass the returned options to ``livekit.rtc.RoomOptions(e2ee=e2ee_options)``, which encrypts media only, like the
    JavaScript SDK. Upstream marks ``e2ee`` deprecated (``Room.connect`` emits a ``DeprecationWarning``) in favour of
    ``encryption``, which also encrypts data packets that not every OneSay participant can read.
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
    if not hasattr(getattr(livekit_rtc, "KeyDerivationFunction", None), "HKDF"):
        # Without HKDF the frame keys cannot match the other OneSay SDKs: refuse instead of joining undecryptable.
        raise _media_key_error("E2EE needs livekit>=1.1.6 (KeyProviderOptions.key_derivation_function).")
    key_opts = livekit_rtc.KeyProviderOptions(
        shared_key=resolved_shared_key,
        ratchet_window_size=ratchet_window_size,
        key_ring_size=key_ring_size,
        failure_tolerance=failure_tolerance,
        key_derivation_function=livekit_rtc.KeyDerivationFunction.HKDF,
    )
    return livekit_rtc.E2EEOptions(key_provider_options=key_opts)


class OneSayMediaKeyController:
    """Installs this connection's E2EE media keys into upstream LiveKit and keeps them current without polling.

    - Right after ``room.connect(...)``, with no ``await`` in between, pass it to ``attach_media_key_controller``;
      then ``await refresh()`` once before publishing local tracks. ``refresh()`` raises ``OneSayError``
      (``sdk.rtc_encryption``) on an invalid or refused response, so the caller can detach, dispose and disconnect.
    - Events before the first ``refresh()`` start no read: its read follows them, and a rotation notice whose
      generation that read does not reach is read once more when it returns.
    - Afterwards keys change only on a server-origin rotation notice (``on_rotation_notice``), Room reconnect
      (``on_reconnected``) or bounded self-healing (``on_encryption_error``, ``on_track_subscribed`` for an
      unknown publisher), each as one single-flight ``getRTCMediaKeys`` call. ``attach_media_key_controller``
      feeds these from the upstream Room events.
    - Receivers are installed before the local sender; the sender's newest key is installed last and its ring
      slot activated through ``OneSayMediaKeySink.activate_sender_key_index``. The sender's keys count as installed
      only after that activation returns, so the next refresh after a failed activation installs and activates again.
    - A failed background refresh keeps every installed key and never disconnects the Room: it retries with
      one-shot backoff (1, 2, 4, 8, 16 s) and then calls ``failed`` once.
    - Contract protocol 7 and later return one ``current_key`` per publisher (``key_model="generation"``);
      protocols 5 and 6 return epoch keys. Both are validated and installed; key bytes are never logged.

    Call every method from the asyncio event loop that runs the upstream Room.
    """

    def __init__(
        self,
        *,
        connection_id: str,
        room_id: str,
        connection_generation: int,
        read: Callable[[], Awaitable[RTCMediaKeysResource]],
        sink: OneSayMediaKeySink,
        local_identity: Callable[[], str | None] | None = None,
        failed: Callable[[OneSayError], None] | None = None,
        schedule_once: MediaKeyScheduleOnce | None = None,
    ) -> None:
        if not isinstance(connection_id, str) or not connection_id:
            raise OneSayError.invalid_input("connection_id must be a non-empty string.")
        if not isinstance(room_id, str) or not room_id:
            raise OneSayError.invalid_input("room_id must be a non-empty string.")
        if not _is_safe_int(connection_generation) or connection_generation < 0:
            raise OneSayError.invalid_input("connection_generation must be a non-negative integer.")
        if not callable(read):
            raise OneSayError.invalid_input("read must be an async callable returning RTCMediaKeysResource.")
        if sink is None or not callable(getattr(sink, "install_media_key", None)):
            raise OneSayError.invalid_input("sink must expose install_media_key(key_data, participant_identity, key_index).")
        self._connection_id = connection_id
        self._room_id = room_id
        self._generation = connection_generation
        self._read = read
        self._sink = sink
        self._local_identity = local_identity
        self._failed = failed
        self._schedule_once: MediaKeyScheduleOnce = schedule_once if schedule_once is not None else _loop_schedule_once

        self._installed_generations: dict[str, int] = {}
        self._installed_legacy_epochs: dict[str, set[int]] = {}
        self._known_peers: set[str] = set()
        self._pending_notice_targets: dict[str, int] = {}
        self._inflight: asyncio.Task[bool] | None = None
        self._first_refresh_started = False
        self._pending_general = False
        self._observed_response = False
        self._has_local_sender = False
        self._disposed = False
        self._reported = False
        self._consecutive_failures = 0
        self._no_progress_retries = 0
        self._retry_token: object | None = None
        self._retry_cancel: Callable[[], None] | None = None
        self._side_tasks: set[asyncio.Task[Any]] = set()
        self._active_sender_key_index: int | None = None
        self._active_sender_identity: str | None = None

    @classmethod
    def from_control(
        cls,
        *,
        control: _BaseOneSayControlClient,
        connection_id: str,
        room_id: str,
        connection_generation: int,
        sink: OneSayMediaKeySink,
        local_identity: Callable[[], str | None] | None = None,
        failed: Callable[[OneSayError], None] | None = None,
        schedule_once: MediaKeyScheduleOnce | None = None,
    ) -> OneSayMediaKeyController:
        """Create a controller whose ``read`` is one ``getRTCMediaKeys`` call on ``control``."""

        async def _read() -> RTCMediaKeysResource:
            resp = await control.aget_rtc_media_keys(connection_id)
            return resp.value

        return cls(
            connection_id=connection_id,
            room_id=room_id,
            connection_generation=connection_generation,
            read=_read,
            sink=sink,
            local_identity=local_identity,
            failed=failed,
            schedule_once=schedule_once,
        )

    @property
    def is_disposed(self) -> bool:
        return self._disposed

    @property
    def active_sender_key_index(self) -> int | None:
        """Ring slot of the local sender's newest installed key, or ``None`` before one is installed."""
        return self._active_sender_key_index

    async def refresh(self) -> None:
        """Fetch and install keys once (single flight; concurrent callers share one call); raises on failure."""
        if self._disposed:
            raise _media_key_error("RTC media keys are closed.")
        self._first_refresh_started = True
        progressed = await asyncio.shield(self._run_single_flight())
        if self._disposed:
            return
        self._consecutive_failures = 0
        if progressed:
            self._no_progress_retries = 0
            self._reported = False
            self._clear_retry_timer()
        if self._has_pending_work():
            self._clear_pending_work()
            self._trigger_background("notice")

    def on_rotation_notice(self, payload: bytes | bytearray | memoryview) -> None:
        """Handle a server-origin rotation notice payload (see ``is_media_key_rotation_packet``)."""
        if self._disposed:
            return
        notice = _parse_rotation_notice(payload, self._room_id)
        if notice is None:
            return
        identity, key_generation = notice
        if self._observed_response and not self._has_local_sender and self._read_local_identity() == identity:
            return
        installed = self._installed_generations.get(identity)
        if installed is not None and installed >= key_generation:
            return
        self._consecutive_failures = 0
        self._no_progress_retries = 0
        self._reported = False
        self._clear_retry_timer()
        self._trigger_background("notice", (identity, key_generation))

    def on_encryption_error(self, participant_identity: str | None = None) -> None:
        """Handle an upstream encryption failure (``e2ee_state_changed`` with a failure state)."""
        self._schedule_self_heal()

    def on_track_subscribed(self, publisher_identity: str) -> None:
        """Handle an upstream ``track_subscribed``; only an unknown publisher starts a self-heal."""
        if self._disposed or not _is_identity(publisher_identity):
            return
        if publisher_identity in self._known_peers:
            return
        self._schedule_self_heal()

    def on_reconnected(self) -> None:
        """Handle an upstream ``reconnected``: one refresh with fresh failure counters."""
        if self._disposed:
            return
        self._consecutive_failures = 0
        self._no_progress_retries = 0
        self._reported = False
        self._clear_retry_timer()
        self._trigger_background("reconnected")

    def on_local_track_published(self) -> None:
        """Apply the sender's active ring slot to frame cryptors of local tracks published after the install."""
        if self._disposed or self._active_sender_key_index is None or self._active_sender_identity is None:
            return
        activate = getattr(self._sink, "activate_sender_key_index", None)
        if not callable(activate):
            return
        try:
            result = activate(self._active_sender_key_index, participant_identity=self._active_sender_identity)
        except OneSayError as error:
            self._report_failure(error)
            return
        except Exception:
            self._report_failure(_media_key_error("RTC media key index could not be activated."))
            return
        if inspect.isawaitable(result):
            task = asyncio.ensure_future(result)
            self._side_tasks.add(task)
            task.add_done_callback(self._side_task_done)

    def dispose(self) -> None:
        """Stop all key work; installed keys stay with the upstream Room until it disconnects."""
        self._disposed = True
        self._clear_pending_work()
        self._clear_retry_timer()
        self._installed_generations.clear()
        self._installed_legacy_epochs.clear()
        self._known_peers.clear()
        self._active_sender_key_index = None
        self._active_sender_identity = None

    def _side_task_done(self, task: asyncio.Task[Any]) -> None:
        self._side_tasks.discard(task)
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            self._report_failure(
                error
                if isinstance(error, OneSayError)
                else _media_key_error("RTC media key index could not be activated.")
            )

    def _read_local_identity(self) -> str | None:
        if self._local_identity is None:
            return None
        try:
            value = self._local_identity()
        except Exception:
            return None
        return value if isinstance(value, str) and value else None

    def _clear_retry_timer(self) -> None:
        self._retry_token = None
        cancel = self._retry_cancel
        self._retry_cancel = None
        if cancel is not None:
            cancel()

    def _report_failure(self, error: BaseException) -> None:
        if self._reported or self._disposed:
            return
        self._reported = True
        if self._failed is not None:
            self._failed(error if isinstance(error, OneSayError) else _media_key_error("RTC media keys could not be refreshed."))

    def _is_installed(self, key: _PlannedKey) -> bool:
        if key.legacy:
            epochs = self._installed_legacy_epochs.get(key.identity)
            return epochs is not None and key.serial in epochs
        current = self._installed_generations.get(key.identity)
        return current is not None and current >= key.serial

    def _record_installed(self, key: _PlannedKey, *, receiver: bool) -> None:
        if key.legacy:
            epochs = self._installed_legacy_epochs.setdefault(key.identity, set())
            epochs.add(key.serial)
            if len(epochs) > MEDIA_KEY_RING_SIZE:
                for stale in sorted(epochs)[: len(epochs) - MEDIA_KEY_RING_SIZE]:
                    epochs.discard(stale)
        else:
            previous = self._installed_generations.get(key.identity)
            if previous is None or key.serial > previous:
                self._installed_generations[key.identity] = key.serial
        if receiver:
            self._known_peers.add(key.identity)

    async def _install(self, key: _PlannedKey) -> None:
        try:
            result = self._sink.install_media_key(
                bytes(key.material),
                participant_identity=key.identity,
                key_index=key.key_index,
            )
            if inspect.isawaitable(result):
                await result
        except OneSayError:
            raise
        except Exception:
            # Map non-OneSay sink exceptions (for example upstream LiveKit errors) to a non-retryable
            # sdk.rtc_encryption error with a fixed message so key bytes never leak and refresh fails closed.
            raise _media_key_error("RTC media key could not be installed.") from None

    async def _activate(self, key: _PlannedKey) -> None:
        activate = getattr(self._sink, "activate_sender_key_index", None)
        if callable(activate):
            try:
                result = activate(key.key_index, participant_identity=key.identity)
                if inspect.isawaitable(result):
                    await result
            except OneSayError:
                raise
            except Exception:
                raise _media_key_error("RTC media key index could not be activated.") from None
        self._active_sender_key_index = key.key_index
        self._active_sender_identity = key.identity

    async def _refresh_once(self) -> bool:
        value: Any = await self._read()
        if self._disposed:
            return False
        if isinstance(value, Mapping):
            try:
                value = RTCMediaKeysResource.from_dict(value)
            except (TypeError, ValueError):
                raise _invalid_response() from None
        issued_at_ms = _timestamp_ms(getattr(value, "issued_at", None))
        receivers = getattr(value, "receivers", None)
        connection_generation = getattr(value, "connection_generation", None)
        if (
            value is None
            or getattr(value, "connection_id", None) != self._connection_id
            or not _is_safe_int(connection_generation)
            or connection_generation != self._generation
            or getattr(value, "media_encryption", None) != "e2ee"
            or issued_at_ms is None
            or not isinstance(receivers, (list, tuple))
            or len(receivers) > MEDIA_KEY_MAX_RECEIVERS
        ):
            raise _invalid_response()

        key_model = getattr(value, "key_model", None)
        generation_model = key_model == "generation"
        if not generation_model and key_model is not None:
            raise _invalid_response()
        sender = getattr(value, "sender", None)

        all_planned: list[_PlannedKey] = []
        planned_receivers: list[_PlannedKey] = []
        planned_sender: list[_PlannedKey] = []
        try:
            seen: set[str] = set()
            if generation_model:
                for receiver in receivers:
                    identity = getattr(receiver, "publisher_identity", None)
                    if not isinstance(identity, str):
                        raise _invalid_response()
                    if identity in seen:
                        raise _media_key_error("RTC media key response contains duplicate receiver identities.")
                    seen.add(identity)
                    planned = _plan_generation(identity, getattr(receiver, "current_key", None))
                    all_planned.append(planned)
                    planned_receivers.append(planned)
                if sender is not None:
                    identity = getattr(sender, "publisher_identity", None)
                    if not isinstance(identity, str):
                        raise _invalid_response()
                    if identity in seen:
                        raise _media_key_error("RTC media key response sender collides with receiver.")
                    planned = _plan_generation(identity, getattr(sender, "current_key", None))
                    all_planned.append(planned)
                    planned_sender = [planned]
            else:
                window_end_ms = _timestamp_ms(getattr(value, "expires_at", None))
                if (
                    window_end_ms is None
                    or window_end_ms <= issued_at_ms
                    or window_end_ms - issued_at_ms > 2 * _LEGACY_EPOCH_MS
                ):
                    raise _invalid_response()
                for receiver in receivers:
                    identity = getattr(receiver, "publisher_identity", None)
                    if not isinstance(identity, str):
                        raise _invalid_response()
                    if identity in seen:
                        raise _media_key_error("RTC media key response contains duplicate receiver identities.")
                    seen.add(identity)
                    planned_list = _plan_legacy(identity, getattr(receiver, "keys", None), issued_at_ms, window_end_ms)
                    all_planned.extend(planned_list)
                    planned_receivers.extend(planned_list)
                if sender is not None:
                    identity = getattr(sender, "publisher_identity", None)
                    if not isinstance(identity, str):
                        raise _invalid_response()
                    if identity in seen:
                        raise _media_key_error("RTC media key response sender collides with receiver.")
                    planned_list = _plan_legacy(identity, getattr(sender, "keys", None), issued_at_ms, window_end_ms)
                    all_planned.extend(planned_list)
                    # The current epoch is installed last so it becomes the sender's active slot.
                    planned_sender = list(reversed(planned_list))
        except BaseException:
            for key in all_planned:
                _zeroize_bytearray(key.material)
            raise

        progressed = False
        installed_receivers = 0
        try:
            for key in planned_receivers:
                if self._disposed:
                    _zeroize_bytearray(key.material)
                    continue
                if self._is_installed(key):
                    _zeroize_bytearray(key.material)
                    self._known_peers.add(key.identity)
                    continue
                await self._install(key)
                self._record_installed(key, receiver=True)
                installed_receivers += 1
                progressed = True

            self._observed_response = True
            self._has_local_sender = len(planned_sender) > 0
            installed_any = installed_receivers > 0
            installed_sender: list[_PlannedKey] = []
            for key in planned_sender:
                if self._disposed:
                    _zeroize_bytearray(key.material)
                    continue
                fresh = not self._is_installed(key)
                if not fresh and not installed_any:
                    _zeroize_bytearray(key.material)
                    continue
                await self._install(key)
                installed_any = True
                installed_sender.append(key)
                if fresh:
                    progressed = True
            if installed_sender and not self._disposed:
                # Native LiveKit separates set_key from the sender's active slot: select it once, after the installs.
                # The sender's keys count as installed only after the activation returns, so a refresh after a failed
                # activation installs and activates again.
                await self._activate(installed_sender[-1])
                if not self._disposed:
                    for key in installed_sender:
                        self._record_installed(key, receiver=False)
            return progressed
        finally:
            for key in all_planned:
                _zeroize_bytearray(key.material)

    async def _run_and_clear(self) -> bool:
        try:
            return await self._refresh_once()
        finally:
            self._inflight = None

    def _run_single_flight(self) -> asyncio.Task[bool]:
        if self._inflight is None:
            self._inflight = asyncio.get_running_loop().create_task(self._run_and_clear())
        return self._inflight

    def _schedule_backoff(self, trigger: _Trigger, attempt: int) -> None:
        if self._disposed or self._retry_token is not None:
            return
        delay = MEDIA_KEY_BACKOFF_SECONDS[min(max(0, attempt), len(MEDIA_KEY_BACKOFF_SECONDS) - 1)]
        token = object()
        self._retry_token = token

        def _fire() -> None:
            if self._retry_token is not token:
                return
            self._retry_token = None
            self._retry_cancel = None
            if not self._disposed:
                self._trigger_background(trigger)

        cancel = self._schedule_once(delay, _fire)
        if self._retry_token is token:
            self._retry_cancel = cancel

    def _prune_satisfied_pending_notices(self) -> None:
        local_identity = (
            self._read_local_identity() if self._observed_response and not self._has_local_sender else None
        )
        for identity, target in list(self._pending_notice_targets.items()):
            if local_identity is not None and identity == local_identity:
                del self._pending_notice_targets[identity]
                continue
            installed = self._installed_generations.get(identity)
            if installed is not None and installed >= target:
                del self._pending_notice_targets[identity]

    def _has_pending_work(self) -> bool:
        self._prune_satisfied_pending_notices()
        return self._pending_general or len(self._pending_notice_targets) > 0

    def _clear_pending_work(self) -> None:
        self._pending_general = False
        self._pending_notice_targets.clear()

    def _record_pending_notice(self, notice_target: tuple[str, int]) -> None:
        identity, key_generation = notice_target
        previous = self._pending_notice_targets.get(identity)
        if previous is None or key_generation > previous:
            self._pending_notice_targets[identity] = key_generation

    def _trigger_background(self, trigger: _Trigger, notice_target: tuple[str, int] | None = None) -> None:
        if self._disposed:
            return
        if not self._first_refresh_started:
            # The first refresh() reads after this event; only a notice target is kept, checked when it returns.
            if notice_target is not None:
                self._record_pending_notice(notice_target)
            return
        if self._inflight is not None:
            if notice_target is not None:
                self._record_pending_notice(notice_target)
            else:
                self._pending_general = True
            return
        task = self._run_single_flight()
        task.add_done_callback(lambda done: self._background_done(done, trigger))

    def _background_done(self, task: asyncio.Task[bool], trigger: _Trigger) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if self._disposed:
            return
        if error is None:
            progressed = task.result()
            self._consecutive_failures = 0
            if progressed:
                self._no_progress_retries = 0
                self._reported = False
                self._clear_retry_timer()
            elif trigger == "self_heal":
                self._no_progress_retries += 1
            if self._has_pending_work():
                self._clear_pending_work()
                if progressed or self._no_progress_retries < MEDIA_KEY_MAX_BACKOFF_RETRIES:
                    self._trigger_background("notice")
            return
        self._clear_pending_work()
        if isinstance(error, OneSayError) and not error.retryable:
            self._report_failure(error)
            return
        self._consecutive_failures += 1
        if self._consecutive_failures <= MEDIA_KEY_MAX_BACKOFF_RETRIES:
            self._schedule_backoff("retry", self._consecutive_failures - 1)
        else:
            self._report_failure(error)

    def _schedule_self_heal(self) -> None:
        if self._disposed:
            return
        if self._inflight is not None:
            if (
                self._no_progress_retries < MEDIA_KEY_MAX_BACKOFF_RETRIES
                and self._consecutive_failures < MEDIA_KEY_MAX_BACKOFF_RETRIES
            ):
                self._pending_general = True
            return
        if self._retry_token is not None:
            return
        if (
            self._no_progress_retries >= MEDIA_KEY_MAX_BACKOFF_RETRIES
            or self._consecutive_failures >= MEDIA_KEY_MAX_BACKOFF_RETRIES
        ):
            return
        if self._no_progress_retries == 0 and self._consecutive_failures == 0:
            self._trigger_background("self_heal")
        else:
            self._schedule_backoff("self_heal", max(self._no_progress_retries, self._consecutive_failures) - 1)


def _loop_schedule_once(delay: float, callback: Callable[[], None]) -> Callable[[], None]:
    handle = asyncio.get_running_loop().call_later(delay, callback)
    return handle.cancel


class OneSayMediaKeyControllerHandle:
    """Handle returned by ``attach_media_key_controller()``; ``detach()`` removes every listener it added."""

    def __init__(self, *, controller: OneSayMediaKeyController, detach_fn: Callable[[], None]) -> None:
        self.controller = controller
        self._detach_fn = detach_fn
        self._detached = False

    @property
    def is_detached(self) -> bool:
        return self._detached

    def detach(self) -> None:
        if self._detached:
            return
        self._detached = True
        self._detach_fn()


def _is_encryption_failure_state(state: Any) -> bool:
    return not isinstance(state, bool) and isinstance(state, int) and state in _LIVEKIT_ENCRYPTION_FAILURE_STATES


def attach_media_key_controller(room: Any, controller: OneSayMediaKeyController) -> OneSayMediaKeyControllerHandle:
    """Feed a caller-owned upstream ``livekit.rtc.Room``'s own events into ``controller`` (no Room wrapper).

    Call it right after ``room.connect(...)``, with no ``await`` in between, and before the first
    ``await controller.refresh()``, so rotation notices and tracks that arrive during that read reach the
    controller. If that ``refresh()`` raises, call ``detach()`` and ``controller.dispose()``, then disconnect the
    Room. It listens to:

    - ``data_received`` -> ``on_rotation_notice`` for packets passing ``is_media_key_rotation_packet``;
    - ``e2ee_state_changed`` with ``ENCRYPTION_FAILED``, ``DECRYPTION_FAILED``, ``MISSING_KEY`` or
      ``INTERNAL_ERROR`` -> ``on_encryption_error``;
    - ``track_subscribed`` -> ``on_track_subscribed`` with the remote participant's identity;
    - ``reconnected`` -> ``on_reconnected``;
    - ``local_track_published`` and ``local_track_republished`` -> ``on_local_track_published``;
    - ``disconnected`` -> ``controller.dispose()`` and ``detach()``.

    Tracks subscribed or published before the attach are covered by the first ``refresh()``; when keys are
    already installed, they are checked once when it runs.
    """
    if room is None or not callable(getattr(room, "on", None)):
        raise OneSayError.invalid_input("room must expose LiveKit event registration method on().")
    if not isinstance(controller, OneSayMediaKeyController):
        raise OneSayError.invalid_input("controller must be a OneSayMediaKeyController.")

    def _remote_participants() -> Mapping[str, Any]:
        remotes = getattr(room, "remote_participants", None)
        return remotes if isinstance(remotes, Mapping) else {}

    def _on_data_received(packet: Any) -> None:
        if is_media_key_rotation_packet(packet):
            controller.on_rotation_notice(bytes(packet.data))

    def _on_e2ee_state_changed(participant: Any, state: Any) -> None:
        if not _is_encryption_failure_state(state):
            return
        identity = getattr(participant, "identity", None)
        controller.on_encryption_error(identity if isinstance(identity, str) and identity else None)

    def _on_track_subscribed(_track: Any, _publication: Any, participant: Any) -> None:
        identity = getattr(participant, "identity", None)
        if not isinstance(identity, str) or not identity:
            return
        if _remote_participants().get(identity) is not participant:
            return
        controller.on_track_subscribed(identity)

    def _on_reconnected(*_args: Any) -> None:
        controller.on_reconnected()

    def _on_local_track_published(*_args: Any) -> None:
        controller.on_local_track_published()

    def _on_disconnected(*_args: Any) -> None:
        controller.dispose()
        handle.detach()

    registrations: list[tuple[str, Callable[..., Any]]] = [
        ("data_received", _on_data_received),
        ("e2ee_state_changed", _on_e2ee_state_changed),
        ("track_subscribed", _on_track_subscribed),
        ("reconnected", _on_reconnected),
        ("local_track_published", _on_local_track_published),
        ("local_track_republished", _on_local_track_published),
        ("disconnected", _on_disconnected),
    ]
    for event_name, callback in registrations:
        room.on(event_name, callback)

    def _detach() -> None:
        off_fn = getattr(room, "off", None)
        if callable(off_fn):
            for event_name, callback in registrations:
                try:
                    off_fn(event_name, callback)
                except Exception:
                    pass

    handle = OneSayMediaKeyControllerHandle(controller=controller, detach_fn=_detach)

    for identity, participant in list(_remote_participants().items()):
        publications = getattr(participant, "track_publications", None)
        if isinstance(publications, Mapping) and any(
            getattr(publication, "subscribed", False) is True for publication in publications.values()
        ):
            controller.on_track_subscribed(identity)
    controller.on_local_track_published()
    return handle


__all__ = [
    "E2EE_KEYRING_SIZE",
    "E2EE_MEDIA_KEY_BYTE_LENGTH",
    "LiveKitKeyProviderSink",
    "MEDIA_KEY_BACKOFF_SECONDS",
    "MEDIA_KEY_MAX_BACKOFF_RETRIES",
    "MEDIA_KEY_MAX_RECEIVERS",
    "MEDIA_KEY_MAX_ROTATION_NOTICE_BYTES",
    "MEDIA_KEY_RING_SIZE",
    "MEDIA_KEY_ROTATION_TOPIC",
    "MediaKeyScheduleOnce",
    "OneSayMediaKeyController",
    "OneSayMediaKeyControllerHandle",
    "OneSayMediaKeySink",
    "attach_media_key_controller",
    "create_livekit_e2ee_options",
    "derive_hkdf_sha256",
    "is_media_key_rotation_packet",
]
