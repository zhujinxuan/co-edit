# 01: Core CLI (`init`/`render`), OOXML `.docx` anchor extraction, legacy fallback & test harness

**What to build:** Establish the zero-dependency Python `unittest` test harness and verify/polish the end-to-end `init` and `render` workflow: scaffolding single-proposal and multi-scheme (`--schemes`) workspaces (including optional per-workspace `--session-id`), read-only `.docx` paragraph/table/image extraction with externalized assets by default and opt-in `--inline-assets`, pass-through preservation of optional future-proof anchor metadata (`para_id`, `anchor_meta`), and compatibility fallback for legacy `wind-edit-review` folders (`review.json` + `hunks-*.json` + `history.json`).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `init` scaffolds a valid single-proposal workspace and a multi-scheme (`--schemes`) workspace, persisting an optional per-workspace `session_id` in `coedit.json` when provided.
- [ ] `render` produces valid standalone HTML for single-proposal, multi-scheme, and inline-text (non-DOCX) workspaces, including the Floating Column Dock toggles/presets, multi-scheme choice selector, review status controls, and group/state filters.
- [ ] Reading a synthetic `.docx` via `/body/p[n]` and `/body/tbl[n]` (with optional `rows` subset, `gridSpan`, header rows, and underline formatting) renders faithful read-only source HTML and raises clear errors on out-of-bounds or duplicate indices.
- [ ] Embedded `.docx` images are extracted to the external workspace asset directory (content-hash deduplicated) by default so HTML stays compact; `--inline-assets` embeds them as base64 data URIs only when explicitly requested.
- [ ] Optional hunk anchor metadata fields (`para_id`, `anchor_meta`) are accepted and preserved without breaking existing workspaces.
- [ ] Legacy `wind-edit-review` workspaces (`review.json` + `hunks-*.json` + `history.json`) load and render cleanly without migration.
- [ ] All behaviors above are covered by automated, offline, zero-dependency `unittest` tests runnable via `uv run python -m unittest` (and CLI invocations via the `co-edit` console script / `uv run co-edit`), using temporary directories and synthetic in-memory `.docx` fixtures.
- [ ] Static quality gates pass cleanly: `uv run ruff check src tests`, `uv run mypy src tests`, and `uv run lint-imports`.
