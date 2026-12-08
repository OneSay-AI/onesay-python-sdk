"""Monotonic visitor conversation content consent state machine and non-intrusive LiveKit room observer."""

from __future__ import annotations

import base64
from collections.abc import Callable, Mapping
from dataclasses import dataclass
import json
import threading
from typing import TYPE_CHECKING, Any, Final

from ..control.errors import OneSayError
from ..control.generated.generated_models import VisitorContentConsentResource, VisitorContentConsentState

if TYPE_CHECKING:
    from .token_source import OneSayTokenSource

CONSENT_CONTENT_DELIVERY_ATTR: Final[str] = "onesay.consent.content_delivery"
CONSENT_EPOCH_ATTR: Final[str] = "onesay.consent.epoch"


def _parse_positive_epoch(raw: object) -> int | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 1 else None
    if not isinstance(raw, str):
        return None
    if not raw or len(raw) > 18:
        return None
    first = ord(raw[0])
    if not (0x31 <= first <= 0x39):
        return None
    for ch in raw[1:]:
        code = ord(ch)
        if not (0x30 <= code <= 0x39):
            return None
    parsed = int(raw)
    return parsed if parsed >= 1 else None


def _decode_base64url(segment: str) -> bytes | None:
    if not segment:
        return None
    padding = (-len(segment)) % 4
    padded = segment + ("=" * padding)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except Exception:
        return None


