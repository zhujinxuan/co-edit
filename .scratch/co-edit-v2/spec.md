# Spec: `co-edit` v2 — Per-Hunk Async Live-Push Loop, Session Subscription & Multi-Round Feedback

Status: resolved

## Source Tickets

Consolidated from field-usage tickets raised during the Kangping 10MW micrositing report review:
- [07-antigravity-session-discovery-in-active-list.md](../co-edit-v1/issues/07-antigravity-session-discovery-in-active-list.md) — Antigravity session discovery & configured-session visibility in the active session dropdown.
- [08-per-hunk-async-push-button.md](../co-edit-v1/issues/08-per-hunk-async-push-button.md) — Strictly per-hunk manual async push button (removing the global top push button).
- [09-auto-subscribe-session-list-remove-manual-refresh.md](../co-edit-v1/issues/09-auto-subscribe-session-list-remove-manual-refresh.md) — Server-side Hub polling + SSE push for live session updates, demoting manual refresh to a subtle icon button.
- [10-table-proposal-rendering-and-full-draft-rule.md](../co-edit-v1/issues/10-table-proposal-rendering-and-full-draft-rule.md) — Complete the unfinished documentation tail (table proposal schema, Markdown pipe-table parsing, full-draft authoring rule in `SKILL.md` and `references/schema.md`, and verify table rendering inside revision-highlighted context previews).
- [11-push-result-round-tracking-ui.md](../co-edit-v1/issues/11-push-result-round-tracking-ui.md) — Per-hunk push lifecycle tracking, Agent callback reply / multi-round feedback display, and in-place DOM hot-patching via SSE.

## Problem Statement

During real multi-round `.docx` report co-editing with `co-edit` v1, five friction points emerged in the browser-to-agent feedback loop:

1. **Missing Antigravity session in the active dropdown (Ticket 07)**: When a workspace is initialized or served with an Antigravity `session_id`, the Hub's `GET /sessions` endpoint only lists Antigravity sessions that have already been announced via `POST /internal/announce` and asynchronously verified by the sidecar (`status === "verified"`). Even though `POST /send` performs on-demand verification, the UI dropdown omits the configured Antigravity session whenever it is not yet cached, confusing reviewers who see a pre-filled ID that is absent from the active list.
2. **Manual session refresh (Ticket 09)**: Reviewers have to click a prominent "刷新会话" button to check whether the `live-push` Hub or target sessions came online. Because the Hub does not expose an SSE/WS subscription endpoint for session changes, the browser cannot stay synchronized unless `co-edit`'s server bridges it over the existing workspace SSE stream.
3. **Coarse-grained global push (Ticket 08)**: v1 only offers a top-level global push button that bundles all non-default hunks at once. In practice, reviewers work paragraph by paragraph and want to manually trigger an asynchronous revision for a single hunk while continuing to read and annotate subsequent hunks.
4. **Opaque async round-trip & jarring full-page reload (Ticket 11)**: After pushing feedback, v1 only shows a top banner ("工作区文件已更新，点击刷新"). Reviewers cannot see per-hunk push status (waiting vs. agent replied vs. confirmed), cannot read the agent's revision summary or multi-round history in context, and lose scroll position / flow if they must manually reload the entire page.
5. **Undocumented table proposal schema & full-draft rule (Ticket 10 tail)**: `ProposalTable` and Markdown pipe-table rendering landed in `workspace.py` and `ui_template.py`, but `SKILL.md` and `references/schema.md` do not yet document the table block schema or enforce the rule that `proposal` lanes must contain complete, verifiable paragraphs and tables rather than summary placeholders.

## Solution

Deliver a focused v2 upgrade strictly inside the `co-edit` repository (zero changes to the external `live-push` Hub or plugin, preserving Python 3.10+ stdlib-only runtime):

