# 更新日志

[English](CHANGELOG.md) | [简体中文](CHANGELOG.zh-CN.md)

## 0.1.0（预览版）

OneSay Python SDK（`onesay-sdk`，导入名`onesay`）首个预览版本。0.x期间API可能变化。

### 新增

- **`onesay.control`（仅Python 3.10+标准库）：** 确定性OpenAPI生成的操作描述与不可变`dataclass` DTO、`OneSayControlClient`（构造时及每次`token_provider`返回时均拒绝`osp_*`服务端密钥）、`OneSayServerClient`（供受信任后端使用`osp_*` API密钥或Bearer Token）、有界流式`UrllibOneSayTransport`（中枢`1 MiB` / RTC与访客`64 KiB`上限，拒绝重定向）、规范JSON与SHA-256同意摘要工具、`Idempotency-Key`校验、Authority Revision工具、结构化`OneSayError`、RFC 8628硬件伴侣二维码配对工具（`parse_pairing_qr_url`、`lookup_device_pairing`、`claim_device_pairing`、`list_my_devices`），以及恒定时间HMAC-SHA256 Webhook验签与防重放窗口校验（`verify_webhook_signature`、`verify_webhook_headers`）。
- **`onesay.rtc`（LiveKit原生组合）：** 支持访客通话链接（内存态`rejoin_secret`轮换与并发安全的`clear_secrets()`）、带HTTP 202准备重试的已认证房间准入以及设备发起通话的`OneSayTokenSource`；直接操作调用方未修改`livekit.rtc.Room()`的薄辅助函数`connect_livekit_room(room, token_source)`；单调`(state, epoch)`状态机`OneSayConsentStateMachine`与非侵入式`attach_consent_observer`；支持RFC 5869 HKDF-SHA256与瞬态错误保活密钥的可选`OneSayE2EEKeyPoller`；以及断线后`fetch_call_end_reason`诊断辅助。
- **快速入门示例（`examples/voice_agent_quickstart.py`）：** 结合未修改`livekit.rtc.Room`、`OneSayTokenSource`、`connect_livekit_room`、`attach_consent_observer`与RFC 8628硬件伴侣扫码配对的完整脚本。

### 已知限制

- 实时WebRTC媒体建连需安装可选扩展`[rtc]`（`livekit>=1.0.0`）。
- SDK核心包不包含旧版非LiveKit的Task WebSocket二进制听写通道。
