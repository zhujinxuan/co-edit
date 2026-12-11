# 02: Rich proposal blocks: figures, read-only `asset_mounts`, and explicit `<del>/<ins>` diff

**What to build:** Extend workspace manifest loading and proposal rendering so proposals can include structured figure/image blocks (referencing either workspace-local assets or zero-copy read-only external directories declared via `asset_mounts` in `coedit.json`) as well as lightweight explicit `<del>` and `<ins>` inline diff markup authored by the user or agent, without bloating HTML with base64 by default or permitting unsafe raw HTML injection.

**Blocked by:** 01: Core CLI (`init`/`render`), OOXML `.docx` anchor extraction, legacy fallback & test harness

**Status:** resolved

- [x] Proposal lists accept both plain paragraph strings and structured figure blocks (image source with optional caption and alt text) alongside existing pending-check callouts.
- [x] `coedit.json` supports an optional `asset_mounts` map (`alias -> directory`) so workspaces inside `workdirs` can reference existing store image directories without copying files, while standalone workspaces continue using their own `assets` directory.
- [x] Static `render` resolves workspace-local and mounted figure references to clean external paths by default (never auto-inlining base64 unless `--inline-assets` is explicitly passed).
- [x] Explicit `<del>` and `<ins>` inline diff markup inside proposal text renders visually as deletions/insertions while arbitrary unsafe HTML tags (such as `<script>` or event-handler attributes) are escaped/sanitized.
- [x] Automated `unittest` tests verify figure rendering (local assets and `asset_mounts`), sanitized `<del>/<ins>` rendering, and HTML-escaping of unsafe markup.

**UI details (follow the existing light slate-navy editorial design system):**
- **Proposal figures:** Render inside a `<figure>` card with `1px solid #d9e2ec`, `0.34rem` border-radius, `#f8fafc` background, `0.5rem` padding, responsive `max-width: 100%; height: auto` image, and a `0.82rem` `#4b5f71` `<figcaption>` below.
- **Inline `<del>` / `<ins>`:** Style `<del>` with soft rose `#fee2e2` background, `#991b1b` text, strikethrough, `0.05rem 0.22rem` padding, `0.2rem` radius; style `<ins>` with soft mint `#dcfce7` background, `#166534` text, subtle `1px solid #86efac` bottom border (no harsh browser default underline), `0.05rem 0.22rem` padding, `0.2rem` radius.

## Answer

- Proposal lists accept `{"type":"figure","src":"assets/<file>"}` or `mounts/<alias>/<file>`, with optional text `caption` and `alt`. Mount roots may be absolute or workspace-relative. Default static URLs are relative to the actual review output when possible; `--inline-assets` embeds local and mounted images without copying or modifying either source.
- Proposal text interprets only attribute-free `<del>` and `<ins>` tags. Source HTML preserves basic formatting tags with attributes stripped, and application config safely encodes HTML delimiters before embedding it as JSON.
- Ticket 03 can call `co_edit.assets.resolve_asset_reference` with a once-decoded `assets/...` or `mounts/...` reference, then serve only the returned contained file. `normalize_asset_mounts` converts the manifest field to roots; `load_workspace` exposes those roots in metadata and accepts a scoped `mounts_url_prefix`.
- Verified with `uv run --locked python -m unittest tests.test_rich_proposals tests.test_core_cli` (12 passed), Ruff on changed files, mypy on the package and rich-proposal tests, and `uv run --locked lint-imports` (2 contracts kept).
