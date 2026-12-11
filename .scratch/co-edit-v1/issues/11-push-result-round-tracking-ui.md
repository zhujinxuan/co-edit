# 意见推送处理后的异步回调结果与多轮反馈展示

Type: feature
Status: resolved

## 背景与需求

当审阅者在 `co-edit` 中将某条（或全部）审阅意见 push 给 Agent 后，Agent 会异步处理并更新 `hunks/*.json`（进入第二轮或后续轮次）。目前页面仅通过 SSE 顶部横幅提示「工作区文件已更新，点击刷新」，无法在单条 hunk 上直观看到：
- 该条意见是否已推送、是否已被 Agent 处理完成；
- Agent 处理完后的回复说明 / 第二轮改动摘要（处理结果回传展示）；
- 哪些意见是本轮已处理待复核、哪些仍是上一轮旧意见。

## 期望行为

1. 参考此前康平审阅工作流的第二轮反馈展示方式，为每条 hunk 记录并展示推送/处理生命周期状态（例如：已推送等待中 → Agent 已处理并回传结果 → 审阅者二次确认）。
2. 定义清晰的回传渠道（例如通过 `hunks/*.json` 扩展字段如 `agent_reply` / `round_notes` 或独立的 `feedback.json` / state 扩展，配合 SSE 局部更新或刷新后高亮展示）。
3. 与 Ticket 08（按单条意见异步 push）协同设计，实现「逐段 push → 异步处理 → 结果回传并就地展示」的闭环体验。

## 参考

- 关联 Ticket：`08-per-hunk-async-push-button.md`
- 相关代码：`src/co_edit/ui_template.py`、`src/co_edit/server.py`、`src/co_edit/workspace.py`

## Comments

- 2026-12-11: 用户在审阅康平 10MW 微观选址报告时提出，与 Ticket 07/08/09 一起由后端同步实现。
- 2026-12-11: 已由 [v2 Ticket 04](../../co-edit-v2/issues/04-sse-hunk-hot-patch-and-multi-round-feedback-ui.md) 解决。SSE 就地更新目标卡片的轮次、回复、历史与 DOCX 联动预览；确认绑定当前 hunk 版本，旧批准不自动生效。Chromium 双标签页验证：仅归档仍与回执匹配的批注，重复归档无副作用，其他已保存意见和编辑焦点不受影响。
