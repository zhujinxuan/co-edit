# 支持按单条审阅意见（per-hunk）异步推送给 Agent

Type: feature
Status: resolved

## 背景与需求

当前 `co-edit` 仅在页面顶部提供全局「推送审阅意见给 Agent」按钮，会将整个工作区的全部非默认意见一次性打包推送。实际审阅时，用户往往是逐条审阅、按单条意见触发异步工作流让 Agent 局部修订并返回结果。

## 期望行为

1. 在第四栏「审阅意见」单元格下方增加一个**针对当前 hunk 的推送按钮**（如「推送此条意见」），点击后先保存该条状态，再仅针对该 hunk（附带 workspace / state 路径与该 hunk ID、状态、选择和批注）触发 live-push 异步工作流。
2. 明确异步反馈链路：Agent 处理完单条意见并更新对应 hunk JSON 后，页面通过 SSE / 状态标识体现该条意见已推送、处理中或已返回新版，避免整页阻塞或重复全量提交。
3. 评估顶部「全量推送审阅意见」按钮的保留必要性（保留为次级操作、仅推送未推送过的变更，或视 per-hunk 体验决定是否移除）。
4. 参考此前康平相关审阅 package 的异步回调工作流设计，保持交互顺滑一致。

## 参考

- 相关代码：`src/co_edit/ui_template.py`、`src/co_edit/server.py`、`src/co_edit/live_push.py`

## Comments

- 2026-12-11: 用户在审阅康平 10MW 微观选址报告时提出，记录至 Ticket 后续统一排期实现。
- 2026-12-11: 已由 [v2 Ticket 03](../../co-edit-v2/issues/03-per-hunk-manual-async-push-and-wake-digest.md) 解决。移除顶部全量推送；每条 hunk 可先保存再单独推送，回执记录实际发送的版本、轮次和批注。Chromium 对接本地模拟 Hub 验证仅投递选中的 hunk，其他意见未被发送。
