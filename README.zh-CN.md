<picture><source media="(prefers-color-scheme: dark) and (max-width: 600px)" srcset="assets/banner-dark-640.png"><source media="(prefers-color-scheme: light) and (max-width: 600px)" srcset="assets/banner-light-640.png"><source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark-1280.png"><img alt="OneSay Python SDK：面向Python应用与后端服务的实时语音和中枢API" src="assets/banner-light-1280.png" width="100%"></picture>

# OneSay Python SDK

为Python 3.10+应用与后端服务接入OneSay中枢API、恒定时间Webhook验签、RFC 8628硬件配对及LiveKit原生实时语音通话：基于OpenAPI生成的零外部依赖中枢契约层，加上与未修改上游[`livekit/python-sdks`](https://github.com/livekit/python-sdks)（`livekit.rtc.Room`）透明组合的加入前`OneSayTokenSource`。

**预览版** · Python 3.10+ · 核心零第三方依赖 + 可选`[rtc]`扩展（`livekit>=1.1.6`） · [English](README.md) | [简体中文](README.zh-CN.md)

> 预览期间API可能变化。

## 功能

| 能力 | 说明 |
| --- | --- |
| LiveKit原生组合 | `OneSayTokenSource`与`connect_livekit_room(room, token_source)`直接操作调用方持有的标准`livekit.rtc.Room()`实例，不封装也不隐藏上游媒体、文本流、字节流或RPC接口 |
| 加入前准入模式 | 支持访客通话链接（`POST /v1/agent-calls/join`，内存态`rejoin_secret`轮换）、已认证房间准入（`POST /v1/rtc/connections`，内置HTTP 202准备态重试）及设备发起通话（`POST /v1/devices/{device_id}/agent-calls`） |
| 客户端与服务端隔离 | `OneSayControlClient`在构造时与每次`token_provider`返回时均拒绝`osp_*`服务端密钥；`OneSayServerClient`明确供受信任后端使用`osp_*` API密钥或Bearer Token |
| 核心零外部依赖 | `onesay.control`与`onesay.rtc`核心层仅依赖Python 3.10+标准库，内置有界流式HTTP传输（中枢`1 MiB` / RTC与访客`64 KiB`上限）并拒绝3xx重定向 |
| 访客内容同意 | 提供单调`(state, epoch)`状态机`OneSayConsentStateMachine`、非侵入式`attach_consent_observer(room, ...)`以及直接席位`grant_visitor_consent`/`withdraw_visitor_consent`接口 |
| 端到端加密媒体 | `OneSayMediaKeyController`在通话加入时把OneSay为每位参与者签发的媒体密钥装入上游LiveKit密钥提供器，此后只在服务端轮换通知、重连或有界自愈时刷新（不轮询），瞬态错误时保留已安装的密钥，绝不挂断通话 |
| 硬件配对与Webhook | 提供RFC 8628二维码URL解析与Crockford Base32规范化（`parse_pairing_qr_url`、`lookup_device_pairing`、`claim_device_pairing`、`list_my_devices`），以及恒定时间HMAC-SHA256验签与防重放窗口校验（`verify_webhook_signature`、`verify_webhook_headers`） |

## 架构

| 模块 | 依赖 | 职责 |
| --- | --- | --- |
| `onesay.control` | 仅Python 3.10+标准库 | 生成的OpenAPI操作描述与不可变`dataclass` DTO、`OneSayControlClient`、`OneSayServerClient`、有界`UrllibOneSayTransport`、规范JSON与同意SHA-256工具、`Idempotency-Key`校验、`OneSayError`、RFC 8628硬件配对及HMAC-SHA256 Webhook验签 |
| `onesay.rtc` | Python 3.10+标准库 + 可选`livekit>=1.1.6`（`[rtc]`扩展） | `OneSayTokenSource`、薄辅助函数`connect_livekit_room(room, token_source)`、单调`OneSayConsentStateMachine`与`attach_consent_observer`、E2EE媒体密钥（`OneSayMediaKeyController`与`attach_media_key_controller`），以及断线后`fetch_call_end_reason`诊断辅助 |

## 环境要求

- **Python 3.10或更高版本**（核心层`onesay.control`与全部单元测试、契约向量测试无需安装任何第三方依赖包）。
- **可选上游LiveKit Python SDK：** 如需通过`livekit.rtc.Room`建立实时WebRTC通话，请安装`[rtc]`可选扩展（`livekit>=1.1.6`）。
- **OneSay账号和项目。** 默认连接`OneSayEnvironment.PRODUCTION`（`https://api.onesay.com`）。如需连接其他地域节点，请传入`OneSayEnvironment.custom(url)`；实时媒体地址由加入前准入响应动态下发。

## 安装

直接通过HTTPS从GitHub安装：

```bash
# 核心中枢API、Webhook验签、硬件配对与TokenSource（零外部依赖）：
pip install "onesay-sdk @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.2.1"

# 含上游LiveKit Python SDK以接入实时WebRTC房间：
pip install "onesay-sdk[rtc] @ git+https://github.com/OneSay-AI/onesay-python-sdk.git@v0.2.1"
```

在代码中使用`import onesay`导入。

## 快速入门

### 使用未修改上游`livekit.rtc.Room`加入访客AI Agent通话

```python
import asyncio
from livekit import rtc as livekit_rtc
from onesay.control import OneSayEnvironment
from onesay.rtc import (
    OneSayConsentStateMachine,
    OneSayTokenSource,
    attach_consent_observer,
    connect_livekit_room,
)

async def main(join_secret: str) -> None:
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
        # 标准livekit.rtc.Room上的全部音视频、数据轨道、流与RPC接口均可直接使用。
    finally:
        observer.detach()
        await room.disconnect()
        token_source.clear_secrets()

asyncio.run(main(join_secret))
```

### 后端中枢API与Webhook验签

```python
from onesay.control import (
    OneSayEnvironment,
    OneSayServerClient,
    assert_valid_webhook_signature,
    parse_webhook_event,
)

# 受信任后端服务使用OneSayServerClient传入服务端API密钥：
server = OneSayServerClient(
    environment=OneSayEnvironment.PRODUCTION,
    api_key=server_api_key,
)

# 使用恒定时间比对校验入站Webhook HMAC-SHA256签名与防重放时间窗口：
assert_valid_webhook_signature(
    raw_body_bytes,
    signature=request_headers["X-OneSay-Signature"],
    secret=webhook_signing_secret,
    timestamp=request_headers["X-OneSay-Timestamp"],
    tolerance_seconds=300,
)
event = parse_webhook_event(raw_body_bytes)
```

### 硬件伴侣二维码配对（RFC 8628）

```python
from onesay.control import (
    DevicePairingConfirmRequest,
    OneSayControlClient,
    OneSayEnvironment,
    parse_pairing_qr_url,
)

parsed = parse_pairing_qr_url(scanned_url)
client = OneSayControlClient(
    environment=OneSayEnvironment.PRODUCTION,
    token_provider=fetch_short_lived_user_token,
)

lookup = client.lookup_device_pairing(parsed.user_code)
claimed = client.claim_device_pairing(
    DevicePairingConfirmRequest(
        user_code=parsed.user_code,
        workspace_mode="personal_default",
    )
)
devices = client.list_my_devices()
```

关键说明：

- **默认环境：** 省略`environment`（或传入`OneSayEnvironment.PRODUCTION`）默认连接`https://api.onesay.com`。连接其他地域节点时传入`OneSayEnvironment.custom(url)`。
- **严格的客户端与服务端凭据隔离：** 分发给终端用户的客户端应用必须使用`OneSayControlClient`并传入短期用户/设备Token（构造时与每次`token_provider`返回时均拒绝`osp_*`密钥）。受信任后端服务使用`OneSayServerClient`。
- **服务端权威校验JWT过期：** SDK不在本地拿系统时钟比对JWT `exp`，避免时钟偏差导致误拒。
- **音频与WebRTC控制权：** OneSay不封装`livekit.rtc.Room`，不对WebRTC建连套外层超时，也不接管宿主音频库。

包含已认证房间准入、访客内容同意与端到端加密媒体的完整步骤请阅读[快速入门](docs/QUICKSTART.zh-CN.md)。

## 示例

| 示例 | 说明 |
| --- | --- |
| [`examples/voice_agent_quickstart.py`](examples/voice_agent_quickstart.py) | 完整示例脚本，演示未修改`livekit.rtc.Room`、`OneSayTokenSource`、`connect_livekit_room`、`attach_consent_observer`与RFC 8628硬件伴侣二维码配对 |

## 文档

- [快速入门：在Python中接入AI Agent通话、Webhook与硬件配对](docs/QUICKSTART.zh-CN.md)
- [快速入门示例脚本（英文）](examples/voice_agent_quickstart.py)
- [OneSay开发者文档与API参考](https://developers.onesay.com/zh-CN/)
- [更新日志](CHANGELOG.zh-CN.md)

## 安全

请假定客户端代码、协议及离开受信任服务器后的连接材料均可被不受信任的客户端观察和复现。客户端内的检查不授予任何权限，所有鉴权、用户同意、委托与额度检查均由OneSay服务端统一执行。

切勿在面向终端分发的客户端应用中嵌入`osp_*`服务端API密钥，也不要在日志中输出真实凭据、join secret或rejoin secret。

报告安全漏洞请见[SECURITY.zh-CN.md](SECURITY.zh-CN.md)。

## 参与贡献

请见[CONTRIBUTING.zh-CN.md](CONTRIBUTING.zh-CN.md)。

## 联系方式

- SDK咨询：`sdk@onesay.com`
- 安全报告：`security@onesay.com`（见[SECURITY.zh-CN.md](SECURITY.zh-CN.md)）

## 许可证

OneSay自身源代码采用Apache License 2.0，详见[LICENSE](LICENSE)与[NOTICE](NOTICE)。

第三方软件包保留各自许可证（包括`livekit/python-sdks`），列于[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
