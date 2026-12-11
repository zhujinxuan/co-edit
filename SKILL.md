---
name: co-edit
description: Co-edit document drafts with side-by-side prose or table proposals, per-hunk decisions, and asynchronous live-push feedback. Use for competing rewrites, read-only DOCX anchor review, or a co-edit single-hunk wake.
---

# Co-edit

## 1. Set up the draft

Use one workspace directory per review task or workdir draft. Run the CLI with `uv run --project "$COEDIT_PROJECT" co-edit` (or use an installed `co-edit`). Set `COEDIT_PROJECT` to the directory containing this skill and its `pyproject.toml`. The shell examples below assume Bash and run from the task directory.

```bash
uv run --project "$COEDIT_PROJECT" co-edit init drafts/summary --title 'Executive summary'
uv run --project "$COEDIT_PROJECT" co-edit init drafts/methods --schemes 'Concise,Detailed'
```

Use `init` only on new workspaces: it replaces `coedit.json` and `hunks/main.json`. For an active `live-push` conversation, add `--session-id "$SESSION_ID"` to `init` with **that workspace's** actual conversation ID, or set `session_id` in its manifest afterward. The reviewer can select the conversation or paste its `/live-push-id` in the page if the ID is not known at setup.

For DOCX review, keep an immutable baseline and pass its absolute path with `--docx`, or set `baseline_docx` in `coedit.json` to a path relative to the workspace. For example, with `drafts/report/baseline.docx` already in place:

```bash
uv run --project "$COEDIT_PROJECT" co-edit init drafts/report --docx baseline.docx
```

## 2. Author the hunks

Read the [schema reference](references/schema.md) for manifest, anchor, and proposal syntax. Replace the sample in `hunks/main.json` with independently reviewable edits and keep each hunk ID unique and stable. Use inline `source` for text or `anchors` for the baseline DOCX; with anchors, remove the scaffold's sample `source`. Use `proposal` for one replacement, or `proposals` keyed by column ID for alternatives (`--schemes` scaffolds `scheme_1`, `scheme_2`, and so on).

