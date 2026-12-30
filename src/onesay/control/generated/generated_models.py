# Generated from OneSay canonical specs (SHA-256: 420a29b11204e51c46186cd6f814146ba35c8abce5808ab228c44376cb5c8ca9). DO NOT EDIT.
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, Sequence

JsonValue = Any
JsonObject = dict[str, Any]


def _require_mapping(data: Any, type_name: str) -> Mapping[str, Any]:
    if not isinstance(data, Mapping):
        raise TypeError(f"{type_name} expects a mapping payload, got {type(data).__name__}")
    return data


def _require_field(data: Mapping[str, Any], wire_name: str, type_name: str) -> Any:
    if wire_name not in data or data[wire_name] is None:
        raise ValueError(f"{type_name} missing required field {wire_name!r}")
    return data[wire_name]


def _decode_str(value: Any, wire_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"Field {wire_name!r} expects str, got {type(value).__name__}")
    return value


def _decode_bool(value: Any, wire_name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"Field {wire_name!r} expects bool, got {type(value).__name__}")
    return value


def _decode_int(value: Any, wire_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"Field {wire_name!r} expects int, got {type(value).__name__}")
    return value


def _decode_float(value: Any, wire_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"Field {wire_name!r} expects float, got {type(value).__name__}")
    return float(value)


def _decode_sequence(value: Any, wire_name: str) -> Sequence[Any]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Sequence):
        raise TypeError(f"Field {wire_name!r} expects sequence, got {type(value).__name__}")
    return value


def _decode_str_map(value: Any, wire_name: str) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise TypeError(f"Field {wire_name!r} expects mapping[str, str], got {type(value).__name__}")
    return {str(k): _decode_str(v, f"{wire_name}.{k}") for k, v in value.items()}


def _copy_json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _copy_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_copy_json_value(item) for item in value]
    return value


def _decode_json_object(value: Any, wire_name: str) -> JsonObject:
    if not isinstance(value, Mapping):
        raise TypeError(f"Field {wire_name!r} expects JSON object mapping, got {type(value).__name__}")
    return {str(k): _copy_json_value(v) for k, v in value.items()}


def _decode_model(value: Any, model_cls: type[Any]) -> Any:
    if isinstance(value, model_cls):
        return value
    return model_cls.from_dict(value)


class VisitorContentConsentState(str, Enum):
    """Source schema: VisitorContentConsentResource.properties.state"""

    GRANTED = "granted"
    DENIED = "denied"
    WITHDRAWN = "withdrawn"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def from_wire_value(cls, value: str | VisitorContentConsentState) -> VisitorContentConsentState:
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise TypeError(f"VisitorContentConsentState expects str, got {type(value).__name__}")
        return cls(value)


