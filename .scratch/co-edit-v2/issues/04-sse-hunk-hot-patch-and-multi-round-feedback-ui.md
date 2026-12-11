# 04: SSE in-place hunk hot-patch, `/api/hunks` endpoint & multi-round feedback UI

**What to build:** Upgrade workspace SSE to emit targeted `event: hunks_updated` notifications when only hunk contents change (falling back to `event: reload` on structural manifest changes), add `GET /w/<name>/api/hunks`, and hot-patch updated hunk cards in place with `agent_reply`, collapsible `reply_history`, input-focus protection, and safe comment auto-archiving.

**Spec:** [spec.md](../spec.md) (Sections 2, 4 & 5; Ticket `11`)

**Blocked by:** 01: Proactive Antigravity announce, background Hub poller & SSE session push; 02: Per-hunk round/reply schema, content hashing & `state.json` push watermarks; 03: Strictly per-hunk manual async push & single-hunk wake digest

**Status:** resolved

- [x] `GET /w/<name>/api/hunks?ids=id1,id2` serves the current review revision, rendered lanes, hunk hash, round, reply, history, and status badge. Missing or empty IDs return `400`; unknown IDs return `404`.
- [x] Workspace SSE emits `hunks_updated` for content-only changes and `reload` for structural changes or parse failures without interrupting `sessions` events.
- [x] Comment lanes show the round, latest reply, and collapsed prior-round history. A short pulse highlights the updated card; structural changes keep the reload banner.
- [x] The browser patches only the updated cards’ replaceable lanes, feedback, and linked previews within expanded DOCX context. It never replaces or refocuses the textarea.
- [x] A delivered comment is archived only when the editor is unfocused and still matches the exact nonblank receipt text, and `POST /w/<name>/api/state/archive` accepts the current hunk hash and expected saved review row. Archival shows `上轮已推送批注`, clears the comment, and resets `revise` to `pending` without overwriting other hunks. Repeating the same archive is safe.
- [x] Loopback and rendering regressions cover the patch endpoint, initial/reconnected streams, single-hunk edits, structural/parse reloads, escaped round feedback, shared linked previews, and conditional per-hunk archival.

## Answer

- The initial `workspace` frame follows `sessions` on every connection. It carries `structural_fingerprint`, `review_revision`, and `hunk_hashes` so a tab can reconcile edits made before subscribing or while disconnected.
- The browser sends the page’s structural fingerprint with each patch fetch; a mismatch returns `409`. Patch requests are serialized and a hunk notified during a request is fetched again rather than updated from a potentially older response.
- A patch that races a pending push waits for the exact sent comment from the successful receipt. The archive endpoint treats an unchanged already-archived row as success without another write; a stale hunk hash or changed row is not archived.
- **Verification:** [`test_workspace_server.py`](../../../tests/test_workspace_server.py) exercises reconnection, targeted updates, and `test_passive_archive_compares_one_receipt_without_replacing_other_state`. [`test_docx_context.py`](../../../tests/test_docx_context.py) verifies patch and context preview parity. Over two Chromium tabs, the target's expanded linked preview advanced in place and the matching comment archived idempotently; an unrelated saved comment and text focus survived, and newer or focused text was not cleared. The [final gates](../spec.md#resolution-and-verification) passed.
