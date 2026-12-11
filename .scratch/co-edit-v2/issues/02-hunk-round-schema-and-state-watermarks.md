# 02: Per-hunk round/reply schema, content hashing & `state.json` push watermarks

**What to build:** Extend the workspace loader and state validator with backward-compatible fields for multi-round agent feedback (`round`, `agent_reply`, `reply_history`), deterministic per-hunk content hashes (`hunk_hash`), per-hunk lane rendering helpers, and optional push watermarks in `coedit-state/v1`.

**Spec:** [spec.md](../spec.md) (Section 4; Tickets `08`, `11`)

**Blocked by:** None

**Status:** ready-for-agent

- [ ] `src/co_edit/workspace.py` normalizes optional per-hunk fields `round` (positive int, default `1`), `agent_reply` (string, default `""`), and `reply_history` (list of `{round, comment, reply, at}` dicts, default `[]`), preserving full compatibility with existing v1 hunk files.
- [ ] Compute a deterministic `hunk_hash` (SHA-256 hex) for every normalized hunk covering its rendered content inputs (`anchors`/extracted source, `source`/`source_html`, `notes`, `proposal`/`proposals`, `round`, `agent_reply`, `reply_history`, `status`), and expose a helper to render a single hunk's lane HTML payloads (`source`, `notes`, proposal lanes) plus feedback metadata for both full-page render and incremental `/api/hunks` responses.
- [ ] Expose a workspace structural fingerprint helper (capturing manifest columns, groups, hunk ID ordering, and baseline `.docx` identity) distinct from per-hunk `hunk_hash` maps so the server can distinguish hunk-only edits from structural manifest changes.
- [ ] Extend `_valid_state()` in `src/co_edit/server.py` so `items[hunk_id]` continues to require `coedit-state/v1` string fields (`status`, `choice`, `comment`) while accepting and type-checking optional push watermarks (`pushed_at`, `pushed_hunk_hash`, `pushed_comment`, `ack_hunk_hash` as strings; `pushed_round` as int).
- [ ] Automated `unittest` coverage verifies v1 backward compatibility, `hunk_hash` determinism and sensitivity to proposal/reply edits, structural vs. hunk-only fingerprint separation, and `state.json` watermark validation & round-trip persistence.