1. **Proactive Antigravity Announce & Synthetic Configured Session Entry**: When `co-edit` serves a workspace with a configured `session_id` that is absent from Hub `GET /sessions`, the server calls Hub `POST /internal/announce` once per `(session_id, hub_pid)` (re-announcing only if the Hub restarts with a new `pid`). In the UI dropdown, any configured `session_id` is always listed with an explicit status label (`已验证在线` vs. `待校验·推送时按需验证`).
2. **Shared Background Session Polling + SSE Push**: `WorkspaceServer` runs a single lightweight background poller (3–5 s interval, shared across all mounted workspaces and SSE clients) against Hub `/healthz` and `/sessions`. Whenever Hub reachability, `hub_pid`, or the normalized session list changes, `GET /w/<name>/api/events` pushes `event: sessions` to connected tabs. The manual refresh control is demoted to a subtle icon button (for immediate reconnect after a Hub restart). Session SSE updates never overwrite a focused or user-edited manual `session_id` input.
3. **Strictly Per-Hunk Manual Async Push**: The global push button is removed. Each `comment` lane has a manual `推送此条意见` button, enabled after state loads when a target session and non-default feedback are present. A click saves `state.json`, sends only that hunk's feedback via `POST /w/<name>/api/live-push/send`, and merges the delivery receipt's watermarks (`pushed_at`, `pushed_hunk_hash`, `pushed_round`, `pushed_comment`) into the latest reviewer state.
4. **Read/Write-Separated Multi-Round Feedback & In-Place Hot-Patch**:
   - **Data separation**: `hunks/*.json` (written by the agent) supports optional per-hunk fields `round` (int, default `1`), `agent_reply` (string), and `reply_history` (`[{round, comment, reply, at}]`). `state.json` (written by the browser) stores optional per-hunk push watermark fields alongside `status`, `choice`, `comment`. Browser auto-save and agent hunk edits never contend on the same file.
   - **Per-hunk lifecycle**: `idle` (未推送) → `waiting` (已推送，等待 Agent 处理中) → `replied` (Agent 已回传第 N 轮修订，待复核) → `confirmed` (用户二次确认/标为已同意). While `waiting`, the button enforces a 1–2 s anti-double-click cooldown but remains clickable so the reviewer can edit their comment and re-push anytime.
   - **In-place SSE hot-patch**: For hunk-only changes, `GET /w/<name>/api/events` emits `hunks_updated`; the browser gets the affected lanes from `/api/hunks` and updates only those cards and their linked DOCX previews. It preserves scroll, expanded context, and focused or changed inputs. A delivered comment can be archived only if it still matches the unfocused editor and the server conditionally accepts the saved hunk row; this never replaces workspace state from a passive tab. A structural change or an unreadable review emits `reload` and shows the reload banner.
5. **Ticket 10 Documentation & Context Verification**: Document `{"type": "table", ...}`, Markdown pipe-table parsing, and the full-draft authoring rule in `SKILL.md` and `references/schema.md`, and add test coverage confirming table proposals render cleanly inside `GET /w/<name>/api/context` revision-highlighted previews.

## User Stories

1. As a reviewer working in an Antigravity conversation, I want the workspace's configured `session_id` to appear in the active session dropdown with a clear online/verification status (and automatically verify via the Hub when possible), so I am never confused about whether pushes will reach my conversation.
2. As a reviewer, I want the active session list and Hub online status to update automatically via SSE without clicking a prominent refresh button, while keeping a small fallback refresh icon for immediate reconnect after restarting the Hub.
3. As a reviewer typing a session ID manually, I want background session SSE updates to never overwrite or steal focus from my half-typed input.
4. As a reviewer going through a long document, I want to manually click a per-hunk push button under each hunk's comment box to asynchronously wake the agent for just that hunk, without a global top push button accidentally re-sending unrelated items.
5. As a reviewer who forgot to mention something after clicking push, I want to edit my comment and re-push the same hunk without being locked out by the "waiting" state.
6. As a reviewer reading hunk B while the agent finishes revising hunk A, I want hunk A's proposal and agent reply to update in place with a clear "Agent 已更新 (第 N 轮)" highlight without reloading the page, losing my scroll position, or interrupting my typing in hunk B.
7. As a reviewer returning to an updated hunk A, I want to see the agent's latest `agent_reply` (and expand optional `reply_history` for prior rounds), and have my already-processed round-1 comment cleanly archived out of the input box (only if I haven't started typing new text) so I can immediately write round-2 feedback or mark it approved.
8. As an AI agent using the `co-edit` skill, I want `SKILL.md` and `references/schema.md` to clearly document table proposals, the full-draft authoring rule, and the `round` / `agent_reply` / `reply_history` callback contract so I follow the async loop consistently.

## Implementation Decisions

