# Third-party notices

This SDK's own source is licensed under Apache-2.0; see `LICENSE`. Its core Control and RTC state-machine layers (`onesay.control` and core `onesay.rtc`) use only the Python 3.10+ standard library and include no vendored third-party source code. When you install the optional `[rtc]` extra for live WebRTC room connections, pip resolves the upstream package below under its own license. Applications that bundle or distribute it must keep its notices.

| Package | Version | License | Source |
| --- | --- | --- | --- |
| `livekit` (`livekit/python-sdks`, optional `[rtc]` extra) | >= 1.0.0 | Apache-2.0 | https://github.com/livekit/python-sdks |

`livekit` brings in its own transitive dependencies (including `livekit-ffi` native binaries and protobuf packages) according to its upstream packaging metadata. Read the upstream repository's `LICENSE` and `NOTICE` files for full transitive license terms.
