# 活跃会话下拉列表未包含当前 Antigravity 会话

Type: bug
Status: resolved

## 背景与现象

在 `co-edit init ... --session-id <antigravity-conversation-id>` 启动后，顶部 live-push 工具栏虽然在右侧输入框中预填了 Antigravity 的 `session_id`，但左侧「选择活跃会话」下拉列表中仅列出了 `omp` 会话，不包含当前正在使用的 Antigravity 会话（实测 `GET http://127.0.0.1:17321/sessions` 仅返回 `harness: "omp"` 的记录）。

## 期望行为

1. 排查 Antigravity 会话未出现在 live-push Hub `/sessions` 中的原因（是 Antigravity 侧未主动注册、心跳协议不同，还是 `co-edit` 侧过滤/展示逻辑问题）。
2. 当工作区配置了有效 Antigravity `session_id`（或 Antigravity 插件已连入 Hub）时，活跃会话下拉列表应能正确显示并标明该 Antigravity 会话的在线状态，避免用户困惑「填了 ID 但不在活跃会话里」。

## 参考

- 现场截图与复现：康平 10MW 微观选址报告 co-edit 工作区（`2026-12-11-kp-micrositing-10mw/drafts/coedit-main`）
- 相关代码：`src/co_edit/live_push.py`、`src/co_edit/ui_template.py`

## Comments

- 2026-12-11: 用户在审阅康平 10MW 微观选址报告时反馈，按要求记录至 Ticket 后续统一修改。
- 2026-12-11: 已由 [v2 Ticket 01](../../co-edit-v2/issues/01-antigravity-announce-and-sse-session-subscription.md) 解决。Hub `/sessions` 尚未返回的工作区配置会话仍可选，并标注「待校验，推送时按需验证」。服务端对同一会话和 Hub PID 只主动登记一次；Hub 验证后使用在线条目。模拟 Hub 回归覆盖 PID 变化后重新登记；Chromium 确认待校验条目可见。
