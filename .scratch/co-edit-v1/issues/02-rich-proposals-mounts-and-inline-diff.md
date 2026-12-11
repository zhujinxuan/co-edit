# 02: Rich proposal blocks: figures, read-only `asset_mounts`, and explicit `<del>/<ins>` diff

**What to build:** Extend workspace manifest loading and proposal rendering so proposals can include structured figure/image blocks (referencing either workspace-local assets or zero-copy read-only external directories declared via `asset_mounts` in `coedit.json`) as well as lightweight explicit `<del>` and `<ins>` inline diff markup authored by the user or agent, without bloating HTML with base64 by default or permitting unsafe raw HTML injection.

**Blocked by:** 01: Core CLI (`init`/`render`), OOXML `.docx` anchor extraction, legacy fallback & test harness

**Status:** ready-for-agent

- [ ] Proposal lists accept both plain paragraph strings and structured figure blocks (image source with optional caption and alt text) alongside existing pending-check callouts.
- [ ] `coedit.json` supports an optional `asset_mounts` map (`alias -> directory`) so workspaces inside `workdirs` can reference existing store image directories without copying files, while standalone workspaces continue using their own `assets` directory.
- [ ] Static `render` resolves workspace-local and mounted figure references to clean external paths by default (never auto-inlining base64 unless `--inline-assets` is explicitly passed).
- [ ] Explicit `<del>` and `<ins>` inline diff markup inside proposal text renders visually as deletions/insertions while arbitrary unsafe HTML tags (such as `<script>` or event-handler attributes) are escaped/sanitized.
- [ ] Automated `unittest` tests verify figure rendering (local assets and `asset_mounts`), sanitized `<del>/<ins>` rendering, and HTML-escaping of unsafe markup.

**UI details (follow the existing light slate-navy editorial design system):**
- **Proposal figures:** Render inside a `<figure>` card with `1px solid #d9e2ec`, `0.34rem` border-radius, `#f8fafc` background, `0.5rem` padding, responsive `max-width: 100%; height: auto` image, and a `0.82rem` `#4b5f71` `<figcaption>` below.
- **Inline `<del>` / `<ins>`:** Style `<del>` with soft rose `#fee2e2` background, `#991b1b` text, strikethrough, `0.05rem 0.22rem` padding, `0.2rem` radius; style `<ins>` with soft mint `#dcfce7` background, `#166534` text, subtle `1px solid #86efac` bottom border (no harsh browser default underline), `0.05rem 0.22rem` padding, `0.2rem` radius.

