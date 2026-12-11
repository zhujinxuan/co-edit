# 04: SSE in-place hunk hot-patch, `/api/hunks` endpoint & multi-round feedback UI

**What to build:** Upgrade workspace SSE to emit targeted `event: hunks_updated` notifications when only hunk contents change (falling back to `event: reload` on structural manifest changes), add `GET /w/<name>/api/hunks`, and hot-patch updated hunk cards in place with `agent_reply`, collapsible `reply_history`, input-focus protection, and safe comment auto-archiving.

**Spec:** [spec.md](../spec.md) (Sections 2, 4 & 5; Ticket `11`)

**Blocked by:** 01: Proactive Antigravity announce, background Hub poller & SSE session push; 02: Per-hunk round/reply schema, content hashing & `state.json` push watermarks; 03: Strictly per-hunk manual async push & single-hunk wake digest

**Status:** ready-for-agent

- [ ] Add `GET /w/<name>/api/hunks?ids=id1,id2` in `src/co_edit/server.py` returning `review_revision` and per-hunk `{hunk_hash, round, agent_reply, reply_history, status_badge, lanes: {source, notes, <proposal_id>...}}`, returning `400` on missing/empty `ids` and `404` on unknown hunk IDs.
- [ ] Upgrade `GET /w/<name>/api/events` in `src/co_edit/server.py` to compare structural fingerprints and per-hunk `hunk_hash` maps on disk changes: emit `event: hunks_updated` with `{"hunk_ids": [...], "review_revision": "..."}` when only hunk content changed, and emit `event: reload` when manifest structure changed or files fail to parse.
- [ ] Update `src/co_edit/ui_template.py` to:
  - Render per-hunk `round` badge, `agent_reply` callout card, and collapsible `<details>` `reply_history` block (`查看历史轮次 (N)`) in the `comment` lane header.
  - Handle `event: hunks_updated` by fetching `/w/<name>/api/hunks?ids=...` and patching ONLY the changed hunk's `source`/`notes`/`proposal` lane content containers and feedback header in place, never touching other hunks' DOM or scroll position.
  - Protect active typing: if the changed hunk's `comment` textarea is unfocused and its value still equals `pushed_comment` (non-empty), archive the previous comment into a collapsible `上轮已推送批注` note, clear the textarea, reset `revise` → `pending`, and save `state.json`; otherwise leave `textarea.value` and focus untouched.
  - Apply a brief visual highlight pulse on patched hunk cards and keep the top reload banner for `event: reload`.
- [ ] Automated `unittest` coverage verifies `event: hunks_updated` on single-hunk JSON edit, `event: reload` on manifest column/order edit, `/api/hunks` payload accuracy and error codes, and rendered `agent_reply` / `reply_history` HTML.
