# 活跃会话下拉列表未包含当前 Antigravity 会话

Type: bug
Status: needs-triage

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
