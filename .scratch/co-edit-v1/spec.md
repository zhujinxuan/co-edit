# Spec: Global `co-edit` Multi-Column Document Co-Editing Skill (v1)

Status: ready-for-agent

## Problem Statement

When collaborating with an AI agent on engineering reports, tender reviews, or multi-version prose edits (especially `.docx`-backed documents), reviewers need to compare original text, editorial notes, and one or more competing rewrite proposals side by side, record per-item decisions and comments, and send feedback back to the active agent session without manually copy-pasting JSON or bloating static HTML files with embedded base64 images.

Today, the proven 3-column DOCX anchor review workflow only exists as one-off project scripts tied to specific review folders, lacks dynamic multi-scheme comparison and column visibility controls, has no built-in local server bridge to wake the active agent session via `live-push`, and is not packaged as a reusable global skill with documented schemas and automated verification.

## Solution

Package and finalize `co-edit` as a zero-dependency (Python 3.10+ stdlib) global skill that provides:

1. A CLI with `init`, `render`, and `serve` workflows supporting per-task / per-draft-workspace isolation (`coedit.json` lives inside each task or workdir draft area, never as a shared global setting), both single-proposal and multi-scheme (`N`-column) document reviews, optional read-only `.docx` anchor extraction, and fallback compatibility for legacy `wind-edit-review` folders.
2. A dynamic multi-column browser review interface with a collapsible bottom-right **Floating Column Dock** (per-column toggles, quick view presets, and per-workspace preference persistence), per-hunk review status and scheme selection, filtering, and non-intrusive live-reload notifications.
3. A loopback-only local HTTP server that mounts one or more named draft workspaces under workspace-scoped URLs (`/w/<name>/`), auto-saves per-workspace working review state, serves externalized images (from each workspace's own asset directory or read-only mounted external directories so HTML files never bloat with base64 by default), and proxies `live-push` session discovery and wake requests strictly server-side without ever exposing authentication tokens to the browser.
4. Clear agent-facing skill documentation, formal schema documentation, and an automated end-to-end test suite covering the CLI, renderer, `.docx` extractor, HTTP endpoints, `live-push` bridge, and SSE reload behavior.

## User Stories

1. As a reviewer, I want to initialize a new single-proposal co-edit workspace with one CLI command, so that I can start reviewing edits immediately without hand-writing boilerplate manifests.
2. As a reviewer, I want to initialize a multi-scheme comparison workspace by naming multiple candidate schemes, so that I can compare competing drafts side by side for each section.
3. As a reviewer, I want each review item (hunk) to render as a dynamic N-column grid (`source`, optional `notes`, 1..N `proposal` columns, and `comment`), so that layout automatically adapts to both single-proposal and multi-scheme reviews.
4. As a reviewer, I want a collapsible Floating Column Dock pinned at the bottom-right of the page, so that I can toggle any column on or off at runtime without losing scroll position.
5. As a reviewer, I want quick view presets in the Floating Column Dock (`默认视图`, `仅对比方案+批注`, `全部展开`), so that I can switch between full context and focused multi-scheme comparison in one click.
6. As a reviewer, I want my column visibility choices to persist per workspace in browser storage, so that reloading the page preserves my preferred layout.
7. As a reviewer, I want editorial notes (`notes`) to default to hidden when configured that way, so that the screen stays uncluttered until I explicitly need the rationale.
8. As a reviewer, I want each hunk's comment lane to provide a review status selector (`待审阅`, `已同意`, `需修改`, `搁置`), so that I can track progress across a long document.
9. As a reviewer comparing multiple schemes, I want a scheme choice selector per hunk (`方案 A`, `方案 B`, …, `保留原文`, `按批注另写`) that visually highlights the chosen scheme column, so that my final selection is unmistakable.
10. As a reviewer, I want to filter hunks by group and by review state (`全部状态`, `仅未同意`, `已有批注/操作`), so that I can focus on remaining open items.
11. As a reviewer working on a `.docx` report, I want source hunks to be live-extracted read-only from an immutable baseline `.docx` using paragraph (`/body/p[n]`) and table (`/body/tbl[n]` with optional row subsets) anchors, so that the original text is always faithful to the source file and never mutated.
12. As a reviewer working on pure text or non-DOCX material, I want hunks to support inline source text or HTML without requiring a baseline `.docx`, so that the same tool works for standalone writing and comparisons.
13. As a reviewer, I want embedded `.docx` images to be extracted to external asset files by default (deduplicated by content hash) rather than inlined as base64, so that rendered HTML remains small and fast.
14. As a reviewer who needs to email or archive a single portable review page, I want an explicit opt-in `--inline-assets` render flag, so that I can still produce a self-contained HTML file when needed.
15. As a reviewer comparing charts or diagrams across proposals, I want proposal blocks to support custom figure/image blocks (PNG/SVG) with optional captions, so that visual evidence can be reviewed alongside prose.
16. As a reviewer working inside a `workdirs` project that already stores generated plots in an existing store directory, I want the workspace manifest to declare read-only mounted asset directories, so that proposals can display those images without copying files or bloating HTML.
17. As a reviewer working outside `workdirs` in a standalone workspace, I want to place generated images in the workspace's own asset directory and reference them cleanly, so that both workdir and standalone workflows behave consistently.
18. As a reviewer checking targeted wording changes, I want proposal content to support lightweight explicit inline `<del>` and `<ins>` diff markup when authored by the agent, so that fine-grained edits stand out without noisy automatic Chinese diff artifacts.
19. As a reviewer using local server mode, I want my status changes, scheme choices, and comments to auto-save atomically to disk, so that I never lose review feedback on browser refresh or crash.
20. As a reviewer using offline static HTML mode, I want manual JSON export and import buttons, so that I can still save, share, or resume review feedback without running a server.
21. As a reviewer in local server mode, I want the UI to list active `live-push` sessions from the local Hub and allow pasting a session ID manually, so that I can target the exact agent conversation I am working in.
22. As a reviewer, I want to click one button to flush my working state and send a concise Chinese digest of commented/decided hunks to the selected agent session via `live-push`, so that the agent wakes up immediately with actionable context.
23. As a security-conscious user, I want the `live-push` bearer token to be read and used strictly server-side and never embedded in HTML or returned to the browser, and I want the local server to bind exclusively to loopback (`127.0.0.1`), so that local credentials and files are never exposed.
24. As a security-conscious user, I want asset serving (both workspace assets and mounted external directories) to reject path traversal attempts, so that arbitrary host files cannot be read through the local HTTP server.
25. As a reviewer collaborating iteratively with an agent, I want the browser to watch for manifest or hunk file updates via Server-Sent Events (SSE) and show a non-intrusive reload banner, so that I know immediately when the agent has posted revised proposals without forcibly wiping my screen.
26. As a reviewer revisiting an older `kangping` `wind-edit-review` folder (`review.json` + `hunks-*.json` + `history.json`), I want `co-edit` to load it cleanly as a compatibility fallback in both `render` and `serve` modes, so that existing review workspaces remain usable without migration.
27. As a reviewer working across multiple directories or revising several `.docx` files concurrently, I want each task or workdir draft area to own its own isolated `coedit.json` workspace with a URL-safe name rather than sharing a global default configuration, so that different review tasks never overwrite or interfere with each other.
28. As a reviewer editing multiple `.docx` drafts at the same time across different agent conversations, I want `serve` to mount one or more named draft workspaces under workspace-scoped URLs (`/w/<name>/`) with isolated working state, assets, SSE watchers, `live-push` target session IDs, and browser storage, so that each tab wakes its own corresponding agent session and never collides with other concurrent reviews.
29. As a reviewer launching `serve` with multiple workspaces, I want `GET /` to display a lightweight launcher listing each mounted workspace's name, title, and link to `/w/<name>/` (and redirect directly to `/w/<name>/` when serving a single workspace), so that navigating between concurrent drafts is effortless.
30. As an AI agent invoking the `co-edit` skill, I want clear, concise skill instructions and a formal schema reference covering workspace setup (including recording that conversation's `session_id` per workspace), hunk authoring, server launch (single or multi-workspace), consuming saved review feedback after a `live-push` wake, and the four lightweight `.docx` writeback invariants via `officecli` / `python-docx` (immutable baseline, stable anchors, `no-word-com`, scoped verification), so that I can drive the full loop safely without losing guardrails.
31. As a maintainer of `co-edit`, I want the hunk schema to reserve optional anchor metadata fields (`para_id`, `anchor_meta`) and the working-state file to remain a lightweight, versioned working draft rather than a permanent replay log, so that future full-document views and separate replay mechanisms can evolve cleanly without breaking v1 workspaces.

## Implementation Decisions

### 1. Runtime & Dependency Posture
- The entire runtime uses Python 3.10+ standard library only (zero third-party `pip` or `npm` dependencies).
- The HTTP server binds exclusively to `127.0.0.1`, defaulting to ephemeral port `0` (auto-selected) and printing the live URL on startup.

### 2. Core Modules & Responsibilities
- **OOXML Source Extractor module**: Read-only `.docx` parser that extracts body paragraphs (`/body/p[n]`) and tables (`/body/tbl[n]` with optional 1-based `rows` subset, header detection, `gridSpan`, and underline preservation). Validates 1-based bounds and rejects duplicate indices with clear error messages. Extracts embedded images to the configured external asset directory with content-hash filenames by default, falling back to base64 data URIs only when inline mode is explicitly enabled.
- **Workspace Loader & CLI module**:
  - Exposes `init`, `render`, and `serve` subcommands.
  - Loads native `coedit.json` manifests (and their grouped hunk JSON files), with a read-only compatibility fallback for legacy `review.json` + `hunks-*.json` + `history.json` workspaces.
  - Computes a deterministic `review_revision` hash from the baseline `.docx` hash, manifest, and hunk payloads.
  - Normalizes column definitions (`source`, `notes`, 1..N `proposal`, `comment`) with `default_visible` and layout `weight`.
  - Preserves optional future-proof hunk anchor fields (`para_id`, `anchor_meta`) in normalized hunk payloads without requiring them in v1.
  - Exposes a reusable server factory (separated from blocking `serve_forever` CLI entry) so automated tests can start, exercise, and cleanly shut down the HTTP server without hanging on SSE connections.
- **Multi-Column UI Renderer module**:
  - Generates the standalone HTML/CSS/JS review application.
  - Supports dynamic N-column CSS grid rendering controlled by the collapsible bottom-right Floating Column Dock (`默认视图`, `仅对比方案+批注`, `全部展开`) with per-workspace `localStorage` persistence.
  - Renders proposal content from plain paragraph strings, structured figure blocks (image `src` + optional `caption`/`alt`), and explicit lightweight inline `<del>` / `<ins>` diff segments (sanitized/allowlisted so arbitrary unsafe HTML is not injected, while preserving intended `<del>`/`<ins>` markup).
  - Supports pending-check callout blocks (`待核提示`) and read-only historical reference / reference list sections.
  - Provides debounced auto-save to `/api/state` in server mode, offline JSON export/import in static mode, `live-push` session picker + wake button in server mode, and an SSE reload banner listener.

### 3. Asset Storage & Zero-Copy Mount Contract
- Workspace-local images (both extracted `.docx` media and standalone agent-generated plots) live in the workspace's `assets` directory and are served at `/assets/<rel>` in server mode or referenced relatively as `assets/<rel>` in rendered HTML.
- To support zero-copy reuse of existing image directories (such as `workdirs` store outputs) without duplicating files or inlining base64 into HTML, `coedit.json` supports an optional `asset_mounts` map (`{ "<alias>": "<relative-or-absolute-dir>" }`).
- In server mode, `/mounts/<alias>/<rel>` resolves strictly within the declared mount root and rejects missing aliases, symlinks/paths escaping the mount root, or non-files with HTTP 404.
- In static `render` mode (without `--inline-assets`), figure blocks referencing a mounted alias resolve cleanly to relative paths when possible (or stay clean external references); `--inline-assets` remains strictly opt-in.

### 4. Per-Task Workspace Isolation, Multi-Workspace Routing & `live-push` HTTP Contract
- **Per-task / per-draft-workspace ownership**: `coedit.json` is strictly per-task or per-workdir draft area — there is no global default config file. Each workspace carries a URL-safe slug (`workspace_id`, defaulting to its directory name, or overridden via CLI `name=path` syntax when mounting multiple workspaces). Duplicate workspace slugs passed to the same `serve` invocation fail fast with a clear error.
- **Multi-workspace `serve` CLI**: `serve` accepts one or more workspace arguments (`workspace` or `name=workspace`), allowing a single loopback server to host multiple `.docx` review workspaces concurrently (while still supporting the common single-workspace invocation cleanly).
- **Root route (`GET /`)**:
  - When serving a single workspace: redirects (`302`) to `/w/<name>/`.
  - When serving multiple workspaces: renders a lightweight HTML index listing each mounted workspace (name, title, source `.docx` name if any) linking to `/w/<name>/`.
- **Workspace-scoped routes (`/w/<name>/...`)**:
  - `GET /w/<name>/` and `GET /w/<name>/index.html`: Renders that workspace live from disk (`Cache-Control: no-store`), with all frontend API and asset URLs prefixed to `/w/<name>/`.
  - `GET /w/<name>/assets/<rel>` and `GET /w/<name>/mounts/<alias>/<rel>`: Serves that workspace's local or mounted read-only assets with strict path-traversal containment.
  - `GET /w/<name>/api/state` and `POST /w/<name>/api/state`: Reads and atomically writes (temp file + replace) that workspace's working review state (`schema: "coedit-state/v1"`). This file is intentionally scoped to lightweight current-session working state and is not coupled to any future replay or audit-log mechanism.
  - `POST /w/<name>/api/live-push/send`: Requires `session_id`, reads that workspace's latest working state, formats a concise Chinese digest of hunks with non-default status, scheme choice, or comments (including workspace name, workspace path, and state file path), and posts a Wake Request (`deliver_as: "auto"`) to the Hub.
  - `GET /w/<name>/api/events`: Streams Server-Sent Events scoped strictly to that workspace and emits `event: reload` whenever the mtime/size fingerprint of that workspace's manifest or hunk JSON files changes (ignoring working-state, temp files, and other mounted workspaces).
- **Server-level `live-push` discovery**:
  - `GET /api/live-push/sessions` (also reachable at `/w/<name>/api/live-push/sessions` for uniform relative frontend calls): Probes the local `live-push` Hub health endpoint and fetches active sessions using the bearer token read from `$LIVE_PUSH_HOME/token` (default `~/.live-push/token`) against `127.0.0.1:$LIVE_PUSH_PORT` (default `17321`). Never returns the token to the browser; degrades gracefully when the Hub is offline or token is missing.
- **Per-workspace `live-push` target session**: Because concurrent draft workspaces may be owned by different agent sessions, each workspace can declare its own default `session_id` in `coedit.json` (configurable via `init --session-id` or written directly by the agent). When rendering `/w/<name>/`, the workspace's own `session_id` takes precedence over any server-level `--session-id` fallback, and any session chosen or pasted in the browser UI is persisted in workspace-namespaced `localStorage` so pushing from one workspace tab never wakes another workspace's session.
- **Browser storage isolation**: All `localStorage` keys (Floating Column Dock visibility, collapse state, selected/pasted `live-push` session ID, offline draft backup) are namespaced by workspace slug so concurrent tabs for different `.docx` workspaces never overwrite each other's UI state.

### 5. Skill & Schema Documentation
- Author the global skill entry document following repo/agent-writing conventions: clear activation triggers, workflow from `init` / per-workspace manifest authoring (recording per-workspace `session_id`) → `serve` (single or multi-workspace) → consuming feedback after `live-push` wake → inline documentation of the four lightweight surgical `.docx` writeback invariants executed via `officecli` / `python-docx` (immutable baseline `.docx`, stable anchors, `no-word-com`, scoped post-writeback verification).
- Author a dedicated schema reference documenting `coedit.json` (including `columns`, `groups`, `asset_mounts`, optional per-workspace `session_id`, and legacy `review.json` fallback), hunk JSON entries (including `anchors`, `source`, `notes`, `proposal`/`proposals`, figure blocks, inline `<del>/<ins>`, and reserved `para_id`/`anchor_meta`), and the `coedit-state/v1` working-state contract.

## Testing Decisions

### What Makes a Good Test
- Tests exercise external behavior through public seams (CLI invocations, rendered HTML/filesystem outputs, and live loopback HTTP requests), not private helper internals or brittle CSS/DOM implementation details.
- Every test uses isolated temporary directories, synthetic minimal `.docx` fixtures built in-memory via `zipfile`, and a local mock `live-push` HTTP server configured via environment variables (`LIVE_PUSH_PORT`, `LIVE_PUSH_HOME`) so tests run offline, deterministically, and leave zero side effects outside temp dirs.

### Testing Seams
1. **CLI & Workspace Renderer Seam** (`init` and `render`):
   - Scaffolding single-proposal and multi-scheme (`--schemes`) workspaces and rendering them to HTML.
   - Rendering against a synthetic `.docx` containing paragraphs, underlined runs, a multi-row table (with `rows` subset and `gridSpan`), and an embedded PNG image — verifying default externalization into `assets/` vs opt-in `--inline-assets` base64 embedding, plus clear errors on invalid/duplicate anchors.
   - Rendering proposal custom figure blocks (workspace `assets/` and `asset_mounts`) and explicit `<del>/<ins>` diff markup (while ensuring arbitrary `<script>` tags are escaped).
   - Rendering a legacy `wind-edit-review` (`review.json` + `hunks-*.json` + `history.json`) fixture without errors.
2. **Local HTTP Server, Multi-Workspace Routing, `live-push` Proxy & SSE Seam** (`serve`):
   - Single-workspace mode: `GET /` redirects to `/w/<name>/`, and `GET /w/<name>/` serves valid HTML with `server_mode` enabled, Floating Column Dock controls, multi-scheme selectors, workspace-scoped API/asset prefixes, and zero token leakage.
   - Multi-workspace mode: serving two named workspaces simultaneously (`name1=dir1`, `name2=dir2`) with distinct per-workspace `session_id`s renders a launcher index at `GET /` linking to `/w/name1/` and `/w/name2/`, pre-fills each workspace page with its own `session_id`, rejects duplicate workspace names on startup, and isolates state writes, assets/mounts, `live-push` wake targets, and SSE reload events (modifying a hunk in workspace 1 triggers `reload` on `/w/name1/api/events` without firing on `/w/name2/api/events`).
   - `GET /w/<name>/assets/*` and `GET /w/<name>/mounts/<alias>/*` serve valid files and return 404 on path-traversal attempts (`..`), unknown workspaces, or unknown mount aliases.
   - `GET /w/<name>/api/state` and `POST /w/<name>/api/state` perform atomic per-workspace round-trip persistence.
   - `GET /api/live-push/sessions` (and `/w/<name>/api/live-push/sessions`) returns session list from mock Hub when online and degrades gracefully when Hub is unreachable or token is missing.
   - `POST /w/<name>/api/live-push/send` forwards the formatted Chinese review digest (including workspace name and path) with the server-side bearer token to the mock Hub and returns 400 when `session_id` is omitted.
   - `GET /w/<name>/api/events` emits a `reload` SSE event when a hunk JSON file in that workspace is modified on disk (and does not spuriously fire on `state.json` writes).

### Prior Art
- No existing test suite is present in this repo yet; tests will use Python's built-in `unittest` (runnable via `python -m unittest` with zero extra dependencies, matching the zero-dependency runtime posture).

## Out of Scope

- **External skill deprecation or cleanup**: Modifying, slimming down, or archiving any skill outside this repository (such as `doc-coedit`, `writing-for-human-who-actually-reads`, `writing-beats`, `writing-fragments`, or `writing-shape`) is strictly out of scope and handled outside this repo. Everything outside this repo is read-only.
- **Full-document `.docx` rendering and writeback**: v1 is strictly hunk-first read-only review; surgical `.docx` writeback remains the responsibility of `officecli` / `python-docx` (guided only by the four lightweight writeback invariants documented in `SKILL.md`).
- **Permanent replay / audit-log persistence format**: Working state persistence in v1 is intentionally lightweight and decoupled from any future replay mechanism.
- **Automatic client-side Chinese text diffing**: Only explicit author/agent-provided `<del>` / `<ins>` diff markup is supported in v1.
- **Browser-automation (Playwright/Selenium) test runner**: Automated verification uses stdlib Python HTTP/CLI tests to preserve zero-dependency execution.

## Further Notes

- Three seed scripts are already scaffolded in the repository and cover a substantial portion of the core layout, `.docx` extraction, legacy fallback, and `live-push` server loop; implementation should audit, refine, and extend them (adding `asset_mounts`, proposal figure blocks, explicit `<del>/<ins>` handling, clean server shutdown/factory seam, skill/schema docs, and tests) rather than rewriting from scratch.
- Upstream reference patterns (previous `kangping` review builders and the `live-push` Hub contract) may be consulted read-only if any contract detail needs cross-checking during implementation.
