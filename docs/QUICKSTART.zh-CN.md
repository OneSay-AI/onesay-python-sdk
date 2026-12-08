# 快速入门：在Python中接入AI Agent通话、Webhook与硬件配对

[English](QUICKSTART.md) | [简体中文](QUICKSTART.zh-CN.md)

在Python 3.10+应用或后端服务中通过未修改的`livekit.rtc.Room`接入OneSay AI Agent语音通话，观察并更新访客内容同意，校验入站HMAC-SHA256 Webhook，以及使用RFC 8628二维码配对OneSay硬件设备。

## 准备工作

- Python 3.10或更高版本。
- OneSay账号和项目。默认连接`OneSayEnvironment.PRODUCTION`（`https://api.onesay.com`）；连接其他地域节点时传入`OneSayEnvironment.custom(url)`。
- 访客AI Agent通话：由自有后端或通话链接签发的43位`join_secret`。
- 已认证房间通话与硬件配对：由`token_provider`返回的短期用户Bearer Token（客户端应用切勿使用`osp_*`服务端API密钥）。
- 受信任后端服务：传入`OneSayServerClient`的服务端`osp_*` API密钥。

## 1. 安装SDK

```bash
# 核心中枢API、Webhook验签、硬件配对与TokenSource（零外部依赖）：
pip install "onesay-sdk @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.1.0"

# 含上游LiveKit Python SDK以接入实时WebRTC房间：
pip install "onesay-sdk[rtc] @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.1.0"
```

## 2. 使用标准`livekit.rtc.Room`加入访客AI Agent通话

由调用方直接创建上游`livekit.rtc.Room()`，并通过`connect_livekit_room`完成建连：

```python
import asyncio
from livekit import rtc as livekit_rtc
from onesay.control import OneSayEnvironment
from onesay.rtc import (
    OneSayConsentStateMachine,
    OneSayTokenSource,
    attach_consent_observer,
    connect_livekit_room,
    grant_visitor_consent,
    withdraw_visitor_consent,
)

async def run_call(join_secret: str) -> None:
    token_source = OneSayTokenSource.guest(
        join_secret=join_secret,
        display_name="Visitor",
        environment=OneSayEnvironment.PRODUCTION,
    )
    room = livekit_rtc.Room()
    consent = OneSayConsentStateMachine()
    observer = attach_consent_observer(room, state_machine=consent, token_source=token_source)
    try:
        await connect_livekit_room(room, token_source, consent_state_machine=consent)

        # 使用当前访客TokenSource内存中的席位凭据授予或撤回内容同意：
        await grant_visitor_consent(token_source, notice_version="v1", state_machine=consent)
        await withdraw_visitor_consent(token_source, state_machine=consent)
    finally:
        observer.detach()
        await room.disconnect()
        token_source.clear_secrets()
```

`OneSayTokenSource`会向`POST /v1/agent-calls/join`请求加入凭据，仅在内存中缓存返回的`rejoin_secret`以支持重连；`connect_livekit_room`将`(server_url, participant_token)`直接交给`room.connect(...)`并立即清空内存中的Token引用。`room`上的全部上游音频、视频、数据轨道、流与RPC接口均可直接使用。

## 3. 已认证房间准入（内置HTTP 202轮询）

```python
from livekit import rtc as livekit_rtc
from onesay.control import OneSayControlClient, OneSayEnvironment
from onesay.rtc import OneSayTokenSource, connect_livekit_room, fetch_call_end_reason

control = OneSayControlClient(
    environment=OneSayEnvironment.PRODUCTION,
    token_provider=fetch_short_lived_user_token,
)
token_source = OneSayTokenSource.authenticated(
    control,
    room_id=room_id,
    app_session_id=app_session_id,
)

room = livekit_rtc.Room()
await connect_livekit_room(room, token_source)

# 房间断开后查询OneSay业务结束原因：
end_info = await fetch_call_end_reason(token_source=token_source)
```

`OneSayTokenSource`会自动按有界`<idempotency_key>:ready-<n>`幂等键重试HTTP `202 Accepted`房间准备响应。

## 4. 受信任后端调用与HMAC-SHA256 Webhook验签

```python
from onesay.control import (
    OneSayEnvironment,
    OneSayServerClient,
    assert_valid_webhook_signature,
    parse_webhook_event,
)

server = OneSayServerClient(
    environment=OneSayEnvironment.PRODUCTION,
    api_key=server_api_key,
)

assert_valid_webhook_signature(
    raw_body_bytes,
    signature=request_headers["X-OneSay-Signature"],
    secret=webhook_signing_secret,
    timestamp=request_headers["X-OneSay-Timestamp"],
    tolerance_seconds=300,
)
event = parse_webhook_event(raw_body_bytes)
```

若使用Standard Webhooks请求头（`webhook-id`、`webhook-timestamp`、`webhook-signature`），请直接调用`verify_webhook_headers(raw_body_bytes, request_headers, webhook_signing_secret)`。

## 5. 硬件伴侣二维码配对（RFC 8628）

```python
from onesay.control import (
    DevicePairingConfirmRequest,
    OneSayControlClient,
    OneSayEnvironment,
    parse_pairing_qr_url,
)

parsed = parse_pairing_qr_url(scanned_url)
control = OneSayControlClient(
    environment=OneSayEnvironment.PRODUCTION,
    token_provider=fetch_short_lived_user_token,
)
preview = control.lookup_device_pairing(parsed.user_code)
claimed = control.claim_device_pairing(
    DevicePairingConfirmRequest(
        user_code=parsed.user_code,
        workspace_mode="personal_default",
    )
)
devices = control.list_my_devices()
```

## 6. 可选E2EE媒体密钥轮询

```python
from onesay.rtc import (
    LiveKitKeyProviderSink,
    OneSayE2EEKeyPoller,
    create_livekit_e2ee_options,
)

# 建连前将create_livekit_e2ee_options()传入livekit.rtc.RoomOptions(encryption=...)，
# 随后启动OneSayE2EEKeyPoller.from_control(...)每15秒轮询一次密钥。
```

瞬态HTTP或429轮询错误会保留既有已安装密钥，绝不挂断通话。

## 常见问题

| 错误 / 现象 | 含义与处理 |
| --- | --- |
| `sdk.forbidden_server_credential` | 向`OneSayControlClient`传入了`osp_*`密钥——请传入短期用户/设备Token，或在受信任后端改用`OneSayServerClient` |
| `grant_missing`（403）或`room_closed`（409） | 准入被拒绝或房间已关闭——请先重新获取授权，不要直接重试 |
| `pairing_code_invalid`（400）或`pairing_session_expired`（410） | 6位配对码格式无效或已过期——请在设备上重新发起配对 |
| `sdk.webhook_signature_invalid` | HMAC-SHA256不匹配或时间戳超出`tolerance_seconds`——请核对原始未解析请求体字节与签名密钥 |
| 调用`clear_secrets()`后出现`sdk.request_cancelled` | 符合预期——每次新通话请创建新的`OneSayTokenSource` |

## 下一步

- [快速入门示例脚本（英文）](../examples/voice_agent_quickstart.py)
- [OneSay开发者文档与API参考](https://developers.onesay.com/zh-CN/)
- [OneSay Swift SDK](https://github.com/OneSay-AI/onesay-swift-sdk)
- [OneSay Android SDK](https://github.com/OneSay-AI/onesay-android-sdk)
