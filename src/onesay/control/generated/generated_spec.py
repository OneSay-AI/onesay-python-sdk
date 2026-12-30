# Generated from OneSay canonical specs (SHA-256: 420a29b11204e51c46186cd6f814146ba35c8abce5808ab228c44376cb5c8ca9). DO NOT EDIT.
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import ClassVar, Final, Mapping
from urllib.parse import urlsplit, urlunsplit

ONESAY_SPEC_SHA256: Final[str] = "420a29b11204e51c46186cd6f814146ba35c8abce5808ab228c44376cb5c8ca9"
DEFAULT_PRODUCTION_BASE_URL: Final[str] = "https://api.onesay.com"
CURRENT_CONTRACT_PROTOCOL: Final[int] = 11
SDK_CONTRACT_PROTOCOL: Final[int] = 5
SERVED_CONTRACT_PROTOCOLS: Final[tuple[int, ...]] = (5, 6, 7, 8, 9, 10, 11)
OPERATION_COUNT: Final[int] = 193
ERROR_CODE_COUNT: Final[int] = 112
REGISTRY_DIGEST_HEADER: Final[str] = "OneSay-Registry-Digest"
IDEMPOTENCY_KEY_HEADER: Final[str] = "Idempotency-Key"
DELEGATION_ID_HEADER: Final[str] = "OneSay-Delegation-Id"
REQUEST_ID_HEADER: Final[str] = "X-OneSay-Request-ID"
FORBIDDEN_CLIENT_CREDENTIAL_PREFIXES: Final[tuple[str, ...]] = ("osp_",)
_LEGACY_FORBIDDEN_DOMAIN: Final[str] = ".".join(("onesay", "io"))


def _normalize_base_url(raw_base_url: str) -> str:
    if not isinstance(raw_base_url, str):
        raise ValueError("OneSay environment base URL is invalid.")
    trimmed = raw_base_url.strip()
    if not trimmed or any(ch.isspace() for ch in trimmed):
        raise ValueError("OneSay environment base URL is invalid.")
    if "?" in trimmed or "#" in trimmed:
        raise ValueError(
            "OneSay environment base URL must not contain credentials, query parameters, or fragments."
        )
    try:
        parts = urlsplit(trimmed)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("OneSay environment base URL is invalid.") from exc
    if not parts.scheme or not parts.netloc or not parts.hostname:
        raise ValueError("OneSay environment base URL is invalid.")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc or parts.query or parts.fragment:
        raise ValueError(
            "OneSay environment base URL must not contain credentials, query parameters, or fragments."
        )
    scheme = parts.scheme.lower()
    hostname = parts.hostname.lower()
    normalized_host = hostname.rstrip(".")
    if normalized_host == _LEGACY_FORBIDDEN_DOMAIN or normalized_host.endswith(f".{_LEGACY_FORBIDDEN_DOMAIN}"):
        raise ValueError("OneSay environment base URL must not target a retired legacy domain.")
    is_loopback = hostname in ("localhost", "127.0.0.1", "::1")
    if not (scheme == "https" or (scheme == "http" and is_loopback)):
        raise ValueError(
            "OneSay environment base URL must use HTTPS (or loopback HTTP for local development)."
        )
    clean_path = parts.path.rstrip("/")
    if clean_path == "/v1" or clean_path.endswith("/v1"):
        clean_path = clean_path[:-3].rstrip("/")
    result = urlunsplit((scheme, parts.netloc.lower(), clean_path, "", "")).rstrip("/")
    if not result:
        raise ValueError("OneSay environment base URL is invalid.")
    return result


@dataclass(frozen=True, slots=True)
class OneSayEnvironment:
    """Multi-region OneSay Control API endpoint configuration."""

    name: str
    base_url: str

    PRODUCTION: ClassVar[OneSayEnvironment]
    DEFAULT: ClassVar[OneSayEnvironment]

    @classmethod
    def custom(cls, base_url: str) -> OneSayEnvironment:
        return cls(name="custom", base_url=_normalize_base_url(base_url))

    @property
    def api_base_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/v1"

    def resolve_url(self, path: str) -> str:
        normalized = path if path.startswith("/") else f"/{path}"
        return f"{self.base_url.rstrip('/')}{normalized}"


OneSayEnvironment.PRODUCTION = OneSayEnvironment(
    name="production",
    base_url=DEFAULT_PRODUCTION_BASE_URL,
)
OneSayEnvironment.DEFAULT = OneSayEnvironment.PRODUCTION


class OneSayContractProtocol(Enum):
    """Canonical OneSay contract protocol versions and registry digests."""

    V1 = (1, "9b51fe333df7b3136d2eb20bc0725b810663a40bf66dc62ae234d1f593d850bf", False)
    V2 = (2, "c372c6fc5dab8ed24436d6fcb6585f4d12ff4dd9ba5a94e9e7f466847194c959", False)
    V3 = (3, "c9b916e050fc3a91e086ee2b8ea6dc49d5ca6fe5dc70eb66422df07750f17cbe", False)
    V4 = (4, "7b6208391d017afd946df1f141590365c6c8f66d178eefdda04bf5f0ea257f72", False)
    V5 = (5, "b442540b23c2af9877d21bd0a993e9be041fc7970c6f92ea9703a0402a15fbd7", True)
    V6 = (6, "a4c96fea09f5a2f0b9dd7587208f2d85a7c51db65a6b53a283a3960d8460c24b", True)
    V7 = (7, "24a36dbdc049996010ac0bfe5a209967d9f23dc7f7915a7f979363eb9f1fedd5", True)
    V8 = (8, "4f49b0e27f0fd7c3e158ea8b64a6b3225de862aed4745483342ffbc789b60227", True)
    V9 = (9, "7aafc612011dbf95ff651fcc81d7dd503045184d02ed2342c75f7d4fc177285b", True)
    V10 = (10, "b3f1e7772a569b71650ce0c1c1486f4eb34395c8e16430a05ead76a56cd62432", True)
    V11 = (11, "2470b44be9e7ffc33ea3adbd3036dcd50dd0f72d298d21e03ca1d6832b6b4e2c", True)

    CURRENT = V11
    SDK_DEFAULT = V5

    def __init__(self, version: int, digest: str, served: bool) -> None:
        self._version = version
        self._digest = digest
        self._served = served

    @property
    def version(self) -> int:
        return self._version

    @property
    def digest(self) -> str:
        return self._digest

    @property
    def registry_digest(self) -> str:
        return self._digest

    @property
    def served(self) -> bool:
        return self._served

    @classmethod
    def from_version(cls, version: int) -> OneSayContractProtocol | None:
        if isinstance(version, bool) or not isinstance(version, int):
            return None
        return _PROTOCOL_BY_VERSION.get(version)

    @classmethod
    def from_digest(cls, digest: str) -> OneSayContractProtocol | None:
        return _PROTOCOL_BY_DIGEST.get(digest)


_PROTOCOL_BY_VERSION: Final[Mapping[int, OneSayContractProtocol]] = MappingProxyType(
    {proto.version: proto for proto in OneSayContractProtocol}
)
_PROTOCOL_BY_DIGEST: Final[Mapping[str, OneSayContractProtocol]] = MappingProxyType(
    {proto.digest: proto for proto in OneSayContractProtocol}
)


