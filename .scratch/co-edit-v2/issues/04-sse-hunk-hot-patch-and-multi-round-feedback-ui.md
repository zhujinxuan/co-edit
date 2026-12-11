# 04: SSE in-place hunk hot-patch, `/api/hunks` endpoint & multi-round feedback UI

**What to build:** Upgrade workspace SSE to emit targeted `event: hunks_updated` notifications when only hunk contents change (falling back to `event: reload` on structural manifest changes), add `GET /w/<name>/api/hunks`, and hot-patch updated hunk cards in place with `agent_reply`, collapsible `reply_history`, input-focus protection, and safe comment auto-archiving.

**Spec:** [spec.md](../spec.md) (Sections 2, 4 & 5; Ticket `11`)

**Blocked by:** 01: Proactive Antigravity announce, background Hub poller & SSE session push; 02: Per-hunk round/reply schema, content hashing & `state.json` push watermarks; 03: Strictly per-hunk manual async push & single-hunk wake digest

**Status:** resolved

- [x] `GET /w/<name>/api/hunks?ids=id1,id2` serves the current review revision, rendered lanes, hunk hash, round, reply, history, and status badge. Missing or empty IDs return `400`; unknown IDs return `404`.
- [x] Workspace SSE emits `hunks_updated` for content-only changes and `reload` for structural changes or parse failures without interrupting `sessions` events.
- [x] Comment lanes show the round, latest reply, and collapsed prior-round history. A short pulse highlights the updated card; structural changes keep the reload banner.
- [x] The browser patches only the updated cards’ replaceable lanes and feedback, leaves expanded DOCX context in place, and never replaces or refocuses the textarea.
- [x] After an agent update, an unfocused textarea is cleared only if it still matches the exact nonblank comment in the delivery receipt. The comment is shown under `上轮已推送批注`, `revise` resets to `pending`, and the normal autosave records the change.
- [x] Loopback and rendering regressions cover the patch endpoint, initial/reconnected streams, a single-hunk edit, structural/parse reloads, and escaped round feedback on the rendered page.

## Answer

- The initial `workspace` frame follows `sessions` on every connection. It carries `structural_fingerprint`, `review_revision`, and `hunk_hashes` so a tab can reconcile edits made before subscribing or while disconnected.
- The browser sends the page’s structural fingerprint with each patch fetch; a mismatch returns `409`. Patch requests are serialized and a hunk notified during a request is fetched again rather than updated from a potentially older response.
- The push receipt and patch both check the archive rule. A patch that races a pending push waits for the exact sent comment from the successful receipt, rather than clearing based on an older watermark.
- Worker changes are ready for centralized automated and browser verification.
