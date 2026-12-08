"""OneSay Model-2 RTC layer: transparent composition with unmodified upstream livekit.rtc.Room."""

from __future__ import annotations

from .consent import (
    CONSENT_CONTENT_DELIVERY_ATTR,
    CONSENT_EPOCH_ATTR,
    ConsentListener,
    OneSayConsentObserverHandle,
    OneSayConsentReducer,
    OneSayConsentStateMachine,
    OneSayVisitorConsentSnapshot,
    attach_consent_observer,
    grant_visitor_consent,
    withdraw_visitor_consent,
)
from .e2ee import (
    DEFAULT_E2EE_POLL_INTERVAL_SECONDS,
    E2EE_KEYRING_SIZE,
    E2EE_MEDIA_KEY_BYTE_LENGTH,
    LiveKitKeyProviderSink,
    OneSayE2EEKeyPollErrorEvent,
    OneSayE2EEKeyPoller,
    OneSayMediaKeySink,
    create_livekit_e2ee_options,
    derive_hkdf_sha256,
)
from .room import connect_livekit_room
from .token_source import (
    DEFAULT_DEVICE_AGENT_PROFILE,
    MAX_ROOM_PREPARATION_ATTEMPTS,
    MAX_ROOM_PREPARATION_RETRY_DELAY_MS,
    KeyGeneratorFn,
    OneSayAdmissionSnapshot,
    OneSayCallEndInfo,
    OneSayConnectionMaterial,
    OneSayTokenSource,
    SleepFn,
    fetch_call_end_reason,
)

__all__ = [
    "CONSENT_CONTENT_DELIVERY_ATTR",
    "CONSENT_EPOCH_ATTR",
    "ConsentListener",
    "DEFAULT_DEVICE_AGENT_PROFILE",
    "DEFAULT_E2EE_POLL_INTERVAL_SECONDS",
    "E2EE_KEYRING_SIZE",
    "E2EE_MEDIA_KEY_BYTE_LENGTH",
    "KeyGeneratorFn",
    "LiveKitKeyProviderSink",
    "MAX_ROOM_PREPARATION_ATTEMPTS",
    "MAX_ROOM_PREPARATION_RETRY_DELAY_MS",
    "OneSayAdmissionSnapshot",
    "OneSayCallEndInfo",
    "OneSayConnectionMaterial",
    "OneSayConsentObserverHandle",
    "OneSayConsentReducer",
    "OneSayConsentStateMachine",
    "OneSayE2EEKeyPollErrorEvent",
    "OneSayE2EEKeyPoller",
    "OneSayMediaKeySink",
    "OneSayTokenSource",
    "OneSayVisitorConsentSnapshot",
    "SleepFn",
    "attach_consent_observer",
    "connect_livekit_room",
    "create_livekit_e2ee_options",
    "derive_hkdf_sha256",
    "fetch_call_end_reason",
    "grant_visitor_consent",
    "withdraw_visitor_consent",
]
