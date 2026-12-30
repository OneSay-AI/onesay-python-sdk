"""OneSay Python SDK quickstart: Guest AI Agent call with unmodified livekit.rtc.Room + RFC 8628 hardware pairing.

Usage (live RTC media needs LiveKit's Python SDK: ``pip install "livekit>=1.1.6"``):
    export ONESAY_JOIN_SECRET="<43-char-join-secret>"
    python examples/voice_agent_quickstart.py

During the call the visitor gives or withdraws content Consent at the terminal: ``g`` and Enter gives it, ``w`` and Enter
withdraws it. Nothing else changes it: without a terminal the example sends no Consent request.

For hardware companion QR pairing:
    export ONESAY_USER_TOKEN="<short-lived-user-bearer-token>"
    export ONESAY_PAIRING_QR_URL="https://portal.example.invalid/pair?code=ABC-234"
    python examples/voice_agent_quickstart.py --pair
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import threading

from onesay.control import (
    DevicePairingConfirmRequest,
    OneSayControlClient,
    OneSayEnvironment,
    OneSayError,
    parse_pairing_qr_url,
)
from onesay.rtc import (
    OneSayConsentStateMachine,
    OneSayTokenSource,
    attach_consent_observer,
    connect_livekit_room,
    grant_visitor_consent,
    withdraw_visitor_consent,
)


def resolve_environment() -> OneSayEnvironment:
    """Default to OneSay Production; override via ONESAY_BASE_URL for regional nodes."""
    custom_url = os.environ.get("ONESAY_BASE_URL", "").strip()
    if custom_url:
        return OneSayEnvironment.custom(custom_url)
    return OneSayEnvironment.PRODUCTION


def start_key_press_reader(presses: asyncio.Queue[str]) -> bool:
    """Queue each line the visitor types. Returns False without a terminal: then nobody can press, so nothing is sent."""
    if not sys.stdin.isatty():
        return False
    loop = asyncio.get_running_loop()

    def _read() -> None:
        # os.read, not input(): a daemon thread that waits in input() holds the stdin lock and breaks the interpreter's exit.
        while line := os.read(sys.stdin.fileno(), 1024):
            try:
                loop.call_soon_threadsafe(presses.put_nowait, line.decode(errors="replace").strip().lower())
            except RuntimeError:
                return  # The call is over and its event loop is closed.

    threading.Thread(target=_read, name="consent-key-presses", daemon=True).start()
    return True


async def handle_consent_presses(
    presses: asyncio.Queue[str],
    token_source: OneSayTokenSource,
    consent_machine: OneSayConsentStateMachine,
) -> None:
    """One press sends one request. What was not confirmed is shown and never repeated by code: the visitor presses again."""
    while True:
        pressed = await presses.get()
        try:
            if pressed == "g":
                await grant_visitor_consent(token_source, notice_version="v1", state_machine=consent_machine)
            elif pressed == "w":
                await withdraw_visitor_consent(token_source, state_machine=consent_machine)
        except OneSayError as exc:
            outcome = f"We couldn't confirm {'the withdrawal' if pressed == 'w' else 'your choice'}."
            print(f"{outcome} Please press again. ({exc})")


async def run_guest_voice_agent_call() -> None:
    """Join a guest AI Agent call using a caller-owned unmodified livekit.rtc.Room()."""
    join_secret = os.environ.get("ONESAY_JOIN_SECRET", "").strip()
    display_name = os.environ.get("ONESAY_DISPLAY_NAME", "Python Visitor").strip()
    if not join_secret:
        raise SystemExit("Set ONESAY_JOIN_SECRET to a 43-character guest join secret before running.")

    try:
        from livekit import rtc as livekit_rtc  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SystemExit(
            "Install LiveKit's Python SDK to join live rooms: pip install 'livekit>=1.1.6'"
        ) from exc

    env = resolve_environment()
    token_source = OneSayTokenSource.guest(
        join_secret=join_secret,
        display_name=display_name,
        environment=env,
    )

    # Caller owns the stock livekit.rtc.Room directly; OneSay never hides or subclasses Room.
    room = livekit_rtc.Room()
    consent_machine = OneSayConsentStateMachine()
    consent_machine.subscribe(
        lambda snap: print(f"[consent] state={snap.state.value} epoch={snap.epoch}")
    )
    observer = attach_consent_observer(
        room,
        state_machine=consent_machine,
        token_source=token_source,
    )

    disconnected = asyncio.Event()
    consent_presses: asyncio.Task[None] | None = None

    @room.on("disconnected")
    def _on_disconnected(*_args) -> None:
        disconnected.set()

    try:
        await connect_livekit_room(
            room,
            token_source,
            consent_state_machine=consent_machine,
        )
        print(f"Connected to OneSay room={room.name}")

        # Only the visitor's own key press gives or withdraws content Consent, through the in-memory seat secrets.
        presses: asyncio.Queue[str] = asyncio.Queue()
        if start_key_press_reader(presses):
            print("Press g and Enter to allow content sharing, w and Enter to withdraw.")
            consent_presses = asyncio.create_task(handle_consent_presses(presses, token_source, consent_machine))
        else:
            print("No terminal to read key presses from: content sharing cannot be changed here. Run the example in a terminal.")

        await disconnected.wait()
    finally:
        if consent_presses is not None:
            consent_presses.cancel()
        observer.detach()
        await room.disconnect()
        token_source.clear_secrets()


async def run_hardware_pairing() -> None:
    """Parse an RFC 8628 hardware pairing QR URL, preview the device, and claim it."""
    qr_url = os.environ.get("ONESAY_PAIRING_QR_URL", "").strip()
    user_token = os.environ.get("ONESAY_USER_TOKEN", "").strip()
    if not qr_url or not user_token:
        raise SystemExit("Set ONESAY_PAIRING_QR_URL and ONESAY_USER_TOKEN (short-lived user bearer token).")

    parsed = parse_pairing_qr_url(qr_url)
    print(f"Parsed hardware pairing code: {parsed.formatted_user_code} (host={parsed.host})")

    client = OneSayControlClient(
        environment=resolve_environment(),
        bearer_token=user_token,
    )
    lookup = await client.alookup_device_pairing(parsed.user_code)
    print(
        f"Device preview: model={lookup.value.model} short_id={lookup.value.hardware_short_id} "
        f"status={lookup.value.status}"
    )

    claimed = await client.aclaim_device_pairing(
        DevicePairingConfirmRequest(
            user_code=parsed.user_code,
            workspace_mode="personal_default",
        )
    )
    print(f"Claimed device: id={claimed.value.device.id} environment={claimed.value.environment_id}")

    devices = await client.alist_my_devices()
    print(f"Paired devices count: {len(devices.value)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OneSay Python SDK voice agent and hardware pairing quickstart.")
    parser.add_argument(
        "--pair",
        action="store_true",
        help="Run the RFC 8628 hardware companion QR pairing flow instead of joining a voice call.",
    )
    args = parser.parse_args(argv)
    if args.pair:
        asyncio.run(run_hardware_pairing())
    else:
        asyncio.run(run_guest_voice_agent_call())
    return 0


if __name__ == "__main__":
    sys.exit(main())