class OneSayErrorCode(str, Enum):
    """Canonical OneSay error codes."""

    http_status: int | None
    retryable: bool
    category: str

    def __new__(
        cls,
        wire_code: str,
        http_status: int | None,
        retryable: bool,
        category: str,
    ) -> OneSayErrorCode:
        obj = str.__new__(cls, wire_code)
        obj._value_ = wire_code
        obj.http_status = http_status
        obj.retryable = retryable
        obj.category = category
        return obj

    def __str__(self) -> str:
        return self.value

    @property
    def wire_code(self) -> str:
        return self.value

    @classmethod
    def from_wire_code(cls, code: str) -> OneSayErrorCode | None:
        return _ERROR_CODE_BY_WIRE.get(code)

    ACL_LIST_FULL = ("acl_list_full", 409, False, "resource")
    AGENT_BUSY = ("agent_busy", 409, True, "resource")
    AGENT_CONTROL_TIMEOUT = ("agent_control_timeout", 504, True, "task_provider")
    AGENT_CONTROL_UNSUPPORTED = ("agent_control_unsupported", 409, False, "resource")
    AGENT_EXECUTION_NOT_ACTIVE = ("agent_execution_not_active", 409, False, "resource")
    AGENT_OUTPUT_DISABLED = ("agent_output_disabled", 409, False, "resource")
    AGENT_PROFILE_BINDING_REQUIRES_REPUBLISH = ("agent_profile_binding_requires_republish", 409, False, "resource")
    AGENT_PROFILE_INVALID = ("agent_profile_invalid", 422, False, "validation")
    AGENT_PROFILE_VERSION_STALE = ("agent_profile_version_stale", 409, False, "resource")
    AGENT_VERBATIM_SPEECH_UNSUPPORTED = ("agent_verbatim_speech_unsupported", 409, False, "resource")
    APP_SESSION_CLOSED = ("app_session_closed", 409, False, "resource")
    APP_SESSION_EXPIRED = ("app_session_expired", 410, False, "resource")
    APP_SESSION_REVOKED = ("app_session_revoked", 403, False, "authorization")
    APPLICATION_INCOMPATIBLE = ("application_incompatible", 409, False, "resource")
    APPLICATION_REQUIREMENTS_MISSING = ("application_requirements_missing", 409, False, "resource")
    ARTIFACT_NOT_FOUND = ("artifact_not_found", 404, False, "resource")
    ARTIFACT_UNAVAILABLE = ("artifact_unavailable", 409, False, "resource")
    AUDIO_FORMAT_UNSUPPORTED = ("audio_format_unsupported", 415, False, "protocol")
    AUTHENTICATION_REQUIRED = ("authentication_required", 401, False, "authentication")
    AUTHORITY_REVISION_EXHAUSTED = ("authority_revision_exhausted", 409, False, "resource")
    BILLING_PRODUCT_UNAVAILABLE = ("billing_product_unavailable", 404, False, "resource")
    BILLING_PROVIDER_UNAVAILABLE = ("billing_provider_unavailable", 503, True, "task_provider")
    BILLING_REFUND_EXCEEDS_REMAINING = ("billing_refund_exceeds_remaining", 409, False, "resource")
    BOARD_NOT_ENABLED = ("board_not_enabled", 403, False, "authorization")
    BUDGET_EXCEEDED = ("budget_exceeded", 429, False, "quota_rate")
    CAPABILITY_AUTHORITY_UNAVAILABLE = ("capability_authority_unavailable", 503, True, "resource")
    CAPABILITY_EVIDENCE_INVALID = ("capability_evidence_invalid", 409, False, "resource")
    CAPABILITY_NOT_ENABLED = ("capability_not_enabled", 403, False, "resource")
    CAPABILITY_REGISTRY_MISMATCH = ("capability_registry_mismatch", 409, False, "protocol")
    CAPABILITY_REVISION_CONFLICT = ("capability_revision_conflict", 409, False, "resource")
    CAPACITY_BUSY = ("capacity_busy", 429, True, "quota_rate")
    CAPACITY_EXCEEDED = ("capacity_exceeded", 409, False, "resource")
    CATALOG_DRAFT_STALE = ("catalog_draft_stale", 409, False, "resource")
    CLIENT_AUDIO_CAPTURE_FAILED = ("client_audio_capture_failed", None, True, "client_esp32")
    CLIENT_BUFFER_OVERFLOW = ("client_buffer_overflow", None, False, "client_esp32")
    CLIENT_DEVICE_NOT_FOUND = ("client_device_not_found", None, False, "client_esp32")
    CLIENT_NETWORK_UNAVAILABLE = ("client_network_unavailable", None, True, "client_esp32")
    CLIENT_NO_MEMORY = ("client_no_memory", None, False, "client_esp32")
    CLIENT_PERMISSION_DENIED = ("client_permission_denied", None, False, "client_esp32")
    CONSENT_DENIED = ("consent_denied", 403, False, "agent")
    CONSENT_REQUEST_MISMATCH = ("consent_request_mismatch", 409, False, "agent")
    CONSENT_REQUIRED = ("consent_required", 409, False, "agent")
    CONTENT_BLOCKED = ("content_blocked", 422, False, "task_provider")
    CREDENTIAL_EXPIRED = ("credential_expired", 401, False, "authentication")
    CREDENTIAL_REVOKED = ("credential_revoked", 401, False, "authentication")
    DELEGATION_EXPIRED = ("delegation_expired", 410, False, "agent")
    DELEGATION_REQUIRED = ("delegation_required", 403, False, "agent")
    DELEGATION_REVOKED = ("delegation_revoked", 403, False, "agent")
    DELEGATION_SCOPE_EXCEEDED = ("delegation_scope_exceeded", 403, False, "agent")
    DEVICE_ALREADY_CLAIMED = ("device_already_claimed", 409, False, "resource")
    DEVICE_CAPABILITY_REPORT_MISSING = ("device_capability_report_missing", 409, False, "resource")
    DEVICE_CAPABILITY_REPORT_STALE = ("device_capability_report_stale", 409, False, "resource")
    DEVICE_CAPABILITY_UNAVAILABLE = ("device_capability_unavailable", 409, False, "resource")
    DEVICE_CONFIGURATION_INVALID = ("device_configuration_invalid", 422, False, "validation")
    DEVICE_CONFIGURATION_VERSION_STALE = ("device_configuration_version_stale", 409, False, "resource")
    DEVICE_REVOKED = ("device_revoked", 403, False, "authorization")
    FRAME_INVALID = ("frame_invalid", 400, False, "protocol")
    FRAME_TOO_LARGE = ("frame_too_large", 413, False, "protocol")
    GRANT_MISSING = ("grant_missing", 403, False, "authorization")
    HEARTBEAT_TIMEOUT = ("heartbeat_timeout", 408, True, "protocol")
    IDEMPOTENCY_CONFLICT = ("idempotency_conflict", 409, False, "request")
    MEMORY_BACKEND_UNAVAILABLE = ("memory_backend_unavailable", 422, False, "validation")
    MEMORY_CONFIG_INVALID = ("memory_config_invalid", 422, False, "validation")
    MEMORY_CONFIG_UNSUPPORTED = ("memory_config_unsupported", 422, False, "validation")
    MESSAGE_ID_CONFLICT = ("message_id_conflict", 409, False, "protocol")
    MESSAGE_INVALID = ("message_invalid", 400, False, "protocol")
    NO_ACTIVE_TURN = ("no_active_turn", 409, False, "resource")
    NO_SPEECH = ("no_speech", 422, False, "task_provider")
    OAUTH_CLIENT_NOT_ALLOWED = ("oauth_client_not_allowed", 403, False, "agent")
    OAUTH_RESOURCE_INVALID = ("oauth_resource_invalid", 401, False, "agent")
    ORDER_QUOTE_STALE = ("order_quote_stale", 409, False, "resource")
    ORDER_REVISION_STALE = ("order_revision_stale", 409, False, "resource")
    PAIRING_CODE_INVALID = ("pairing_code_invalid", 400, False, "validation")
    PAIRING_SESSION_EXPIRED = ("pairing_session_expired", 410, False, "resource")
    PARTICIPANT_LIMIT_REACHED = ("participant_limit_reached", 409, False, "resource")
    PRINCIPAL_SUSPENDED = ("principal_suspended", 403, False, "authorization")
    PROJECT_ENVIRONMENT_MISMATCH = ("project_environment_mismatch", 403, False, "authorization")
    PROTOCOL_SEQUENCE_CONFLICT = ("protocol_sequence_conflict", 409, False, "protocol")
    PROTOCOL_VERSION_UNSUPPORTED = ("protocol_version_unsupported", 400, False, "protocol")
    PROVIDER_AUTHENTICATION_FAILED = ("provider_authentication_failed", 502, False, "task_provider")
    PROVIDER_INVALID_RESPONSE = ("provider_invalid_response", 502, True, "task_provider")
    PROVIDER_RATE_LIMITED = ("provider_rate_limited", 503, True, "task_provider")
    PROVIDER_TIMEOUT = ("provider_timeout", 504, True, "task_provider")
    PROVIDER_UNAVAILABLE = ("provider_unavailable", 503, True, "task_provider")
    QUOTA_EXCEEDED = ("quota_exceeded", 429, False, "quota_rate")
    RATE_LIMITED = ("rate_limited", 429, True, "quota_rate")
    RESERVATION_FAILED = ("reservation_failed", 409, True, "quota_rate")
    RESOURCE_BUSY = ("resource_busy", None, True, "client_esp32")
    RESOURCE_NOT_FOUND = ("resource_not_found", 404, False, "resource")
    RESOURCE_OWNER_MISMATCH = ("resource_owner_mismatch", 403, False, "authorization")
    RESOURCE_STATE_INVALID = ("resource_state_invalid", 409, False, "resource")
    RESUME_STATE_EXPIRED = ("resume_state_expired", 410, False, "protocol")
    ROOM_CLOSED = ("room_closed", 409, False, "resource")
    SANDBOX_NOT_CONFIGURED = ("sandbox_not_configured", 503, False, "resource")
    SEQUENCE_GAP = ("sequence_gap", 409, True, "protocol")
    SERVICE_UNAVAILABLE = ("service_unavailable", 503, True, "resource")
    SIGNAL_NOT_FOUND = ("signal_not_found", 404, False, "resource")
    SOURCE_NOT_FOUND = ("source_not_found", 404, False, "resource")
    TASK_CANCELLED = ("task_cancelled", 409, False, "task_provider")
    TASK_INPUT_INVALID = ("task_input_invalid", 422, False, "validation")
    TASK_NOT_FOUND = ("task_not_found", 404, False, "resource")
    TASK_PROFILE_INPUT_UNSUPPORTED = ("task_profile_input_unsupported", 422, False, "validation")
    TASK_TIMEOUT = ("task_timeout", 504, True, "task_provider")
    TICKET_CONSUMED = ("ticket_consumed", 409, False, "authentication")
    TICKET_EXPIRED = ("ticket_expired", 401, False, "authentication")
    TICKET_INVALID = ("ticket_invalid", 401, False, "authentication")
    TOKEN_AUDIENCE_INVALID = ("token_audience_invalid", 401, False, "authentication")
    TOKEN_EXPIRED = ("token_expired", 401, False, "authentication")
    TOKEN_INVALID = ("token_invalid", 401, False, "authentication")
    UNSUPPORTED_CONTENT = ("unsupported_content", 409, False, "request")
    USAGE_PIPELINE_UNAVAILABLE = ("usage_pipeline_unavailable", 503, True, "quota_rate")
    VISITOR_BUSY = ("visitor_busy", 429, False, "quota_rate")


_ERROR_CODE_BY_WIRE: Final[Mapping[str, OneSayErrorCode]] = MappingProxyType(
    {code.value: code for code in OneSayErrorCode}
)


