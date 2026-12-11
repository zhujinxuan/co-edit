# Co-edit v2 schema and local API

`coedit.json`, hunk files, and `state.json` are UTF-8 JSON stored in the task's workspace. They have separate purposes: the manifest defines the review, hunks contain the authored content, and state stores reviewer decisions. The examples below are files in the same workspace.

## `coedit.json`

Example: a two-scheme review with a single hunk file.

```json
{
  "workspace_id": "summary",
  "title": "Executive summary",
  "intro": "Compare the two phrasings before choosing one.",
  "columns": [
    {"id": "source", "label": "Original", "role": "source", "weight": 5},
    {"id": "notes", "label": "Rationale", "role": "notes", "default_visible": false},
    {"id": "scheme_1", "label": "Concise", "role": "proposal"},
    {"id": "scheme_2", "label": "Detailed", "role": "proposal"},
    {"id": "comment", "label": "Review", "role": "comment"}
  ],
  "groups": [{"id": "main", "title": "Summary", "file": "hunks/main.json"}],
  "refs": ["Draft report §1"]
}
```

| Field | Meaning |
| --- | --- |
| `workspace_id` | Nonempty slug containing only ASCII letters, digits, `_` or `-`. `init` and manifests without a slug use the directory basename: keep valid names; otherwise replace runs of other characters with `-`, trim those edge separators, and use `workspace-<basename hash>` if no slug remains. A `name=path` argument overrides the slug for `serve` without rewriting the manifest. Duplicate effective names or directories in one server invocation are errors. |
| `title`, `intro` | Optional display text. The title defaults to the effective slug; the intro defaults to empty. |
| `baseline_docx` | Optional path to a read-only `.docx`; absolute or relative to the workspace. Missing or empty means text-only. A nonempty path must exist. |
| `columns` | Optional ordered list of column objects. Each has `id`, `label`, and `role` (`source`, `notes`, `proposal`, `comment`). Use distinct IDs, one source and comment lane, optional notes, and one or more proposals. `default_visible` defaults to `true` for explicit columns; `weight` is a positive relative width, default `4`. Define proposal IDs to match hunk content. If columns are omitted or empty, the renderer supplies source, optional notes (hidden by default), one proposal lane per discovered `proposals` key (or `proposal`), and comment. |
| `groups` | Optional ordered list. Each group has `id`, an optional `title` (defaults to `id`), and either `file` (a workspace-relative hunk JSON path that stays inside the workspace after resolving links) or `hunks` (an inline hunk array, used in preference to `file`). If omitted or empty, load `hunks/*.json` in filename order, excluding dotfiles and `*.tmp.json`. Use unique group IDs. |
| `asset_mounts` | Optional object mapping aliases (ASCII letters, digits, `_` or `-`) to read-only directory paths, absolute or relative to this workspace. Example: `{"plots": "../store/plots"}`. See [figure paths](#proposals-and-figures). |
| `session_id` | Optional `live-push` conversation ID for this workspace. Used to prefill the served page ahead of `serve --session-id`; a target remembered in that browser for this workspace takes precedence over both. This is an ID, not the Hub token. |
| `refs` | Optional array of plain-text reference entries. |
| `history_file`, `history` | Optional read-only historical reference. Set `history_file` to a workspace-relative JSON file or supply an inline `history` array (`history_file` takes precedence when nonempty). Rows can contain text `title`, `status`, `source`, and text arrays `before`, `after`. This does not record review actions. |

**Legacy fallback:** `render` and `serve` use `review.json` only if there is no `coedit.json` file. The legacy manifest supplies `title`, `intro`, `baseline_docx`, and `refs`; sorted root-level `hunks-*.json` files become groups named by filename stem, and `history.json`, if present, supplies history. The input files are read without migration. A served legacy directory can still acquire `state.json` and extracted `assets/`.

Browser preferences and remembered wake targets are scoped to both the resolved workspace directory and effective slug, within the browser origin. Reusing a slug and port for a different directory does not restore the other directory's settings or target.

## Hunk arrays

Save the following as `hunks/main.json` for the example manifest above:

```json
[
  {
    "id": "scope-01",
    "title": "Inspection cadence",
    "source": ["Inspect access roads monthly."],
    "notes": ["State when the seasonal schedule applies."],
    "proposals": {
      "scheme_1": ["Inspect access roads <del>monthly</del><ins>monthly during the rainy season</ins>."],
      "scheme_2": ["During the rainy season, inspect all access roads once per month."]
    }
  }
]
```

| Field | Meaning |
| --- | --- |
| `id` | Required hunk ID. Use a unique stable string across the whole workspace: state and context links use it as their key. |
| `title`, `status` | Optional display title (defaults to `id`) and a read-only badge. Hunk `status` does not set the review decision in `state.json`. |
| `anchors` | Optional array of DOCX selections. A nonempty array requires `baseline_docx`; see below. |
| `source`, `source_html` | Optional text paragraph or array of text paragraphs for `source`; optional basic formatting markup for `source_html`. Source text is escaped; source HTML only retains allowlisted formatting elements and strips their attributes. When present together, the renderer appends inline text and HTML after the anchored source. |
| `notes` | Optional array of plain-text editorial notes. |
| `proposal`, `proposals` | `proposal` feeds the lane whose ID is `proposal`; `proposals` maps proposal column IDs to bodies, taking precedence over `proposal` when it is an object. See [body syntax](#proposals-and-figures). |
| `para_id`, `anchor_meta` | Optional reserved metadata, preserved as supplied. Prefer a paragraph ID string and a JSON object respectively. Neither field resolves an anchor, changes context, or writes back to Word. Put these fields on the hunk, not inside an anchor object. |
| `round` | Optional positive integer (default `1`); increment after revising the hunk in response to a push. |
| `agent_reply` | Optional plain-text summary of the latest revision (default empty). |
| `reply_history` | Optional array of prior feedback entries (default empty). Each entry requires a positive integer `round` and a string `reply`; `comment` and `at` are optional strings (default empty). Record the delivered comment and, if known, its timestamp. The card displays the history in array order under `查看历史轮次`. |

### DOCX anchors

`"anchors": [{"p": [2, 3]}, {"tbl": 1, "rows": [1, 3]}]` selects `/body/p[2]`, `/body/p[3]`, and rows 1 and 3 of `/body/tbl[1]`. Each anchor is exactly one of:

- `{"p": [2, 3]}` — a nonempty list of top-level paragraph indices.
- `{"tbl": 1}` — one top-level table, all rows.
- `{"tbl": 1, "rows": [1, 3]}` — one top-level table with a nonempty row subset.

Each kind is numbered separately starting at 1. Rows are also 1-based, and list order is respected. Out-of-bounds indices and duplicates within a `p` or `rows` array are errors. Headers, footers and paragraphs inside table cells are not addressable as `/body/p[n]`.

### Proposals and figures

Each proposal body is a string or an ordered array of paragraph strings, table blocks, and figure blocks. `null`, a missing proposal, or an empty array can leave a lane empty. Bare `<del>…</del>` and `<ins>…</ins>` are the only interpreted tags in prose and table text; attribute-bearing and other tags are escaped. A paragraph starting with a `【待…】` label or a `【…不入正文…】` label goes in a pending-check callout, not in the replacement wording.

**Full-Draft Authoring Rule:** Include the complete revised paragraphs and tables in each offered proposal, including all rows and cells. Do not substitute “同表 X” or “同步更新为……” for a full draft; put explanations in `notes`.

### Proposal tables

Put a block with `"type": "table"` in the proposal array. `caption` is an optional string; `headers` is an array of header strings and `rows` is an array of arrays of cell strings (omitted arrays default to `[]`). Use `<del>` and `<ins>` directly in cells to show edits without losing the rest of the table.

```json
[
  {
    "type": "table",
    "caption": "Access inspections",
    "headers": ["Route", "Frequency"],
    "rows": [
      ["North", "<del>Monthly</del><ins>Weekly</ins>"],
      ["South", "Quarterly"]
    ]
  }
]
```

Alternatively, use one string per line of a Markdown pipe table: a header, a separator, then contiguous data rows. Use opening and closing `|` on every line and at least two `-` per separator cell (optional edge `:`); the separator must match the header width. Supply the same number of cells in every row: the parser pads short rows and drops cells beyond the header width. Use a structured block if a cell needs a literal pipe. The same cell diff tags work in both forms, which render as `.proposal-table` in the proposal lane and in revision-linked context previews.

```json
[
  "| Route | Frequency |",
  "| --- | --- |",
  "| North | <del>Monthly</del><ins>Weekly</ins> |",
  "| South | Quarterly |"
]
```

### Proposal figures

```json
[
  "Inspect the two access routes shown below.",
  {"type": "figure", "src": "assets/site-map.png", "alt": "Two access routes", "caption": "Inspection area"},
  {"type": "figure", "src": "mounts/plots/route-profile.svg"},
  "【待核】Confirm whether the second route is open year-round."
]
```

A figure block has `"type": "figure"` and a `src` pointing to an existing GIF, JPEG, PNG, SVG, or WebP via `assets/<relative-file>` or `mounts/<alias>/<relative-file>`. `alt` and `caption` are optional plain text. Declare mounts in the manifest and use `/` between path components. Files must resolve inside the named root, including after symlink resolution. Direct paths and remote URLs are not figure sources.

By default, extracted DOCX images are written to workspace `assets/` with content-hash names, and existing proposal figures are referenced without copying. `render` uses URLs relative to the output HTML where possible, including for mounts; on Windows, cross-volume references become `file:` URLs. `render --inline-assets` embeds the supported images instead. Served pages use workspace-scoped, versioned figure URLs. Replacing a referenced image changes the affected hunk hashes and invalidates earlier approvals even if the figure path stays the same.

## `state.json`: `coedit-state/v1`

| Field | Meaning |
| --- | --- |
| `schema` | Required for API writes: `"coedit-state/v1"`. |
| `items` | Required object keyed by hunk ID. A browser snapshot includes each rendered hunk; each item is an object with the decision fields and optional watermarks below. |
| `workspace_id` | Effective workspace slug, included by the browser. |
| `source_sha256` | Baseline file SHA-256 as a hex string; `""` for text-only. Included by the browser. |
| `review_revision` | Full deterministic SHA-256 hex digest, included by the browser (the page displays its first 12 characters). Covers the baseline SHA-256 string, the parsed manifest serialized with sorted keys, the raw file-backed hunk JSON bytes in group order, and the SHA-256 of each referenced proposal figure. Inline hunks are part of the manifest. `state.json` and separately loaded history bytes are not inputs. |
| `updated_at` | Browser-generated ISO 8601 UTC timestamp of the snapshot. |

Example of an `items` value:

```json
{
  "scope-01": {"status": "revise", "choice": "scheme_1", "comment": "Specify which roads."}
}
```

- `status`: `pending` (`待审阅`, UI default), `approved` (`已同意`), `revise` (`需修改`), or `hold` (`搁置`).
- `choice`: empty string (no choice), a proposal column ID, `__keep_source__` (`保留原文`), or `__custom__` (`按批注另写`). The UI exposes choices only when there are multiple proposal columns.
- `comment`: free text; empty string by default.

Optional per-hunk watermarks:

| Field | Meaning |
| --- | --- |
| `pushed_at` | ISO 8601 UTC timestamp of the last successful delivery. |
| `pushed_hunk_hash` | Hunk hash captured when the server read the draft for that push. |
| `pushed_round` | Integer hunk round captured for that push. |
| `pushed_comment` | Exact comment string read from saved state and delivered in the wake, including whitespace, or `""` if absent. The browser records it from the successful send receipt, not from the textarea after delivery. |
| `ack_hunk_hash` | Hunk hash recorded when the reviewer explicitly approves the displayed draft or clicks `确认此版本` to reconfirm it. |

The server validates `schema`, the `items` object and the field types when present (`pushed_round` is an integer, not a boolean; the other item fields above are strings). A regular save atomically replaces the complete workspace state (last write wins) without enforcing decision enums, ID membership, or a revision match. Passive comment archival uses a separate conditional per-hunk update. Before the first save, the state endpoint returns `{"schema":"coedit-state/v1","items":{}}`. For reliable handoff, wait for the saved indicator or export JSON; served edits are debounced.

A served page enables editing, JSON import/export and wake only after reading saved state. If the read fails, repair the state file or restore service and use `重试读取审阅状态`; the page does not save defaults over unread state. Matching hunk IDs can retain decisions across revisions, and JSON import does not check revision or baseline hashes. Offline browser drafts are scoped to the revision. Imports also accept `tender-review-comments/v1` with a `comments` array of `{ "id": "…", "text": "…" }` rows. Served imports save to disk.

**Approval is version-specific:** for writeback, require `status: "approved"` and `ack_hunk_hash` equal to the current hunk hash. Neither a carried `approved` status nor `review_revision` attests to approval of the current content. Marking the item non-approved removes the acknowledgement in the browser. A successful new push clears the previous acknowledgement unless the reviewer changed it during delivery.

With no `pushed_at` the push badge is idle. It shows waiting when the hunk hash still matches the pushed hash and the round has not advanced. After a hash change or round advance, it shows replied until `ack_hunk_hash` matches the current hunk hash. The `仅未同意` filter keeps stale approvals visible for reconfirmation once the hunk is no longer waiting. An updated card can archive and clear a nonblank comment only while its textarea is unfocused and still exactly equals `pushed_comment`; clearing also resets `revise` to `pending`. A failed re-push leaves the previous successful receipt in force. The agent writes the hunk file, not these reviewer-owned fields.

## Local HTTP interface

Use the URL printed by `serve` (loopback `127.0.0.1`; `--port 0` is the default). `GET /` redirects to the only workspace with HTTP `302` or serves the multi-workspace launcher. The other routes are relative to `/w/<name>/` except where noted. State and wake POSTs use `Content-Type: application/json`.

| Method and path | Result |
| --- | --- |
| `GET /w/<name>/` or `/w/<name>/index.html` | Live review HTML from disk (`Cache-Control: no-store`). |
| `GET /w/<name>/assets/<rel>` or `/w/<name>/mounts/<alias>/<rel>` | Local or mounted file, read-only; missing or out-of-root targets return `404`. |
| `GET /w/<name>/api/state` | Saved state from that workspace, or the empty state above. Unreadable or invalid saved state returns `500`. |
| `POST /w/<name>/api/state` | Replace that workspace's state with a `coedit-state/v1` object; success returns `{"ok":true,"path":"<absolute state.json path>"}`. |
| `POST /w/<name>/api/state/archive` | Conditionally clear the delivered comment on one hunk. See [passive archival](#passive-archival). |
| `GET /w/<name>/api/context` | Read adjacent baseline body elements with overlapping hunk proposals. See [DOCX context](#docx-context). |
| `GET /w/<name>/api/hunks?ids=id1,id2` | Read patchable hunk content. See [response and errors](#hunk-patch-response). |
| `GET /w/<name>/api/events` | Subscribe to workspace and Hub changes. See [SSE events](#sse-events). |
| `GET /api/live-push/sessions` or `/w/<name>/api/live-push/sessions` | Return the shared discovery snapshot (`hub_online`, `hub_pid` as an integer or `null`, `sessions`, `sessions_epoch`, `sessions_version`, and optional `warning` or `error`). Sessions have `session_id`, `harness`, and optional `title` and `cwd`. Add `?refresh=1` to probe the Hub immediately and update the shared cache. |
| `POST /w/<name>/api/live-push/send` | Deliver feedback for one hunk. Requires nonblank `session_id` and `hunk_id`; optional `harness` is `omp` or `antigravity`. Missing/invalid parameters return `400`; an unknown hunk ID returns `404`. See [send receipt](#single-hunk-wake). |

The Hub runs on `127.0.0.1:$LIVE_PUSH_PORT` (default `17321`). The server reads `$LIVE_PUSH_HOME/token` (default `~/.live-push/token`) locally; the token is not part of the workspace schema or browser API.

One background poller shares the discovery cache across mounts. When the Hub is reachable, reports its PID, and provides a usable session list, the poller announces each missing configured session once per session ID and Hub PID. A manual ID entered in the page is only verified on demand when sent.

GET and SSE include the same `sessions_epoch` (opaque, unique to the running co-edit server) and `sessions_version` (starts at 1 and increases when the discovery snapshot changes). The browser discards stale refresh responses and accepts the new epoch on reconnect after a server restart.

### Passive archival

The browser posts `hunk_id`, the displayed `hunk_hash`, and an `expected` object containing `status`, `choice`, `comment`, `pushed_at`, `pushed_hunk_hash`, `pushed_round`, `pushed_comment`, and optionally `ack_hunk_hash`. The comment must be nonblank and exactly equal to `pushed_comment`. Malformed requests return `400`.

`{"ok":true,"archived":true}` means the displayed hunk is current, has changed since the receipt, and the saved row matched either the expected review or its already-archived form with the same receipt. The server clears only this hunk's comment and resets `revise` to `pending` atomically with respect to normal saves. If another tab already archived the same review, the server confirms success without writing again. A stale version or mismatched saved row returns `{"ok":true,"archived":false}` without changing state.

### Single-hunk wake

The page flushes state before sending. The endpoint reads the saved decision, choice, and comment for the requested hunk; it does not save state. The digest includes only that hunk's feedback, workspace and state paths, review revision, and the exact target JSON path (the manifest for an inline hunk). It instructs the agent to update only that hunk and publish its next round atomically. A `200` receipt confirms Hub delivery, not completion of the revision:

```json
{
  "ok": true,
  "hunk_id": "scope-01",
  "pushed_at": "2026-01-02T03:04:05+00:00",
  "pushed_hunk_hash": "<sha256>",
  "pushed_round": 1,
  "pushed_comment": "Specify which roads."
}
```

The browser merges the receipt's watermarks into current review state without replacing edits made during delivery.

### Hunk patch response

`ids` is a single comma-separated list. Percent-encode each ID individually, then join with literal commas. Missing or empty IDs return `400`, unknown IDs return `404`, and an optional `structure` parameter that does not match the current structural fingerprint returns `409`.

```json
{
  "review_revision": "<sha256>",
  "hunks": {
    "scope-01": {
      "hunk_hash": "<sha256>",
      "round": 2,
      "agent_reply": "Named the two access roads.",
      "reply_history": [],
      "lanes": {
        "source": "<p>Inspect access roads monthly.</p>",
        "notes": "<aside class=\"editor-note\"><p>State when the seasonal schedule applies.</p></aside>",
        "scheme_1": "<div class=\"proposal-text\"><p>Inspect the north and south access roads monthly during the rainy season.</p></div>",
        "scheme_2": "<div class=\"proposal-text\"><p>During the rainy season, inspect all access roads once per month.</p></div>"
      },
      "status_badge": "",
      "preview": {"anchors": ["/body/p[1]"], "proposal_columns": ["scheme_1", "scheme_2"]}
    }
  }
}
```

`hunk_hash` hashes the normalized hunk content, including round, reply fields and referenced figure bytes, not reviewer state. `lanes` maps configured source, notes and proposal column IDs to rendered inner HTML; it excludes the comment lane. `status_badge` is rendered HTML for the optional author-supplied hunk status, not the review decision. `preview` gives current anchor labels and the IDs of nonempty proposal lanes to reuse in expanded linked context.

### SSE events

The event stream sends named events with JSON in `data:`. It ignores `state.json` writes and changes to unrelated files in other workspaces. It watches the workspace's resolved proposal figures, including declared mounts.

| Event | Data and timing |
| --- | --- |
| `event: sessions` | Discovery snapshot on connect and whenever the shared snapshot changes. The browser updates the options without overwriting manual session ID input. |
| `event: workspace` | On connect or reconnect, `{ "review_revision": "…", "structural_fingerprint": "…", "hunk_hashes": { "scope-01": "…" } }` for reconciliation. |
| `event: hunks_updated` | `{ "hunk_ids": ["scope-01"], "review_revision": "…" }` when hunk hashes change without a structural change. The browser requests `/api/hunks` and patches only the changed cards and their linked previews in place, leaving other cards and expanded windows intact. |
| `event: reload` | `{ "reason": "structure" }` when a structural change or unreadable review prevents a patch. The browser shows a reload banner rather than reloading itself. |

### DOCX context

**Context query:** `?direction=after&anchor_index=2&count=3` counts from an exclusive, 1-based cursor in the *mixed* sequence of top-level paragraphs and tables in document order. This is not the number in `/body/p[n]` or `/body/tbl[n]` if the types are interleaved. `direction` is `before` or `after`; `count` defaults to `3` and ranges from `1` to `20`. Invalid parameters or cursors return `400`. A valid query in a text-only workspace returns an empty window.

The response is `{"elements":[…],"has_more":false,"previews":{…}}`. Elements are in document order and each has `body_index`, `anchor`, original `html`, and `revisions` (the IDs of overlapping hunks). A subset of table rows overlaps its containing table; its preview still names the selected rows. `previews` maps hunk ID to `{ "anchors": ["/body/p[1]", …], "proposals": { "scheme_1": "<rendered HTML>" } }`, once per overlapping hunk. The browser shows one labeled whole-hunk preview per scheme in each expanded window, not a guessed paragraph alignment. Expansion is unavailable while the original column is hidden. Static HTML includes only each hunk's selected source, not the neighboring elements, context modes, or a context service.
