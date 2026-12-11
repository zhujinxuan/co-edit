# 06: Global `SKILL.md`, formal `references/schema.md` & full-suite verification

**What to build:** Author the trigger-clear global `co-edit` skill instructions and formal schema documentation matching the final verified implementation — including multi-workspace `/w/<name>/` routing, per-workspace `session_id`, expandable `.docx` context modes, and the four lightweight `.docx` writeback invariants executed via `officecli` / `python-docx` — and run a full end-to-end verification pass across the entire test suite.

**Blocked by:** 02: Rich proposal blocks: figures, read-only `asset_mounts`, and explicit `<del>/<ins>` diff; 04: Per-workspace `live-push` session discovery, wake digest proxy & browser persistence; 05: Expandable surrounding `.docx` context (simple & revision-highlighted modes) & UI consistency

**Status:** resolved

- [x] Global skill documentation (`SKILL.md`) acts as the clean agent entrypoint to the `uv`-managed Python project (invoking `uv run --project ... co-edit` or installed `co-edit`, never bare `python scripts/...`), clearly stating activation triggers, per-task/per-draft-workspace setup (`init` with optional `--schemes` and `--session-id`), hunk authoring, launching `serve` (single or multi-workspace `/w/<name>/`), using expandable `.docx` context (simple vs revision-highlighted modes), consuming `state.json` after a `live-push` wake, and the four lightweight `.docx` writeback guardrails via `officecli` / `python-docx` (immutable baseline `.docx`, stable anchors, `no-word-com`, scoped post-writeback verification).
- [x] Formal schema documentation (`references/schema.md`) accurately specifies `coedit.json` (including `columns`, `groups`, `asset_mounts`, per-workspace `session_id`, and legacy `review.json` fallback), hunk JSON entries (`anchors`, `source`, `notes`, `proposal`/`proposals`, figure blocks, explicit `<del>/<ins>`, reserved `para_id`/`anchor_meta`), and the lightweight `coedit-state/v1` working-state contract.
- [x] Every documented CLI flag, HTTP route, and schema field matches the actual implemented behavior with no drift.
- [x] The complete zero-dependency `unittest` suite passes cleanly via `uv run python -m unittest` from a fresh invocation, and all static quality gates (`uv run ruff check src tests`, `uv run mypy src tests`, `uv run lint-imports`) pass with zero errors.

## Answer

- [Skill entrypoint](../../../SKILL.md) walks through per-draft setup, review with one or several workspaces, feedback handoff, and approved DOCX writeback on a separate copy. The [schema and HTTP reference](../../../references/schema.md) distinguishes static review from served context, documents snapshot/revision behavior, and explains why carried decisions must be reconfirmed after relevant proposal changes.
- In the ticket worktree, `uv run python -m unittest` created a fresh virtual environment and passed all 30 tests. `uv run ruff check src tests` passed; `uv run mypy src tests` reported no issues in 13 files; `uv run lint-imports` kept both contracts.
- A temporary-directory smoke run exercised the `uv run --project … co-edit` examples, rendered the reference manifest/hunk pair, verified the single-workspace redirect and multi-workspace launcher and session prefill, and confirmed the offline DOCX notice versus served context expansion. The documented OfficeCLI edit reported one match; the saved copy contained the approved wording, passed OpenXML validation, and left the baseline SHA-256 unchanged.