class OneSayHttpMethod(str, Enum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"
    HEAD = "HEAD"
    OPTIONS = "OPTIONS"
    TRACE = "TRACE"

    def __str__(self) -> str:
        return self.value


class OneSayAuthMode(str, Enum):
    BEARER = "bearer"
    ANONYMOUS = "anonymous"
    DEVICE_SECRET = "device_secret"
    PROVISIONING_CODE = "provisioning_code"

    def __str__(self) -> str:
        return self.value


class OneSayIdempotencyMode(str, Enum):
    REQUIRED = "required"
    OPTIONAL = "optional"
    NONE = "none"

    def __str__(self) -> str:
        return self.value


class OneSayOperationId(str, Enum):
    """Canonical public OpenAPI operation identifiers."""

    ACCEPT_MERCHANT_ORDER = "acceptMerchantOrder"
    ACCEPT_ORGANIZATION_INVITATION = "acceptOrganizationInvitation"
    APPROVE_AGENT_SANDBOX_ACTION = "approveAgentSandboxAction"
    ARCHIVE_AGENT_DEFINITION = "archiveAgentDefinition"
    ARCHIVE_PROJECT = "archiveProject"
    AUTHORIZE_INTEGRATION_CONNECTION = "authorizeIntegrationConnection"
    CANCEL_MERCHANT_ORDER = "cancelMerchantOrder"
    CANCEL_TASK = "cancelTask"
    CLAIM_DEVICE_PAIRING_SESSION = "claimDevicePairingSession"
    CLEAR_AGENT_DEFINITION_BRAIN_SECRET = "clearAgentDefinitionBrainSecret"
    CLOSE_APP_SESSION = "closeAppSession"
    CLOSE_ROOM = "closeRoom"
    COMPLETE_MERCHANT_ORDER = "completeMerchantOrder"
    CREATE_AGENT_DEFINITION = "createAgentDefinition"
    CREATE_AGENT_EXECUTION = "createAgentExecution"
    CREATE_AGENT_SANDBOX_SESSION = "createAgentSandboxSession"
    CREATE_APP_SESSION = "createAppSession"
    CREATE_APPLICATION = "createApplication"
    CREATE_CALL_SUMMARY = "createCallSummary"
    CREATE_CATALOG = "createCatalog"
    CREATE_CONSENT_REQUEST = "createConsentRequest"
    CREATE_CONTEXT_SNAPSHOT = "createContextSnapshot"
    CREATE_CREDENTIAL = "createCredential"
    CREATE_DELEGATION = "createDelegation"
    CREATE_DEVICE = "createDevice"
    CREATE_DEVICE_PAIRING_SESSION = "createDevicePairingSession"
    CREATE_DEVICE_PROVISIONING_SESSION = "createDeviceProvisioningSession"
    CREATE_INTEGRATION_CONNECTION = "createIntegrationConnection"
    CREATE_MERCHANT_ORDER = "createMerchantOrder"
    CREATE_ORGANIZATION = "createOrganization"
    CREATE_ORGANIZATION_INVITATION = "createOrganizationInvitation"
    CREATE_ORGANIZATION_MEMBERSHIP = "createOrganizationMembership"
    CREATE_PROJECT = "createProject"
    CREATE_RTC_CONNECTION = "createRTCConnection"
    CREATE_REALTIME_CONNECTION = "createRealtimeConnection"
    CREATE_ROOM = "createRoom"
    CREATE_ROOM_INVITATION = "createRoomInvitation"
    CREATE_ROOM_INVITATION_CONNECTION = "createRoomInvitationConnection"
    CREATE_SOURCE = "createSource"
    CREATE_STANDING_DELEGATION = "createStandingDelegation"
    CREATE_TASK = "createTask"
    CREATE_VOICE_WIDGET = "createVoiceWidget"
    CREATE_VOICE_WIDGET_CALL = "createVoiceWidgetCall"
    CREATE_WEBHOOK_ENDPOINT = "createWebhookEndpoint"
    DECIDE_CONSENT_REQUEST = "decideConsentRequest"
    DELETE_WEBHOOK_ENDPOINT = "deleteWebhookEndpoint"
    DISABLE_INBOX = "disableInbox"
    DISABLE_WEBHOOK_ENDPOINT = "disableWebhookEndpoint"
    ENABLE_INBOX = "enableInbox"
    ENABLE_WEBHOOK_ENDPOINT = "enableWebhookEndpoint"
    END_RTC_PUBLICATION = "endRTCPublication"
    EVALUATE_APPLICATION_COMPATIBILITY = "evaluateApplicationCompatibility"
    EXCHANGE_DEVICE_ACCESS_TOKEN = "exchangeDeviceAccessToken"
    EXCHANGE_DEVICE_PROVISIONING_CODE = "exchangeDeviceProvisioningCode"
    GET_ACTION = "getAction"
    GET_AGENT_DEFINITION = "getAgentDefinition"
    GET_AGENT_EXECUTION = "getAgentExecution"
    GET_AGENT_SANDBOX_SESSION = "getAgentSandboxSession"
    GET_APP_SESSION = "getAppSession"
    GET_APP_SESSION_CAPABILITIES = "getAppSessionCapabilities"
    GET_APPLICATION = "getApplication"
    GET_APPLICATION_REQUIREMENTS = "getApplicationRequirements"
    GET_ARTIFACT = "getArtifact"
    GET_BILLING_BALANCE = "getBillingBalance"
    GET_BILLING_ORDER = "getBillingOrder"
    GET_CAPABILITY = "getCapability"
    GET_CATALOG = "getCatalog"
    GET_CONSENT_REQUEST = "getConsentRequest"
    GET_CONTEXT_SNAPSHOT = "getContextSnapshot"
    GET_CREDENTIAL = "getCredential"
    GET_CURRENT_CREDENTIAL = "getCurrentCredential"
    GET_CURRENT_USER = "getCurrentUser"
    GET_DELEGATION = "getDelegation"
    GET_DEVELOPER_LOG_TIMELINE = "getDeveloperLogTimeline"
    GET_DEVICE = "getDevice"
    GET_DEVICE_AGENT_CALL = "getDeviceAgentCall"
    GET_DEVICE_CONFIGURATION_OPTIONS = "getDeviceConfigurationOptions"
    GET_DEVICE_CONFIGURATION_OVERRIDES = "getDeviceConfigurationOverrides"
    GET_DEVICE_FLASH_CONFIGURATION = "getDeviceFlashConfiguration"
    GET_EFFECTIVE_DEVICE_CONFIGURATION = "getEffectiveDeviceConfiguration"
    GET_ENVIRONMENT_DEVICE_CONFIGURATION = "getEnvironmentDeviceConfiguration"
    GET_INTEGRATION_CONNECTION = "getIntegrationConnection"
    GET_MERCHANT_ORDER = "getMerchantOrder"
    GET_ORGANIZATION = "getOrganization"
    GET_ORGANIZATION_DEVICE_CONFIGURATION = "getOrganizationDeviceConfiguration"
    GET_OWN_DEVICE_CONFIGURATION = "getOwnDeviceConfiguration"
    GET_PAY_ORDER = "getPayOrder"
    GET_PROJECT = "getProject"
    GET_PROJECT_DEVICE_CONFIGURATION = "getProjectDeviceConfiguration"
    GET_PUBLISHED_CATALOG = "getPublishedCatalog"
    GET_RTC_CONNECTION = "getRTCConnection"
    GET_RTC_CONNECTION_PRESENCE = "getRTCConnectionPresence"
    GET_RTC_MEDIA_KEYS = "getRTCMediaKeys"
    GET_REALTIME_CAPABILITIES = "getRealtimeCapabilities"
    GET_ROOM = "getRoom"
    GET_SOURCE = "getSource"
    GET_TASK = "getTask"
    GET_USAGE_SUMMARY = "getUsageSummary"
    GET_VOICE_WIDGET = "getVoiceWidget"
    GET_VOICE_WIDGET_PUBLIC_CONFIG = "getVoiceWidgetPublicConfig"
    GET_WEBHOOK_ENDPOINT = "getWebhookEndpoint"
    GRANT_AGENT_CALL_VISITOR_CONTENT_CONSENT = "grantAgentCallVisitorContentConsent"
    GRANT_VISITOR_CONTENT_CONSENT = "grantVisitorContentConsent"
    JOIN_AGENT_CALL = "joinAgentCall"
    LIST_ACTIONS = "listActions"
    LIST_AGENT_DEFINITION_VERSIONS = "listAgentDefinitionVersions"
    LIST_AGENT_DEFINITIONS = "listAgentDefinitions"
    LIST_APPLICATIONS = "listApplications"
    LIST_ARTIFACTS = "listArtifacts"
    LIST_BILLING_DOCUMENTS = "listBillingDocuments"
    LIST_BILLING_ORDERS = "listBillingOrders"
    LIST_BILLING_PRODUCTS = "listBillingProducts"
    LIST_CAPABILITIES = "listCapabilities"
    LIST_CATALOGS = "listCatalogs"
    LIST_CREDENTIALS = "listCredentials"
    LIST_DELEGATIONS = "listDelegations"
    LIST_DEVELOPER_LOGS = "listDeveloperLogs"
    LIST_DEVICES = "listDevices"
    LIST_INBOX_BINDINGS = "listInboxBindings"
    LIST_INTEGRATION_CONNECTIONS = "listIntegrationConnections"
    LIST_MERCHANT_ORDERS = "listMerchantOrders"
    LIST_MY_DEVICES = "listMyDevices"
    LIST_ORGANIZATION_INVITATIONS = "listOrganizationInvitations"
    LIST_ORGANIZATION_MEMBERSHIPS = "listOrganizationMemberships"
    LIST_ORGANIZATIONS = "listOrganizations"
    LIST_PROJECT_ENVIRONMENTS = "listProjectEnvironments"
    LIST_PROJECTS = "listProjects"
    LIST_ROOM_PARTICIPANTS = "listRoomParticipants"
    LIST_ROOM_SIGNALS = "listRoomSignals"
    LIST_ROOMS = "listRooms"
    LIST_SOURCES = "listSources"
    LIST_STANDING_DELEGATIONS = "listStandingDelegations"
    LIST_TASKS = "listTasks"
    LIST_USAGE_EVENTS = "listUsageEvents"
    LIST_VOICE_WIDGET_USAGE_EVENTS = "listVoiceWidgetUsageEvents"
    LIST_VOICE_WIDGETS = "listVoiceWidgets"
    LIST_WEBHOOK_ENDPOINTS = "listWebhookEndpoints"
    LOOKUP_DEVICE_PAIRING_SESSION = "lookupDevicePairingSession"
    MARK_MERCHANT_ORDER_READY = "markMerchantOrderReady"
    OPEN_PAY_ORDER = "openPayOrder"
    POLL_DEVICE_PAIRING_SESSION = "pollDevicePairingSession"
    PUBLISH_CATALOG = "publishCatalog"
    PUBLISH_DEVICE_CAPABILITIES = "publishDeviceCapabilities"
    PUBLISH_DEVICE_RPC_METHODS = "publishDeviceRPCMethods"
    PUBLISH_VOICE_WIDGET = "publishVoiceWidget"
    QUOTE_MERCHANT_ORDER = "quoteMerchantOrder"
    REGISTER_AGENT_CALL_APPLICATION = "registerAgentCallApplication"
    REPLACE_APPLICATION_REQUIREMENTS = "replaceApplicationRequirements"
    REPLACE_CATALOG_DRAFT = "replaceCatalogDraft"
    REPLACE_DEVICE_CONFIGURATION_OVERRIDES = "replaceDeviceConfigurationOverrides"
    REPLACE_ENVIRONMENT_DEVICE_CONFIGURATION = "replaceEnvironmentDeviceConfiguration"
    REPLACE_MERCHANT_ORDER_LINES = "replaceMerchantOrderLines"
    REPLACE_ORGANIZATION_DEVICE_CONFIGURATION = "replaceOrganizationDeviceConfiguration"
    REPLACE_PROJECT_DEVICE_CONFIGURATION = "replaceProjectDeviceConfiguration"
    REQUEST_MERCHANT_ORDER_PAYMENT = "requestMerchantOrderPayment"
    RESUME_REALTIME_CONNECTION = "resumeRealtimeConnection"
    RETAIN_CALL_CONTENT = "retainCallContent"
    REVOKE_AGENT_CALL_APPLICATION = "revokeAgentCallApplication"
    REVOKE_APP_SESSION = "revokeAppSession"
    REVOKE_APPLICATION = "revokeApplication"
    REVOKE_CREDENTIAL = "revokeCredential"
    REVOKE_DELEGATION = "revokeDelegation"
    REVOKE_DEVICE = "revokeDevice"
    REVOKE_INTEGRATION_CONNECTION = "revokeIntegrationConnection"
    REVOKE_ORGANIZATION_INVITATION = "revokeOrganizationInvitation"
    REVOKE_RTC_CONNECTION = "revokeRTCConnection"
    REVOKE_ROOM_INVITATION = "revokeRoomInvitation"
    REVOKE_STANDING_DELEGATION = "revokeStandingDelegation"
    REVOKE_VOICE_WIDGET = "revokeVoiceWidget"
    ROTATE_CREDENTIAL = "rotateCredential"
    ROTATE_DEVICE_CREDENTIAL = "rotateDeviceCredential"
    ROTATE_INBOX_CREDENTIALS = "rotateInboxCredentials"
    ROTATE_WEBHOOK_ENDPOINT_SECRET = "rotateWebhookEndpointSecret"
    SAY_AGENT_EXECUTION = "sayAgentExecution"
    SET_AGENT_DEFINITION_BRAIN_SECRET = "setAgentDefinitionBrainSecret"
    SET_CATALOG_AVAILABILITY = "setCatalogAvailability"
    START_AGENT_CALL = "startAgentCall"
    START_DEVICE_AGENT_CALL = "startDeviceAgentCall"
    STOP_AGENT_EXECUTION = "stopAgentExecution"
    STOP_AGENT_SANDBOX_SESSION = "stopAgentSandboxSession"
    SUBMIT_MERCHANT_ORDER = "submitMerchantOrder"
    UPDATE_AGENT_DEFINITION = "updateAgentDefinition"
    UPDATE_APPLICATION = "updateApplication"
    UPDATE_CURRENT_USER = "updateCurrentUser"
    UPDATE_DEVICE = "updateDevice"
    UPDATE_ORGANIZATION = "updateOrganization"
    UPDATE_PROJECT = "updateProject"
    UPDATE_VOICE_WIDGET = "updateVoiceWidget"
    UPDATE_WEBHOOK_ENDPOINT = "updateWebhookEndpoint"
    UPGRADE_ORGANIZATION_TO_ENTERPRISE = "upgradeOrganizationToEnterprise"
    WITHDRAW_AGENT_CALL_VISITOR_CONTENT_CONSENT = "withdrawAgentCallVisitorContentConsent"
    WITHDRAW_CALL_CONTENT = "withdrawCallContent"
    WITHDRAW_VISITOR_CONTENT_CONSENT = "withdrawVisitorContentConsent"

    def __str__(self) -> str:
        return self.value

    @property
    def spec(self) -> OperationSpec:
        return OPERATIONS[self]

    @classmethod
    def from_wire_id(cls, wire_id: str) -> OneSayOperationId | None:
        return _OPERATION_ID_BY_WIRE.get(wire_id)


_OPERATION_ID_BY_WIRE: Final[Mapping[str, OneSayOperationId]] = MappingProxyType(
    {op_id.value: op_id for op_id in OneSayOperationId}
)


@dataclass(frozen=True, slots=True)
class OperationSpec:
    """Immutable descriptor for a canonical OneSay public OpenAPI operation."""

    operation_id: OneSayOperationId
    method: OneSayHttpMethod
    path: str
    auth: OneSayAuthMode
    idempotency: OneSayIdempotencyMode
    minimum_protocol: int
    admits_registry_digest: bool
    is_device_principal: bool
    has_request_body: bool
    path_params: tuple[str, ...]
    query_params: tuple[str, ...]
    summary: str


OPERATIONS: Final[Mapping[OneSayOperationId, OperationSpec]] = MappingProxyType(
    {
        OneSayOperationId.ACCEPT_MERCHANT_ORDER: OperationSpec(
            operation_id=OneSayOperationId.ACCEPT_MERCHANT_ORDER,
            method=OneSayHttpMethod.POST,
            path="/v1/merchant-orders/{merchant_order_id}/accept",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("merchant_order_id",),
            query_params=(),
            summary="Accept a Merchant Order",
        ),
        OneSayOperationId.ACCEPT_ORGANIZATION_INVITATION: OperationSpec(
            operation_id=OneSayOperationId.ACCEPT_ORGANIZATION_INVITATION,
            method=OneSayHttpMethod.POST,
            path="/v1/organization-invitations/accept",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Accept a member invitation as the signed-in user",
        ),
        OneSayOperationId.APPROVE_AGENT_SANDBOX_ACTION: OperationSpec(
            operation_id=OneSayOperationId.APPROVE_AGENT_SANDBOX_ACTION,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/agent-sandbox-sessions/{agent_sandbox_session_id}/actions",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=2,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id", "agent_sandbox_session_id"),
            query_params=(),
            summary="Approve Agent sandbox action",
        ),
        OneSayOperationId.ARCHIVE_AGENT_DEFINITION: OperationSpec(
            operation_id=OneSayOperationId.ARCHIVE_AGENT_DEFINITION,
            method=OneSayHttpMethod.POST,
            path="/v1/agent-definitions/{agent_definition_id}/archive",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("agent_definition_id",),
            query_params=(),
            summary="Archive an Agent Definition",
        ),
        OneSayOperationId.ARCHIVE_PROJECT: OperationSpec(
            operation_id=OneSayOperationId.ARCHIVE_PROJECT,
            method=OneSayHttpMethod.POST,
            path="/v1/projects/{project_id}/archive",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("project_id",),
            query_params=(),
            summary="Draft archiveProject",
        ),
        OneSayOperationId.AUTHORIZE_INTEGRATION_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.AUTHORIZE_INTEGRATION_CONNECTION,
            method=OneSayHttpMethod.POST,
            path="/v1/integration-connections/{integration_connection_id}/authorize",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("integration_connection_id",),
            query_params=(),
            summary="Complete a pending integration connection with the provider's authorization code",
        ),
        OneSayOperationId.CANCEL_MERCHANT_ORDER: OperationSpec(
            operation_id=OneSayOperationId.CANCEL_MERCHANT_ORDER,
            method=OneSayHttpMethod.POST,
            path="/v1/merchant-orders/{merchant_order_id}/cancel",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("merchant_order_id",),
            query_params=(),
            summary="Cancel a Merchant Order",
        ),
        OneSayOperationId.CANCEL_TASK: OperationSpec(
            operation_id=OneSayOperationId.CANCEL_TASK,
            method=OneSayHttpMethod.POST,
            path="/v1/tasks/{task_id}/cancel",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("task_id",),
            query_params=(),
            summary="Cancel one non-terminal Task",
        ),
        OneSayOperationId.CLAIM_DEVICE_PAIRING_SESSION: OperationSpec(
            operation_id=OneSayOperationId.CLAIM_DEVICE_PAIRING_SESSION,
            method=OneSayHttpMethod.POST,
            path="/v1/device-pairings/claim",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=7,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Claim a pending device pairing session",
        ),
        OneSayOperationId.CLEAR_AGENT_DEFINITION_BRAIN_SECRET: OperationSpec(
            operation_id=OneSayOperationId.CLEAR_AGENT_DEFINITION_BRAIN_SECRET,
            method=OneSayHttpMethod.DELETE,
            path="/v1/agent-definitions/{agent_definition_id}/brain-secret",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("agent_definition_id",),
            query_params=(),
            summary="Clear Agent Definition brain secret",
        ),
        OneSayOperationId.CLOSE_APP_SESSION: OperationSpec(
            operation_id=OneSayOperationId.CLOSE_APP_SESSION,
            method=OneSayHttpMethod.POST,
            path="/v1/app-sessions/{app_session_id}/close",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("app_session_id",),
            query_params=(),
            summary="closeAppSession",
        ),
        OneSayOperationId.CLOSE_ROOM: OperationSpec(
            operation_id=OneSayOperationId.CLOSE_ROOM,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/close",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id",),
            query_params=(),
            summary="Close a Room and terminalize its realtime children",
        ),
        OneSayOperationId.COMPLETE_MERCHANT_ORDER: OperationSpec(
            operation_id=OneSayOperationId.COMPLETE_MERCHANT_ORDER,
            method=OneSayHttpMethod.POST,
            path="/v1/merchant-orders/{merchant_order_id}/complete",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("merchant_order_id",),
            query_params=(),
            summary="Complete a Merchant Order",
        ),
        OneSayOperationId.CREATE_AGENT_DEFINITION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_AGENT_DEFINITION,
            method=OneSayHttpMethod.POST,
            path="/v1/agent-definitions",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create an Agent Definition",
        ),
        OneSayOperationId.CREATE_AGENT_EXECUTION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_AGENT_EXECUTION,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/agent-executions",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id",),
            query_params=(),
            summary="Create explicit Agent execution",
        ),
        OneSayOperationId.CREATE_AGENT_SANDBOX_SESSION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_AGENT_SANDBOX_SESSION,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/agent-sandbox-sessions",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=2,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id",),
            query_params=(),
            summary="Start Agent sandbox session",
        ),
        OneSayOperationId.CREATE_APP_SESSION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_APP_SESSION,
            method=OneSayHttpMethod.POST,
            path="/v1/app-sessions",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="createAppSession",
        ),
        OneSayOperationId.CREATE_APPLICATION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_APPLICATION,
            method=OneSayHttpMethod.POST,
            path="/v1/applications",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create a Project-owned Application",
        ),
        OneSayOperationId.CREATE_CALL_SUMMARY: OperationSpec(
            operation_id=OneSayOperationId.CREATE_CALL_SUMMARY,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/agent-executions/{agent_execution_id}/summary",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=2,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id", "agent_execution_id"),
            query_params=(),
            summary="Create call summary",
        ),
        OneSayOperationId.CREATE_CATALOG: OperationSpec(
            operation_id=OneSayOperationId.CREATE_CATALOG,
            method=OneSayHttpMethod.POST,
            path="/v1/catalogs",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create a Catalog",
        ),
        OneSayOperationId.CREATE_CONSENT_REQUEST: OperationSpec(
            operation_id=OneSayOperationId.CREATE_CONSENT_REQUEST,
            method=OneSayHttpMethod.POST,
            path="/v1/consent-requests",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="createConsentRequest",
        ),
        OneSayOperationId.CREATE_CONTEXT_SNAPSHOT: OperationSpec(
            operation_id=OneSayOperationId.CREATE_CONTEXT_SNAPSHOT,
            method=OneSayHttpMethod.POST,
            path="/v1/context-snapshots",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create bounded immutable private context in one Project Environment",
        ),
        OneSayOperationId.CREATE_CREDENTIAL: OperationSpec(
            operation_id=OneSayOperationId.CREATE_CREDENTIAL,
            method=OneSayHttpMethod.POST,
            path="/v1/credentials",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create a Service Principal credential",
        ),
        OneSayOperationId.CREATE_DELEGATION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_DELEGATION,
            method=OneSayHttpMethod.POST,
            path="/v1/delegations",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="createDelegation",
        ),
        OneSayOperationId.CREATE_DEVICE: OperationSpec(
            operation_id=OneSayOperationId.CREATE_DEVICE,
            method=OneSayHttpMethod.POST,
            path="/v1/devices",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Draft createDevice",
        ),
        OneSayOperationId.CREATE_DEVICE_PAIRING_SESSION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_DEVICE_PAIRING_SESSION,
            method=OneSayHttpMethod.POST,
            path="/v1/device-pairings",
            auth=OneSayAuthMode.ANONYMOUS,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=7,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Start a device pairing session",
        ),
        OneSayOperationId.CREATE_DEVICE_PROVISIONING_SESSION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_DEVICE_PROVISIONING_SESSION,
            method=OneSayHttpMethod.POST,
            path="/v1/devices/{device_id}/provisioning-sessions",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("device_id",),
            query_params=(),
            summary="Draft createDeviceProvisioningSession",
        ),
        OneSayOperationId.CREATE_INTEGRATION_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_INTEGRATION_CONNECTION,
            method=OneSayHttpMethod.POST,
            path="/v1/integration-connections",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Start an integration connection to a provider",
        ),
        OneSayOperationId.CREATE_MERCHANT_ORDER: OperationSpec(
            operation_id=OneSayOperationId.CREATE_MERCHANT_ORDER,
            method=OneSayHttpMethod.POST,
            path="/v1/merchant-orders",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create a Merchant Order",
        ),
        OneSayOperationId.CREATE_ORGANIZATION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_ORGANIZATION,
            method=OneSayHttpMethod.POST,
            path="/v1/organizations",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Draft createOrganization",
        ),
        OneSayOperationId.CREATE_ORGANIZATION_INVITATION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_ORGANIZATION_INVITATION,
            method=OneSayHttpMethod.POST,
            path="/v1/organizations/{organization_id}/invitations",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("organization_id",),
            query_params=(),
            summary="Invite a member to an enterprise Organization",
        ),
        OneSayOperationId.CREATE_ORGANIZATION_MEMBERSHIP: OperationSpec(
            operation_id=OneSayOperationId.CREATE_ORGANIZATION_MEMBERSHIP,
            method=OneSayHttpMethod.POST,
            path="/v1/organizations/{organization_id}/memberships",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("organization_id",),
            query_params=(),
            summary="Draft createOrganizationMembership",
        ),
        OneSayOperationId.CREATE_PROJECT: OperationSpec(
            operation_id=OneSayOperationId.CREATE_PROJECT,
            method=OneSayHttpMethod.POST,
            path="/v1/projects",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Draft createProject",
        ),
        OneSayOperationId.CREATE_RTC_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_RTC_CONNECTION,
            method=OneSayHttpMethod.POST,
            path="/v1/rtc/connections",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="create RTC connection",
        ),
        OneSayOperationId.CREATE_REALTIME_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_REALTIME_CONNECTION,
            method=OneSayHttpMethod.POST,
            path="/v1/realtime/connections",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create a short-lived single-use Realtime connection ticket",
        ),
        OneSayOperationId.CREATE_ROOM: OperationSpec(
            operation_id=OneSayOperationId.CREATE_ROOM,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create a Room",
        ),
        OneSayOperationId.CREATE_ROOM_INVITATION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_ROOM_INVITATION,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/invitations",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id",),
            query_params=(),
            summary="Invite guests to a Room by a revocable join link",
        ),
        OneSayOperationId.CREATE_ROOM_INVITATION_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_ROOM_INVITATION_CONNECTION,
            method=OneSayHttpMethod.POST,
            path="/v1/room-invitations/connections",
            auth=OneSayAuthMode.ANONYMOUS,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Join a Room as a guest by an invitation",
        ),
        OneSayOperationId.CREATE_SOURCE: OperationSpec(
            operation_id=OneSayOperationId.CREATE_SOURCE,
            method=OneSayHttpMethod.POST,
            path="/v1/sources",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Register a semantic signal origin in one Project Environment",
        ),
        OneSayOperationId.CREATE_STANDING_DELEGATION: OperationSpec(
            operation_id=OneSayOperationId.CREATE_STANDING_DELEGATION,
            method=OneSayHttpMethod.POST,
            path="/v1/devices/{device_id}/standing-delegations",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("device_id",),
            query_params=(),
            summary="createStandingDelegation",
        ),
        OneSayOperationId.CREATE_TASK: OperationSpec(
            operation_id=OneSayOperationId.CREATE_TASK,
            method=OneSayHttpMethod.POST,
            path="/v1/tasks",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create a bounded dictation Task from typed inputs",
        ),
        OneSayOperationId.CREATE_VOICE_WIDGET: OperationSpec(
            operation_id=OneSayOperationId.CREATE_VOICE_WIDGET,
            method=OneSayHttpMethod.POST,
            path="/v1/voice-widgets",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create a Voice Widget",
        ),
        OneSayOperationId.CREATE_VOICE_WIDGET_CALL: OperationSpec(
            operation_id=OneSayOperationId.CREATE_VOICE_WIDGET_CALL,
            method=OneSayHttpMethod.POST,
            path="/v1/voice-widgets/{voice_widget_id}/calls",
            auth=OneSayAuthMode.ANONYMOUS,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("voice_widget_id",),
            query_params=(),
            summary="Start a call from a Voice Widget",
        ),
        OneSayOperationId.CREATE_WEBHOOK_ENDPOINT: OperationSpec(
            operation_id=OneSayOperationId.CREATE_WEBHOOK_ENDPOINT,
            method=OneSayHttpMethod.POST,
            path="/v1/webhook-endpoints",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Create a webhook endpoint",
        ),
        OneSayOperationId.DECIDE_CONSENT_REQUEST: OperationSpec(
            operation_id=OneSayOperationId.DECIDE_CONSENT_REQUEST,
            method=OneSayHttpMethod.POST,
            path="/v1/consent-requests/{consent_request_id}/decision",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("consent_request_id",),
            query_params=(),
            summary="decideConsentRequest",
        ),
        OneSayOperationId.DELETE_WEBHOOK_ENDPOINT: OperationSpec(
            operation_id=OneSayOperationId.DELETE_WEBHOOK_ENDPOINT,
            method=OneSayHttpMethod.DELETE,
            path="/v1/webhook-endpoints/{webhook_endpoint_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("webhook_endpoint_id",),
            query_params=(),
            summary="Delete a webhook endpoint",
        ),
        OneSayOperationId.DISABLE_INBOX: OperationSpec(
            operation_id=OneSayOperationId.DISABLE_INBOX,
            method=OneSayHttpMethod.POST,
            path="/v1/inbox/disable",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=2,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Disable Inbox",
        ),
        OneSayOperationId.DISABLE_WEBHOOK_ENDPOINT: OperationSpec(
            operation_id=OneSayOperationId.DISABLE_WEBHOOK_ENDPOINT,
            method=OneSayHttpMethod.POST,
            path="/v1/webhook-endpoints/{webhook_endpoint_id}/disable",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("webhook_endpoint_id",),
            query_params=(),
            summary="Disable a webhook endpoint",
        ),
        OneSayOperationId.ENABLE_INBOX: OperationSpec(
            operation_id=OneSayOperationId.ENABLE_INBOX,
            method=OneSayHttpMethod.POST,
            path="/v1/inbox/enable",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=2,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Enable Inbox",
        ),
        OneSayOperationId.ENABLE_WEBHOOK_ENDPOINT: OperationSpec(
            operation_id=OneSayOperationId.ENABLE_WEBHOOK_ENDPOINT,
            method=OneSayHttpMethod.POST,
            path="/v1/webhook-endpoints/{webhook_endpoint_id}/enable",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("webhook_endpoint_id",),
            query_params=(),
            summary="Enable a webhook endpoint",
        ),
        OneSayOperationId.END_RTC_PUBLICATION: OperationSpec(
            operation_id=OneSayOperationId.END_RTC_PUBLICATION,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/rtc/publications/{publication_id}/end",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id", "publication_id"),
            query_params=(),
            summary="request RTC publication end",
        ),
        OneSayOperationId.EVALUATE_APPLICATION_COMPATIBILITY: OperationSpec(
            operation_id=OneSayOperationId.EVALUATE_APPLICATION_COMPATIBILITY,
            method=OneSayHttpMethod.GET,
            path="/v1/applications/{application_id}/compatibility",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("application_id",),
            query_params=("device_id", "environment_id", "expected_requirement_revision"),
            summary="evaluateApplicationCompatibility",
        ),
        OneSayOperationId.EXCHANGE_DEVICE_ACCESS_TOKEN: OperationSpec(
            operation_id=OneSayOperationId.EXCHANGE_DEVICE_ACCESS_TOKEN,
            method=OneSayHttpMethod.POST,
            path="/v1/device-access-tokens",
            auth=OneSayAuthMode.DEVICE_SECRET,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=True,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Exchange a Device secret for a short-lived Control API access token",
        ),
        OneSayOperationId.EXCHANGE_DEVICE_PROVISIONING_CODE: OperationSpec(
            operation_id=OneSayOperationId.EXCHANGE_DEVICE_PROVISIONING_CODE,
            method=OneSayHttpMethod.POST,
            path="/v1/device-provisioning/exchange",
            auth=OneSayAuthMode.PROVISIONING_CODE,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=True,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Draft exchangeDeviceProvisioningCode",
        ),
        OneSayOperationId.GET_ACTION: OperationSpec(
            operation_id=OneSayOperationId.GET_ACTION,
            method=OneSayHttpMethod.GET,
            path="/v1/actions/{action_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("action_id",),
            query_params=(),
            summary="Get a canonical action available to the principal",
        ),
        OneSayOperationId.GET_AGENT_DEFINITION: OperationSpec(
            operation_id=OneSayOperationId.GET_AGENT_DEFINITION,
            method=OneSayHttpMethod.GET,
            path="/v1/agent-definitions/{agent_definition_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("agent_definition_id",),
            query_params=(),
            summary="Get an Agent Definition",
        ),
        OneSayOperationId.GET_AGENT_EXECUTION: OperationSpec(
            operation_id=OneSayOperationId.GET_AGENT_EXECUTION,
            method=OneSayHttpMethod.GET,
            path="/v1/rooms/{room_id}/agent-executions/{agent_execution_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("room_id", "agent_execution_id"),
            query_params=(),
            summary="Read Agent execution",
        ),
        OneSayOperationId.GET_AGENT_SANDBOX_SESSION: OperationSpec(
            operation_id=OneSayOperationId.GET_AGENT_SANDBOX_SESSION,
            method=OneSayHttpMethod.GET,
            path="/v1/rooms/{room_id}/agent-sandbox-sessions/{agent_sandbox_session_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("room_id", "agent_sandbox_session_id"),
            query_params=(),
            summary="Read Agent sandbox session",
        ),
        OneSayOperationId.GET_APP_SESSION: OperationSpec(
            operation_id=OneSayOperationId.GET_APP_SESSION,
            method=OneSayHttpMethod.GET,
            path="/v1/app-sessions/{app_session_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("app_session_id",),
            query_params=(),
            summary="getAppSession",
        ),
        OneSayOperationId.GET_APP_SESSION_CAPABILITIES: OperationSpec(
            operation_id=OneSayOperationId.GET_APP_SESSION_CAPABILITIES,
            method=OneSayHttpMethod.GET,
            path="/v1/app-sessions/{app_session_id}/capabilities",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("app_session_id",),
            query_params=(),
            summary="getAppSessionCapabilities",
        ),
        OneSayOperationId.GET_APPLICATION: OperationSpec(
            operation_id=OneSayOperationId.GET_APPLICATION,
            method=OneSayHttpMethod.GET,
            path="/v1/applications/{application_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("application_id",),
            query_params=(),
            summary="Get an Application",
        ),
        OneSayOperationId.GET_APPLICATION_REQUIREMENTS: OperationSpec(
            operation_id=OneSayOperationId.GET_APPLICATION_REQUIREMENTS,
            method=OneSayHttpMethod.GET,
            path="/v1/applications/{application_id}/requirements",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("application_id",),
            query_params=(),
            summary="getApplicationRequirements",
        ),
        OneSayOperationId.GET_ARTIFACT: OperationSpec(
            operation_id=OneSayOperationId.GET_ARTIFACT,
            method=OneSayHttpMethod.GET,
            path="/v1/artifacts/{artifact_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=2,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("artifact_id",),
            query_params=(),
            summary="Read call artifact",
        ),
        OneSayOperationId.GET_BILLING_BALANCE: OperationSpec(
            operation_id=OneSayOperationId.GET_BILLING_BALANCE,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations/{organization_id}/billing/balance",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("organization_id",),
            query_params=(),
            summary="Get the Organization's billing balance",
        ),
        OneSayOperationId.GET_BILLING_ORDER: OperationSpec(
            operation_id=OneSayOperationId.GET_BILLING_ORDER,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations/{organization_id}/billing/orders/{order_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("organization_id", "order_id"),
            query_params=(),
            summary="Get one of the Organization's billing orders",
        ),
        OneSayOperationId.GET_CAPABILITY: OperationSpec(
            operation_id=OneSayOperationId.GET_CAPABILITY,
            method=OneSayHttpMethod.GET,
            path="/v1/capabilities/{capability_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("capability_id",),
            query_params=(),
            summary="Get a canonical capability",
        ),
        OneSayOperationId.GET_CATALOG: OperationSpec(
            operation_id=OneSayOperationId.GET_CATALOG,
            method=OneSayHttpMethod.GET,
            path="/v1/catalogs/{catalog_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("catalog_id",),
            query_params=(),
            summary="Get a Catalog",
        ),
        OneSayOperationId.GET_CONSENT_REQUEST: OperationSpec(
            operation_id=OneSayOperationId.GET_CONSENT_REQUEST,
            method=OneSayHttpMethod.GET,
            path="/v1/consent-requests/{consent_request_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("consent_request_id",),
            query_params=(),
            summary="getConsentRequest",
        ),
        OneSayOperationId.GET_CONTEXT_SNAPSHOT: OperationSpec(
            operation_id=OneSayOperationId.GET_CONTEXT_SNAPSHOT,
            method=OneSayHttpMethod.GET,
            path="/v1/context-snapshots/{context_snapshot_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("context_snapshot_id",),
            query_params=(),
            summary="Read independently authorized immutable context",
        ),
        OneSayOperationId.GET_CREDENTIAL: OperationSpec(
            operation_id=OneSayOperationId.GET_CREDENTIAL,
            method=OneSayHttpMethod.GET,
            path="/v1/credentials/{credential_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("credential_id",),
            query_params=(),
            summary="Get Service Principal credential metadata",
        ),
        OneSayOperationId.GET_CURRENT_CREDENTIAL: OperationSpec(
            operation_id=OneSayOperationId.GET_CURRENT_CREDENTIAL,
            method=OneSayHttpMethod.GET,
            path="/v1/me/credential",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=(),
            summary="Get the presenting API key's own credential",
        ),
        OneSayOperationId.GET_CURRENT_USER: OperationSpec(
            operation_id=OneSayOperationId.GET_CURRENT_USER,
            method=OneSayHttpMethod.GET,
            path="/v1/me",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=(),
            summary="Get the signed-in user",
        ),
        OneSayOperationId.GET_DELEGATION: OperationSpec(
            operation_id=OneSayOperationId.GET_DELEGATION,
            method=OneSayHttpMethod.GET,
            path="/v1/delegations/{delegation_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("delegation_id",),
            query_params=(),
            summary="getDelegation",
        ),
        OneSayOperationId.GET_DEVELOPER_LOG_TIMELINE: OperationSpec(
            operation_id=OneSayOperationId.GET_DEVELOPER_LOG_TIMELINE,
            method=OneSayHttpMethod.GET,
            path="/v1/logs/{request_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("request_id",),
            query_params=(),
            summary="Get the safe Developer Log timeline for one request",
        ),
        OneSayOperationId.GET_DEVICE: OperationSpec(
            operation_id=OneSayOperationId.GET_DEVICE,
            method=OneSayHttpMethod.GET,
            path="/v1/devices/{device_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("device_id",),
            query_params=(),
            summary="Draft getDevice",
        ),
        OneSayOperationId.GET_DEVICE_AGENT_CALL: OperationSpec(
            operation_id=OneSayOperationId.GET_DEVICE_AGENT_CALL,
            method=OneSayHttpMethod.GET,
            path="/v1/devices/{device_id}/agent-calls",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=True,
            has_request_body=False,
            path_params=("device_id",),
            query_params=(),
            summary="Read a Device's Agent call",
        ),
        OneSayOperationId.GET_DEVICE_CONFIGURATION_OPTIONS: OperationSpec(
            operation_id=OneSayOperationId.GET_DEVICE_CONFIGURATION_OPTIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/device-configuration/options",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("environment_id", "project_id"),
            summary="Get the Device Configuration Options",
        ),
        OneSayOperationId.GET_DEVICE_CONFIGURATION_OVERRIDES: OperationSpec(
            operation_id=OneSayOperationId.GET_DEVICE_CONFIGURATION_OVERRIDES,
            method=OneSayHttpMethod.GET,
            path="/v1/devices/{device_id}/device-configuration",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("device_id",),
            query_params=(),
            summary="Get a Device's Configuration Overrides",
        ),
        OneSayOperationId.GET_DEVICE_FLASH_CONFIGURATION: OperationSpec(
            operation_id=OneSayOperationId.GET_DEVICE_FLASH_CONFIGURATION,
            method=OneSayHttpMethod.GET,
            path="/v1/devices/{device_id}/flash-configuration",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("device_id",),
            query_params=("board", "nvs_layout"),
            summary="Get a Device's Flash Configuration",
        ),
        OneSayOperationId.GET_EFFECTIVE_DEVICE_CONFIGURATION: OperationSpec(
            operation_id=OneSayOperationId.GET_EFFECTIVE_DEVICE_CONFIGURATION,
            method=OneSayHttpMethod.GET,
            path="/v1/devices/{device_id}/device-configuration/effective",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("device_id",),
            query_params=(),
            summary="Get the Effective Device Configuration",
        ),
        OneSayOperationId.GET_ENVIRONMENT_DEVICE_CONFIGURATION: OperationSpec(
            operation_id=OneSayOperationId.GET_ENVIRONMENT_DEVICE_CONFIGURATION,
            method=OneSayHttpMethod.GET,
            path="/v1/device-configuration",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("environment_id", "project_id"),
            summary="Get an Environment's Device Configuration",
        ),
        OneSayOperationId.GET_INTEGRATION_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.GET_INTEGRATION_CONNECTION,
            method=OneSayHttpMethod.GET,
            path="/v1/integration-connections/{integration_connection_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("integration_connection_id",),
            query_params=(),
            summary="Get an integration connection",
        ),
        OneSayOperationId.GET_MERCHANT_ORDER: OperationSpec(
            operation_id=OneSayOperationId.GET_MERCHANT_ORDER,
            method=OneSayHttpMethod.GET,
            path="/v1/merchant-orders/{merchant_order_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("merchant_order_id",),
            query_params=(),
            summary="Get a Merchant Order",
        ),
        OneSayOperationId.GET_ORGANIZATION: OperationSpec(
            operation_id=OneSayOperationId.GET_ORGANIZATION,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations/{organization_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("organization_id",),
            query_params=(),
            summary="Draft getOrganization",
        ),
        OneSayOperationId.GET_ORGANIZATION_DEVICE_CONFIGURATION: OperationSpec(
            operation_id=OneSayOperationId.GET_ORGANIZATION_DEVICE_CONFIGURATION,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations/{organization_id}/device-configuration",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("organization_id",),
            query_params=(),
            summary="Get an Organization's Device Configuration",
        ),
        OneSayOperationId.GET_OWN_DEVICE_CONFIGURATION: OperationSpec(
            operation_id=OneSayOperationId.GET_OWN_DEVICE_CONFIGURATION,
            method=OneSayHttpMethod.GET,
            path="/v1/devices/{device_id}/device-configuration/self",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=False,
            is_device_principal=True,
            has_request_body=False,
            path_params=("device_id",),
            query_params=(),
            summary="Get a Device's Own Effective Configuration",
        ),
        OneSayOperationId.GET_PAY_ORDER: OperationSpec(
            operation_id=OneSayOperationId.GET_PAY_ORDER,
            method=OneSayHttpMethod.GET,
            path="/v1/pay-orders/{pay_order_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("pay_order_id",),
            query_params=(),
            summary="Get a Pay Order",
        ),
        OneSayOperationId.GET_PROJECT: OperationSpec(
            operation_id=OneSayOperationId.GET_PROJECT,
            method=OneSayHttpMethod.GET,
            path="/v1/projects/{project_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("project_id",),
            query_params=(),
            summary="Draft getProject",
        ),
        OneSayOperationId.GET_PROJECT_DEVICE_CONFIGURATION: OperationSpec(
            operation_id=OneSayOperationId.GET_PROJECT_DEVICE_CONFIGURATION,
            method=OneSayHttpMethod.GET,
            path="/v1/projects/{project_id}/device-configuration",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("project_id",),
            query_params=(),
            summary="Get a Project's Device Configuration",
        ),
        OneSayOperationId.GET_PUBLISHED_CATALOG: OperationSpec(
            operation_id=OneSayOperationId.GET_PUBLISHED_CATALOG,
            method=OneSayHttpMethod.GET,
            path="/v1/catalogs/{catalog_id}/published",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("catalog_id",),
            query_params=("version",),
            summary="Get a Published Catalog",
        ),
        OneSayOperationId.GET_RTC_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.GET_RTC_CONNECTION,
            method=OneSayHttpMethod.GET,
            path="/v1/rtc/connections/{connection_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("connection_id",),
            query_params=(),
            summary="read RTC connection",
        ),
        OneSayOperationId.GET_RTC_CONNECTION_PRESENCE: OperationSpec(
            operation_id=OneSayOperationId.GET_RTC_CONNECTION_PRESENCE,
            method=OneSayHttpMethod.GET,
            path="/v1/rtc/connections/{connection_id}/presence",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("connection_id",),
            query_params=(),
            summary="read RTC connection presence",
        ),
        OneSayOperationId.GET_RTC_MEDIA_KEYS: OperationSpec(
            operation_id=OneSayOperationId.GET_RTC_MEDIA_KEYS,
            method=OneSayHttpMethod.GET,
            path="/v1/rtc/connections/{connection_id}/media-keys",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("connection_id",),
            query_params=(),
            summary="read RTC media keys",
        ),
        OneSayOperationId.GET_REALTIME_CAPABILITIES: OperationSpec(
            operation_id=OneSayOperationId.GET_REALTIME_CAPABILITIES,
            method=OneSayHttpMethod.GET,
            path="/v1/realtime/capabilities",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=(),
            summary="Read the canonical Realtime transport capabilities",
        ),
        OneSayOperationId.GET_ROOM: OperationSpec(
            operation_id=OneSayOperationId.GET_ROOM,
            method=OneSayHttpMethod.GET,
            path="/v1/rooms/{room_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("room_id",),
            query_params=(),
            summary="Get a Room",
        ),
        OneSayOperationId.GET_SOURCE: OperationSpec(
            operation_id=OneSayOperationId.GET_SOURCE,
            method=OneSayHttpMethod.GET,
            path="/v1/sources/{source_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("source_id",),
            query_params=(),
            summary="Get an authorized Source",
        ),
        OneSayOperationId.GET_TASK: OperationSpec(
            operation_id=OneSayOperationId.GET_TASK,
            method=OneSayHttpMethod.GET,
            path="/v1/tasks/{task_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("task_id",),
            query_params=(),
            summary="Get one Task",
        ),
        OneSayOperationId.GET_USAGE_SUMMARY: OperationSpec(
            operation_id=OneSayOperationId.GET_USAGE_SUMMARY,
            method=OneSayHttpMethod.GET,
            path="/v1/usage/summary",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("environment_id", "project_id"),
            summary="Get the canonical Usage summary for one Project Environment",
        ),
        OneSayOperationId.GET_VOICE_WIDGET: OperationSpec(
            operation_id=OneSayOperationId.GET_VOICE_WIDGET,
            method=OneSayHttpMethod.GET,
            path="/v1/voice-widgets/{voice_widget_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("voice_widget_id",),
            query_params=(),
            summary="Get a Voice Widget",
        ),
        OneSayOperationId.GET_VOICE_WIDGET_PUBLIC_CONFIG: OperationSpec(
            operation_id=OneSayOperationId.GET_VOICE_WIDGET_PUBLIC_CONFIG,
            method=OneSayHttpMethod.GET,
            path="/v1/voice-widgets/{voice_widget_id}/public-config",
            auth=OneSayAuthMode.ANONYMOUS,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("voice_widget_id",),
            query_params=(),
            summary="Get a Voice Widget's public settings",
        ),
        OneSayOperationId.GET_WEBHOOK_ENDPOINT: OperationSpec(
            operation_id=OneSayOperationId.GET_WEBHOOK_ENDPOINT,
            method=OneSayHttpMethod.GET,
            path="/v1/webhook-endpoints/{webhook_endpoint_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("webhook_endpoint_id",),
            query_params=(),
            summary="Get a webhook endpoint",
        ),
        OneSayOperationId.GRANT_AGENT_CALL_VISITOR_CONTENT_CONSENT: OperationSpec(
            operation_id=OneSayOperationId.GRANT_AGENT_CALL_VISITOR_CONTENT_CONSENT,
            method=OneSayHttpMethod.POST,
            path="/v1/agent-calls/{agent_call_link_id}/visitor-consent/grant",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("agent_call_link_id",),
            query_params=(),
            summary="Relay visitor content delivery consent grant for an Agent call",
        ),
        OneSayOperationId.GRANT_VISITOR_CONTENT_CONSENT: OperationSpec(
            operation_id=OneSayOperationId.GRANT_VISITOR_CONTENT_CONSENT,
            method=OneSayHttpMethod.POST,
            path="/v1/agent-calls/visitor-consent/grant",
            auth=OneSayAuthMode.ANONYMOUS,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Record visitor content delivery consent with seat secrets",
        ),
        OneSayOperationId.JOIN_AGENT_CALL: OperationSpec(
            operation_id=OneSayOperationId.JOIN_AGENT_CALL,
            method=OneSayHttpMethod.POST,
            path="/v1/agent-calls/join",
            auth=OneSayAuthMode.ANONYMOUS,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Join an Agent call by its link",
        ),
        OneSayOperationId.LIST_ACTIONS: OperationSpec(
            operation_id=OneSayOperationId.LIST_ACTIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/actions",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "limit"),
            summary="List canonical actions available to the principal",
        ),
        OneSayOperationId.LIST_AGENT_DEFINITION_VERSIONS: OperationSpec(
            operation_id=OneSayOperationId.LIST_AGENT_DEFINITION_VERSIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/agent-definitions/{agent_definition_id}/versions",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("agent_definition_id",),
            query_params=("cursor", "limit"),
            summary="List Agent Definition versions",
        ),
        OneSayOperationId.LIST_AGENT_DEFINITIONS: OperationSpec(
            operation_id=OneSayOperationId.LIST_AGENT_DEFINITIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/agent-definitions",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List Agent Definitions",
        ),
        OneSayOperationId.LIST_APPLICATIONS: OperationSpec(
            operation_id=OneSayOperationId.LIST_APPLICATIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/applications",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "limit", "project_id"),
            summary="List Applications in one Project",
        ),
        OneSayOperationId.LIST_ARTIFACTS: OperationSpec(
            operation_id=OneSayOperationId.LIST_ARTIFACTS,
            method=OneSayHttpMethod.GET,
            path="/v1/artifacts",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=2,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("agent_execution_id", "cursor", "environment_id", "kind", "limit", "room_id"),
            summary="List call artifacts",
        ),
        OneSayOperationId.LIST_BILLING_DOCUMENTS: OperationSpec(
            operation_id=OneSayOperationId.LIST_BILLING_DOCUMENTS,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations/{organization_id}/billing/documents",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("organization_id",),
            query_params=("cursor", "limit"),
            summary="List the Organization's billing documents, newest first",
        ),
        OneSayOperationId.LIST_BILLING_ORDERS: OperationSpec(
            operation_id=OneSayOperationId.LIST_BILLING_ORDERS,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations/{organization_id}/billing/orders",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("organization_id",),
            query_params=("cursor", "limit"),
            summary="List the Organization's billing orders, newest first",
        ),
        OneSayOperationId.LIST_BILLING_PRODUCTS: OperationSpec(
            operation_id=OneSayOperationId.LIST_BILLING_PRODUCTS,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations/{organization_id}/billing/products",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("organization_id",),
            query_params=(),
            summary="List the top-up products of the serving region",
        ),
        OneSayOperationId.LIST_CAPABILITIES: OperationSpec(
            operation_id=OneSayOperationId.LIST_CAPABILITIES,
            method=OneSayHttpMethod.GET,
            path="/v1/capabilities",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "limit"),
            summary="List canonical capabilities",
        ),
        OneSayOperationId.LIST_CATALOGS: OperationSpec(
            operation_id=OneSayOperationId.LIST_CATALOGS,
            method=OneSayHttpMethod.GET,
            path="/v1/catalogs",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List Catalogs",
        ),
        OneSayOperationId.LIST_CREDENTIALS: OperationSpec(
            operation_id=OneSayOperationId.LIST_CREDENTIALS,
            method=OneSayHttpMethod.GET,
            path="/v1/credentials",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List Service Principal credentials",
        ),
        OneSayOperationId.LIST_DELEGATIONS: OperationSpec(
            operation_id=OneSayOperationId.LIST_DELEGATIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/delegations",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="listDelegations",
        ),
        OneSayOperationId.LIST_DEVELOPER_LOGS: OperationSpec(
            operation_id=OneSayOperationId.LIST_DEVELOPER_LOGS,
            method=OneSayHttpMethod.GET,
            path="/v1/logs",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List safe Developer Logs in one Project Environment",
        ),
        OneSayOperationId.LIST_DEVICES: OperationSpec(
            operation_id=OneSayOperationId.LIST_DEVICES,
            method=OneSayHttpMethod.GET,
            path="/v1/devices",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="Draft listDevices",
        ),
        OneSayOperationId.LIST_INBOX_BINDINGS: OperationSpec(
            operation_id=OneSayOperationId.LIST_INBOX_BINDINGS,
            method=OneSayHttpMethod.GET,
            path="/v1/inbox",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("environment_id", "project_id"),
            summary="List Inbox Bindings",
        ),
        OneSayOperationId.LIST_INTEGRATION_CONNECTIONS: OperationSpec(
            operation_id=OneSayOperationId.LIST_INTEGRATION_CONNECTIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/integration-connections",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("agent_definition_id", "application_id", "cursor", "environment_id", "limit", "project_id", "scope_kind"),
            summary="List the caller's integration connections",
        ),
        OneSayOperationId.LIST_MERCHANT_ORDERS: OperationSpec(
            operation_id=OneSayOperationId.LIST_MERCHANT_ORDERS,
            method=OneSayHttpMethod.GET,
            path="/v1/merchant-orders",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id", "state"),
            summary="List Merchant Orders",
        ),
        OneSayOperationId.LIST_MY_DEVICES: OperationSpec(
            operation_id=OneSayOperationId.LIST_MY_DEVICES,
            method=OneSayHttpMethod.GET,
            path="/v1/me/devices",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=7,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("include_revoked",),
            summary="List canonical devices across the signed-in user's workspaces",
        ),
        OneSayOperationId.LIST_ORGANIZATION_INVITATIONS: OperationSpec(
            operation_id=OneSayOperationId.LIST_ORGANIZATION_INVITATIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations/{organization_id}/invitations",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("organization_id",),
            query_params=("cursor", "limit"),
            summary="List an Organization's member invitations",
        ),
        OneSayOperationId.LIST_ORGANIZATION_MEMBERSHIPS: OperationSpec(
            operation_id=OneSayOperationId.LIST_ORGANIZATION_MEMBERSHIPS,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations/{organization_id}/memberships",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("organization_id",),
            query_params=("cursor", "limit"),
            summary="Draft listOrganizationMemberships",
        ),
        OneSayOperationId.LIST_ORGANIZATIONS: OperationSpec(
            operation_id=OneSayOperationId.LIST_ORGANIZATIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/organizations",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "limit"),
            summary="Draft listOrganizations",
        ),
        OneSayOperationId.LIST_PROJECT_ENVIRONMENTS: OperationSpec(
            operation_id=OneSayOperationId.LIST_PROJECT_ENVIRONMENTS,
            method=OneSayHttpMethod.GET,
            path="/v1/projects/{project_id}/environments",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("project_id",),
            query_params=("cursor", "limit"),
            summary="List the Environments of one Project",
        ),
        OneSayOperationId.LIST_PROJECTS: OperationSpec(
            operation_id=OneSayOperationId.LIST_PROJECTS,
            method=OneSayHttpMethod.GET,
            path="/v1/projects",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "limit"),
            summary="List the Projects the caller can access",
        ),
        OneSayOperationId.LIST_ROOM_PARTICIPANTS: OperationSpec(
            operation_id=OneSayOperationId.LIST_ROOM_PARTICIPANTS,
            method=OneSayHttpMethod.GET,
            path="/v1/rooms/{room_id}/participants",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("room_id",),
            query_params=("cursor", "limit"),
            summary="List canonical Participants in a Room",
        ),
        OneSayOperationId.LIST_ROOM_SIGNALS: OperationSpec(
            operation_id=OneSayOperationId.LIST_ROOM_SIGNALS,
            method=OneSayHttpMethod.GET,
            path="/v1/rooms/{room_id}/signals",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("room_id",),
            query_params=("cursor", "limit"),
            summary="List canonical SignalStreams in a Room",
        ),
        OneSayOperationId.LIST_ROOMS: OperationSpec(
            operation_id=OneSayOperationId.LIST_ROOMS,
            method=OneSayHttpMethod.GET,
            path="/v1/rooms",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List Rooms in one Project Environment",
        ),
        OneSayOperationId.LIST_SOURCES: OperationSpec(
            operation_id=OneSayOperationId.LIST_SOURCES,
            method=OneSayHttpMethod.GET,
            path="/v1/sources",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List authorized Sources in one Project Environment",
        ),
        OneSayOperationId.LIST_STANDING_DELEGATIONS: OperationSpec(
            operation_id=OneSayOperationId.LIST_STANDING_DELEGATIONS,
            method=OneSayHttpMethod.GET,
            path="/v1/devices/{device_id}/standing-delegations",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=("device_id",),
            query_params=(),
            summary="listStandingDelegations",
        ),
        OneSayOperationId.LIST_TASKS: OperationSpec(
            operation_id=OneSayOperationId.LIST_TASKS,
            method=OneSayHttpMethod.GET,
            path="/v1/tasks",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List Tasks in one Project Environment",
        ),
        OneSayOperationId.LIST_USAGE_EVENTS: OperationSpec(
            operation_id=OneSayOperationId.LIST_USAGE_EVENTS,
            method=OneSayHttpMethod.GET,
            path="/v1/usage/events",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List immutable UsageEvents in one Project Environment",
        ),
        OneSayOperationId.LIST_VOICE_WIDGET_USAGE_EVENTS: OperationSpec(
            operation_id=OneSayOperationId.LIST_VOICE_WIDGET_USAGE_EVENTS,
            method=OneSayHttpMethod.GET,
            path="/v1/voice-widgets/{voice_widget_id}/usage-events",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=4,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("voice_widget_id",),
            query_params=("cursor", "limit"),
            summary="List one Voice Widget's UsageEvents",
        ),
        OneSayOperationId.LIST_VOICE_WIDGETS: OperationSpec(
            operation_id=OneSayOperationId.LIST_VOICE_WIDGETS,
            method=OneSayHttpMethod.GET,
            path="/v1/voice-widgets",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List Voice Widgets",
        ),
        OneSayOperationId.LIST_WEBHOOK_ENDPOINTS: OperationSpec(
            operation_id=OneSayOperationId.LIST_WEBHOOK_ENDPOINTS,
            method=OneSayHttpMethod.GET,
            path="/v1/webhook-endpoints",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("cursor", "environment_id", "limit", "project_id"),
            summary="List webhook endpoints",
        ),
        OneSayOperationId.LOOKUP_DEVICE_PAIRING_SESSION: OperationSpec(
            operation_id=OneSayOperationId.LOOKUP_DEVICE_PAIRING_SESSION,
            method=OneSayHttpMethod.GET,
            path="/v1/device-pairings/lookup",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=7,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=(),
            query_params=("user_code",),
            summary="Look up a pending device pairing session by short user code",
        ),
        OneSayOperationId.MARK_MERCHANT_ORDER_READY: OperationSpec(
            operation_id=OneSayOperationId.MARK_MERCHANT_ORDER_READY,
            method=OneSayHttpMethod.POST,
            path="/v1/merchant-orders/{merchant_order_id}/ready",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("merchant_order_id",),
            query_params=(),
            summary="Mark a Merchant Order Ready",
        ),
        OneSayOperationId.OPEN_PAY_ORDER: OperationSpec(
            operation_id=OneSayOperationId.OPEN_PAY_ORDER,
            method=OneSayHttpMethod.POST,
            path="/v1/pay-orders",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Open a Pay Order",
        ),
        OneSayOperationId.POLL_DEVICE_PAIRING_SESSION: OperationSpec(
            operation_id=OneSayOperationId.POLL_DEVICE_PAIRING_SESSION,
            method=OneSayHttpMethod.POST,
            path="/v1/device-pairings/poll",
            auth=OneSayAuthMode.ANONYMOUS,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=7,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Poll a device pairing session for one-shot credentials",
        ),
        OneSayOperationId.PUBLISH_CATALOG: OperationSpec(
            operation_id=OneSayOperationId.PUBLISH_CATALOG,
            method=OneSayHttpMethod.POST,
            path="/v1/catalogs/{catalog_id}/publish",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("catalog_id",),
            query_params=(),
            summary="Publish a Catalog",
        ),
        OneSayOperationId.PUBLISH_DEVICE_CAPABILITIES: OperationSpec(
            operation_id=OneSayOperationId.PUBLISH_DEVICE_CAPABILITIES,
            method=OneSayHttpMethod.PUT,
            path="/v1/devices/{device_id}/capabilities",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=True,
            has_request_body=True,
            path_params=("device_id",),
            query_params=(),
            summary="Replace the authenticated Device's semantic capability report",
        ),
        OneSayOperationId.PUBLISH_DEVICE_RPC_METHODS: OperationSpec(
            operation_id=OneSayOperationId.PUBLISH_DEVICE_RPC_METHODS,
            method=OneSayHttpMethod.PUT,
            path="/v1/devices/{device_id}/rpc-methods",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=True,
            has_request_body=True,
            path_params=("device_id",),
            query_params=(),
            summary="Replace the authenticated Device's declared RPC methods",
        ),
        OneSayOperationId.PUBLISH_VOICE_WIDGET: OperationSpec(
            operation_id=OneSayOperationId.PUBLISH_VOICE_WIDGET,
            method=OneSayHttpMethod.POST,
            path="/v1/voice-widget-publications",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Publish a Voice Widget",
        ),
        OneSayOperationId.QUOTE_MERCHANT_ORDER: OperationSpec(
            operation_id=OneSayOperationId.QUOTE_MERCHANT_ORDER,
            method=OneSayHttpMethod.GET,
            path="/v1/merchant-orders/{merchant_order_id}/quote",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.NONE,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("merchant_order_id",),
            query_params=(),
            summary="Quote a Merchant Order",
        ),
        OneSayOperationId.REGISTER_AGENT_CALL_APPLICATION: OperationSpec(
            operation_id=OneSayOperationId.REGISTER_AGENT_CALL_APPLICATION,
            method=OneSayHttpMethod.POST,
            path="/v1/environments/{environment_id}/agent-call-applications",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("environment_id",),
            query_params=(),
            summary="Register an Application for Agent calls",
        ),
        OneSayOperationId.REPLACE_APPLICATION_REQUIREMENTS: OperationSpec(
            operation_id=OneSayOperationId.REPLACE_APPLICATION_REQUIREMENTS,
            method=OneSayHttpMethod.PUT,
            path="/v1/applications/{application_id}/requirements",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("application_id",),
            query_params=(),
            summary="replaceApplicationRequirements",
        ),
        OneSayOperationId.REPLACE_CATALOG_DRAFT: OperationSpec(
            operation_id=OneSayOperationId.REPLACE_CATALOG_DRAFT,
            method=OneSayHttpMethod.PUT,
            path="/v1/catalogs/{catalog_id}/draft",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("catalog_id",),
            query_params=(),
            summary="Replace a Catalog Draft",
        ),
        OneSayOperationId.REPLACE_DEVICE_CONFIGURATION_OVERRIDES: OperationSpec(
            operation_id=OneSayOperationId.REPLACE_DEVICE_CONFIGURATION_OVERRIDES,
            method=OneSayHttpMethod.PUT,
            path="/v1/devices/{device_id}/device-configuration",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("device_id",),
            query_params=(),
            summary="Replace a Device's Configuration Overrides",
        ),
        OneSayOperationId.REPLACE_ENVIRONMENT_DEVICE_CONFIGURATION: OperationSpec(
            operation_id=OneSayOperationId.REPLACE_ENVIRONMENT_DEVICE_CONFIGURATION,
            method=OneSayHttpMethod.PUT,
            path="/v1/device-configuration",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=("environment_id", "project_id"),
            summary="Replace an Environment's Device Configuration",
        ),
        OneSayOperationId.REPLACE_MERCHANT_ORDER_LINES: OperationSpec(
            operation_id=OneSayOperationId.REPLACE_MERCHANT_ORDER_LINES,
            method=OneSayHttpMethod.POST,
            path="/v1/merchant-orders/{merchant_order_id}/lines",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("merchant_order_id",),
            query_params=(),
            summary="Replace Merchant Order Lines",
        ),
        OneSayOperationId.REPLACE_ORGANIZATION_DEVICE_CONFIGURATION: OperationSpec(
            operation_id=OneSayOperationId.REPLACE_ORGANIZATION_DEVICE_CONFIGURATION,
            method=OneSayHttpMethod.PUT,
            path="/v1/organizations/{organization_id}/device-configuration",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("organization_id",),
            query_params=(),
            summary="Replace an Organization's Device Configuration",
        ),
        OneSayOperationId.REPLACE_PROJECT_DEVICE_CONFIGURATION: OperationSpec(
            operation_id=OneSayOperationId.REPLACE_PROJECT_DEVICE_CONFIGURATION,
            method=OneSayHttpMethod.PUT,
            path="/v1/projects/{project_id}/device-configuration",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("project_id",),
            query_params=(),
            summary="Replace a Project's Device Configuration",
        ),
        OneSayOperationId.REQUEST_MERCHANT_ORDER_PAYMENT: OperationSpec(
            operation_id=OneSayOperationId.REQUEST_MERCHANT_ORDER_PAYMENT,
            method=OneSayHttpMethod.POST,
            path="/v1/merchant-orders/{merchant_order_id}/payment",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("merchant_order_id",),
            query_params=(),
            summary="Request Merchant Order Payment",
        ),
        OneSayOperationId.RESUME_REALTIME_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.RESUME_REALTIME_CONNECTION,
            method=OneSayHttpMethod.POST,
            path="/v1/realtime/connections/resume",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Exchange one resume token for a new single-use Realtime ticket",
        ),
        OneSayOperationId.RETAIN_CALL_CONTENT: OperationSpec(
            operation_id=OneSayOperationId.RETAIN_CALL_CONTENT,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/call-content-retention",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=2,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("room_id",),
            query_params=(),
            summary="Keep call content",
        ),
        OneSayOperationId.REVOKE_AGENT_CALL_APPLICATION: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_AGENT_CALL_APPLICATION,
            method=OneSayHttpMethod.DELETE,
            path="/v1/environments/{environment_id}/agent-call-applications/{application_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("environment_id", "application_id"),
            query_params=(),
            summary="Revoke an Agent call Application registration",
        ),
        OneSayOperationId.REVOKE_APP_SESSION: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_APP_SESSION,
            method=OneSayHttpMethod.POST,
            path="/v1/app-sessions/{app_session_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("app_session_id",),
            query_params=(),
            summary="revokeAppSession",
        ),
        OneSayOperationId.REVOKE_APPLICATION: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_APPLICATION,
            method=OneSayHttpMethod.POST,
            path="/v1/applications/{application_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("application_id",),
            query_params=(),
            summary="Revoke an active Application",
        ),
        OneSayOperationId.REVOKE_CREDENTIAL: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_CREDENTIAL,
            method=OneSayHttpMethod.POST,
            path="/v1/credentials/{credential_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("credential_id",),
            query_params=(),
            summary="Revoke a Service Principal credential",
        ),
        OneSayOperationId.REVOKE_DELEGATION: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_DELEGATION,
            method=OneSayHttpMethod.POST,
            path="/v1/delegations/{delegation_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("delegation_id",),
            query_params=(),
            summary="revokeDelegation",
        ),
        OneSayOperationId.REVOKE_DEVICE: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_DEVICE,
            method=OneSayHttpMethod.POST,
            path="/v1/devices/{device_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("device_id",),
            query_params=(),
            summary="Draft revokeDevice",
        ),
        OneSayOperationId.REVOKE_INTEGRATION_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_INTEGRATION_CONNECTION,
            method=OneSayHttpMethod.POST,
            path="/v1/integration-connections/{integration_connection_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("integration_connection_id",),
            query_params=(),
            summary="Revoke an integration connection",
        ),
        OneSayOperationId.REVOKE_ORGANIZATION_INVITATION: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_ORGANIZATION_INVITATION,
            method=OneSayHttpMethod.POST,
            path="/v1/organizations/{organization_id}/invitations/{invitation_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("organization_id", "invitation_id"),
            query_params=(),
            summary="Revoke a pending member invitation",
        ),
        OneSayOperationId.REVOKE_RTC_CONNECTION: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_RTC_CONNECTION,
            method=OneSayHttpMethod.POST,
            path="/v1/rtc/connections/{connection_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("connection_id",),
            query_params=(),
            summary="revoke RTC connection",
        ),
        OneSayOperationId.REVOKE_ROOM_INVITATION: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_ROOM_INVITATION,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/invitations/{invitation_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id", "invitation_id"),
            query_params=(),
            summary="Revoke a Room invitation and remove its guests",
        ),
        OneSayOperationId.REVOKE_STANDING_DELEGATION: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_STANDING_DELEGATION,
            method=OneSayHttpMethod.POST,
            path="/v1/devices/{device_id}/standing-delegations/{delegation_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("device_id", "delegation_id"),
            query_params=(),
            summary="revokeStandingDelegation",
        ),
        OneSayOperationId.REVOKE_VOICE_WIDGET: OperationSpec(
            operation_id=OneSayOperationId.REVOKE_VOICE_WIDGET,
            method=OneSayHttpMethod.POST,
            path="/v1/voice-widgets/{voice_widget_id}/revoke",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("voice_widget_id",),
            query_params=(),
            summary="Revoke a Voice Widget",
        ),
        OneSayOperationId.ROTATE_CREDENTIAL: OperationSpec(
            operation_id=OneSayOperationId.ROTATE_CREDENTIAL,
            method=OneSayHttpMethod.POST,
            path="/v1/credentials/{credential_id}/rotate",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("credential_id",),
            query_params=(),
            summary="Rotate a Service Principal credential",
        ),
        OneSayOperationId.ROTATE_DEVICE_CREDENTIAL: OperationSpec(
            operation_id=OneSayOperationId.ROTATE_DEVICE_CREDENTIAL,
            method=OneSayHttpMethod.POST,
            path="/v1/devices/{device_id}/credentials/rotate",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("device_id",),
            query_params=(),
            summary="Draft rotateDeviceCredential",
        ),
        OneSayOperationId.ROTATE_INBOX_CREDENTIALS: OperationSpec(
            operation_id=OneSayOperationId.ROTATE_INBOX_CREDENTIALS,
            method=OneSayHttpMethod.POST,
            path="/v1/inbox/credentials/rotate",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Rotate Inbox Credentials",
        ),
        OneSayOperationId.ROTATE_WEBHOOK_ENDPOINT_SECRET: OperationSpec(
            operation_id=OneSayOperationId.ROTATE_WEBHOOK_ENDPOINT_SECRET,
            method=OneSayHttpMethod.POST,
            path="/v1/webhook-endpoints/{webhook_endpoint_id}/rotate-secret",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("webhook_endpoint_id",),
            query_params=(),
            summary="Rotate a webhook endpoint signing secret",
        ),
        OneSayOperationId.SAY_AGENT_EXECUTION: OperationSpec(
            operation_id=OneSayOperationId.SAY_AGENT_EXECUTION,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/agent-executions/{agent_execution_id}/say",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id", "agent_execution_id"),
            query_params=(),
            summary="Speak verbatim text in an active Agent Execution",
        ),
        OneSayOperationId.SET_AGENT_DEFINITION_BRAIN_SECRET: OperationSpec(
            operation_id=OneSayOperationId.SET_AGENT_DEFINITION_BRAIN_SECRET,
            method=OneSayHttpMethod.PUT,
            path="/v1/agent-definitions/{agent_definition_id}/brain-secret",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("agent_definition_id",),
            query_params=(),
            summary="Set Agent Definition brain secret",
        ),
        OneSayOperationId.SET_CATALOG_AVAILABILITY: OperationSpec(
            operation_id=OneSayOperationId.SET_CATALOG_AVAILABILITY,
            method=OneSayHttpMethod.POST,
            path="/v1/catalogs/{catalog_id}/availability",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("catalog_id",),
            query_params=(),
            summary="Set Catalog Availability",
        ),
        OneSayOperationId.START_AGENT_CALL: OperationSpec(
            operation_id=OneSayOperationId.START_AGENT_CALL,
            method=OneSayHttpMethod.POST,
            path="/v1/agent-calls",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=2,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Start an Agent call with a join link",
        ),
        OneSayOperationId.START_DEVICE_AGENT_CALL: OperationSpec(
            operation_id=OneSayOperationId.START_DEVICE_AGENT_CALL,
            method=OneSayHttpMethod.POST,
            path="/v1/devices/{device_id}/agent-calls",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=True,
            has_request_body=True,
            path_params=("device_id",),
            query_params=(),
            summary="Start an Agent call from a Device",
        ),
        OneSayOperationId.STOP_AGENT_EXECUTION: OperationSpec(
            operation_id=OneSayOperationId.STOP_AGENT_EXECUTION,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/agent-executions/{agent_execution_id}/stop",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id", "agent_execution_id"),
            query_params=(),
            summary="Request Agent execution stop",
        ),
        OneSayOperationId.STOP_AGENT_SANDBOX_SESSION: OperationSpec(
            operation_id=OneSayOperationId.STOP_AGENT_SANDBOX_SESSION,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/agent-sandbox-sessions/{agent_sandbox_session_id}/stop",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=2,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("room_id", "agent_sandbox_session_id"),
            query_params=(),
            summary="Stop Agent sandbox session",
        ),
        OneSayOperationId.SUBMIT_MERCHANT_ORDER: OperationSpec(
            operation_id=OneSayOperationId.SUBMIT_MERCHANT_ORDER,
            method=OneSayHttpMethod.POST,
            path="/v1/merchant-orders/{merchant_order_id}/submit",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("merchant_order_id",),
            query_params=(),
            summary="Submit a Merchant Order",
        ),
        OneSayOperationId.UPDATE_AGENT_DEFINITION: OperationSpec(
            operation_id=OneSayOperationId.UPDATE_AGENT_DEFINITION,
            method=OneSayHttpMethod.PUT,
            path="/v1/agent-definitions/{agent_definition_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("agent_definition_id",),
            query_params=(),
            summary="Update an Agent Definition",
        ),
        OneSayOperationId.UPDATE_APPLICATION: OperationSpec(
            operation_id=OneSayOperationId.UPDATE_APPLICATION,
            method=OneSayHttpMethod.PATCH,
            path="/v1/applications/{application_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("application_id",),
            query_params=(),
            summary="Update an active Application",
        ),
        OneSayOperationId.UPDATE_CURRENT_USER: OperationSpec(
            operation_id=OneSayOperationId.UPDATE_CURRENT_USER,
            method=OneSayHttpMethod.PATCH,
            path="/v1/me",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Set or clear the signed-in user's own display name",
        ),
        OneSayOperationId.UPDATE_DEVICE: OperationSpec(
            operation_id=OneSayOperationId.UPDATE_DEVICE,
            method=OneSayHttpMethod.PATCH,
            path="/v1/devices/{device_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("device_id",),
            query_params=(),
            summary="Draft updateDevice",
        ),
        OneSayOperationId.UPDATE_ORGANIZATION: OperationSpec(
            operation_id=OneSayOperationId.UPDATE_ORGANIZATION,
            method=OneSayHttpMethod.PATCH,
            path="/v1/organizations/{organization_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("organization_id",),
            query_params=(),
            summary="Draft updateOrganization",
        ),
        OneSayOperationId.UPDATE_PROJECT: OperationSpec(
            operation_id=OneSayOperationId.UPDATE_PROJECT,
            method=OneSayHttpMethod.PATCH,
            path="/v1/projects/{project_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("project_id",),
            query_params=(),
            summary="Draft updateProject",
        ),
        OneSayOperationId.UPDATE_VOICE_WIDGET: OperationSpec(
            operation_id=OneSayOperationId.UPDATE_VOICE_WIDGET,
            method=OneSayHttpMethod.PATCH,
            path="/v1/voice-widgets/{voice_widget_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("voice_widget_id",),
            query_params=(),
            summary="Update a Voice Widget",
        ),
        OneSayOperationId.UPDATE_WEBHOOK_ENDPOINT: OperationSpec(
            operation_id=OneSayOperationId.UPDATE_WEBHOOK_ENDPOINT,
            method=OneSayHttpMethod.PATCH,
            path="/v1/webhook-endpoints/{webhook_endpoint_id}",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=("webhook_endpoint_id",),
            query_params=(),
            summary="Update a webhook endpoint",
        ),
        OneSayOperationId.UPGRADE_ORGANIZATION_TO_ENTERPRISE: OperationSpec(
            operation_id=OneSayOperationId.UPGRADE_ORGANIZATION_TO_ENTERPRISE,
            method=OneSayHttpMethod.POST,
            path="/v1/organizations/{organization_id}/upgrade",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=1,
            admits_registry_digest=False,
            is_device_principal=False,
            has_request_body=True,
            path_params=("organization_id",),
            query_params=(),
            summary="Upgrade an individual Organization to an enterprise Organization",
        ),
        OneSayOperationId.WITHDRAW_AGENT_CALL_VISITOR_CONTENT_CONSENT: OperationSpec(
            operation_id=OneSayOperationId.WITHDRAW_AGENT_CALL_VISITOR_CONTENT_CONSENT,
            method=OneSayHttpMethod.POST,
            path="/v1/agent-calls/{agent_call_link_id}/visitor-consent/withdraw",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("agent_call_link_id",),
            query_params=(),
            summary="Relay visitor content delivery consent withdrawal for an Agent call",
        ),
        OneSayOperationId.WITHDRAW_CALL_CONTENT: OperationSpec(
            operation_id=OneSayOperationId.WITHDRAW_CALL_CONTENT,
            method=OneSayHttpMethod.POST,
            path="/v1/rooms/{room_id}/call-content-retention/withdraw",
            auth=OneSayAuthMode.BEARER,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=3,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=False,
            path_params=("room_id",),
            query_params=(),
            summary="Stop keeping call content",
        ),
        OneSayOperationId.WITHDRAW_VISITOR_CONTENT_CONSENT: OperationSpec(
            operation_id=OneSayOperationId.WITHDRAW_VISITOR_CONTENT_CONSENT,
            method=OneSayHttpMethod.POST,
            path="/v1/agent-calls/visitor-consent/withdraw",
            auth=OneSayAuthMode.ANONYMOUS,
            idempotency=OneSayIdempotencyMode.REQUIRED,
            minimum_protocol=6,
            admits_registry_digest=True,
            is_device_principal=False,
            has_request_body=True,
            path_params=(),
            query_params=(),
            summary="Withdraw visitor content delivery consent with seat secrets",
        ),
    }
)

