# 会话列表改用订阅推送（SSE）替代手动「刷新会话」按钮

Type: enhancement
Status: resolved

## 背景与需求

当前 `co-edit` 顶部 live-push 工具栏提供手动「刷新会话」按钮，需要用户显式点击去拉取 `/api/live-push/sessions`。

## 期望行为

1. 核查此前康平相关实现及 live-push Hub 是否已支持会话变更订阅（SSE / subscribe 机制）。
2. 若 Hub 支持订阅（或由 `co-edit` 服务端轻量监听并通过现有 `/w/<name>/api/events` SSE 推送会话列表变化），则自动实时更新活跃会话列表与在线状态，去掉或弱化手动「刷新会话」按钮。

## 参考

- 相关代码：`src/co_edit/server.py`（SSE `/api/events`）、`src/co_edit/live_push.py`、`src/co_edit/ui_template.py`

## Comments

- 2026-12-11: 用户在审阅康平 10MW 微观选址报告时提出，记录至 Ticket 后续统一排期实现。
- 2026-12-11: 已由 [v2 Ticket 01](../../co-edit-v2/issues/01-antigravity-announce-and-sse-session-subscription.md) 解决。工作区共享服务端 Hub 轮询，通过 SSE 自动更新在线状态与会话列表；保留小型立即刷新图标。模拟 Hub 回归覆盖初始及变更事件；Chromium 验证刷新不覆盖手动填写的会话 ID。
