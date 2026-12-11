# 01: Core CLI (`init`/`render`), OOXML `.docx` anchor extraction, legacy fallback & test harness

**What to build:** Establish the zero-dependency Python `unittest` test harness and verify/polish the end-to-end `init` and `render` workflow: scaffolding single-proposal and multi-scheme (`--schemes`) workspaces (including optional per-workspace `--session-id`), read-only `.docx` paragraph/table/image extraction with externalized assets by default and opt-in `--inline-assets`, pass-through preservation of optional future-proof anchor metadata (`para_id`, `anchor_meta`), and compatibility fallback for legacy `wind-edit-review` folders (`review.json` + `hunks-*.json` + `history.json`).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `init` scaffolds a valid single-proposal workspace and a multi-scheme (`--schemes`) workspace, persisting an optional per-workspace `session_id` in `coedit.json` when provided.
- [x] `render` produces valid standalone HTML for single-proposal, multi-scheme, and inline-text (non-DOCX) workspaces, including the Floating Column Dock toggles/presets, multi-scheme choice selector, review status controls, and group/state filters.
- [x] Reading a synthetic `.docx` via `/body/p[n]` and `/body/tbl[n]` (with optional `rows` subset, `gridSpan`, header rows, and underline formatting) renders faithful read-only source HTML and raises clear errors on out-of-bounds or duplicate indices.
- [x] Embedded `.docx` images are extracted to the external workspace asset directory (content-hash deduplicated) by default so HTML stays compact; `--inline-assets` embeds them as base64 data URIs only when explicitly requested.
- [x] Optional hunk anchor metadata fields (`para_id`, `anchor_meta`) are accepted and preserved without breaking existing workspaces.
- [x] Legacy `wind-edit-review` workspaces (`review.json` + `hunks-*.json` + `history.json`) load and render cleanly without migration.
- [x] All behaviors above are covered by automated, offline, zero-dependency `unittest` tests runnable via `uv run python -m unittest` (and CLI invocations via the `co-edit` console script / `uv run co-edit`), using temporary directories and synthetic in-memory `.docx` fixtures.
- [x] Static quality gates pass cleanly: `uv run ruff check src tests`, `uv run mypy src tests`, and `uv run lint-imports`.

## Answer

- `init --session-id` writes the optional ID into the workspace manifest. The existing single- and multi-scheme scaffolds render through the installed console entry point.
- DOCX source stays byte-for-byte unchanged. The renderer handles documents without a relationships part, preserves the ordering of inline text and drawings, and stores identical images under one content-hash name in workspace `assets/`. Custom `--out` locations reference those same files; `--inline-assets` creates no files.
- The workspace loader preserves optional metadata on normalized hunks and exposes it as `hunk_anchor_metadata` keyed by hunk ID. Legacy manifests, grouped hunks, and history render without rewriting those files.
- In the ticket worktree, `uv run --locked --offline python -m unittest` passed all 9 tests. `uv run --locked --offline co-edit init --help` verified the locally installed console entry point; Ruff, mypy, and both import contracts passed.