### 1. Antigravity Session Discovery & Hub Announce (`src/co_edit/live_push.py`)
- Extend `live_push_sessions()` to also return `hub_pid` (from `/healthz`) alongside `hub_online`, `sessions`, and optional `warning`/`error`.
- Add `live_push_announce(session_id: str, workspace_paths: list[str], cwd: str = "") -> bool`:
  - Calls `POST http://127.0.0.1:<port>/internal/announce` with the server-side Bearer token and JSON body `{"session_id": session_id, "workspace_paths": workspace_paths, "cwd": cwd}` (short timeout ~1.5 s, failures silently swallowed/degraded — never blocks page load or leaks token).
- Deduplication guard in `WorkspaceServer`:
  - Track `announced_keys: set[tuple[str, int]]` keyed by `(session_id, hub_pid)`.
  - Whenever the session poller sees `hub_online=True` with a valid `hub_pid`, for each mounted workspace whose configured `session_id` (manifest `session_id` or server `default_session_id`) is non-empty and **not** present in the current Hub `sessions` list, if `(session_id, hub_pid)` is not in `announced_keys`, record it and trigger `live_push_announce(...)` once.
  - If the Hub restarts (new `hub_pid`), the key changes so one fresh announce is automatically issued.
  - Never auto-announce arbitrary text typed into the browser's manual `session_id` box (manual inputs rely on Hub's on-demand verification upon `POST /send`).
- Dropdown rendering (`src/co_edit/ui_template.py`):
  - If the workspace has a configured `default_session_id` that is not in the Hub's `sessions` list, synthesize a selectable `<option>` at the top of the dropdown labeled `当前配置会话 (<short_id> · 待校验，推送时按需验证)`. Once verified and returned by Hub `/sessions`, it appears as the live verified `antigravity` entry (`[antigravity] ... · 已验证在线`).

### 2. Shared Session Poller & SSE Protocol (`src/co_edit/server.py`)
- Add a single daemon/joinable background poller thread owned by `WorkspaceServer` (stopped cleanly on `shutdown()`/`server_close()`):
  - Polls `live_push.live_push_sessions()` every `4.0` seconds (configurable parameter for fast deterministic tests, e.g. `session_poll_interval: float = 4.0`).
  - Stores the latest snapshot + monotonic `sessions_version` under a lock; triggers proactive announce for missing configured workspace `session_id`s when `hub_online` is true.
  - `GET /api/live-push/sessions` and `GET /w/<name>/api/live-push/sessions` accept an optional `?refresh=1` query parameter:
    - Default: returns the latest cached snapshot (or performs an immediate probe if no snapshot exists yet).
    - `?refresh=1` (triggered by the demoted subtle refresh icon button): forces an immediate synchronous Hub probe, updates the shared cache, and bumps `sessions_version` if changed.
  - Both GET and SSE include `sessions_epoch` (unique to the running co-edit server) and `sessions_version`. The browser rejects older refresh responses and accepts a new epoch after a server restart.