**Full-Draft Authoring Rule.** Put every complete revised paragraph and complete revised table in `proposal` (or each offered `proposals` lane). Include all table rows and cells so the reviewer can verify the change in place. Use a [structured table or pipe table](references/schema.md#proposal-tables) with `<del>` and `<ins>` where useful. Put commentary in `notes`; never substitute “同表 X” or “同步更新为……” for the revised text or table.

## 3. Start the review

Run one of these commands and share the printed local URL with the reviewer. A single workspace redirects to `/w/<name>/`; multiple workspaces get a launcher. Use distinct URL names and directories. To reuse browser preferences on later launches, use the same directory, name, and port. The server binds to `127.0.0.1`; by default it picks a free port.

```bash
# One workspace
uv run --project "$COEDIT_PROJECT" co-edit serve drafts/summary

# Two workspaces in a single server (stop the previous run first)
uv run --project "$COEDIT_PROJECT" co-edit serve summary=drafts/summary methods=drafts/methods
```

Reviewers can filter hunks, change column visibility in `栏位控制`, and record status, comments, and (for multiple schemes) a choice. In a served DOCX review, show the original column to expand the surrounding paragraphs and tables above or below an anchored hunk. `简洁上下文` shows muted baseline context. `修订联动高亮` links overlapping hunks and shows each whole proposal once per expanded window in its scheme lane. Previews are read-only.

For an offline handoff, render instead. Keep the HTML with its referenced assets, or use `--inline-assets` to embed images deliberately. Static pages show the anchored source but do not expand surrounding DOCX context, autosave to disk, or wake an agent; export and import review JSON with the page controls.

```bash
uv run --project "$COEDIT_PROJECT" co-edit render drafts/summary
uv run --project "$COEDIT_PROJECT" co-edit render drafts/methods --inline-assets
```

## 4. Run the per-hunk async loop

The served page enables review and push after loading `state.json`. If reading fails, restore access and click `重试读取审阅状态`. Check the wake target before pushing: a target remembered for this workspace overrides the manifest default, then the `serve --session-id` fallback. Session discovery updates automatically; use `↻` for an immediate refresh. A configured session can appear as pending verification until the Hub reports it online.

1. **Reviewer:** Set a decision, choose a proposal, or enter a comment, then click `推送此条意见` on that hunk. The page flushes state and sends only that hunk. Keep reviewing other hunks while the agent works; the same hunk can be pushed again with refined feedback.
2. **Agent on wake:** Read the target path and hunk ID in the digest; use the decision, choice, and exact comment delivered in that message, not newer text in `state.json`. Check the current hunk's round before applying the feedback; resolve any conflict with a newer revision. Edit only that hunk in the named JSON file (the manifest for an inline hunk). Apply the Full-Draft Authoring Rule, increment `round` from the current round (default `1`), and write a concise `agent_reply` describing the changes. To keep earlier feedback, append an entry to `reply_history`; use the delivered comment, not a later draft. See the [round/reply schema](references/schema.md#hunk-arrays).
3. **Publish:** Atomically replace the target JSON file using a temporary file in the same directory and a rename/replace. Preserve other hunks, IDs, titles, the baseline elements linked by the hunk, and lane layout so the served page patches the existing card in place. Do not edit reviewer-owned `state.json` or the baseline DOCX.
4. **Reviewer:** Review the updated draft and reply in the card. The page can archive an unchanged, unfocused comment that exactly matches the delivered `pushed_comment`; newer or focused text stays in the editor. Approve the current version; if `已同意` was carried forward from a prior version, use `确认此版本` to approve again.

For offline review, use the exported review JSON and update the hunk file for the next render; there is no wake or hot-patching.

## 5. Write back an approved DOCX edit

Co-edit never writes DOCX files. Load the `officecli` skill and use OfficeCLI or `python-docx` for the approved edit.

Before writeback, match the hunk ID and the reviewed baseline `source_sha256`. Require `status: "approved"` and an `ack_hunk_hash` equal to the current hunk hash (from [`/api/hunks`](references/schema.md#hunk-patch-response) for live review or `data-hunk-hash` in the current offline render). Neither a carried approval nor a matching workspace `review_revision` approves revised wording. Apply the confirmed choice and wording: `__keep_source__` leaves the original, `__custom__` follows the confirmed comment, and a proposal column ID selects that exact lane. For a single lane use `proposal`. Resolve ambiguous or stale decisions with the reviewer before editing.

1. **Immutable baseline.** Copy the exact reviewed baseline to a separate output file before any edits. Keep `baseline_docx` pointing to the original and check its SHA-256 against the reviewed state.
2. **Stable anchors.** Resolve the target in the copy before editing; prefer a stable paragraph ID when available. With positional paths, verify the expected text and location on each edit, especially after an insertion or deletion. For tables, check the intended row and cell. Apply final wording, not review-only `<del>/<ins>` markup, rationale, or pending checks.
3. **`no-word-com`.** Use scoped OOXML operations through OfficeCLI or `python-docx`, without Word COM automation or reconstructing the whole document.
4. **Scoped verification.** After saving, reopen or read back the touched paragraphs or cells and nearby anchors. Check the intended text, formatting, and scope; validate the DOCX and confirm the baseline hash is unchanged. For OfficeCLI, flush with `save` or `close` before a different program reads the output.

For example, start with a fresh output path and a confirmed paragraph 2 change. Copy and inspect the target first:

```bash
cp drafts/report/baseline.docx drafts/report/approved.docx
officecli get drafts/report/approved.docx '/body/p[2]' --json
```

If the target contains exactly one instance of the reviewed phrase `Inspect access roads monthly.`, apply the scoped replacement. Check that `set` reports one match, then verify the saved copy and compare the baseline digest with the review's `source_sha256`.

```bash
officecli set drafts/report/approved.docx '/body/p[2]' --find 'Inspect access roads monthly.' \
  --replace 'Inspect access roads monthly during the rainy season.' --json
officecli close drafts/report/approved.docx
officecli get drafts/report/approved.docx '/body/p[2]' --json
officecli validate drafts/report/approved.docx
sha256sum drafts/report/baseline.docx
```
