# 更新日志

[English](CHANGELOG.md) | [简体中文](CHANGELOG.zh-CN.md)

## 0.2.2（预览版）

### 变更

- **快速入门的内容同意示例仅在访客按键时发送**。在`examples/voice_agent_quickstart.py`与`docs/QUICKSTART.zh-CN.md`中，输入`g`并回车授予内容同意，输入`w`并回车撤回：一次按键只发送一次请求，失败或未获答复时仅提示未确认，不会由代码自动重试；无终端时不发送任何同意请求。
- **接口约定协议9、10和11列为已提供服务**。`SERVED_CONTRACT_PROTOCOLS`现为`(5, 6, 7, 8, 9, 10, 11)`，`CURRENT_CONTRACT_PROTOCOL`为`11`（SDK默认仍为`5`）；`listDevices`与`getDevice`现支持协议声明请求头。
- **`DeviceSummary`新增可选字段`call_setup`与`last_firmware_update`**。声明接口约定协议11的调用方可在`listDevices`与`getDevice`响应中读取`call_setup`。

### 修复

- **取消加入房间不再影响进程**。`livekit`低于1.4.0时，在加入过程中取消`connect_livekit_room()`（包括`asyncio.wait_for`超时），访客会留在房间里，约15秒后整个进程会退出。现在调用会立即返回，加入在后台完成后随即离开房间。再次尝试时请使用新的`Room`。
- **缺少LiveKit Python SDK时的安装提示现在可用**。之前`create_livekit_e2ee_options()`与快速入门脚本给出的命令无法使用，现在改为`pip install 'livekit>=1.1.6'`，也就是`[rtc]`扩展所安装的包。
- **端到端加密示例可通过类型检查**。`last_admission`及其中的ID都可能为空，快速入门现在会先检查，再创建媒体密钥控制器。

## 0.2.1（预览版）

### 变更

- **E2EE媒体密钥不再轮询**。`OneSayMediaKeyController`取代`OneSayE2EEKeyPoller`。通话加入时获取一次密钥（`await refresh()`），此后只在收到服务端轮换通知（主题为`onesay.e2ee.rotate`、没有发送方参与者的LiveKit可靠数据）、房间重连，或加密失败、收到未知发布者的轨道后有界自愈时刷新。`attach_media_key_controller(room, controller)`把上游`livekit.rtc.Room`的事件接入控制器，`is_media_key_rotation_packet`负责确认通知来自服务端。应在房间连接后、首次`refresh()`之前立即挂接：首次读取期间到达的通知和轨道都会保留，在它之前发生的事件不会单独触发读取。15秒轮询循环、`start()`与`stop()`、`DEFAULT_E2EE_POLL_INTERVAL_SECONDS`、`OneSayE2EEKeyPollErrorEvent`、按时间激活发送端密钥以及HKDF二次派生选项均已移除：密钥按签发原样安装，由LiveKit自行派生帧密钥。
- **`[rtc]`扩展需要`livekit>=1.1.6`**，这是上游`KeyProviderOptions`首个可以选择密钥派生函数的版本。遇到更旧的`livekit`时，`create_livekit_e2ee_options()`以`sdk.rtc_encryption`拒绝。
- **只加密媒体**。示例以`livekit.rtc.RoomOptions(e2ee=...)`传入E2EE选项，只加密音视频，与JavaScript SDK一致。上游的`encryption`选项还会加密数据包，并非每个OneSay参与者都能读取；上游已将`e2ee`标为弃用，因此`Room.connect`会发出`DeprecationWarning`。

### 修复

- **E2EE帧密钥与其他OneSay SDK一致**。`create_livekit_e2ee_options()`选用HKDF（`KeyProviderOptions(key_derivation_function=KeyDerivationFunction.HKDF)`），沿用上游默认的棘轮盐值，同一媒体密钥派生出的帧密钥与JavaScript、Swift、Go和C++ SDK相同。此前版本沿用LiveKit原生默认的PBKDF2，在混合E2EE通话中，本SDK与其他SDK无法解密彼此的媒体。本SDK的0.2.1客户端与0.2.0客户端之间同样无法互相解密：同一E2EE通话中的所有Python参与者需要一起升级。
- **发送端启用失败后会重试**。发送端密钥要等密钥索引启用成功后才算安装完成，因此启用失败后，下一次刷新会重新安装并启用，不会跳过。
- **轮次媒体密钥现在会被安装**。接口协议7及以上的`getRTCMediaKeys`为每位发布者返回一个`current_key`（`key_model: "generation"`），不再返回`keys`列表。此前SDK对这类响应一个密钥都没有安装，却仍报告成功。现在会把每个接收端和发送端的`current_key`装入环形槽位`key_generation % 16`并激活发送端槽位；条目缺少`current_key`或校验不通过时直接抛出`sdk.rtc_encryption`，不安装任何密钥。接口协议5和6的纪元密钥仍然支持。