@dataclass(frozen=True, slots=True)
class OneSayErrorDetail:
    """Source schema: ErrorEnvelope.properties.error"""

    code: str
    message: str
    type_: str
    request_id: str
    retryable: bool
    details: JsonObject | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> OneSayErrorDetail:
        payload = _require_mapping(data, "OneSayErrorDetail")
        return cls(
            code=_decode_str(_require_field(payload, "code", "OneSayErrorDetail"), "code"),
            message=_decode_str(_require_field(payload, "message", "OneSayErrorDetail"), "message"),
            type_=_decode_str(_require_field(payload, "type", "OneSayErrorDetail"), "type"),
            request_id=_decode_str(_require_field(payload, "request_id", "OneSayErrorDetail"), "request_id"),
            retryable=_decode_bool(_require_field(payload, "retryable", "OneSayErrorDetail"), "retryable"),
            details=None if (details_raw := payload.get("details")) is None else _decode_json_object(details_raw, "details"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["code"] = self.code
        out["message"] = self.message
        out["type"] = self.type_
        out["request_id"] = self.request_id
        out["retryable"] = self.retryable
        if self.details is not None:
            out["details"] = {str(k): _copy_json_value(v) for k, v in self.details.items()}
        return out


@dataclass(frozen=True, slots=True)
class OneSayErrorEnvelope:
    """Source schema: ErrorEnvelope"""

    error: OneSayErrorDetail

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> OneSayErrorEnvelope:
        payload = _require_mapping(data, "OneSayErrorEnvelope")
        return cls(
            error=_decode_model(_require_field(payload, "error", "OneSayErrorEnvelope"), OneSayErrorDetail),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["error"] = self.error.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class VisitorContentConsentDecisionInput:
    """Source schema: VisitorContentConsentDecisionInput"""

    decision: str
    notice_version: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VisitorContentConsentDecisionInput:
        payload = _require_mapping(data, "VisitorContentConsentDecisionInput")
        return cls(
            decision=_decode_str(_require_field(payload, "decision", "VisitorContentConsentDecisionInput"), "decision"),
            notice_version=None if (notice_version_raw := payload.get("notice_version")) is None else _decode_str(notice_version_raw, "notice_version"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["decision"] = self.decision
        if self.notice_version is not None:
            out["notice_version"] = self.notice_version
        return out


@dataclass(frozen=True, slots=True)
class AgentCallJoinRequest:
    """Source schema: JoinAgentCallRequest"""

    join_secret: str
    display_name: str
    rejoin_secret: str | None = None
    visitor_content_consent: VisitorContentConsentDecisionInput | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AgentCallJoinRequest:
        payload = _require_mapping(data, "AgentCallJoinRequest")
        return cls(
            join_secret=_decode_str(_require_field(payload, "join_secret", "AgentCallJoinRequest"), "join_secret"),
            display_name=_decode_str(_require_field(payload, "display_name", "AgentCallJoinRequest"), "display_name"),
            rejoin_secret=None if (rejoin_secret_raw := payload.get("rejoin_secret")) is None else _decode_str(rejoin_secret_raw, "rejoin_secret"),
            visitor_content_consent=None if (visitor_content_consent_raw := payload.get("visitor_content_consent")) is None else _decode_model(visitor_content_consent_raw, VisitorContentConsentDecisionInput),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["join_secret"] = self.join_secret
        out["display_name"] = self.display_name
        if self.rejoin_secret is not None:
            out["rejoin_secret"] = self.rejoin_secret
        if self.visitor_content_consent is not None:
            out["visitor_content_consent"] = self.visitor_content_consent.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class RTCConnectionMaterial:
    """Source schema: RTCConnectionMaterial"""

    type_: str
    server_url: str
    access_token: str
    expires_at: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCConnectionMaterial:
        payload = _require_mapping(data, "RTCConnectionMaterial")
        return cls(
            type_=_decode_str(_require_field(payload, "type", "RTCConnectionMaterial"), "type"),
            server_url=_decode_str(_require_field(payload, "server_url", "RTCConnectionMaterial"), "server_url"),
            access_token=_decode_str(_require_field(payload, "access_token", "RTCConnectionMaterial"), "access_token"),
            expires_at=_decode_str(_require_field(payload, "expires_at", "RTCConnectionMaterial"), "expires_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["type"] = self.type_
        out["server_url"] = self.server_url
        out["access_token"] = self.access_token
        out["expires_at"] = self.expires_at
        return out


@dataclass(frozen=True, slots=True)
class RTCConnectionCapabilities:
    """Source schema: RTCConnectionCapabilities"""

    audio: bool
    data_packets: bool
    data_tracks: bool
    e2ee: bool

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCConnectionCapabilities:
        payload = _require_mapping(data, "RTCConnectionCapabilities")
        return cls(
            audio=_decode_bool(_require_field(payload, "audio", "RTCConnectionCapabilities"), "audio"),
            data_packets=_decode_bool(_require_field(payload, "data_packets", "RTCConnectionCapabilities"), "data_packets"),
            data_tracks=_decode_bool(_require_field(payload, "data_tracks", "RTCConnectionCapabilities"), "data_tracks"),
            e2ee=_decode_bool(_require_field(payload, "e2ee", "RTCConnectionCapabilities"), "e2ee"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["audio"] = self.audio
        out["data_packets"] = self.data_packets
        out["data_tracks"] = self.data_tracks
        out["e2ee"] = self.e2ee
        return out


@dataclass(frozen=True, slots=True)
class RTCPublicationBindingMaterial:
    """Source schema: RTCPublicationBindingMaterial"""

    type_: str
    bind_handle: str
    expires_at: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCPublicationBindingMaterial:
        payload = _require_mapping(data, "RTCPublicationBindingMaterial")
        return cls(
            type_=_decode_str(_require_field(payload, "type", "RTCPublicationBindingMaterial"), "type"),
            bind_handle=_decode_str(_require_field(payload, "bind_handle", "RTCPublicationBindingMaterial"), "bind_handle"),
            expires_at=_decode_str(_require_field(payload, "expires_at", "RTCPublicationBindingMaterial"), "expires_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["type"] = self.type_
        out["bind_handle"] = self.bind_handle
        out["expires_at"] = self.expires_at
        return out


@dataclass(frozen=True, slots=True)
class RTCMicrophonePublication:
    """Source schema: AgentCallJoinResource.properties.microphone_publication"""

    publication_id: str
    binding_material: RTCPublicationBindingMaterial

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCMicrophonePublication:
        payload = _require_mapping(data, "RTCMicrophonePublication")
        return cls(
            publication_id=_decode_str(_require_field(payload, "publication_id", "RTCMicrophonePublication"), "publication_id"),
            binding_material=_decode_model(_require_field(payload, "binding_material", "RTCMicrophonePublication"), RTCPublicationBindingMaterial),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["publication_id"] = self.publication_id
        out["binding_material"] = self.binding_material.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class AgentCallJoinResource:
    """Source schema: AgentCallJoinResource"""

    agent_call_link_id: str
    connection_id: str
    room_id: str
    participant_id: str
    service_kind: str
    connection_generation: int
    state: str
    expires_at: str
    connection_material: RTCConnectionMaterial
    capabilities: RTCConnectionCapabilities
    microphone_publication: RTCMicrophonePublication
    revoked_at: str | None = None
    rejoin_secret: str | None = None
    content_consent_state: VisitorContentConsentState | None = None
    content_consent_epoch: int | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AgentCallJoinResource:
        payload = _require_mapping(data, "AgentCallJoinResource")
        return cls(
            agent_call_link_id=_decode_str(_require_field(payload, "agent_call_link_id", "AgentCallJoinResource"), "agent_call_link_id"),
            connection_id=_decode_str(_require_field(payload, "connection_id", "AgentCallJoinResource"), "connection_id"),
            room_id=_decode_str(_require_field(payload, "room_id", "AgentCallJoinResource"), "room_id"),
            participant_id=_decode_str(_require_field(payload, "participant_id", "AgentCallJoinResource"), "participant_id"),
            service_kind=_decode_str(_require_field(payload, "service_kind", "AgentCallJoinResource"), "service_kind"),
            connection_generation=_decode_int(_require_field(payload, "connection_generation", "AgentCallJoinResource"), "connection_generation"),
            state=_decode_str(_require_field(payload, "state", "AgentCallJoinResource"), "state"),
            expires_at=_decode_str(_require_field(payload, "expires_at", "AgentCallJoinResource"), "expires_at"),
            connection_material=_decode_model(_require_field(payload, "connection_material", "AgentCallJoinResource"), RTCConnectionMaterial),
            capabilities=_decode_model(_require_field(payload, "capabilities", "AgentCallJoinResource"), RTCConnectionCapabilities),
            microphone_publication=_decode_model(_require_field(payload, "microphone_publication", "AgentCallJoinResource"), RTCMicrophonePublication),
            revoked_at=None if (revoked_at_raw := payload.get("revoked_at")) is None else _decode_str(revoked_at_raw, "revoked_at"),
            rejoin_secret=None if (rejoin_secret_raw := payload.get("rejoin_secret")) is None else _decode_str(rejoin_secret_raw, "rejoin_secret"),
            content_consent_state=None if (content_consent_state_raw := payload.get("content_consent_state")) is None else VisitorContentConsentState.from_wire_value(content_consent_state_raw),
            content_consent_epoch=None if (content_consent_epoch_raw := payload.get("content_consent_epoch")) is None else _decode_int(content_consent_epoch_raw, "content_consent_epoch"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["agent_call_link_id"] = self.agent_call_link_id
        out["connection_id"] = self.connection_id
        out["room_id"] = self.room_id
        out["participant_id"] = self.participant_id
        out["service_kind"] = self.service_kind
        out["connection_generation"] = self.connection_generation
        out["state"] = self.state
        out["expires_at"] = self.expires_at
        if self.revoked_at is not None:
            out["revoked_at"] = self.revoked_at
        out["connection_material"] = self.connection_material.to_dict()
        out["capabilities"] = self.capabilities.to_dict()
        out["microphone_publication"] = self.microphone_publication.to_dict()
        if self.rejoin_secret is not None:
            out["rejoin_secret"] = self.rejoin_secret
        if self.content_consent_state is not None:
            out["content_consent_state"] = self.content_consent_state.value
        if self.content_consent_epoch is not None:
            out["content_consent_epoch"] = self.content_consent_epoch
        return out


@dataclass(frozen=True, slots=True)
class AgentCallJoinResponse:
    """Source schema: AgentCallJoinResponse"""

    data: AgentCallJoinResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AgentCallJoinResponse:
        payload = _require_mapping(data, "AgentCallJoinResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "AgentCallJoinResponse"), AgentCallJoinResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class VisitorConsentRequest:
    """Source schema: SeatSecretGrantVisitorContentConsentRequest"""

    join_secret: str
    rejoin_secret: str
    notice_version: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VisitorConsentRequest:
        payload = _require_mapping(data, "VisitorConsentRequest")
        return cls(
            join_secret=_decode_str(_require_field(payload, "join_secret", "VisitorConsentRequest"), "join_secret"),
            rejoin_secret=_decode_str(_require_field(payload, "rejoin_secret", "VisitorConsentRequest"), "rejoin_secret"),
            notice_version=None if (notice_version_raw := payload.get("notice_version")) is None else _decode_str(notice_version_raw, "notice_version"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["join_secret"] = self.join_secret
        out["rejoin_secret"] = self.rejoin_secret
        if self.notice_version is not None:
            out["notice_version"] = self.notice_version
        return out


@dataclass(frozen=True, slots=True)
class VisitorConsentWithdrawRequest:
    """Source schema: SeatSecretWithdrawVisitorContentConsentRequest"""

    join_secret: str
    rejoin_secret: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VisitorConsentWithdrawRequest:
        payload = _require_mapping(data, "VisitorConsentWithdrawRequest")
        return cls(
            join_secret=_decode_str(_require_field(payload, "join_secret", "VisitorConsentWithdrawRequest"), "join_secret"),
            rejoin_secret=_decode_str(_require_field(payload, "rejoin_secret", "VisitorConsentWithdrawRequest"), "rejoin_secret"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["join_secret"] = self.join_secret
        out["rejoin_secret"] = self.rejoin_secret
        return out


@dataclass(frozen=True, slots=True)
class VisitorContentConsentResource:
    """Source schema: VisitorContentConsentResource"""

    visitor_content_consent_id: str
    room_id: str
    purpose: str
    state: VisitorContentConsentState
    consent_epoch: int
    updated_at: str
    agent_call_link_id: str | None = None
    notice_version: str | None = None
    granted_at: str | None = None
    withdrawn_at: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VisitorContentConsentResource:
        payload = _require_mapping(data, "VisitorContentConsentResource")
        return cls(
            visitor_content_consent_id=_decode_str(_require_field(payload, "visitor_content_consent_id", "VisitorContentConsentResource"), "visitor_content_consent_id"),
            room_id=_decode_str(_require_field(payload, "room_id", "VisitorContentConsentResource"), "room_id"),
            purpose=_decode_str(_require_field(payload, "purpose", "VisitorContentConsentResource"), "purpose"),
            state=VisitorContentConsentState.from_wire_value(_require_field(payload, "state", "VisitorContentConsentResource")),
            consent_epoch=_decode_int(_require_field(payload, "consent_epoch", "VisitorContentConsentResource"), "consent_epoch"),
            updated_at=_decode_str(_require_field(payload, "updated_at", "VisitorContentConsentResource"), "updated_at"),
            agent_call_link_id=None if (agent_call_link_id_raw := payload.get("agent_call_link_id")) is None else _decode_str(agent_call_link_id_raw, "agent_call_link_id"),
            notice_version=None if (notice_version_raw := payload.get("notice_version")) is None else _decode_str(notice_version_raw, "notice_version"),
            granted_at=None if (granted_at_raw := payload.get("granted_at")) is None else _decode_str(granted_at_raw, "granted_at"),
            withdrawn_at=None if (withdrawn_at_raw := payload.get("withdrawn_at")) is None else _decode_str(withdrawn_at_raw, "withdrawn_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["visitor_content_consent_id"] = self.visitor_content_consent_id
        out["room_id"] = self.room_id
        if self.agent_call_link_id is not None:
            out["agent_call_link_id"] = self.agent_call_link_id
        out["purpose"] = self.purpose
        out["state"] = self.state.value
        out["consent_epoch"] = self.consent_epoch
        if self.notice_version is not None:
            out["notice_version"] = self.notice_version
        if self.granted_at is not None:
            out["granted_at"] = self.granted_at
        if self.withdrawn_at is not None:
            out["withdrawn_at"] = self.withdrawn_at
        out["updated_at"] = self.updated_at
        return out


@dataclass(frozen=True, slots=True)
class VisitorConsentResponse:
    """Source schema: VisitorContentConsentResponse"""

    data: VisitorContentConsentResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VisitorConsentResponse:
        payload = _require_mapping(data, "VisitorConsentResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "VisitorConsentResponse"), VisitorContentConsentResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class RTCConnectionAgentOptions:
    """Source schema: RtcConnectionCreateInput.properties.agent"""

    mode: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCConnectionAgentOptions:
        payload = _require_mapping(data, "RTCConnectionAgentOptions")
        return cls(
            mode=_decode_str(_require_field(payload, "mode", "RTCConnectionAgentOptions"), "mode"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["mode"] = self.mode
        return out


@dataclass(frozen=True, slots=True)
class RTCConnectionCreateRequest:
    """Source schema: RtcConnectionCreateInput"""

    room_id: str
    app_session_id: str
    media_encryption: str | None = None
    microphone_source_id: str | None = None
    agent: RTCConnectionAgentOptions | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCConnectionCreateRequest:
        payload = _require_mapping(data, "RTCConnectionCreateRequest")
        return cls(
            room_id=_decode_str(_require_field(payload, "room_id", "RTCConnectionCreateRequest"), "room_id"),
            app_session_id=_decode_str(_require_field(payload, "app_session_id", "RTCConnectionCreateRequest"), "app_session_id"),
            media_encryption=None if (media_encryption_raw := payload.get("media_encryption")) is None else _decode_str(media_encryption_raw, "media_encryption"),
            microphone_source_id=None if (microphone_source_id_raw := payload.get("microphone_source_id")) is None else _decode_str(microphone_source_id_raw, "microphone_source_id"),
            agent=None if (agent_raw := payload.get("agent")) is None else _decode_model(agent_raw, RTCConnectionAgentOptions),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["room_id"] = self.room_id
        out["app_session_id"] = self.app_session_id
        if self.media_encryption is not None:
            out["media_encryption"] = self.media_encryption
        if self.microphone_source_id is not None:
            out["microphone_source_id"] = self.microphone_source_id
        if self.agent is not None:
            out["agent"] = self.agent.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class RTCConnectionResource:
    """Source schema: RTCConnectionResource"""

    connection_id: str
    room_id: str
    participant_id: str
    app_session_id: str
    service_kind: str
    connection_generation: int
    state: str
    expires_at: str
    revoked_at: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCConnectionResource:
        payload = _require_mapping(data, "RTCConnectionResource")
        return cls(
            connection_id=_decode_str(_require_field(payload, "connection_id", "RTCConnectionResource"), "connection_id"),
            room_id=_decode_str(_require_field(payload, "room_id", "RTCConnectionResource"), "room_id"),
            participant_id=_decode_str(_require_field(payload, "participant_id", "RTCConnectionResource"), "participant_id"),
            app_session_id=_decode_str(_require_field(payload, "app_session_id", "RTCConnectionResource"), "app_session_id"),
            service_kind=_decode_str(_require_field(payload, "service_kind", "RTCConnectionResource"), "service_kind"),
            connection_generation=_decode_int(_require_field(payload, "connection_generation", "RTCConnectionResource"), "connection_generation"),
            state=_decode_str(_require_field(payload, "state", "RTCConnectionResource"), "state"),
            expires_at=_decode_str(_require_field(payload, "expires_at", "RTCConnectionResource"), "expires_at"),
            revoked_at=None if (revoked_at_raw := payload.get("revoked_at")) is None else _decode_str(revoked_at_raw, "revoked_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["connection_id"] = self.connection_id
        out["room_id"] = self.room_id
        out["participant_id"] = self.participant_id
        out["app_session_id"] = self.app_session_id
        out["service_kind"] = self.service_kind
        out["connection_generation"] = self.connection_generation
        out["state"] = self.state
        out["expires_at"] = self.expires_at
        if self.revoked_at is not None:
            out["revoked_at"] = self.revoked_at
        return out


@dataclass(frozen=True, slots=True)
class RTCConnectionResponse:
    """Source schema: RTCConnectionResponse"""

    data: RTCConnectionResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCConnectionResponse:
        payload = _require_mapping(data, "RTCConnectionResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "RTCConnectionResponse"), RTCConnectionResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class RTCConnectionAdmissionResource:
    """Source schema: RTCConnectionAdmissionResource"""

    connection_id: str
    room_id: str
    participant_id: str
    app_session_id: str
    service_kind: str
    connection_generation: int
    state: str
    expires_at: str
    connection_material: RTCConnectionMaterial
    capabilities: RTCConnectionCapabilities
    revoked_at: str | None = None
    microphone_publication: RTCMicrophonePublication | None = None
    agent_execution_id: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCConnectionAdmissionResource:
        payload = _require_mapping(data, "RTCConnectionAdmissionResource")
        return cls(
            connection_id=_decode_str(_require_field(payload, "connection_id", "RTCConnectionAdmissionResource"), "connection_id"),
            room_id=_decode_str(_require_field(payload, "room_id", "RTCConnectionAdmissionResource"), "room_id"),
            participant_id=_decode_str(_require_field(payload, "participant_id", "RTCConnectionAdmissionResource"), "participant_id"),
            app_session_id=_decode_str(_require_field(payload, "app_session_id", "RTCConnectionAdmissionResource"), "app_session_id"),
            service_kind=_decode_str(_require_field(payload, "service_kind", "RTCConnectionAdmissionResource"), "service_kind"),
            connection_generation=_decode_int(_require_field(payload, "connection_generation", "RTCConnectionAdmissionResource"), "connection_generation"),
            state=_decode_str(_require_field(payload, "state", "RTCConnectionAdmissionResource"), "state"),
            expires_at=_decode_str(_require_field(payload, "expires_at", "RTCConnectionAdmissionResource"), "expires_at"),
            connection_material=_decode_model(_require_field(payload, "connection_material", "RTCConnectionAdmissionResource"), RTCConnectionMaterial),
            capabilities=_decode_model(_require_field(payload, "capabilities", "RTCConnectionAdmissionResource"), RTCConnectionCapabilities),
            revoked_at=None if (revoked_at_raw := payload.get("revoked_at")) is None else _decode_str(revoked_at_raw, "revoked_at"),
            microphone_publication=None if (microphone_publication_raw := payload.get("microphone_publication")) is None else _decode_model(microphone_publication_raw, RTCMicrophonePublication),
            agent_execution_id=None if (agent_execution_id_raw := payload.get("agent_execution_id")) is None else _decode_str(agent_execution_id_raw, "agent_execution_id"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["connection_id"] = self.connection_id
        out["room_id"] = self.room_id
        out["participant_id"] = self.participant_id
        out["app_session_id"] = self.app_session_id
        out["service_kind"] = self.service_kind
        out["connection_generation"] = self.connection_generation
        out["state"] = self.state
        out["expires_at"] = self.expires_at
        if self.revoked_at is not None:
            out["revoked_at"] = self.revoked_at
        out["connection_material"] = self.connection_material.to_dict()
        out["capabilities"] = self.capabilities.to_dict()
        if self.microphone_publication is not None:
            out["microphone_publication"] = self.microphone_publication.to_dict()
        if self.agent_execution_id is not None:
            out["agent_execution_id"] = self.agent_execution_id
        return out


@dataclass(frozen=True, slots=True)
class RTCConnectionCreateResponse:
    """Source schema: RTCConnectionAdmissionResponse"""

    data: RTCConnectionAdmissionResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCConnectionCreateResponse:
        payload = _require_mapping(data, "RTCConnectionCreateResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "RTCConnectionCreateResponse"), RTCConnectionAdmissionResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class RTCRoomPreparationAcceptedResource:
    """Source schema: RTCRoomPreparationAcceptedResource"""

    room_id: str
    state: str
    retry_after_ms: int

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCRoomPreparationAcceptedResource:
        payload = _require_mapping(data, "RTCRoomPreparationAcceptedResource")
        return cls(
            room_id=_decode_str(_require_field(payload, "room_id", "RTCRoomPreparationAcceptedResource"), "room_id"),
            state=_decode_str(_require_field(payload, "state", "RTCRoomPreparationAcceptedResource"), "state"),
            retry_after_ms=_decode_int(_require_field(payload, "retry_after_ms", "RTCRoomPreparationAcceptedResource"), "retry_after_ms"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["room_id"] = self.room_id
        out["state"] = self.state
        out["retry_after_ms"] = self.retry_after_ms
        return out


@dataclass(frozen=True, slots=True)
class RTCRoomPreparationAcceptedResponse:
    """Source schema: RTCRoomPreparationAcceptedResponse"""

    data: RTCRoomPreparationAcceptedResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCRoomPreparationAcceptedResponse:
        payload = _require_mapping(data, "RTCRoomPreparationAcceptedResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "RTCRoomPreparationAcceptedResponse"), RTCRoomPreparationAcceptedResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class RTCPublicationAdmissionResource:
    """Source schema: RTCPublicationAdmissionResource"""

    publication_id: str
    signal_id: str
    room_id: str
    participant_id: str
    source_id: str
    connection_id: str
    connection_generation: int
    publication_generation: int
    profile: str
    media_direction: str
    desired_state: str
    state: str
    authority_expires_at: str
    binding_material: RTCPublicationBindingMaterial
    requested_end_at: str | None = None
    started_at: str | None = None
    ended_at: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCPublicationAdmissionResource:
        payload = _require_mapping(data, "RTCPublicationAdmissionResource")
        return cls(
            publication_id=_decode_str(_require_field(payload, "publication_id", "RTCPublicationAdmissionResource"), "publication_id"),
            signal_id=_decode_str(_require_field(payload, "signal_id", "RTCPublicationAdmissionResource"), "signal_id"),
            room_id=_decode_str(_require_field(payload, "room_id", "RTCPublicationAdmissionResource"), "room_id"),
            participant_id=_decode_str(_require_field(payload, "participant_id", "RTCPublicationAdmissionResource"), "participant_id"),
            source_id=_decode_str(_require_field(payload, "source_id", "RTCPublicationAdmissionResource"), "source_id"),
            connection_id=_decode_str(_require_field(payload, "connection_id", "RTCPublicationAdmissionResource"), "connection_id"),
            connection_generation=_decode_int(_require_field(payload, "connection_generation", "RTCPublicationAdmissionResource"), "connection_generation"),
            publication_generation=_decode_int(_require_field(payload, "publication_generation", "RTCPublicationAdmissionResource"), "publication_generation"),
            profile=_decode_str(_require_field(payload, "profile", "RTCPublicationAdmissionResource"), "profile"),
            media_direction=_decode_str(_require_field(payload, "media_direction", "RTCPublicationAdmissionResource"), "media_direction"),
            desired_state=_decode_str(_require_field(payload, "desired_state", "RTCPublicationAdmissionResource"), "desired_state"),
            state=_decode_str(_require_field(payload, "state", "RTCPublicationAdmissionResource"), "state"),
            authority_expires_at=_decode_str(_require_field(payload, "authority_expires_at", "RTCPublicationAdmissionResource"), "authority_expires_at"),
            binding_material=_decode_model(_require_field(payload, "binding_material", "RTCPublicationAdmissionResource"), RTCPublicationBindingMaterial),
            requested_end_at=None if (requested_end_at_raw := payload.get("requested_end_at")) is None else _decode_str(requested_end_at_raw, "requested_end_at"),
            started_at=None if (started_at_raw := payload.get("started_at")) is None else _decode_str(started_at_raw, "started_at"),
            ended_at=None if (ended_at_raw := payload.get("ended_at")) is None else _decode_str(ended_at_raw, "ended_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["publication_id"] = self.publication_id
        out["signal_id"] = self.signal_id
        out["room_id"] = self.room_id
        out["participant_id"] = self.participant_id
        out["source_id"] = self.source_id
        out["connection_id"] = self.connection_id
        out["connection_generation"] = self.connection_generation
        out["publication_generation"] = self.publication_generation
        out["profile"] = self.profile
        out["media_direction"] = self.media_direction
        out["desired_state"] = self.desired_state
        out["state"] = self.state
        out["authority_expires_at"] = self.authority_expires_at
        if self.requested_end_at is not None:
            out["requested_end_at"] = self.requested_end_at
        if self.started_at is not None:
            out["started_at"] = self.started_at
        if self.ended_at is not None:
            out["ended_at"] = self.ended_at
        out["binding_material"] = self.binding_material.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class RTCMediaKeyEntry:
    """Source schema: RTCMediaKeyEpoch"""

    epoch: int
    key_index: int
    starts_at: str
    ends_at: str
    key: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCMediaKeyEntry:
        payload = _require_mapping(data, "RTCMediaKeyEntry")
        return cls(
            epoch=_decode_int(_require_field(payload, "epoch", "RTCMediaKeyEntry"), "epoch"),
            key_index=_decode_int(_require_field(payload, "key_index", "RTCMediaKeyEntry"), "key_index"),
            starts_at=_decode_str(_require_field(payload, "starts_at", "RTCMediaKeyEntry"), "starts_at"),
            ends_at=_decode_str(_require_field(payload, "ends_at", "RTCMediaKeyEntry"), "ends_at"),
            key=_decode_str(_require_field(payload, "key", "RTCMediaKeyEntry"), "key"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["epoch"] = self.epoch
        out["key_index"] = self.key_index
        out["starts_at"] = self.starts_at
        out["ends_at"] = self.ends_at
        out["key"] = self.key
        return out


@dataclass(frozen=True, slots=True)
class RTCMediaKeyGeneration:
    """Source schema: RTCMediaKeyGeneration"""

    key_generation: int
    key_index: int
    key: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCMediaKeyGeneration:
        payload = _require_mapping(data, "RTCMediaKeyGeneration")
        return cls(
            key_generation=_decode_int(_require_field(payload, "key_generation", "RTCMediaKeyGeneration"), "key_generation"),
            key_index=_decode_int(_require_field(payload, "key_index", "RTCMediaKeyGeneration"), "key_index"),
            key=_decode_str(_require_field(payload, "key", "RTCMediaKeyGeneration"), "key"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["key_generation"] = self.key_generation
        out["key_index"] = self.key_index
        out["key"] = self.key
        return out


@dataclass(frozen=True, slots=True)
class RTCMediaKeySender:
    """Source schema: RTCMediaKeySender"""

    publisher_identity: str
    keys: tuple[RTCMediaKeyEntry, ...] | None = None
    current_key: RTCMediaKeyGeneration | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCMediaKeySender:
        payload = _require_mapping(data, "RTCMediaKeySender")
        return cls(
            publisher_identity=_decode_str(_require_field(payload, "publisher_identity", "RTCMediaKeySender"), "publisher_identity"),
            keys=None if (keys_raw := payload.get("keys")) is None else tuple(_decode_model(item, RTCMediaKeyEntry) for item in _decode_sequence(keys_raw, "keys")),
            current_key=None if (current_key_raw := payload.get("current_key")) is None else _decode_model(current_key_raw, RTCMediaKeyGeneration),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["publisher_identity"] = self.publisher_identity
        if self.keys is not None:
            out["keys"] = [item.to_dict() for item in self.keys]
        if self.current_key is not None:
            out["current_key"] = self.current_key.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class RTCMediaKeyReceiver:
    """Source schema: RTCMediaKeyReceiver"""

    publisher_identity: str
    publication_id: str | None = None
    keys: tuple[RTCMediaKeyEntry, ...] | None = None
    current_key: RTCMediaKeyGeneration | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCMediaKeyReceiver:
        payload = _require_mapping(data, "RTCMediaKeyReceiver")
        return cls(
            publisher_identity=_decode_str(_require_field(payload, "publisher_identity", "RTCMediaKeyReceiver"), "publisher_identity"),
            publication_id=None if (publication_id_raw := payload.get("publication_id")) is None else _decode_str(publication_id_raw, "publication_id"),
            keys=None if (keys_raw := payload.get("keys")) is None else tuple(_decode_model(item, RTCMediaKeyEntry) for item in _decode_sequence(keys_raw, "keys")),
            current_key=None if (current_key_raw := payload.get("current_key")) is None else _decode_model(current_key_raw, RTCMediaKeyGeneration),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.publication_id is not None:
            out["publication_id"] = self.publication_id
        out["publisher_identity"] = self.publisher_identity
        if self.keys is not None:
            out["keys"] = [item.to_dict() for item in self.keys]
        if self.current_key is not None:
            out["current_key"] = self.current_key.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class RTCMediaKeysResource:
    """Source schema: RTCMediaKeysResource"""

    connection_id: str
    connection_generation: int
    media_encryption: str
    root_version: str
    issued_at: str
    receivers: tuple[RTCMediaKeyReceiver, ...]
    key_model: str | None = None
    expires_at: str | None = None
    sender: RTCMediaKeySender | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCMediaKeysResource:
        payload = _require_mapping(data, "RTCMediaKeysResource")
        return cls(
            connection_id=_decode_str(_require_field(payload, "connection_id", "RTCMediaKeysResource"), "connection_id"),
            connection_generation=_decode_int(_require_field(payload, "connection_generation", "RTCMediaKeysResource"), "connection_generation"),
            media_encryption=_decode_str(_require_field(payload, "media_encryption", "RTCMediaKeysResource"), "media_encryption"),
            root_version=_decode_str(_require_field(payload, "root_version", "RTCMediaKeysResource"), "root_version"),
            issued_at=_decode_str(_require_field(payload, "issued_at", "RTCMediaKeysResource"), "issued_at"),
            receivers=tuple(_decode_model(item, RTCMediaKeyReceiver) for item in _decode_sequence(_require_field(payload, "receivers", "RTCMediaKeysResource"), "receivers")),
            key_model=None if (key_model_raw := payload.get("key_model")) is None else _decode_str(key_model_raw, "key_model"),
            expires_at=None if (expires_at_raw := payload.get("expires_at")) is None else _decode_str(expires_at_raw, "expires_at"),
            sender=None if (sender_raw := payload.get("sender")) is None else _decode_model(sender_raw, RTCMediaKeySender),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["connection_id"] = self.connection_id
        out["connection_generation"] = self.connection_generation
        out["media_encryption"] = self.media_encryption
        if self.key_model is not None:
            out["key_model"] = self.key_model
        out["root_version"] = self.root_version
        out["issued_at"] = self.issued_at
        if self.expires_at is not None:
            out["expires_at"] = self.expires_at
        if self.sender is not None:
            out["sender"] = self.sender.to_dict()
        out["receivers"] = [item.to_dict() for item in self.receivers]
        return out


@dataclass(frozen=True, slots=True)
class RTCMediaKeysResponse:
    """Source schema: RTCMediaKeysResponse"""

    data: RTCMediaKeysResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RTCMediaKeysResponse:
        payload = _require_mapping(data, "RTCMediaKeysResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "RTCMediaKeysResponse"), RTCMediaKeysResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class DeviceAgentCallStartRequest:
    """Source schema: StartDeviceAgentCallRequest"""

    agent_profile: str
    source_id: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceAgentCallStartRequest:
        payload = _require_mapping(data, "DeviceAgentCallStartRequest")
        return cls(
            agent_profile=_decode_str(_require_field(payload, "agent_profile", "DeviceAgentCallStartRequest"), "agent_profile"),
            source_id=None if (source_id_raw := payload.get("source_id")) is None else _decode_str(source_id_raw, "source_id"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["agent_profile"] = self.agent_profile
        if self.source_id is not None:
            out["source_id"] = self.source_id
        return out


@dataclass(frozen=True, slots=True)
class DeviceAgentCallResource:
    """Source schema: DeviceAgentCallResponse.properties.data"""

    room_id: str
    app_session_id: str
    connection: RTCConnectionAdmissionResource
    publication: RTCPublicationAdmissionResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceAgentCallResource:
        payload = _require_mapping(data, "DeviceAgentCallResource")
        return cls(
            room_id=_decode_str(_require_field(payload, "room_id", "DeviceAgentCallResource"), "room_id"),
            app_session_id=_decode_str(_require_field(payload, "app_session_id", "DeviceAgentCallResource"), "app_session_id"),
            connection=_decode_model(_require_field(payload, "connection", "DeviceAgentCallResource"), RTCConnectionAdmissionResource),
            publication=_decode_model(_require_field(payload, "publication", "DeviceAgentCallResource"), RTCPublicationAdmissionResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["room_id"] = self.room_id
        out["app_session_id"] = self.app_session_id
        out["connection"] = self.connection.to_dict()
        out["publication"] = self.publication.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class DeviceAgentCallResponse:
    """Source schema: DeviceAgentCallResponse"""

    data: DeviceAgentCallResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceAgentCallResponse:
        payload = _require_mapping(data, "DeviceAgentCallResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "DeviceAgentCallResponse"), DeviceAgentCallResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class DeviceAgentCallState:
    """Source schema: DeviceAgentCallState"""

    id: str
    state: str
    room_id: str
    end_reason: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceAgentCallState:
        payload = _require_mapping(data, "DeviceAgentCallState")
        return cls(
            id=_decode_str(_require_field(payload, "id", "DeviceAgentCallState"), "id"),
            state=_decode_str(_require_field(payload, "state", "DeviceAgentCallState"), "state"),
            room_id=_decode_str(_require_field(payload, "room_id", "DeviceAgentCallState"), "room_id"),
            end_reason=None if (end_reason_raw := payload.get("end_reason")) is None else _decode_str(end_reason_raw, "end_reason"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["id"] = self.id
        out["state"] = self.state
        out["room_id"] = self.room_id
        if self.end_reason is not None:
            out["end_reason"] = self.end_reason
        return out


@dataclass(frozen=True, slots=True)
class DeviceAgentCallListResponse:
    """Source schema: DeviceAgentCallListResponse"""

    data: tuple[DeviceAgentCallState, ...]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceAgentCallListResponse:
        payload = _require_mapping(data, "DeviceAgentCallListResponse")
        return cls(
            data=tuple(_decode_model(item, DeviceAgentCallState) for item in _decode_sequence(_require_field(payload, "data", "DeviceAgentCallListResponse"), "data")),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = [item.to_dict() for item in self.data]
        return out


@dataclass(frozen=True, slots=True)
class DeviceSummary:
    """Source schema: DeviceResource"""

    id: str
    project_id: str
    environment_id: str
    application_id: str
    name: str
    model: str
    status: str
    firmware_version: str
    sdk_version: str
    metadata: dict[str, str]
    created_at: str
    updated_at: str
    last_seen_at: str | None = None
    revoked_at: str | None = None
    call_setup: JsonObject | None = None
    last_firmware_update: JsonObject | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceSummary:
        payload = _require_mapping(data, "DeviceSummary")
        return cls(
            id=_decode_str(_require_field(payload, "id", "DeviceSummary"), "id"),
            project_id=_decode_str(_require_field(payload, "project_id", "DeviceSummary"), "project_id"),
            environment_id=_decode_str(_require_field(payload, "environment_id", "DeviceSummary"), "environment_id"),
            application_id=_decode_str(_require_field(payload, "application_id", "DeviceSummary"), "application_id"),
            name=_decode_str(_require_field(payload, "name", "DeviceSummary"), "name"),
            model=_decode_str(_require_field(payload, "model", "DeviceSummary"), "model"),
            status=_decode_str(_require_field(payload, "status", "DeviceSummary"), "status"),
            firmware_version=_decode_str(_require_field(payload, "firmware_version", "DeviceSummary"), "firmware_version"),
            sdk_version=_decode_str(_require_field(payload, "sdk_version", "DeviceSummary"), "sdk_version"),
            metadata=_decode_str_map(_require_field(payload, "metadata", "DeviceSummary"), "metadata"),
            created_at=_decode_str(_require_field(payload, "created_at", "DeviceSummary"), "created_at"),
            updated_at=_decode_str(_require_field(payload, "updated_at", "DeviceSummary"), "updated_at"),
            last_seen_at=None if (last_seen_at_raw := payload.get("last_seen_at")) is None else _decode_str(last_seen_at_raw, "last_seen_at"),
            revoked_at=None if (revoked_at_raw := payload.get("revoked_at")) is None else _decode_str(revoked_at_raw, "revoked_at"),
            call_setup=None if (call_setup_raw := payload.get("call_setup")) is None else _decode_json_object(call_setup_raw, "call_setup"),
            last_firmware_update=None if (last_firmware_update_raw := payload.get("last_firmware_update")) is None else _decode_json_object(last_firmware_update_raw, "last_firmware_update"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["id"] = self.id
        out["project_id"] = self.project_id
        out["environment_id"] = self.environment_id
        out["application_id"] = self.application_id
        out["name"] = self.name
        out["model"] = self.model
        out["status"] = self.status
        out["firmware_version"] = self.firmware_version
        out["sdk_version"] = self.sdk_version
        out["metadata"] = dict(self.metadata)
        out["created_at"] = self.created_at
        out["updated_at"] = self.updated_at
        if self.last_seen_at is not None:
            out["last_seen_at"] = self.last_seen_at
        if self.revoked_at is not None:
            out["revoked_at"] = self.revoked_at
        if self.call_setup is not None:
            out["call_setup"] = {str(k): _copy_json_value(v) for k, v in self.call_setup.items()}
        if self.last_firmware_update is not None:
            out["last_firmware_update"] = {str(k): _copy_json_value(v) for k, v in self.last_firmware_update.items()}
        return out


@dataclass(frozen=True, slots=True)
class DeviceListResponse:
    """Source schema: DevicePageEnvelope"""

    data: tuple[DeviceSummary, ...]
    has_more: bool
    next_cursor: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceListResponse:
        payload = _require_mapping(data, "DeviceListResponse")
        return cls(
            data=tuple(_decode_model(item, DeviceSummary) for item in _decode_sequence(_require_field(payload, "data", "DeviceListResponse"), "data")),
            has_more=_decode_bool(_require_field(payload, "has_more", "DeviceListResponse"), "has_more"),
            next_cursor=None if (next_cursor_raw := payload.get("next_cursor")) is None else _decode_str(next_cursor_raw, "next_cursor"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = [item.to_dict() for item in self.data]
        if self.next_cursor is not None:
            out["next_cursor"] = self.next_cursor
        out["has_more"] = self.has_more
        return out


@dataclass(frozen=True, slots=True)
class MyDeviceSummary:
    """Source schema: MyDeviceSummary"""

    device: DeviceSummary
    organization_id: str
    organization_name: str
    project_name: str
    environment_kind: str
    is_personal_workspace: bool
    hardware_board_family: str | None = None
    hardware_short_id: str | None = None
    paired_by_user_id: str | None = None
    standing_delegation_active: bool | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MyDeviceSummary:
        payload = _require_mapping(data, "MyDeviceSummary")
        return cls(
            device=_decode_model(_require_field(payload, "device", "MyDeviceSummary"), DeviceSummary),
            organization_id=_decode_str(_require_field(payload, "organization_id", "MyDeviceSummary"), "organization_id"),
            organization_name=_decode_str(_require_field(payload, "organization_name", "MyDeviceSummary"), "organization_name"),
            project_name=_decode_str(_require_field(payload, "project_name", "MyDeviceSummary"), "project_name"),
            environment_kind=_decode_str(_require_field(payload, "environment_kind", "MyDeviceSummary"), "environment_kind"),
            is_personal_workspace=_decode_bool(_require_field(payload, "is_personal_workspace", "MyDeviceSummary"), "is_personal_workspace"),
            hardware_board_family=None if (hardware_board_family_raw := payload.get("hardware_board_family")) is None else _decode_str(hardware_board_family_raw, "hardware_board_family"),
            hardware_short_id=None if (hardware_short_id_raw := payload.get("hardware_short_id")) is None else _decode_str(hardware_short_id_raw, "hardware_short_id"),
            paired_by_user_id=None if (paired_by_user_id_raw := payload.get("paired_by_user_id")) is None else _decode_str(paired_by_user_id_raw, "paired_by_user_id"),
            standing_delegation_active=None if (standing_delegation_active_raw := payload.get("standing_delegation_active")) is None else _decode_bool(standing_delegation_active_raw, "standing_delegation_active"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["device"] = self.device.to_dict()
        out["organization_id"] = self.organization_id
        out["organization_name"] = self.organization_name
        out["project_name"] = self.project_name
        out["environment_kind"] = self.environment_kind
        out["is_personal_workspace"] = self.is_personal_workspace
        if self.hardware_board_family is not None:
            out["hardware_board_family"] = self.hardware_board_family
        if self.hardware_short_id is not None:
            out["hardware_short_id"] = self.hardware_short_id
        if self.paired_by_user_id is not None:
            out["paired_by_user_id"] = self.paired_by_user_id
        if self.standing_delegation_active is not None:
            out["standing_delegation_active"] = self.standing_delegation_active
        return out


@dataclass(frozen=True, slots=True)
class MyDeviceListResponse:
    """Source schema: MyDeviceListEnvelope"""

    data: tuple[MyDeviceSummary, ...]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MyDeviceListResponse:
        payload = _require_mapping(data, "MyDeviceListResponse")
        return cls(
            data=tuple(_decode_model(item, MyDeviceSummary) for item in _decode_sequence(_require_field(payload, "data", "MyDeviceListResponse"), "data")),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = [item.to_dict() for item in self.data]
        return out


@dataclass(frozen=True, slots=True)
class DeviceProvisioningExchangeRequest:
    """Source schema: ExchangeDeviceProvisioningRequest"""

    provisioning_code: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceProvisioningExchangeRequest:
        payload = _require_mapping(data, "DeviceProvisioningExchangeRequest")
        return cls(
            provisioning_code=_decode_str(_require_field(payload, "provisioning_code", "DeviceProvisioningExchangeRequest"), "provisioning_code"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["provisioning_code"] = self.provisioning_code
        return out


@dataclass(frozen=True, slots=True)
class DeviceCredentialMetadata:
    """Source schema: DeviceCredentialMetadata"""

    id: str
    prefix: str
    status: str
    scopes: tuple[str, ...]
    created_at: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceCredentialMetadata:
        payload = _require_mapping(data, "DeviceCredentialMetadata")
        return cls(
            id=_decode_str(_require_field(payload, "id", "DeviceCredentialMetadata"), "id"),
            prefix=_decode_str(_require_field(payload, "prefix", "DeviceCredentialMetadata"), "prefix"),
            status=_decode_str(_require_field(payload, "status", "DeviceCredentialMetadata"), "status"),
            scopes=tuple(_decode_str(item, "scopes[]") for item in _decode_sequence(_require_field(payload, "scopes", "DeviceCredentialMetadata"), "scopes")),
            created_at=_decode_str(_require_field(payload, "created_at", "DeviceCredentialMetadata"), "created_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["id"] = self.id
        out["prefix"] = self.prefix
        out["status"] = self.status
        out["scopes"] = [item for item in self.scopes]
        out["created_at"] = self.created_at
        return out


@dataclass(frozen=True, slots=True)
class DeviceCredentialResource:
    """Source schema: DeviceCredentialResource"""

    device: DeviceSummary
    credential: DeviceCredentialMetadata
    device_secret: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceCredentialResource:
        payload = _require_mapping(data, "DeviceCredentialResource")
        return cls(
            device=_decode_model(_require_field(payload, "device", "DeviceCredentialResource"), DeviceSummary),
            credential=_decode_model(_require_field(payload, "credential", "DeviceCredentialResource"), DeviceCredentialMetadata),
            device_secret=_decode_str(_require_field(payload, "device_secret", "DeviceCredentialResource"), "device_secret"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["device"] = self.device.to_dict()
        out["credential"] = self.credential.to_dict()
        out["device_secret"] = self.device_secret
        return out


@dataclass(frozen=True, slots=True)
class DeviceProvisioningExchangeResponse:
    """Source schema: DeviceCredentialEnvelope"""

    data: DeviceCredentialResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceProvisioningExchangeResponse:
        payload = _require_mapping(data, "DeviceProvisioningExchangeResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "DeviceProvisioningExchangeResponse"), DeviceCredentialResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class DeviceAccessTokenResource:
    """Source schema: DeviceAccessTokenEnvelope.properties.data"""

    access_token: str
    token_type: str
    expires_at: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceAccessTokenResource:
        payload = _require_mapping(data, "DeviceAccessTokenResource")
        return cls(
            access_token=_decode_str(_require_field(payload, "access_token", "DeviceAccessTokenResource"), "access_token"),
            token_type=_decode_str(_require_field(payload, "token_type", "DeviceAccessTokenResource"), "token_type"),
            expires_at=_decode_str(_require_field(payload, "expires_at", "DeviceAccessTokenResource"), "expires_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["access_token"] = self.access_token
        out["token_type"] = self.token_type
        out["expires_at"] = self.expires_at
        return out


@dataclass(frozen=True, slots=True)
class DeviceAccessTokenResponse:
    """Source schema: DeviceAccessTokenEnvelope"""

    data: DeviceAccessTokenResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DeviceAccessTokenResponse:
        payload = _require_mapping(data, "DeviceAccessTokenResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "DeviceAccessTokenResponse"), DeviceAccessTokenResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingStartRequest:
    """Source schema: CreateDevicePairingSessionRequest"""

    hardware_id: str
    board_family: str
    model: str
    gateway_host: str | None = None
    firmware_version: str | None = None
    hardware_variant: str | None = None
    application_type: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingStartRequest:
        payload = _require_mapping(data, "DevicePairingStartRequest")
        return cls(
            hardware_id=_decode_str(_require_field(payload, "hardware_id", "DevicePairingStartRequest"), "hardware_id"),
            board_family=_decode_str(_require_field(payload, "board_family", "DevicePairingStartRequest"), "board_family"),
            model=_decode_str(_require_field(payload, "model", "DevicePairingStartRequest"), "model"),
            gateway_host=None if (gateway_host_raw := payload.get("gateway_host")) is None else _decode_str(gateway_host_raw, "gateway_host"),
            firmware_version=None if (firmware_version_raw := payload.get("firmware_version")) is None else _decode_str(firmware_version_raw, "firmware_version"),
            hardware_variant=None if (hardware_variant_raw := payload.get("hardware_variant")) is None else _decode_str(hardware_variant_raw, "hardware_variant"),
            application_type=None if (application_type_raw := payload.get("application_type")) is None else _decode_str(application_type_raw, "application_type"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["hardware_id"] = self.hardware_id
        out["board_family"] = self.board_family
        out["model"] = self.model
        if self.gateway_host is not None:
            out["gateway_host"] = self.gateway_host
        if self.firmware_version is not None:
            out["firmware_version"] = self.firmware_version
        if self.hardware_variant is not None:
            out["hardware_variant"] = self.hardware_variant
        if self.application_type is not None:
            out["application_type"] = self.application_type
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingSessionResource:
    """Source schema: DevicePairingSessionResource"""

    id: str
    device_code: str
    user_code: str
    verification_uri: str
    verification_uri_complete: str
    hardware_short_id: str
    expires_in: int
    interval: int
    expires_at: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingSessionResource:
        payload = _require_mapping(data, "DevicePairingSessionResource")
        return cls(
            id=_decode_str(_require_field(payload, "id", "DevicePairingSessionResource"), "id"),
            device_code=_decode_str(_require_field(payload, "device_code", "DevicePairingSessionResource"), "device_code"),
            user_code=_decode_str(_require_field(payload, "user_code", "DevicePairingSessionResource"), "user_code"),
            verification_uri=_decode_str(_require_field(payload, "verification_uri", "DevicePairingSessionResource"), "verification_uri"),
            verification_uri_complete=_decode_str(_require_field(payload, "verification_uri_complete", "DevicePairingSessionResource"), "verification_uri_complete"),
            hardware_short_id=_decode_str(_require_field(payload, "hardware_short_id", "DevicePairingSessionResource"), "hardware_short_id"),
            expires_in=_decode_int(_require_field(payload, "expires_in", "DevicePairingSessionResource"), "expires_in"),
            interval=_decode_int(_require_field(payload, "interval", "DevicePairingSessionResource"), "interval"),
            expires_at=_decode_str(_require_field(payload, "expires_at", "DevicePairingSessionResource"), "expires_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["id"] = self.id
        out["device_code"] = self.device_code
        out["user_code"] = self.user_code
        out["verification_uri"] = self.verification_uri
        out["verification_uri_complete"] = self.verification_uri_complete
        out["hardware_short_id"] = self.hardware_short_id
        out["expires_in"] = self.expires_in
        out["interval"] = self.interval
        out["expires_at"] = self.expires_at
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingStartResponse:
    """Source schema: DevicePairingSessionEnvelope"""

    data: DevicePairingSessionResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingStartResponse:
        payload = _require_mapping(data, "DevicePairingStartResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "DevicePairingStartResponse"), DevicePairingSessionResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingPollRequest:
    """Source schema: PollDevicePairingSessionRequest"""

    device_code: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingPollRequest:
        payload = _require_mapping(data, "DevicePairingPollRequest")
        return cls(
            device_code=_decode_str(_require_field(payload, "device_code", "DevicePairingPollRequest"), "device_code"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["device_code"] = self.device_code
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingPollResource:
    """Source schema: DevicePairingPollResource"""

    status: str
    interval: int
    expires_at: str
    device_id: str | None = None
    device_secret: str | None = None
    control_api_url: str | None = None
    gateway_host: str | None = None
    environment_id: str | None = None
    project_id: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingPollResource:
        payload = _require_mapping(data, "DevicePairingPollResource")
        return cls(
            status=_decode_str(_require_field(payload, "status", "DevicePairingPollResource"), "status"),
            interval=_decode_int(_require_field(payload, "interval", "DevicePairingPollResource"), "interval"),
            expires_at=_decode_str(_require_field(payload, "expires_at", "DevicePairingPollResource"), "expires_at"),
            device_id=None if (device_id_raw := payload.get("device_id")) is None else _decode_str(device_id_raw, "device_id"),
            device_secret=None if (device_secret_raw := payload.get("device_secret")) is None else _decode_str(device_secret_raw, "device_secret"),
            control_api_url=None if (control_api_url_raw := payload.get("control_api_url")) is None else _decode_str(control_api_url_raw, "control_api_url"),
            gateway_host=None if (gateway_host_raw := payload.get("gateway_host")) is None else _decode_str(gateway_host_raw, "gateway_host"),
            environment_id=None if (environment_id_raw := payload.get("environment_id")) is None else _decode_str(environment_id_raw, "environment_id"),
            project_id=None if (project_id_raw := payload.get("project_id")) is None else _decode_str(project_id_raw, "project_id"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["status"] = self.status
        out["interval"] = self.interval
        out["expires_at"] = self.expires_at
        if self.device_id is not None:
            out["device_id"] = self.device_id
        if self.device_secret is not None:
            out["device_secret"] = self.device_secret
        if self.control_api_url is not None:
            out["control_api_url"] = self.control_api_url
        if self.gateway_host is not None:
            out["gateway_host"] = self.gateway_host
        if self.environment_id is not None:
            out["environment_id"] = self.environment_id
        if self.project_id is not None:
            out["project_id"] = self.project_id
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingPollResponse:
    """Source schema: DevicePairingPollEnvelope"""

    data: DevicePairingPollResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingPollResponse:
        payload = _require_mapping(data, "DevicePairingPollResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "DevicePairingPollResponse"), DevicePairingPollResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingWorkspaceSummary:
    """Source schema: DevicePairingWorkspaceSummary"""

    organization_id: str
    organization_name: str
    is_personal: bool
    project_id: str
    project_name: str
    environment_id: str
    environment_kind: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingWorkspaceSummary:
        payload = _require_mapping(data, "DevicePairingWorkspaceSummary")
        return cls(
            organization_id=_decode_str(_require_field(payload, "organization_id", "DevicePairingWorkspaceSummary"), "organization_id"),
            organization_name=_decode_str(_require_field(payload, "organization_name", "DevicePairingWorkspaceSummary"), "organization_name"),
            is_personal=_decode_bool(_require_field(payload, "is_personal", "DevicePairingWorkspaceSummary"), "is_personal"),
            project_id=_decode_str(_require_field(payload, "project_id", "DevicePairingWorkspaceSummary"), "project_id"),
            project_name=_decode_str(_require_field(payload, "project_name", "DevicePairingWorkspaceSummary"), "project_name"),
            environment_id=_decode_str(_require_field(payload, "environment_id", "DevicePairingWorkspaceSummary"), "environment_id"),
            environment_kind=_decode_str(_require_field(payload, "environment_kind", "DevicePairingWorkspaceSummary"), "environment_kind"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["organization_id"] = self.organization_id
        out["organization_name"] = self.organization_name
        out["is_personal"] = self.is_personal
        out["project_id"] = self.project_id
        out["project_name"] = self.project_name
        out["environment_id"] = self.environment_id
        out["environment_kind"] = self.environment_kind
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingLookupResource:
    """Source schema: DevicePairingLookupResource"""

    session_id: str
    status: str
    board_family: str
    hardware_short_id: str
    model: str
    ownership_state: str
    expires_at: str
    workspaces: tuple[DevicePairingWorkspaceSummary, ...]
    application_type: str | None = None
    firmware_version: str | None = None
    hardware_variant: str | None = None
    existing_device_id: str | None = None
    existing_project_id: str | None = None
    existing_environment_id: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingLookupResource:
        payload = _require_mapping(data, "DevicePairingLookupResource")
        return cls(
            session_id=_decode_str(_require_field(payload, "session_id", "DevicePairingLookupResource"), "session_id"),
            status=_decode_str(_require_field(payload, "status", "DevicePairingLookupResource"), "status"),
            board_family=_decode_str(_require_field(payload, "board_family", "DevicePairingLookupResource"), "board_family"),
            hardware_short_id=_decode_str(_require_field(payload, "hardware_short_id", "DevicePairingLookupResource"), "hardware_short_id"),
            model=_decode_str(_require_field(payload, "model", "DevicePairingLookupResource"), "model"),
            ownership_state=_decode_str(_require_field(payload, "ownership_state", "DevicePairingLookupResource"), "ownership_state"),
            expires_at=_decode_str(_require_field(payload, "expires_at", "DevicePairingLookupResource"), "expires_at"),
            workspaces=tuple(_decode_model(item, DevicePairingWorkspaceSummary) for item in _decode_sequence(_require_field(payload, "workspaces", "DevicePairingLookupResource"), "workspaces")),
            application_type=None if (application_type_raw := payload.get("application_type")) is None else _decode_str(application_type_raw, "application_type"),
            firmware_version=None if (firmware_version_raw := payload.get("firmware_version")) is None else _decode_str(firmware_version_raw, "firmware_version"),
            hardware_variant=None if (hardware_variant_raw := payload.get("hardware_variant")) is None else _decode_str(hardware_variant_raw, "hardware_variant"),
            existing_device_id=None if (existing_device_id_raw := payload.get("existing_device_id")) is None else _decode_str(existing_device_id_raw, "existing_device_id"),
            existing_project_id=None if (existing_project_id_raw := payload.get("existing_project_id")) is None else _decode_str(existing_project_id_raw, "existing_project_id"),
            existing_environment_id=None if (existing_environment_id_raw := payload.get("existing_environment_id")) is None else _decode_str(existing_environment_id_raw, "existing_environment_id"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["session_id"] = self.session_id
        out["status"] = self.status
        if self.application_type is not None:
            out["application_type"] = self.application_type
        out["board_family"] = self.board_family
        out["hardware_short_id"] = self.hardware_short_id
        out["model"] = self.model
        if self.firmware_version is not None:
            out["firmware_version"] = self.firmware_version
        if self.hardware_variant is not None:
            out["hardware_variant"] = self.hardware_variant
        out["ownership_state"] = self.ownership_state
        if self.existing_device_id is not None:
            out["existing_device_id"] = self.existing_device_id
        if self.existing_project_id is not None:
            out["existing_project_id"] = self.existing_project_id
        if self.existing_environment_id is not None:
            out["existing_environment_id"] = self.existing_environment_id
        out["expires_at"] = self.expires_at
        out["workspaces"] = [item.to_dict() for item in self.workspaces]
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingLookupResponse:
    """Source schema: DevicePairingLookupEnvelope"""

    data: DevicePairingLookupResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingLookupResponse:
        payload = _require_mapping(data, "DevicePairingLookupResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "DevicePairingLookupResponse"), DevicePairingLookupResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingConfirmRequest:
    """Source schema: ClaimDevicePairingSessionRequest"""

    user_code: str
    workspace_mode: str
    project_id: str | None = None
    environment_id: str | None = None
    device_name: str | None = None
    transfer_confirmed: bool | None = None
    copy_configuration: bool | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingConfirmRequest:
        payload = _require_mapping(data, "DevicePairingConfirmRequest")
        return cls(
            user_code=_decode_str(_require_field(payload, "user_code", "DevicePairingConfirmRequest"), "user_code"),
            workspace_mode=_decode_str(_require_field(payload, "workspace_mode", "DevicePairingConfirmRequest"), "workspace_mode"),
            project_id=None if (project_id_raw := payload.get("project_id")) is None else _decode_str(project_id_raw, "project_id"),
            environment_id=None if (environment_id_raw := payload.get("environment_id")) is None else _decode_str(environment_id_raw, "environment_id"),
            device_name=None if (device_name_raw := payload.get("device_name")) is None else _decode_str(device_name_raw, "device_name"),
            transfer_confirmed=None if (transfer_confirmed_raw := payload.get("transfer_confirmed")) is None else _decode_bool(transfer_confirmed_raw, "transfer_confirmed"),
            copy_configuration=None if (copy_configuration_raw := payload.get("copy_configuration")) is None else _decode_bool(copy_configuration_raw, "copy_configuration"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["user_code"] = self.user_code
        out["workspace_mode"] = self.workspace_mode
        if self.project_id is not None:
            out["project_id"] = self.project_id
        if self.environment_id is not None:
            out["environment_id"] = self.environment_id
        if self.device_name is not None:
            out["device_name"] = self.device_name
        if self.transfer_confirmed is not None:
            out["transfer_confirmed"] = self.transfer_confirmed
        if self.copy_configuration is not None:
            out["copy_configuration"] = self.copy_configuration
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingClaimResource:
    """Source schema: DevicePairingClaimResource"""

    session_id: str
    status: str
    device: DeviceSummary
    organization_id: str
    project_id: str
    environment_id: str
    application_id: str
    reused_existing_device: bool
    standing_consent_required: bool
    source_id: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingClaimResource:
        payload = _require_mapping(data, "DevicePairingClaimResource")
        return cls(
            session_id=_decode_str(_require_field(payload, "session_id", "DevicePairingClaimResource"), "session_id"),
            status=_decode_str(_require_field(payload, "status", "DevicePairingClaimResource"), "status"),
            device=_decode_model(_require_field(payload, "device", "DevicePairingClaimResource"), DeviceSummary),
            organization_id=_decode_str(_require_field(payload, "organization_id", "DevicePairingClaimResource"), "organization_id"),
            project_id=_decode_str(_require_field(payload, "project_id", "DevicePairingClaimResource"), "project_id"),
            environment_id=_decode_str(_require_field(payload, "environment_id", "DevicePairingClaimResource"), "environment_id"),
            application_id=_decode_str(_require_field(payload, "application_id", "DevicePairingClaimResource"), "application_id"),
            reused_existing_device=_decode_bool(_require_field(payload, "reused_existing_device", "DevicePairingClaimResource"), "reused_existing_device"),
            standing_consent_required=_decode_bool(_require_field(payload, "standing_consent_required", "DevicePairingClaimResource"), "standing_consent_required"),
            source_id=None if (source_id_raw := payload.get("source_id")) is None else _decode_str(source_id_raw, "source_id"),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["session_id"] = self.session_id
        out["status"] = self.status
        out["device"] = self.device.to_dict()
        out["organization_id"] = self.organization_id
        out["project_id"] = self.project_id
        out["environment_id"] = self.environment_id
        out["application_id"] = self.application_id
        if self.source_id is not None:
            out["source_id"] = self.source_id
        out["reused_existing_device"] = self.reused_existing_device
        out["standing_consent_required"] = self.standing_consent_required
        return out


@dataclass(frozen=True, slots=True)
class DevicePairingConfirmResponse:
    """Source schema: DevicePairingClaimEnvelope"""

    data: DevicePairingClaimResource

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DevicePairingConfirmResponse:
        payload = _require_mapping(data, "DevicePairingConfirmResponse")
        return cls(
            data=_decode_model(_require_field(payload, "data", "DevicePairingConfirmResponse"), DevicePairingClaimResource),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["data"] = self.data.to_dict()
        return out


__all__ = [
    "AgentCallJoinRequest",
    "AgentCallJoinResource",
    "AgentCallJoinResponse",
    "DeviceAccessTokenResource",
    "DeviceAccessTokenResponse",
    "DeviceAgentCallListResponse",
    "DeviceAgentCallResource",
    "DeviceAgentCallResponse",
    "DeviceAgentCallStartRequest",
    "DeviceAgentCallState",
    "DeviceCredentialMetadata",
    "DeviceCredentialResource",
    "DeviceListResponse",
    "DevicePairingClaimResource",
    "DevicePairingConfirmRequest",
    "DevicePairingConfirmResponse",
    "DevicePairingLookupResource",
    "DevicePairingLookupResponse",
    "DevicePairingPollRequest",
    "DevicePairingPollResource",
    "DevicePairingPollResponse",
    "DevicePairingSessionResource",
    "DevicePairingStartRequest",
    "DevicePairingStartResponse",
    "DevicePairingWorkspaceSummary",
    "DeviceProvisioningExchangeRequest",
    "DeviceProvisioningExchangeResponse",
    "DeviceSummary",
    "JsonObject",
    "JsonValue",
    "MyDeviceListResponse",
    "MyDeviceSummary",
    "OneSayErrorDetail",
    "OneSayErrorEnvelope",
    "RTCConnectionAdmissionResource",
    "RTCConnectionAgentOptions",
    "RTCConnectionCapabilities",
    "RTCConnectionCreateRequest",
    "RTCConnectionCreateResponse",
    "RTCConnectionMaterial",
    "RTCConnectionResource",
    "RTCConnectionResponse",
    "RTCMediaKeyEntry",
    "RTCMediaKeyGeneration",
    "RTCMediaKeyReceiver",
    "RTCMediaKeySender",
    "RTCMediaKeysResource",
    "RTCMediaKeysResponse",
    "RTCMicrophonePublication",
    "RTCPublicationAdmissionResource",
    "RTCPublicationBindingMaterial",
    "RTCRoomPreparationAcceptedResource",
    "RTCRoomPreparationAcceptedResponse",
    "VisitorConsentRequest",
    "VisitorConsentResponse",
    "VisitorConsentWithdrawRequest",
    "VisitorContentConsentDecisionInput",
    "VisitorContentConsentResource",
    "VisitorContentConsentState",
]
