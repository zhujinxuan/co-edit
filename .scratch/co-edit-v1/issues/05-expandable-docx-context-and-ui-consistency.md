# 05: Expandable surrounding `.docx` context (simple & revision-highlighted modes) & UI consistency

**What to build:** Add on-demand expand-up and expand-down surrounding `.docx` context controls (`向上展开 N 段` / `向下展开 N 段` + collapse) to `.docx`-backed hunks with two user-selectable display modes — **Simple mode** (clean muted original context) and **Revision-highlighted mode** (highlighting expanded paragraphs that belong to other modified hunks in both the original column and corresponding proposal column(s) with coordinated colors and jump badges) — while auditing and ensuring visual UI consistency across all columns, cards, controls, and the Floating Column Dock.

**Blocked by:** 03: Multi-workspace named routing (`/w/<name>/`), testable server factory, isolated state & SSE

**Status:** resolved

- [x] `GET /w/<name>/api/context` returns surrounding body paragraphs/tables before or after a given anchor index from `baseline_docx` (respecting start/end document boundaries and returning a clean empty/error response when no `baseline_docx` is configured).
- [x] Each returned context element is annotated with any overlapping hunk IDs in the same workspace and their corresponding proposal snippets per scheme.
- [x] Every `.docx`-backed hunk renders consistent, compact expand-up / expand-down (plus collapse) controls that fetch and reveal additional surrounding segments incrementally without reloading the page.
- [x] The UI provides a clear two-mode switch for expanded context: **Simple mode (`简洁展开`)** renders plain muted original context; **Revision-highlighted mode (`修订联动高亮`)** applies coordinated color highlights and hunk jump badges to modified surrounding paragraphs in the source column and renders matching highlighted revised text in the proposal column(s) (supporting both single-proposal and multi-scheme views).
- [x] Visual styling (typography, borders, badges, spacing, button hierarchy, column headers, and Floating Column Dock) is consistent across all column roles and expanded-context blocks.
- [x] Automated `unittest` tests verify `GET /w/<name>/api/context` boundary handling, non-DOCX fallback, overlapping-hunk revision annotations (single and multi-scheme), and presence of the expand controls and two-mode switch in rendered HTML.

**UI details (do not invent a new theme — stay strictly within the existing editorial light palette):**
- **Base palette & spacing:** Canvas `#eff3f6`, cards `#ffffff` (`1px solid #c5d1da`, `0.48rem` radius), lane panels (`1px solid #ced7de`, `0.34rem` radius), primary text `#192733`, muted `#4b5f71`, primary accent `#164e72`, approved green `#166534`. Keep role-coded column headers (`source` `#eaf0f4`, `notes` `#fff4df`, `proposal` variants `#e3f0ea`/`#e4eef9`/`#efe8f8`/`#e3f3f1`, `comment` `#fff0d5`).
- **Expand/collapse bars (above & below `.docx` hunk content):** Compact subtle full-width bar (`#f4f7fa` background, `1px dashed #c5d1da` border, `0.3rem` radius, `0.28rem 0.55rem` padding, `0.82rem` `#164e72` text) containing `▲ 向上展开 3 段` / `▼ 向下展开 3 段`, an optional expanded-count label (`已展开上方 N 段`), and a `收起` link-button when expanded. When at document start/end, disable cleanly with muted text (`已到文首` / `已到文末`).
- **Two-mode segmented toggle:** Place a compact pill/segmented switch in the toolbar (`展开视图：简洁上下文 | 修订联动高亮`), persisted in `localStorage` per workspace, with active state `#164e72` background + white text matching existing `.filter-pill.active`.
- **Simple mode (`简洁展开`):** Render expanded surrounding paragraphs in a visually subordinate block (`background: #f7f9fb`, `color: #4b5f71`, `border-inline-start: 2px dashed #b6c6d2`, `padding: 0.4rem 0.6rem`, `font-size: 0.92rem`) with small muted `/body/p[n]` index tags.
- **Revision-highlighted mode (`修订联动高亮`):**
  - Unmodified expanded paragraphs keep the quiet muted style above.
  - Expanded paragraphs anchored by another hunk in the workspace get a coordinated highlight pair:
    - **Source lane:** warm amber tint (`background: #fff4e6`, `border-inline-start: 3px solid #d97706`, `color: #192733`) with a clickable pill badge (`关联修订: <hunk_id> ↗`, `#fef3c7` bg / `#92400e` text) that smooth-scrolls to `#hunk-<hunk_id>`.
    - **Proposal lane(s):** matching companion context block at the corresponding top/bottom edge of each proposal lane with soft emerald tint (`background: #ecfdf5`, `border-inline-start: 3px solid #059669`, `color: #192733`) and the same `<hunk_id>` pill badge showing that hunk's revised text for that scheme (or muted `（该方案未修改此段）` if that scheme omits it).

## Answer

- The live endpoint pages through a one-based mixed paragraph/table sequence in document order. `anchor_index` is an exclusive cursor; `count` defaults to 3 (range 1–20). Each element carries its `/body/p[n]` or `/body/tbl[n]` anchor, escaped original HTML, and overlapping hunk IDs with rendered proposal previews by scheme. A row-subset anchor overlaps its enclosing table. A workspace without a baseline returns an empty page.
- Live cards expand independently from the earliest and latest anchors. The toolbar remembers simple or linked mode per workspace; linked previews follow the same visible columns and proposal colors as the review and dock. Offline pages keep review and JSON import/export usable, with a notice that expansion requires the local server.
- Evidence: `uv run python -m unittest -v tests.test_docx_context` passed six tests; scoped Ruff, mypy, and JavaScript syntax checks passed. An isolated Chromium run exercised repeated expansion to a boundary, both modes, an omitted scheme, a jump to a filtered hunk, independent collapse, mode persistence, and matching dock/lane tints.