## 0.2.0（预览版）

### 变更

- **设备模式默认使用Agent预设`call`**。`onesay.rtc.DEFAULT_DEVICE_AGENT_PROFILE`现为`call`，即所在环境的实时AI Agent，也是OneSay提供的唯一Agent预设。之前的默认值`voice.realtime.v1`不是Agent预设，所以这类通话不会有Agent加入。对于其他预设，服务会在创建任何内容之前拒绝，返回404 `resource_not_found`（`details.resource`为`agent_profile`）。
- **生成的OpenAPI契约与模型更新至接口协议5–8**。重新生成`generated_spec.py`与`generated_models.py`，包含已提供服务的接口协议`(5, 6, 7, 8)`、`getRTCMediaKeys`协议声明支持、已发布的Agent预设错误码与授权，以及基于轮次的`RTCMediaKeysResource`（`key_model`、`current_key`、可选`keys`与`expires_at`）DTO更新。
- **E2EE密钥轮询器空安全处理与`0.2.0`包版本标记**。`OneSayE2EEKeyPoller`现可安全处理基于轮次的`RTCMediaKeysResource`响应中的可选`keys`列表，导出的`pyproject.toml`与`onesay.__version__`已标记为`0.2.0`。

### 修复

- **回环控制客户端测试不再阻塞事件循环**。在`tests/test_control_client.py`中将同步回环请求移出asyncio事件循环。

## 0.1.0（预览版）

OneSay Python SDK（`onesay-sdk`，导入名`onesay`）首个预览版本。0.x期间API可能变化。

### 新增

- **`onesay.control`（仅Python 3.10+标准库）：** 确定性OpenAPI生成的操作描述与不可变`dataclass` DTO、`OneSayControlClient`（构造时及每次`token_provider`返回时均拒绝`osp_*`服务端密钥）、`OneSayServerClient`（供受信任后端使用`osp_*` API密钥或Bearer Token）、有界流式`UrllibOneSayTransport`（中枢`1 MiB` / RTC与访客`64 KiB`上限，拒绝重定向）、规范JSON与SHA-256同意摘要工具、`Idempotency-Key`校验、Authority Revision工具、结构化`OneSayError`、RFC 8628硬件伴侣二维码配对工具（`parse_pairing_qr_url`、`lookup_device_pairing`、`claim_device_pairing`、`list_my_devices`），以及恒定时间HMAC-SHA256 Webhook验签与防重放窗口校验（`verify_webhook_signature`、`verify_webhook_headers`）。
- **`onesay.rtc`（LiveKit原生组合）：** 支持访客通话链接（内存态`rejoin_secret`轮换与并发安全的`clear_secrets()`）、带HTTP 202准备重试的已认证房间准入以及设备发起通话的`OneSayTokenSource`；直接操作调用方未修改`livekit.rtc.Room()`的薄辅助函数`connect_livekit_room(room, token_source)`；单调`(state, epoch)`状态机`OneSayConsentStateMachine`与非侵入式`attach_consent_observer`；支持RFC 5869 HKDF-SHA256与瞬态错误保活密钥的可选`OneSayE2EEKeyPoller`；以及断线后`fetch_call_end_reason`诊断辅助。
- **快速入门示例（`examples/voice_agent_quickstart.py`）：** 结合未修改`livekit.rtc.Room`、`OneSayTokenSource`、`connect_livekit_room`、`attach_consent_observer`与RFC 8628硬件伴侣扫码配对的完整脚本。

### 已知限制

- 实时WebRTC媒体建连需安装可选扩展`[rtc]`（`livekit>=1.0.0`）。
- SDK核心包不包含旧版非LiveKit的Task WebSocket二进制听写通道。
