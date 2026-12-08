"""Thin Model-2 LiveKit Room connection helper — zero Room wrapping, zero outer connect timeout."""

from __future__ import annotations

from typing import Any, TypeVar

from ..control.errors import OneSayError
from .consent import OneSayConsentStateMachine
from .token_source import OneSayTokenSource

RoomT = TypeVar("RoomT")


async def connect_livekit_room(
    room: RoomT,
    token_source: OneSayTokenSource,
    *,
    participant_name: str | None = None,
    options: Any | None = None,
    consent_state_machine: OneSayConsentStateMachine | None = None,
) -> RoomT:
    """Connect a caller-owned upstream ``livekit.rtc.Room`` using a OneSay pre-join token source.

    Model-2 architectural guarantees:
    - Accepts and returns the caller's unmodified ``livekit.rtc.Room`` instance directly.
    - Fetches pre-join ``OneSayConnectionMaterial`` once and invokes ``await room.connect(...)``
      directly with zero outer blanket timeout and zero error collapsing.
    - Immediately clears the in-memory ``participant_token`` reference once passed to ``room.connect()``.
    """
    if room is None or not hasattr(room, "connect") or not callable(room.connect):
        raise OneSayError.invalid_input("room must be an upstream livekit.rtc.Room instance exposing connect().")

    material = await token_source.fetch(participant_name=participant_name)
    server_url = material.server_url
    token_holder: list[str | None] = [material.participant_token]
    try:
        if consent_state_machine is not None:
            if material.admission is not None and material.admission.consent is not None:
                consent_state_machine.apply(material.admission.consent)
            elif token_holder[0] is not None:
                consent_state_machine.apply_jwt(token_holder[0])
        material.clear_token()
        token_value = token_holder[0] or ""
        token_holder[0] = None
        if options is None:
            await room.connect(server_url, token_value)
        else:
            await room.connect(server_url, token_value, options=options)
    finally:
        material.clear_token()
        token_holder[0] = None
    return room


__all__ = [
    "connect_livekit_room",
]
