# 提案栏（proposal）原生支持表格渲染与完整修改稿规范

Type: feature
Status: resolved

## 实现进度
- 2026-12-11: 已在 `src/co_edit/ui_template.py` 与 `src/co_edit/workspace.py` 中实现 `ProposalTable` 结构化表格块（`{"type": "table", "headers": [...], "rows": [[...]], "caption": "..."}`）及 Markdown 管道表格自动解析渲染，输出 `.proposal-table` HTML 表格并保留单元格内 `<del>/<ins>` 差异高亮。

## 背景与现象

当前 `co-edit` v1 的 `source` 栏能够将基线 DOCX 中的 `tbl[n]` 原生渲染为 HTML `<table>`，但 `proposal` 栏的 schema 仅支持段落字符串（含 `<del>/<ins>`）和 `{"type": "figure", ...}` 对象，不支持原生表格对象（如 `{"type": "table", "caption": "...", "headers": [...], "rows": [...]}`）或 Markdown 管道表格自动渲染。

当修订涉及 DOCX 表格替换或增删行时，如果 Agent 在 `proposal` 栏只写文字摘要或纯文本行，审阅者在对比原件表格、以及向上/向下展开上下文时难以直观核对每一行和每个单元格的改动。

## 期望行为

1. **Schema 与渲染扩展**：在 `proposal` body 块类型中新增原生表格支持（例如 `{"type": "table", "caption": "...", "headers": [...], "rows": [[...]]}`，单元格内同样支持 `<del>/<ins>` 标红标绿，或支持标准 Markdown 表格语法渲染为 `<table class="proposal-table">`）。
2. **上下文联动一致**：表格类 proposal 在「修订联动高亮」展开窗口中也能以完整表格预览，便于审阅者上下展开核对。
3. **Authoring 规范约束**：在 `SKILL.md` 与 `references/schema.md` 中明确要求：所有正文段落与表格类 hunk 的 `proposal` 必须生成修改后的完整正文段落与完整表格内容（逐字逐行可核对），禁止仅用“同表 X”“同步更新为……”等摘要句替代；说明性文字应放在 `notes` 栏。

## 参考

- 现场反馈：康平 10MW 微观选址报告审阅 `sec2-2-1-tbl5` 批注（`2026-12-11-kp-micrositing-10mw/drafts/coedit-main`）
- 相关代码：`src/co_edit/workspace.py`、`src/co_edit/ui_template.py`、`references/schema.md`、`SKILL.md`

## Comments

- 2026-12-11: 用户在审阅 `sec2-2-1-tbl5` 时明确提出：proposal 栏必须生成修改后的完整表格与完整文字段落，并先在 co-edit 中立项记录。
- 2026-12-11: [v2 Ticket 05](../../co-edit-v2/issues/05-docs-table-context-preview-and-verification.md) 补全 `SKILL.md` 和 `references/schema.md` 的完整修改稿规则：`proposal` 必须给出可逐项核对的完整段落和表格，摘要说明放入 `notes`。HTTP 回归确认结构化表格与 Markdown 管道表格在 DOCX 修订联动预览中均保留完整表头、数据行与单元格差异。
