"""OneSay Python SDK quickstart: Guest AI Agent call with unmodified livekit.rtc.Room + RFC 8628 hardware pairing.

Usage (requires ``pip install onesay-sdk[rtc]`` for live RTC media):
    export ONESAY_JOIN_SECRET="<43-char-join-secret>"
    python examples/voice_agent_quickstart.py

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

from onesay.control import (
    DevicePairingConfirmRequest,
    OneSayControlClient,
    OneSayEnvironment,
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
            "Install upstream LiveKit Python SDK to join live rooms: pip install onesay-sdk[rtc]"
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

        # Optional: grant or withdraw visitor content consent via in-memory seat secrets.
        if os.environ.get("ONESAY_DEMO_GRANT_CONSENT") == "1":
            granted = await grant_visitor_consent(
                token_source,
                notice_version="v1",
                state_machine=consent_machine,
            )
            print(f"Consent updated: state={granted.state.value} epoch={granted.consent_epoch}")
        elif os.environ.get("ONESAY_DEMO_WITHDRAW_CONSENT") == "1":
            withdrawn = await withdraw_visitor_consent(
                token_source,
                state_machine=consent_machine,
            )
            print(f"Consent updated: state={withdrawn.state.value} epoch={withdrawn.consent_epoch}")

        await disconnected.wait()
    finally:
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
