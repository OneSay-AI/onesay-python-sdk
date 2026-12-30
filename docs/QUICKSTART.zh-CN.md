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
pip install "onesay-sdk @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.2.2"

# 含上游LiveKit Python SDK以接入实时WebRTC房间：
pip install "onesay-sdk[rtc] @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.2.2"
```

## 2. 使用标准`livekit.rtc.Room`加入访客AI Agent通话

由调用方直接创建上游`livekit.rtc.Room()`，并通过`connect_livekit_room`完成建连：

```python
import asyncio
from livekit import rtc as livekit_rtc
from onesay.control import OneSayEnvironment, OneSayError
from onesay.rtc import (
    OneSayConsentStateMachine,
    OneSayTokenSource,
    attach_consent_observer,
    connect_livekit_room,
    grant_visitor_consent,
    withdraw_visitor_consent,
)

async def run_call(join_secret: str, ui) -> None:  # ui: 你自己的界面或终端
    token_source = OneSayTokenSource.guest(
        join_secret=join_secret,
        display_name="Visitor",
        environment=OneSayEnvironment.PRODUCTION,
    )
    room = livekit_rtc.Room()
    consent = OneSayConsentStateMachine()
    observer = attach_consent_observer(room, state_machine=consent, token_source=token_source)
    # 由访客自己按下，按一次只发一次请求；失败时告诉访客，代码不重发。
    async def on_allow_pressed() -> None:
        try:
            await grant_visitor_consent(token_source, notice_version="v1", state_machine=consent)
        except OneSayError:
            ui.show_message("We couldn't confirm your choice. Please press again.")

    async def on_withdraw_pressed() -> None:
        try:
            await withdraw_visitor_consent(token_source, state_machine=consent)
        except OneSayError:
            ui.show_message("We couldn't confirm the withdrawal. Please press again.")

    try:
        await connect_livekit_room(room, token_source, consent_state_machine=consent)
        ui.allow_button.on_press(on_allow_pressed)
        ui.withdraw_button.on_press(on_withdraw_pressed)
        await ui.wait_for_hang_up()
    finally:
        observer.detach()
        await room.disconnect()
        token_source.clear_secrets()
```

**只有访客自己按下，才能给出或撤回用户同意。** 授予和撤回方法只能在访客按下按钮的处理函数里调用，不能在加入、重连、定时器或后台调用。按一次只发一次请求。请求失败或没有收到答复时，告诉访客尚未确认，由访客再按一次；即使错误标记为可重试，也不要用代码自动重发。收到确认之前，状态应显示为“未确认”，不要显示为“未同意”，因为请求可能已经生效。只有撤回请求成功后，才能显示已撤回。

`OneSayTokenSource`会向`POST /v1/agent-calls/join`请求加入凭据，仅在内存中缓存返回的`rejoin_secret`以支持重连；`connect_livekit_room`将`(server_url, participant_token)`直接交给`room.connect(...)`并立即清空内存中的Token引用。`room`上的全部上游音频、视频、数据轨道、流与RPC接口均可直接使用。

可以取消`connect_livekit_room()`，也可以用`asyncio.wait_for`限时。代码会立即继续；已经开始的加入在后台完成，随后离开该房间。**再次尝试时请使用新的`Room`**：如果沿用同一个`Room`，第一次的离开会让第二次加入也断开。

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

## 6. 端到端加密媒体（E2EE）

以`media_encryption="e2ee"`创建的房间连接由OneSay为每位参与者签发32字节媒体密钥，`OneSayMediaKeyController`通过`room.e2ee_manager.key_provider.set_key(...)`把密钥装入上游LiveKit：

```python
from livekit import rtc as livekit_rtc
from onesay.control import OneSayError
from onesay.rtc import (
    LiveKitKeyProviderSink,
    OneSayMediaKeyController,
    OneSayTokenSource,
    attach_media_key_controller,
    connect_livekit_room,
    create_livekit_e2ee_options,
)

token_source = OneSayTokenSource.authenticated(
    control,
    room_id=room_id,
    app_session_id=app_session_id,
    media_encryption="e2ee",
)
room = livekit_rtc.Room()
await connect_livekit_room(
    room,
    token_source,
    options=livekit_rtc.RoomOptions(e2ee=create_livekit_e2ee_options()),  # 只加密媒体
)
admission = token_source.last_admission
if admission is None or admission.connection_id is None or admission.room_id is None or admission.connection_generation is None:
    await room.disconnect()  # 缺少这些ID就无法获取媒体密钥，先离开通话
    raise RuntimeError("the admission names no RTC connection")
