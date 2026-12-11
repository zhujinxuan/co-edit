---
name: co-edit
description: Co-edit document drafts with side-by-side proposals, per-hunk decisions and comments, and live-push feedback. Use for multi-column prose review, competing rewrites, or read-only DOCX anchor review.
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

Read the [schema reference](references/schema.md) before editing the manifest or hunk JSON; it covers anchors, scheme IDs, figures, asset mounts, and working state. Replace the sample in `hunks/main.json` with small, independently reviewable edits. Keep hunk IDs unique and stable for the same review item. Use inline `source` for text or `anchors` for the baseline DOCX; for anchored source, remove the scaffold's sample `source` text. Write notes separately from replacement prose. The default proposal field is `proposal`; `--schemes` scaffolds `proposals` keyed by `scheme_1`, `scheme_2`, and so on, in label order.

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

## 4. Consume feedback

The served page loads that workspace's `state.json` before enabling editing or wake; if reading fails, restore access and click `重试读取审阅状态`. Before pressing `推送审阅意见给 Agent`, verify the displayed target: a remembered target for this directory and slug overrides the manifest default, which overrides the optional `serve --session-id` fallback. The button finishes saving edits before sending the digest. The Hub token stays server-side.

On wake, read the `state.json` at the path in the digest, the current manifest, and the relevant hunk files. For offline review, use the exported JSON instead. Match by hunk ID and compare `review_revision` and `source_sha256`; even matching hashes do not prove that a reviewer reconfirmed a carried decision after a proposal change. Apply `choice` and `comment` together: keep original for `__keep_source__`, write from the comment for `__custom__`, or read the exact named proposal. Resolve unclear or stale decisions before writeback. Update the hunk JSON for another review round; the served page prompts for a reload rather than replacing itself. Wait for confirmation of the wording and scope before editing a DOCX copy. `state.json` is the current working draft, not decision history.

## 5. Write back an approved DOCX edit

Co-edit never writes DOCX files. Load the `officecli` skill and use OfficeCLI or `python-docx` for the approved edit. Keep these four invariants:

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
