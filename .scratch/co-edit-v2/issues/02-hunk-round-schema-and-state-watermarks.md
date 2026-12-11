# 02: Per-hunk round/reply schema, content hashing & `state.json` push watermarks

**What to build:** Extend the workspace loader and state validator with backward-compatible fields for multi-round agent feedback (`round`, `agent_reply`, `reply_history`), deterministic per-hunk content hashes (`hunk_hash`), per-hunk lane rendering helpers, and optional push watermarks in `coedit-state/v1`.

**Spec:** [spec.md](../spec.md) (Section 4; Tickets `08`, `11`)

**Blocked by:** None

**Status:** resolved

- [x] `src/co_edit/workspace.py` normalizes optional per-hunk fields `round` (positive int, default `1`), `agent_reply` (string, default `""`), and `reply_history` (list of `{round, comment, reply, at}` dicts, default `[]`), preserving full compatibility with existing v1 hunk files.
- [x] Compute a deterministic `hunk_hash` (SHA-256 hex) for every normalized hunk covering its rendered content inputs (`anchors`/extracted source, `source`/`source_html`, `notes`, `proposal`/`proposals`, `round`, `agent_reply`, `reply_history`, `status`), and expose a helper to render a single hunk's lane HTML payloads (`source`, `notes`, proposal lanes) plus feedback metadata for both full-page render and incremental `/api/hunks` responses.
- [x] Expose a workspace structural fingerprint helper (capturing manifest columns, groups, hunk ID ordering, and baseline `.docx` identity) distinct from per-hunk `hunk_hash` maps so the server can distinguish hunk-only edits from structural manifest changes.
- [x] Extend `_valid_state()` in `src/co_edit/server.py` so `items[hunk_id]` continues to type-check the existing v1 string fields (`status`, `choice`, `comment`) when present, while accepting and type-checking optional push watermarks (`pushed_at`, `pushed_hunk_hash`, `pushed_comment`, `ack_hunk_hash` as strings; `pushed_round` as int).
- [x] Automated `unittest` coverage verifies v1 backward compatibility, `hunk_hash` determinism and sensitivity to proposal/reply edits, structural vs. hunk-only fingerprint separation, and `state.json` watermark validation & round-trip persistence.

## Answer

- `workspace.load_workspace_snapshot(workspace_dir, *, assets_dir, assets_url_prefix="assets", mounts_url_prefix="/mounts", output_dir=None, inline_assets=False, server_mode=False, default_session_id="", workspace_name=None) -> WorkspaceSnapshot` loads without building the full page.
- For push, use `snapshot.workspace_id`, `.title`, `.columns`, and `.hunks[hunk_id]` (`id`, `title`, `status`, `round`, `agent_reply`, `reply_history`, `hunk_hash`, and `group_file`). The wake file is `hunk["group_file"] or snapshot.manifest_path` for inline hunks.
- For SSE, compare `snapshot.structural_fingerprint` and `snapshot.hunk_hashes`, and send `snapshot.review_revision`. Hunk titles and DOCX context bounds are structural because their markup sits outside patchable lanes.
- `snapshot.hunk_payload(hunk_id)` raises `KeyError` for missing IDs and returns `hunk_hash`, `round`, `agent_reply`, `reply_history`, `status_badge` (rendered HTML), and `lanes` (inner HTML by actual column ID, excluding reviewer comments). It uses `ui_template.render_hunk_payload(hunk, columns)`, also used by the full page. Initial cards expose `data-hunk-hash` and `data-round`; `[data-hunk-status]` wraps `status_badge`.
- **Verification:** [`test_workspace_snapshot.py`](../../../tests/test_workspace_snapshot.py) covers old and new hunk fields together, stable hashes that change with table cells and callback fields, structural separation, and shared rendering for structured and Markdown tables. The loopback state test in [`test_workspace_server.py`](../../../tests/test_workspace_server.py) round-trips watermarks and checks v1 state compatibility. The [final gates](../spec.md#resolution-and-verification) passed.