OPERATIONS_BY_WIRE_ID: Final[Mapping[str, OperationSpec]] = MappingProxyType(
    {spec.operation_id.value: spec for spec in OPERATIONS.values()}
)

PROTOCOL_DECLARATION_OPERATION_IDS: Final[frozenset[OneSayOperationId]] = frozenset(
    op_id for op_id, spec in OPERATIONS.items() if spec.admits_registry_digest
)

DEVICE_PRINCIPAL_OPERATION_IDS: Final[frozenset[OneSayOperationId]] = frozenset(
    op_id for op_id, spec in OPERATIONS.items() if spec.is_device_principal
)


def get_operation_spec(operation_id: OneSayOperationId | str) -> OperationSpec | None:
    if isinstance(operation_id, OneSayOperationId):
        return OPERATIONS.get(operation_id)
    return OPERATIONS_BY_WIRE_ID.get(operation_id)


__all__ = [
    "CURRENT_CONTRACT_PROTOCOL",
    "DEFAULT_PRODUCTION_BASE_URL",
    "DELEGATION_ID_HEADER",
    "DEVICE_PRINCIPAL_OPERATION_IDS",
    "ERROR_CODE_COUNT",
    "FORBIDDEN_CLIENT_CREDENTIAL_PREFIXES",
    "IDEMPOTENCY_KEY_HEADER",
    "ONESAY_SPEC_SHA256",
    "OPERATIONS",
    "OPERATIONS_BY_WIRE_ID",
    "OPERATION_COUNT",
    "OneSayAuthMode",
    "OneSayContractProtocol",
    "OneSayEnvironment",
    "OneSayErrorCode",
    "OneSayHttpMethod",
    "OneSayIdempotencyMode",
    "OneSayOperationId",
    "OperationSpec",
    "PROTOCOL_DECLARATION_OPERATION_IDS",
    "REGISTRY_DIGEST_HEADER",
    "REQUEST_ID_HEADER",
    "SDK_CONTRACT_PROTOCOL",
    "SERVED_CONTRACT_PROTOCOLS",
    "get_operation_spec",
]
