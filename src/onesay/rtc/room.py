"""Thin Model-2 LiveKit Room connection helper — zero Room wrapping, zero outer connect timeout."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, TypeVar

from ..control.errors import OneSayError
from .consent import OneSayConsentStateMachine
from .token_source import OneSayTokenSource

RoomT = TypeVar("RoomT")

_LOG = logging.getLogger(__name__)

# The Rooms still to be left after a cancelled join: asyncio itself keeps only a weak reference to a task.
_LEAVING: set[asyncio.Task[None]] = set()


async def _join(room: Any, *args: Any, **options: Any) -> None:
    """``room.connect()`` in a task of its own, which the caller's cancel does not reach.

    ``livekit`` below 1.4.0 ends the whole process with SIGTERM about 15 s after its ``connect()`` was cancelled. For those versions
    upstream says to let the join finish and then disconnect (livekit/python-sdks issue 784). Remove this function, for a plain
    ``await room.connect()``, once a released ``livekit-agents`` accepts ``livekit`` 1.4.0 and the ``[rtc]`` extra can ask for it.
    """
    join = asyncio.ensure_future(room.connect(*args, **options))
    try:
        await asyncio.wait({join})
    except asyncio.CancelledError:
        leaving = asyncio.ensure_future(_leave_once_joined(room, join))
        _LEAVING.add(leaving)
        leaving.add_done_callback(_LEAVING.discard)
        raise
    try:
        join.result()
    finally:
        # A join that failed holds its error, the error this frame, and this frame the join: without this the Room and its token wait for the
        # garbage collector.
        del join


async def _leave_once_joined(room: Any, join: asyncio.Future[None]) -> None:
    await asyncio.wait({join})
    if join.cancelled() or join.exception() is not None:
        return
    try:
        await room.disconnect()
    except Exception as error:  # nobody waits for this task; only the error's type is logged
        _LOG.warning("Leaving the Room after a cancelled join failed: %s", type(error).__name__)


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
    - Fetches pre-join ``OneSayConnectionMaterial`` once and invokes ``room.connect(...)``
      with zero outer blanket timeout and zero error collapsing.
    - Can be cancelled, by ``asyncio.wait_for`` too: the caller continues at once, and a join in flight runs
      to its end, after which the Room is left. Use a new ``Room`` for the next attempt.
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
            await _join(room, server_url, token_value)
        else:
            await _join(room, server_url, token_value, options=options)
    finally:
        material.clear_token()
        token_holder[0] = None
    return room


__all__ = [
    "connect_livekit_room",
]
