# 06: Global `SKILL.md`, formal `references/schema.md` & full-suite verification

**What to build:** Author the trigger-clear global `co-edit` skill instructions and formal schema documentation matching the final verified implementation — including multi-workspace `/w/<name>/` routing, per-workspace `session_id`, expandable `.docx` context modes, and the four lightweight `.docx` writeback invariants executed via `officecli` / `python-docx` — and run a full end-to-end verification pass across the entire test suite.

**Blocked by:** 02: Rich proposal blocks: figures, read-only `asset_mounts`, and explicit `<del>/<ins>` diff; 04: Per-workspace `live-push` session discovery, wake digest proxy & browser persistence; 05: Expandable surrounding `.docx` context (simple & revision-highlighted modes) & UI consistency

**Status:** ready-for-agent

- [ ] Global skill documentation (`SKILL.md`) acts as the clean agent entrypoint to the `uv`-managed Python project (invoking `uv run --project ... co-edit` or installed `co-edit`, never bare `python scripts/...`), clearly stating activation triggers, per-task/per-draft-workspace setup (`init` with optional `--schemes` and `--session-id`), hunk authoring, launching `serve` (single or multi-workspace `/w/<name>/`), using expandable `.docx` context (simple vs revision-highlighted modes), consuming `state.json` after a `live-push` wake, and the four lightweight `.docx` writeback guardrails via `officecli` / `python-docx` (immutable baseline `.docx`, stable anchors, `no-word-com`, scoped post-writeback verification).
- [ ] Formal schema documentation (`references/schema.md`) accurately specifies `coedit.json` (including `columns`, `groups`, `asset_mounts`, per-workspace `session_id`, and legacy `review.json` fallback), hunk JSON entries (`anchors`, `source`, `notes`, `proposal`/`proposals`, figure blocks, explicit `<del>/<ins>`, reserved `para_id`/`anchor_meta`), and the lightweight `coedit-state/v1` working-state contract.
- [ ] Every documented CLI flag, HTTP route, and schema field matches the actual implemented behavior with no drift.
- [ ] The complete zero-dependency `unittest` suite passes cleanly via `uv run python -m unittest` from a fresh invocation, and all static quality gates (`uv run ruff check src tests`, `uv run mypy src tests`, `uv run lint-imports`) pass with zero errors.
