# 05: Table context preview verification, v2 docs (`SKILL.md` / `schema.md`) & quality gates

**What to build:** Complete Ticket 10's unfinished documentation and context-preview verification, update `SKILL.md` and `references/schema.md` for all v2 contracts (table proposals, full-draft rule, per-hunk async loop, round/reply schema, SSE events, `/api/hunks`), and run all automated quality gates.

**Spec:** [spec.md](../spec.md) (Section 6; Ticket `10` tail & v2 closeout)

**Blocked by:** 01: Proactive Antigravity announce, background Hub poller & SSE session push; 03: Strictly per-hunk manual async push & single-hunk wake digest; 04: SSE in-place hunk hot-patch, `/api/hunks` endpoint & multi-round feedback UI

**Status:** resolved

- [x] Verify that `ProposalTable` and Markdown pipe-table proposals render as `.proposal-table` HTML inside `GET /w/<name>/api/context` revision-highlighted `previews`.
  - [`test_revision_context_previews_show_complete_structured_and_pipe_tables`](../../../tests/test_docx_context.py) passed for both forms, including all headers, rows, and cell-level diff markup.
- [x] Update `references/schema.md` to document:
  - Proposal table block syntax (`{"type": "table", "caption", "headers", "rows"}`) with cell-level `<del>`/`<ins>` and Markdown pipe-table auto-parsing.
  - Optional hunk fields `round`, `agent_reply`, `reply_history`.
  - Optional `coedit-state/v1` push watermarks (`pushed_at`, `pushed_hunk_hash`, `pushed_round`, `pushed_comment`, `ack_hunk_hash`).
  - v2 HTTP & SSE contract (`GET /w/<name>/api/hunks`, `GET /api/live-push/sessions?refresh=1`, per-hunk `POST /w/<name>/api/live-push/send`, conditional `POST /w/<name>/api/state/archive`, and SSE `sessions`, `workspace`, `hunks_updated`, and `reload`).
- [x] Update `SKILL.md` to document:
  - The **Full-Draft Authoring Rule** (all prose and table hunks must output complete revised paragraphs and complete tables in `proposal`; no summary placeholders like "同表 X" or "同步更新为……"; explanations go in `notes`).
  - The **Per-Hunk Async Loop** (how agents respond to single-hunk wakes by updating only the targeted hunk, incrementing `round`, writing `agent_reply`, and saving atomically for in-place hot-patching).
- [x] Run and pass all repo verification gates at `966d51727bceb4d11d4c7416a38bed3a2131ac6d`:
  - `uv run python -m unittest`: 61 passed in 41.986 s.
  - `uv run ruff check src tests`: passed.
  - `uv run mypy src tests`: passed (15 files).
  - `uv run lint-imports`: both import contracts kept.
- [x] Update the v1 source tickets 07–11 and the [v2 spec](../spec.md#resolution-and-verification) with resolution notes.

## Answer

[`SKILL.md`](../../../SKILL.md) documents the full-draft rule and the targeted callback workflow; [`references/schema.md`](../../../references/schema.md) documents the table schema and live-review contracts. The HTTP regression verifies complete tables in linked contexts, and Chromium confirmed that an already expanded DOCX linked preview updates when the agent replies, without a page reload.