- Extend `GET /w/<name>/api/events` SSE stream:
  - **Initial event**: Immediately emit the current `event: sessions\ndata: <json>\n\n` on connect so the UI does not wait 4 seconds on load.
  - **Workspace reconciliation**: On connect or reconnect, `event: workspace` supplies the current `structural_fingerprint`, `review_revision`, and `hunk_hashes` so the browser can reconcile changes missed before subscribing or while disconnected.
  - **Session updates**: Whenever `sessions_version` advances, emit `event: sessions\ndata: <json>\n\n`.
  - **Hunk vs. Manifest updates**:
    - Track both a **structural fingerprint** (manifest columns, groups, hunk ID ordering, baseline `.docx` metadata) and **per-hunk content hashes** (`dict[hunk_id, sha256_hex]` computed from each hunk's rendered/normalized payload including `proposal`, `notes`, `round`, `agent_reply`, `reply_history`).
    - When files change:
      - If structural fingerprint changed (or manifest/hunks temporarily fail to parse cleanly): emit `event: reload\ndata: {"reason": "structure"}\n\n` (triggers the non-intrusive top reload banner).
      - If structure is unchanged and one or more hunk hashes changed: emit `event: hunks_updated\ndata: {"hunk_ids": ["..."], "review_revision": "..."}\n\n`.
- Add `GET /w/<name>/api/hunks` endpoint:
  - Accepts `?ids=id1,id2,...` (comma-separated hunk IDs; rejects empty/unknown with `400`/`404`). An optional `structure` parameter that does not match the current structural fingerprint returns `409`.
  - Renders and returns JSON:
    ```json
    {
      "review_revision": "<sha256>",
      "hunks": {
        "<hunk_id>": {
          "hunk_hash": "<sha256>",
          "round": 2,
          "agent_reply": "...",
          "reply_history": [...],
          "lanes": {
            "source": "<rendered inner HTML>",
            "notes": "<rendered inner HTML>",
            "proposal": "<rendered inner HTML>"
          },
          "status_badge": "...",
          "preview": {"anchors": ["/body/p[1]"], "proposal_columns": ["proposal"]}
        }
      }
    }
    ```
  - The browser updates individual hunk lanes, feedback badges, and linked previews inside expanded context without replacing the comment editor or touching other hunks.

### 3. Strictly Per-Hunk Manual Push (`src/co_edit/live_push.py`, `src/co_edit/server.py`, `src/co_edit/ui_template.py`)
- **UI**:
  - Remove the top toolbar global push button (`推送审阅意见给 Agent`). The top toolbar keeps the Hub status indicator, active session `<select>`, manual `session_id` input, and the demoted subtle icon-only refresh button (`↻`, `title="立即刷新会话列表"`).
  - Add a per-hunk action footer in every hunk's `comment` lane containing:
    - Push button: `推送此条意见` (with a 1.5 s post-click anti-double-click cooldown; never permanently locked during `waiting` state so the reviewer can refine comments and re-push anytime).
    - Disabled state when `status === "pending"` AND `!choice` AND `!comment.trim()` (with tooltip `请先选择方案、修改状态或填写批注`), or when `session_id` is empty.
    - Lifecycle status badge next to the button:
      - `idle`: no badge (or subtle `未推送`)
      - `waiting`: amber pill `已推送 · 等待 Agent 处理中…` (with pushed timestamp tooltip)
      - `replied`: green-blue pill `Agent 已更新 · 第 N 轮待复核`
      - `confirmed`: muted green pill `已确认` (when the reviewer explicitly acknowledges the current hunk hash). Stale approvals remain visible in `仅未同意` after an update and can be reconfirmed with `确认此版本`.
- **Server API (`POST /w/<name>/api/live-push/send`)**:
  - Require non-empty `session_id` AND non-empty `hunk_id` (strictly per-hunk; missing/unknown `hunk_id` returns `400`/`404`).
  - Optional `harness` (`omp` or `antigravity`).
  - Format a focused single-hunk Chinese wake message via `format_hunk_push_message(...)` containing:
    - Workspace title, `workspace_id`, `workspace_dir`, `state.json` path, review revision, and exact target JSON path (`group_file`, or `coedit.json` for an inline hunk).
    - Target hunk `id`, `title`, current `round`, reviewer `status`, selected `choice` (if any), and `comment`.
    - Explicit agent instruction: read the target hunk file, revise **only** hunk `<hunk_id>` (with complete revised paragraphs/tables, never summary placeholders), increment `round` (from `N` to `N+1`), write a concise `agent_reply` (and optionally append to `reply_history`), and save the hunk JSON atomically so `co-edit` hot-patches the browser in place.
  - On Hub `200 ok`, return `{"ok": true, "hunk_id": "<id>", "pushed_at": "<iso-utc>", "pushed_hunk_hash": "<hash>", "pushed_round": N, "pushed_comment": "..."}`. These values describe the payload delivered, not later disk edits or agent completion.

### 4. Multi-Round Schema & State Contract (`src/co_edit/workspace.py`, `src/co_edit/server.py`)
- **`hunks/*.json` optional fields** (backward compatible — all optional):
  - `round`: positive integer (defaults to `1` if omitted).
  - `agent_reply`: optional string summarizing the agent's latest revision for this hunk.
  - `reply_history`: optional array of objects `{"round": int, "comment": str, "reply": str, "at": str}` (all string fields optional except `reply`; rendered inside a collapsed `<details>` block labeled `查看历史轮次 (N)`).
- **`state.json` (`coedit-state/v1`) optional per-hunk watermark fields** (backward compatible with v1 `_valid_state`):
  - Existing fields: `status`, `choice`, `comment` (strings).
  - New optional fields per item in `items[hunk_id]`:
    - `pushed_at`: ISO 8601 UTC string of the last push for this hunk.
    - `pushed_hunk_hash`: hunk content hash at the moment of the last push.
    - `pushed_round`: integer round number at the moment of the last push.
    - `pushed_comment`: string snapshot of the comment that was pushed.
    - `ack_hunk_hash`: optional hunk hash acknowledged/confirmed by the reviewer (cleared/updated when reviewer marks `approved` or pushes a new round).
  - `_valid_state()` continues to require `schema == "coedit-state/v1"` and `items` dict with string `status`/`choice`/`comment`, while validating optional watermark fields if present (`pushed_at`/`pushed_hunk_hash`/`pushed_comment`/`ack_hunk_hash` as `str`, `pushed_round` as `int`).
- **Lifecycle derivation (pure client-side rule from `hunk` + `state.items[id]`)**:
  - If `pushed_at` is absent: `idle`.
  - Else if current `hunk_hash !== pushed_hunk_hash` or `hunk.round > pushed_round`:
    - If `ack_hunk_hash === current_hunk_hash`: `confirmed`. A carried `approved` status alone is not confirmation. Writeback requires both `approved` and a matching acknowledgment.
    - Else: `replied` (`Agent 已更新 · 第 N 轮待复核`).
  - Else: `waiting` (`已推送 · 等待 Agent 处理中…`).

### 5. Input Protection & Comment Archiving on Hot-Patch (`src/co_edit/ui_template.py`)
- **Manual `session_id` input protection**:
  - Track `sessionInputDirty` / `document.activeElement === sessionInput`.
  - On `event: sessions`, update the Hub status indicator and rebuild `<select>` options (preserving the selected value if still valid), without modifying `sessionInput.value` while focused or manually edited.
- **In-place hunk hot-patch protection**:
  - On `event: hunks_updated`, fetch `/w/<name>/api/hunks?ids=...`.
  - For each returned hunk:
    - Replace only the patchable lane contents and update linked previews in already-open DOCX context, without closing the context or replacing the editor.
    - Update the hunk's `round` badge, `agent_reply` callout box, and collapsible `reply_history` `<details>` inside the `comment` lane header (above the textarea).
    - **Conditional comment archival**: Only consider a reply whose hash or round differs from the push receipt and whose unfocused textarea still exactly matches the nonblank `pushed_comment`. A patch that races a pending delivery waits for the receipt.
      - `POST /w/<name>/api/state/archive` compares the displayed hunk hash and the expected saved review fields and receipt against the current values. It atomically clears only that hunk's comment and resets `revise` to `pending`; an already archived match succeeds without writing again, and a stale version or changed saved row is left untouched.
      - The browser shows `上轮已推送批注` and clears its textarea only on server acceptance and only while the local editor still matches. No passive whole-workspace autosave occurs; focused or newer text is left alone.
    - Apply a brief subtle highlight pulse on the updated hunk card and update the per-hunk badge to `Agent 已更新 · 第 N 轮待复核`.

### 6. Ticket 10 Documentation & Context Preview Completion (`SKILL.md`, `references/schema.md`, `src/co_edit/workspace.py`)
- Update `references/schema.md` to document:
  - Proposal table block object `{"type": "table", "caption": "...", "headers": [...], "rows": [[...]]}` (with inline `<del>`/`<ins>` support inside cells) and automatic Markdown pipe-table parsing.
  - Per-hunk callback fields `round`, `agent_reply`, `reply_history`, `coedit-state/v1` push watermark fields, `GET /w/<name>/api/hunks`, SSE `event: sessions` / `event: hunks_updated`, and per-hunk `POST /w/<name>/api/live-push/send`.
- Update `SKILL.md` to document:
  - The **Full-Draft Authoring Rule**: every prose and table hunk `proposal` MUST contain the complete revised paragraphs and complete revised tables (row-by-row and cell-by-cell verifiable); summary placeholders like "同表 X" or "同步更新为……" are forbidden in `proposal` (editorial explanations belong in `notes`).
  - The **Per-Hunk Async Loop**: when woken by a single-hunk push, revise only the targeted hunk in its `hunks/*.json`, increment `round`, write a concise `agent_reply` (and optional `reply_history`), and write atomically so the browser hot-patches in place.
- Verify that table proposals render as `.proposal-table` inside `GET /w/<name>/api/context` revision-highlighted previews (fix if missing and add regression test).

## Testing Decisions

All tests remain stdlib `unittest` against public seams (CLI, renderer, live loopback HTTP server + mock Hub), passing `uv run python -m unittest`, `uv run ruff check src tests`, `uv run mypy src tests`, and `uv run lint-imports`:

1. **Antigravity Announce & Session Discovery Seam**:
   - Mock Hub starts without the configured `session_id` in `/sessions`. Verify `WorkspaceServer` calls `POST /internal/announce` exactly once for that `(session_id, hub_pid)` (not on subsequent polls), and re-announces once when the mock Hub reports a new `pid`.
   - Verify rendered HTML includes the synthetic configured-session option when absent from `/sessions`, and switches to verified online display once returned by `/sessions`.
2. **SSE Session Push & Manual Refresh Seam**:
   - Connect to `GET /w/<name>/api/events`; verify immediate initial `event: sessions` frame, and verify a second `event: sessions` frame arrives automatically when the mock Hub's session list changes without any browser polling.
   - Verify `GET /w/<name>/api/live-push/sessions?refresh=1` triggers an immediate Hub probe.
3. **Per-Hunk Push & Watermark Seam**:
   - Verify rendered HTML has per-hunk push buttons in each `comment` lane and no global top push button.
   - Verify `POST /w/<name>/api/live-push/send` requires `hunk_id`, rejects unknown `hunk_id` with `404`, and returns receipt fields bound to the single-hunk digest (including its exact JSON path, callback instructions, and delivered comment), even if the review changes during delivery.
   - Verify `POST /w/<name>/api/state` accepts and round-trips optional push watermark fields while remaining backward-compatible with v1 `state.json` files.
4. **Hot-Patch SSE & `/api/hunks` Seam**:
   - Modify a single hunk in `hunks/main.json` (adding `round: 2`, `agent_reply`, `reply_history`, updated `proposal`): verify `GET /w/<name>/api/events` emits `event: hunks_updated` with only that hunk ID (not `event: reload`), and `GET /w/<name>/api/hunks?ids=<id>` returns updated lane HTML, `hunk_hash`, `round`, `agent_reply`, and `reply_history`.
   - Modify `coedit.json` columns or hunk order: verify `GET /w/<name>/api/events` emits `event: reload`.
   - Verify conditional per-hunk archival is idempotent, does not overwrite another hunk, and refuses stale versions or changed review fields. Verify the patch payload and DOCX context use the same revised preview.
5. **Ticket 10 Table Context Preview Seam**:
   - Verify `.docx` revision-linked `/api/context` previews return complete `.proposal-table` HTML with cell diffs for both structured and Markdown pipe-table proposals.

## Resolution and Verification

All five v2 tickets and their v1 source tickets are resolved. Final gates passed on implementation commit `966d51727bceb4d11d4c7416a38bed3a2131ac6d`:

| Gate | Result |
| --- | --- |
| `uv run python -m unittest` | 61 tests passed in 41.986 s. |
| `uv run ruff check src tests` | Passed. |
| `uv run mypy src tests` | Passed (15 files). |
| `uv run lint-imports` | Both import contracts kept. |

Chromium with an isolated loopback mock Hub verified a selectable configured target awaiting verification, manual target input surviving an explicit refresh, and single-hunk delivery with the exact receipt. Agent replies updated the target card and expanded DOCX linked preview in place. Focused or dirty text survived. Two tabs archived the same matching comment idempotently while an unrelated saved comment and focus survived. A revised card with stale approval reappeared under `仅未同意` with `确认此版本`; explicit reapproval confirmed the new version.

## Out of Scope

- Modifying the external `live-push` Hub (`C:\Users\zhu_j\workspace\agents\live-push`) or Antigravity `live-push` plugin (`announce.mjs` / sidecar).
- Automatic pushing of comments without an explicit reviewer button click (all pushes are strictly manual per-hunk).
- Re-introducing a global batch push button (can be revisited later if needed).
- Adding third-party Python or JS runtime dependencies.
