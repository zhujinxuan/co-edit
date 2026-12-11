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

- Ticket 04 can use `mount.snapshot()` for consistent render and push hashes. After patching `card.dataset.hunkHash` and `card.dataset.round`, call `refreshCardBadges(card)`; `pushLifecycle(card)` derives `idle`, `waiting`, `replied`, or `confirmed`.
- `pushWatermarks.get(id)?.pushed_comment` is the exact delivered comment, separate from the live textarea. Call `editState()` after an archive/reset to use the same save queue as ordinary edits and push receipts. Reconcile a fast agent update that arrives before the browser receives the delivery receipt.
- Checks for central verification: `uv run python -m unittest`, `uv run ruff check src tests`, `uv run mypy src tests`, `uv run lint-imports`. Not run in this worker checkout.
