# 01: Proactive Antigravity announce, background Hub poller & SSE session push

**What to build:** Ensure a workspace's configured Antigravity `session_id` is proactively announced to the local `live-push` Hub (once per `hub_pid`) and always visible with verification status in the active session dropdown, and replace manual session polling with a shared server-side Hub poller that pushes `event: sessions` over each workspace's SSE stream while demoting manual refresh to a subtle icon button.

**Spec:** [spec.md](../spec.md) (Sections 1 & 2; Tickets `07`, `09`)

**Blocked by:** None

**Status:** resolved

- [x] `live_push.live_push_sessions()` includes `hub_pid` from `/healthz` alongside `hub_online`, `sessions`, and optional `warning`/`error`, never leaking the bearer token.
- [x] Add `live_push.live_push_announce(session_id, workspace_paths, cwd="")` posting to `POST /internal/announce` with the server-side bearer token and short timeout, degrading silently on failure.
- [x] `WorkspaceServer` runs one shared joinable background session poller (default 4.0 s, configurable for tests, stopped cleanly on `shutdown()`/`server_close()`) that caches the latest Hub snapshot, bumps a monotonic version on change, and triggers `live_push_announce` at most once per `(configured_session_id, hub_pid)` when a workspace's configured `session_id` is absent from `/sessions` (re-announcing only if `hub_pid` changes after a Hub restart).
- [x] `GET /api/live-push/sessions` and `GET /w/<name>/api/live-push/sessions` serve the shared snapshot by default and force an immediate Hub probe when `?refresh=1` is passed.
- [x] `GET /w/<name>/api/events` immediately emits the current `event: sessions` payload on connect and emits subsequent `event: sessions` frames whenever the shared snapshot changes.
- [x] UI dropdown (`src/co_edit/ui_template.py`) synthesizes a selectable entry for any workspace-configured `session_id` not yet present in Hub `/sessions` (labeled `待校验，推送时按需验证`), updates live on `event: sessions` without overwriting a focused or user-edited manual `session_id` input, and replaces the prominent "刷新会话" button with a subtle icon-only refresh button calling `?refresh=1`.
- [x] Automated `unittest` coverage against a mock Hub verifies single-shot announce deduplication, re-announce on `hub_pid` change, initial + incremental `event: sessions` SSE frames, `?refresh=1`, and synthetic dropdown rendering.

## Answer

Session discovery is shared across mounts. Announcements include all mounted paths configured for that ID. Session snapshots carry a server epoch and version so a slow refresh cannot replace newer SSE data.

**Verification:** [`test_session_subscription.py`](../../../tests/test_session_subscription.py) covers authenticated announce, PID deduplication and restart, shared cache and explicit refresh, distinct server epochs, and delivery of initial and changed snapshots to open tabs. Chromium with a loopback mock Hub showed the configured unverified target and preserved a manually typed target through refresh. The [final gates](../spec.md#resolution-and-verification) passed.
