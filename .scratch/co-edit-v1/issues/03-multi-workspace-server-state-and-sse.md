# 03: Multi-workspace named routing (`/w/<name>/`), testable server factory, isolated state & SSE

**What to build:** Refactor `serve` to expose a cleanly startable/stoppable server factory and support mounting one or more named draft workspaces concurrently (`workspace` or `name=workspace`), giving each workspace its own URL namespace (`/w/<name>/`), isolated working state, isolated local/mounted asset serving with path-traversal protection, isolated SSE file watcher, and workspace-namespaced browser `localStorage`.

**Blocked by:** 02: Rich proposal blocks: figures, read-only `asset_mounts`, and explicit `<del>/<ins>` diff

**Status:** resolved

- [x] `serve` accepts one or more workspace arguments (`workspace` or `name=workspace`), binds strictly to loopback (`127.0.0.1`, default port `0`), and fails fast with a clear error on duplicate or invalid workspace names.
- [x] `GET /` redirects (`302`) to `/w/<name>/` when serving a single workspace, and renders a lightweight launcher index linking to every mounted `/w/<name>/` when serving multiple workspaces.
- [x] Each workspace renders live from disk at `GET /w/<name>/` (`Cache-Control: no-store`) with frontend API, SSE, and asset URLs scoped to `/w/<name>/` and all `localStorage` keys namespaced by workspace slug.
- [x] `GET /w/<name>/assets/<rel>` and `GET /w/<name>/mounts/<alias>/<rel>` serve valid files and return HTTP `404` on unknown workspaces, unknown aliases, missing files, or path-traversal attempts (`..` or paths escaping the root).
- [x] `GET /w/<name>/api/state` and `POST /w/<name>/api/state` read and atomically write that workspace's lightweight `coedit-state/v1` working state without affecting other mounted workspaces.
- [x] `GET /w/<name>/api/events` streams SSE `reload` events when that workspace's manifest or hunk JSON files change, while ignoring working-state writes, temp files, and edits in other mounted workspaces.
- [x] Automated end-to-end HTTP `unittest` tests exercise single-workspace and two-workspace concurrent serving, asset/mount path-traversal rejection, atomic state round-trip, and isolated SSE reload delivery, shutting down cleanly with no hung threads.

**UI details (follow the existing light slate-navy editorial design system):**
- **Multi-workspace launcher (`GET /`):** Match the exact workspace page visual language (`#eff3f6` canvas, `15px/1.65` Chinese-friendly system sans-serif, centered max-width container, white `#ffffff` cards with `1px solid #c5d1da` borders and `0.48rem` radius). Each card displays the workspace title, a pill badge with its URL slug (`/w/<name>/`), its source `.docx` filename (or pure-text badge), and a `#164e72` primary button linking to `/w/<name>/`.

## Answer

`co_edit.server.create_server(workspaces, *, port=0, default_session_id="")` is the non-blocking factory. Each named mount owns its routes, `state.json`, and SSE fingerprint of the live manifest and selected hunk inputs. Mounts use `co_edit.assets.resolve_asset_reference`; asset responses enforce CSP sandboxing and `nosniff`. Review state and extracted DOCX images are published by same-directory atomic replacement. Loopback Host and same-origin checks run before dispatch, and the direct Hub connection does not follow redirects or use network proxies.

- **04 live-push seam:** `co_edit.live_push`, `WorkspaceRequestHandler._send_review`, and the browser `initLivePush()` function, with shared `apiUrl(endpoint)` and `workspaceStorageKey(key)` helpers.
- **05 context seam:** `WorkspaceRequestHandler._get_workspace` with `WorkspaceMount.directory`, `assets_dir`, and `url_prefix`, plus `co_edit.workspace.read_manifest` and `workspace_groups`.

Verification: `uv run python -m unittest -v tests.test_workspace_server tests.test_core_cli tests.test_rich_proposals` passed 22 tests, including 10 live HTTP/CLI server tests covering state and image concurrency, browser-origin and Hub credential protections, and SSE isolation/EOF on shutdown. `uv run ruff check src tests`, `uv run mypy src tests`, and `uv run lint-imports` passed.
