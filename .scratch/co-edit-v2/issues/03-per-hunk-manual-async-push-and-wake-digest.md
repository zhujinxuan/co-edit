# 03: Strictly per-hunk manual async push & single-hunk wake digest

**What to build:** Remove the top global push button and replace it with a manual per-hunk push button in each hunk's `comment` lane that saves `state.json`, sends a targeted single-hunk wake digest via `POST /w/<name>/api/live-push/send`, records push watermarks, and renders per-hunk push lifecycle badges.

**Spec:** [spec.md](../spec.md) (Section 3; Ticket `08`)

**Blocked by:** 02: Per-hunk round/reply schema, content hashing & `state.json` push watermarks

**Status:** ready-for-agent

- [ ] Add `live_push.format_hunk_push_message(...)` formatting a concise Chinese wake message for a single hunk containing workspace title, `workspace_id`, `workspace_dir`, `state.json` path, the exact target hunk JSON file path, hunk `id`/`title`/`round`, reviewer `status`/`choice`/`comment`, and explicit instructions to revise only that hunk (complete draft, no summaries) and write back `agent_reply` + incremented `round`.
- [ ] Update `POST /w/<name>/api/live-push/send` in `src/co_edit/server.py` to require both `session_id` and `hunk_id` (returning `400` when missing, `404` when `hunk_id` is unknown), send the single-hunk wake message to the Hub, and return `{"ok": true, "hunk_id", "pushed_at", "pushed_hunk_hash", "pushed_round"}`.
- [ ] Update `src/co_edit/ui_template.py`:
  - Remove the top toolbar global push button (`推送审阅意见给 Agent`).
  - Add a per-hunk `推送此条意见` button and lifecycle status badge (`idle` / `已推送 · 等待 Agent 处理中…` / `Agent 已更新 · 第 N 轮待复核` / `已确认`) in every hunk's `comment` lane footer.
  - Disable the button when `status === "pending"` with no `choice` and empty `comment` (with tooltip `请先选择方案、修改状态或填写批注`) or when `session_id` is empty.
  - Clicking flushes `state.json`, sends `POST /w/<name>/api/live-push/send` with `hunk_id`, persists returned watermarks (`pushed_at`, `pushed_hunk_hash`, `pushed_round`, `pushed_comment`) into `state.json`, and applies a 1.5 s anti-double-click cooldown without permanently locking re-pushes during `waiting`.
- [ ] Automated `unittest` coverage verifies missing/unknown `hunk_id` errors, single-hunk digest formatting and Hub forwarding, watermark fields in the send response, absence of the top global push button, and presence of per-hunk push controls in rendered HTML.