@dataclass(frozen=True, slots=True)
class OneSayVisitorConsentSnapshot:
    """Immutable ``(state, epoch)`` snapshot for visitor conversation content delivery consent."""

    state: VisitorContentConsentState
    epoch: int

    @classmethod
    def parse(
        cls,
        state: VisitorContentConsentState | str | None,
        epoch: int | None,
    ) -> OneSayVisitorConsentSnapshot | None:
        if state is None or epoch is None or isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 1:
            return None
        try:
            resolved_state = VisitorContentConsentState.from_wire_value(state)
        except (TypeError, ValueError):
            return None
        return cls(state=resolved_state, epoch=epoch)

    @classmethod
    def parse_attributes(cls, attributes: Mapping[str, str] | None) -> OneSayVisitorConsentSnapshot | None:
        if not isinstance(attributes, Mapping):
            return None
        raw_state = attributes.get(CONSENT_CONTENT_DELIVERY_ATTR)
        raw_epoch = attributes.get(CONSENT_EPOCH_ATTR)
        if not isinstance(raw_state, str) or not isinstance(raw_epoch, str):
            return None
        epoch = _parse_positive_epoch(raw_epoch)
        if epoch is None:
            return None
        return cls.parse(raw_state, epoch)

    @classmethod
    def parse_from_jwt_claims(cls, token: str) -> OneSayVisitorConsentSnapshot | None:
        """Read consent attributes from a participant JWT ``attributes`` claim.

        Deliberately never inspects or compares any JWT expiry claim against local wall clock.
        """
        if not isinstance(token, str):
            return None
        segments = token.split(".")
        if len(segments) != 3:
            return None
        payload_bytes = _decode_base64url(segments[1])
        if payload_bytes is None:
            return None
        try:
            decoded = json.loads(payload_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        if not isinstance(decoded, Mapping):
            return None
        attrs = decoded.get("attributes")
        if not isinstance(attrs, Mapping):
            return None
        return cls.parse_attributes(attrs)


class OneSayConsentReducer:
    """Pure, deterministic monotonic ``(state, epoch)`` consent reducer.

    Never regresses to a lower epoch and allows same-epoch transition strictly toward ``withdrawn``.
    """

    def __init__(self, initial: OneSayVisitorConsentSnapshot | None = None) -> None:
        self._current: OneSayVisitorConsentSnapshot | None = (
            initial if initial is not None and initial.epoch >= 1 else None
        )

    @property
    def current(self) -> OneSayVisitorConsentSnapshot | None:
        return self._current

    @property
    def has_authoritative_state(self) -> bool:
        return self._current is not None

    @property
    def effective_state(self) -> VisitorContentConsentState:
        return self._current.state if self._current is not None else VisitorContentConsentState.DENIED

    @property
    def effective_epoch(self) -> int:
        return self._current.epoch if self._current is not None else 0

    def apply(self, incoming: OneSayVisitorConsentSnapshot) -> bool:
        if incoming.epoch < 1:
            return False
        existing = self._current
        if existing is None:
            self._current = incoming
            return True
        if incoming.epoch > existing.epoch:
            self._current = incoming
            return True
        if incoming.epoch < existing.epoch:
            return False
        # Same epoch: transition strictly toward WITHDRAWN from any non-withdrawn state.
        if (
            incoming.state == VisitorContentConsentState.WITHDRAWN
            and existing.state != VisitorContentConsentState.WITHDRAWN
        ):
            self._current = incoming
            return True
        return False

    def reset(self) -> None:
        self._current = None


ConsentListener = Callable[[OneSayVisitorConsentSnapshot], None]


class OneSayConsentStateMachine:
    """Thread-safe monotonic visitor consent state machine with subscriber notifications."""

    def __init__(self, initial: OneSayVisitorConsentSnapshot | None = None) -> None:
        self._lock = threading.Lock()
        self._reducer = OneSayConsentReducer(initial=initial)
        self._listeners: dict[int, ConsentListener] = {}
        self._next_listener_id = 1

    @property
    def current_snapshot(self) -> OneSayVisitorConsentSnapshot | None:
        with self._lock:
            return self._reducer.current

    @property
    def effective_state(self) -> VisitorContentConsentState:
        with self._lock:
            return self._reducer.effective_state

    @property
    def effective_epoch(self) -> int:
        with self._lock:
            return self._reducer.effective_epoch

    def apply(self, incoming: OneSayVisitorConsentSnapshot) -> bool:
        with self._lock:
            changed = self._reducer.apply(incoming)
            latest = self._reducer.current
            listeners = list(self._listeners.values()) if changed and latest is not None else []
        if changed and latest is not None:
            for callback in listeners:
                callback(latest)
        return changed

    def apply_attributes(self, attributes: Mapping[str, str] | None) -> bool:
        snapshot = OneSayVisitorConsentSnapshot.parse_attributes(attributes)
        if snapshot is None:
            return False
        return self.apply(snapshot)

    def apply_resource(self, resource: VisitorContentConsentResource) -> bool:
        snapshot = OneSayVisitorConsentSnapshot.parse(resource.state, resource.consent_epoch)
        if snapshot is None:
            return False
        return self.apply(snapshot)

    def apply_jwt(self, token: str) -> bool:
        snapshot = OneSayVisitorConsentSnapshot.parse_from_jwt_claims(token)
        if snapshot is None:
            return False
        return self.apply(snapshot)

    def subscribe(
        self,
        callback: ConsentListener,
        *,
        emit_current: bool = True,
    ) -> Callable[[], None]:
        with self._lock:
            listener_id = self._next_listener_id
            self._next_listener_id += 1
            self._listeners[listener_id] = callback
            current = self._reducer.current if emit_current else None
        if current is not None:
            callback(current)

        def _unsubscribe() -> None:
            with self._lock:
                self._listeners.pop(listener_id, None)

        return _unsubscribe

    def reset(self) -> None:
        with self._lock:
            self._reducer.reset()


def _is_local_participant(room: Any, participant: Any) -> bool:
    local = getattr(room, "local_participant", None)
    if local is None or participant is None:
        return False
    if participant is local:
        return True
    participant_id = getattr(participant, "identity", None)
    local_id = getattr(local, "identity", None)
    if (
        isinstance(participant_id, str)
        and isinstance(local_id, str)
        and participant_id != ""
        and local_id != ""
        and participant_id == local_id
    ):
        return True
    return False


class OneSayConsentObserverHandle:
    """Lightweight handle returned by ``attach_consent_observer()`` for detaching and consent mutations."""

    def __init__(
        self,
        *,
        state_machine: OneSayConsentStateMachine,
        detach_fn: Callable[[], None],
        token_source: OneSayTokenSource | None = None,
    ) -> None:
        self.state_machine = state_machine
        self._detach_fn = detach_fn
        self._token_source = token_source
        self._detached = False
        self._lock = threading.Lock()

    @property
    def is_detached(self) -> bool:
        with self._lock:
            return self._detached

    def detach(self) -> None:
        with self._lock:
            if self._detached:
                return
            self._detached = True
        self._detach_fn()

    async def grant_visitor_consent(
        self,
        *,
        notice_version: str | None = None,
        idempotency_key: str | None = None,
    ) -> VisitorContentConsentResource:
        if self._token_source is None:
            raise OneSayError.invalid_input(
                "grant_visitor_consent requires a guest token_source passed to attach_consent_observer()."
            )
        return await grant_visitor_consent(
            self._token_source,
            notice_version=notice_version,
            idempotency_key=idempotency_key,
            state_machine=self.state_machine,
        )

    async def withdraw_visitor_consent(
        self,
        *,
        idempotency_key: str | None = None,
    ) -> VisitorContentConsentResource:
        if self._token_source is None:
            raise OneSayError.invalid_input(
                "withdraw_visitor_consent requires a guest token_source passed to attach_consent_observer()."
            )
        return await withdraw_visitor_consent(
            self._token_source,
            idempotency_key=idempotency_key,
            state_machine=self.state_machine,
        )


def attach_consent_observer(
    room: Any,
    *,
    state_machine: OneSayConsentStateMachine | None = None,
    token_source: OneSayTokenSource | None = None,
) -> OneSayConsentObserverHandle:
    """Attach a non-intrusive consent observer to an unmodified upstream ``livekit.rtc.Room``.

    - Listens strictly to ``participant_attributes_changed``, ``connected``, and ``reconnected``.
    - Never registers teardown or disconnect behavior on ``reconnecting``.
    - Merges full ``participant.attributes`` with changed attribute diffs before parsing ``(state, epoch)``.
    - Rejects empty or missing ``identity`` values so unrelated participants never falsely match local participant.
    """
    if room is None or not hasattr(room, "on") or not callable(room.on):
        raise OneSayError.invalid_input("room must expose LiveKit event registration method on().")

    machine = state_machine if state_machine is not None else OneSayConsentStateMachine()

    def _sync_from_room_and_admission(*_args: Any, **_kwargs: Any) -> None:
        if token_source is not None:
            admission = token_source.last_admission
            if admission is not None and admission.consent is not None:
                machine.apply(admission.consent)
        local = getattr(room, "local_participant", None)
        if local is not None:
            attrs = getattr(local, "attributes", None)
            if isinstance(attrs, Mapping):
                machine.apply_attributes(attrs)

    def _on_participant_attributes_changed(first: Any, second: Any) -> None:
        # Upstream livekit-rtc emits (changed_attributes: dict[str, str], participant: Participant).
        # Support either ordering defensively while remaining 100% compatible with stock livekit-rtc.
        if isinstance(first, Mapping) and not isinstance(second, Mapping):
            changed_attributes: Mapping[str, str] = first
            participant = second
        elif isinstance(second, Mapping) and not isinstance(first, Mapping):
            participant = first
            changed_attributes = second
        else:
            return

        if not _is_local_participant(room, participant):
            return

        merged: dict[str, str] = {}
        existing_attrs = getattr(participant, "attributes", None)
        if isinstance(existing_attrs, Mapping):
            for key, value in existing_attrs.items():
                if isinstance(key, str) and isinstance(value, str):
                    merged[key] = value
        for key, value in changed_attributes.items():
            if isinstance(key, str) and isinstance(value, str):
                merged[key] = value
        machine.apply_attributes(merged)

    registrations: list[tuple[str, Callable[..., Any]]] = [
        ("participant_attributes_changed", _on_participant_attributes_changed),
        ("connected", _sync_from_room_and_admission),
        ("reconnected", _sync_from_room_and_admission),
    ]
    for event_name, callback in registrations:
        room.on(event_name, callback)

    _sync_from_room_and_admission()

    def _detach() -> None:
        off_fn = getattr(room, "off", None)
        if callable(off_fn):
            for event_name, callback in registrations:
                try:
                    off_fn(event_name, callback)
                except Exception:
                    pass

    return OneSayConsentObserverHandle(
        state_machine=machine,
        detach_fn=_detach,
        token_source=token_source,
    )


async def grant_visitor_consent(
    token_source: OneSayTokenSource,
    *,
    notice_version: str | None = None,
    idempotency_key: str | None = None,
    state_machine: OneSayConsentStateMachine | None = None,
) -> VisitorContentConsentResource:
    """Grant visitor content delivery consent via ``token_source`` and advance ``state_machine`` monotonically."""
    resource = await token_source.grant_visitor_content_consent(
        notice_version=notice_version,
        idempotency_key=idempotency_key,
    )
    if state_machine is not None:
        state_machine.apply_resource(resource)
    return resource


async def withdraw_visitor_consent(
    token_source: OneSayTokenSource,
    *,
    idempotency_key: str | None = None,
    state_machine: OneSayConsentStateMachine | None = None,
) -> VisitorContentConsentResource:
    """Withdraw visitor content delivery consent via ``token_source`` and advance ``state_machine`` monotonically."""
    resource = await token_source.withdraw_visitor_content_consent(
        idempotency_key=idempotency_key,
    )
    if state_machine is not None:
        state_machine.apply_resource(resource)
    return resource


__all__ = [
    "CONSENT_CONTENT_DELIVERY_ATTR",
    "CONSENT_EPOCH_ATTR",
    "ConsentListener",
    "OneSayConsentObserverHandle",
    "OneSayConsentReducer",
    "OneSayConsentStateMachine",
    "OneSayVisitorConsentSnapshot",
    "attach_consent_observer",
    "grant_visitor_consent",
    "withdraw_visitor_consent",
]
