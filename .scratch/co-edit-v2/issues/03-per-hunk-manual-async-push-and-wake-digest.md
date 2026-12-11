# 03: Strictly per-hunk manual async push & single-hunk wake digest

**What to build:** Remove the top global push button and replace it with a manual per-hunk push button in each hunk's `comment` lane that saves `state.json`, sends a targeted single-hunk wake digest via `POST /w/<name>/api/live-push/send`, records push watermarks, and renders per-hunk push lifecycle badges.

**Spec:** [spec.md](../spec.md) (Section 3; Ticket `08`)

**Blocked by:** 02: Per-hunk round/reply schema, content hashing & `state.json` push watermarks

**Status:** resolved

- [x] `live_push.format_hunk_push_message(...)` sends one hunk's saved feedback, exact JSON path, revision and round, plus full-draft and atomic callback instructions.
- [x] `POST /w/<name>/api/live-push/send` requires `session_id` and `hunk_id` (`400` when missing, `404` for an unknown hunk). A successful receipt returns `ok`, `hunk_id`, `pushed_at`, `pushed_hunk_hash`, `pushed_round`, and `pushed_comment`.
- [x] Each comment lane has a per-hunk `推送此条意见` control and lifecycle badge; the global send control is removed. Sending requires loaded state, a session, and non-default feedback. A 1.5-second click cooldown does not lock the hunk while waiting on the agent.
- [x] Browser saves before send and serializes the receipt save with in-flight edits. Only a current-hash acknowledgment confirms a revised hunk; prior `approved` status alone does not, and `确认此版本` supports reapproval.
- [x] Renderer and loopback coverage includes per-hunk controls, required/unknown hunk IDs, Hub forwarding, exact inline/file-backed paths, payload-bound receipt fields despite edits during delivery, and fail-closed handling for unreadable state or nonrenderable snapshots.

## Answer

- Push and SSE share the `mount.snapshot()` hunk identity. The browser saves exact receipt watermarks through the ordinary save queue while keeping edits made during delivery. If the agent patches the card before the receipt arrives, comment archival waits for the receipt and uses the conditional per-hunk endpoint, not the ordinary save queue.
- **Verification:** The loopback tests in [`test_workspace_server.py`](../../../tests/test_workspace_server.py) cover exact inline/file-backed wake paths, receipts bound to the sent digest despite edits during delivery, and failure without a wake if the saved review cannot be read. In Chromium, pushing `alpha` delivered only `alpha` and recorded the exact delivered round and comment; `beta` stayed untouched. A stale approval did not confirm the updated card; explicit reapproval did. The [final gates](../spec.md#resolution-and-verification) passed.
