# 04: Per-workspace `live-push` session discovery, wake digest proxy & browser persistence

**What to build:** Complete the server-side `live-push` bridge across workspace-scoped routes so each concurrent workspace targets its own agent conversation (`session_id` from `coedit.json`, falling back to CLI `--session-id`, and persisted per workspace in browser storage), formats a concise Chinese review digest for that workspace, and never exposes the local `live-push` bearer token to the browser.

**Blocked by:** 03: Multi-workspace named routing (`/w/<name>/`), testable server factory, isolated state & SSE

**Status:** ready-for-agent

- [ ] `GET /api/live-push/sessions` (and `/w/<name>/api/live-push/sessions`) probes the local `live-push` Hub (`LIVE_PUSH_PORT`, default `17321`) using the token read strictly server-side from `LIVE_PUSH_HOME/token` (default `~/.live-push/token`), degrading gracefully when the Hub is offline or the token is missing.
- [ ] Rendered HTML and JSON API responses never include or leak the `live-push` bearer token.
- [ ] Each `/w/<name>/` page pre-fills `session_id` from that workspace's `coedit.json` (falling back to server CLI `--session-id` only when unset), and remembers any user-selected or manually pasted `session_id` in workspace-namespaced `localStorage`.
- [ ] `POST /w/<name>/api/live-push/send` validates `session_id` (returning `400` when missing), reads that workspace's latest working state, formats a concise Chinese digest (including workspace name, workspace path, state file path, and non-default hunk decisions/comments), and forwards a `deliver_as: "auto"` Wake Request to the Hub.
- [ ] Automated `unittest` tests against a local mock `live-push` Hub verify session discovery (online, offline, missing token), missing `session_id` rejection, zero token leakage, and concurrent two-workspace wake routing where workspace 1 and workspace 2 wake their own distinct target sessions.
