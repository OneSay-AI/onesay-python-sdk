# 安全

## 报告漏洞

请私下发送到`security@onesay.com`，不要提交公开的issue。

请写明SDK版本、Python版本与操作系统、复现步骤和影响。不要发送凭据、API密钥、join secret或访问令牌。OneSay会在3个工作日内确认收到。

## 支持的版本

预览期间，安全修复只提供给最新发布的版本。

| 版本 | 安全修复 |
| --- | --- |
| 最新发布的版本 | 提供 |
| 更早的版本 | 不提供 |

## 本SDK的安全前提

- **严格隔离客户端与服务端凭据。** 面向终端分发的客户端应用必须使用`OneSayControlClient`与短期用户或设备Bearer Token（在初始化及每次`token_provider`返回时都会拒绝`osp_*`服务端密钥）。`OneSayServerClient`仅用于受信任的后端服务器。
- **服务端权威鉴权。** 所有授权、用户同意、委托与额度检查均在OneSay服务器端执行，对绕过本SDK的客户端同样如此。
- **挂断时清空通话凭据。** 通话结束时请调用`token_source.clear_secrets()`，并为下一次通话创建新的`OneSayTokenSource`。
- **恒定时间校验入站Webhook。** 请使用`verify_webhook_signature`或`verify_webhook_headers`并配置防重放窗口，切勿使用普通字符串比对。
- **谨慎对待日志。** 不要记录API密钥、Bearer Token、join secret、rejoin secret、连接材料或用户内容。

## 依赖

核心模块（`onesay.control`与`onesay.rtc`核心）仅依赖Python 3.10+标准库。安装可选`[rtc]`扩展后，pip会引入上游`livekit`（`>= 1.0.0`，`livekit/python-sdks`），列于`THIRD_PARTY_NOTICES.md`。如果你认为问题出在某个依赖中，请按上述方式告诉OneSay，也可以向其维护者报告。

## 你的责任

后端的凭据存储与签发、密钥轮换、Webhook端点的TLS与网络防护以及用户数据由你负责。