keys = OneSayMediaKeyController.from_control(
    control=control,
    connection_id=admission.connection_id,
    room_id=admission.room_id,
    connection_generation=admission.connection_generation,
    sink=LiveKitKeyProviderSink.from_e2ee_manager(room.e2ee_manager),
    local_identity=lambda: room.local_participant.identity,
    failed=lambda error: print("media keys unavailable:", error.raw_code),
)
media_keys = attach_media_key_controller(room, keys)  # 首次读取前先开始监听，中间不插入await
try:
    await keys.refresh()  # 发布任何本地轨道前先装好密钥
except OneSayError:
    media_keys.detach()
    keys.dispose()
    await room.disconnect()  # 没有密钥就离开通话
    raise
# 之后用标准livekit.rtc接口发布麦克风。
```

`create_livekit_e2ee_options()`选用HKDF派生帧密钥（`KeyDerivationFunction.HKDF`，需要`livekit>=1.1.6`），沿用上游默认的棘轮盐值，因此每位参与者派生出的帧密钥与JavaScript、Swift、Go和C++ SDK相同。`RoomOptions(e2ee=...)`只加密音视频，与JavaScript SDK一致；上游已将它标为弃用（`Room.connect`会发出`DeprecationWarning`），而替代它的`encryption`还会加密数据包，并非每个OneSay参与者都能读取。

密钥如何保持最新：

- `connect_livekit_room`返回后立即挂接控制器，中间不插入`await`，然后再调用`refresh()`。这样首次读取期间到达的轮换通知和轨道都会交给控制器处理，不会丢失。
- 通话加入时获取一次密钥。SDK不轮询，客户端也不会让密钥过期。
- 有成员离开、失去订阅权限或有新发布者加入时，LiveKit服务端会在主题`onesay.e2ee.rotate`上以可靠数据发送轮换通知。通知没有发送方参与者，也不含密钥字节。控制器随后调用一次`getRTCMediaKeys`；其他参与者在同一主题上发送的数据一律忽略。
- 加密失败（`e2ee_state_changed`）、收到未知发布者的轨道（`track_subscribed`）或重连（`reconnected`）也会刷新一次。若没有拿到新密钥，之后的尝试依次等待1、2、4、8、16秒，然后停止。
- 后台刷新失败时保留已安装的密钥，绝不挂断通话；重试用尽后调用一次`failed`。
- 其他发布者的密钥先于本地发送端密钥安装，之后发布的本地轨道也会使用发送端当前的密钥索引。发送端密钥要等密钥索引启用成功后才算安装完成，因此启用失败后，下一次刷新会重新安装并启用。

## 常见问题

| 错误 / 现象 | 含义与处理 |
| --- | --- |
| `sdk.forbidden_server_credential` | 向`OneSayControlClient`传入了`osp_*`密钥——请传入短期用户/设备Token，或在受信任后端改用`OneSayServerClient` |
| `grant_missing`（403）或`room_closed`（409） | 准入被拒绝或房间已关闭——请先重新获取授权，不要直接重试 |
| `pairing_code_invalid`（400）或`pairing_session_expired`（410） | 6位配对码格式无效或已过期——请在设备上重新发起配对 |
| `sdk.webhook_signature_invalid` | HMAC-SHA256不匹配或时间戳超出`tolerance_seconds`——请核对原始未解析请求体字节与签名密钥 |
| 调用`clear_secrets()`后出现`sdk.request_cancelled` | 符合预期——每次新通话请创建新的`OneSayTokenSource` |
| `refresh()`抛出`sdk.rtc_encryption` | 媒体密钥响应被拒绝或校验不通过，其中的密钥一个都没有安装——请断开后重新加入 |

## 下一步

- [快速入门示例脚本（英文）](../examples/voice_agent_quickstart.py)
- [OneSay开发者文档与API参考](https://developers.onesay.com/zh-CN/)
- [OneSay Swift SDK](https://github.com/OneSay-AI/onesay-swift-sdk)
- [OneSay Android SDK](https://github.com/OneSay-AI/onesay-android-sdk)
