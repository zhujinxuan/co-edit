"""Multi-column co-edit SPA renderer with Floating Column Dock and live-push UI."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser

STYLE = r"""
:root {
  color-scheme: light;
  --bg: #eff3f6;
  --card: #ffffff;
  --border: #c5d1da;
  --border-soft: #d9e2ec;
  --text: #192733;
  --muted: #4b5f71;
  --accent: #164e72;
  --accent-soft: #eaf3f8;
  --control-bg: #f4f7fa;
  --source-head: #eaf0f4;
  --notes-head: #fff4df;
  --proposal-head: #e3f0ea;
  --proposal-alt-1: #e4eef9;
  --proposal-alt-2: #efe8f8;
  --proposal-alt-3: #e3f3f1;
  --comment-head: #fff0d5;
  --warn-bg: #fff7e9;
  --warn-border: #aa6c25;
  font: 15px/1.65 system-ui, -apple-system, "Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif;
  color: var(--text);
  background: var(--bg);
}
* { box-sizing: border-box; }
body { margin: 0; padding-bottom: 5.5rem; }
main {
  max-width: 118rem;
  margin: auto;
  padding: 1.5rem clamp(.85rem, 2.5vw, 2.5rem);
  overflow-wrap: anywhere;
}
h1, h2, h3, h4, p, dl, dd, figure, blockquote { margin: 0; }
h1 { font-size: clamp(1.5rem, 3.2vw, 2.15rem); line-height: 1.25; }
h2 { font-size: 1.25rem; margin-bottom: .6rem; }
h3 { font-size: 1.08rem; line-height: 1.4; }
a { color: #174d76; }
section { scroll-margin-top: 1rem; }

.top-header {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: .5rem;
  padding: 1.1rem 1.3rem;
}
.intro { max-width: 92ch; margin-top: .55rem; white-space: pre-wrap; color: var(--text); }
.review-meta { color: var(--muted); font-size: .86rem; margin-top: .3rem; white-space: pre-wrap; }
.review-meta strong { color: var(--text); }
nav.toc { display: flex; flex-wrap: wrap; gap: .4rem 1rem; margin-top: .75rem; font-size: .92rem; }

.reload-banner {
  display: none;
  position: sticky;
  top: 0;
  z-index: 40;
  background: #164e72;
  color: #fff;
  padding: .6rem 1.2rem;
  font-size: .92rem;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}
.reload-banner.visible { display: flex; }
.reload-banner button {
  background: #fff;
  color: #164e72;
  border-color: #fff;
}

.toolbar-card {
  margin-top: 1rem;
  border: 1px solid var(--border);
  border-radius: .5rem;
  padding: .85rem 1.1rem;
  background: var(--card);
  display: flex;
  flex-direction: column;
  gap: .65rem;
}
.toolbar-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: .5rem .75rem;
}
.toolbar-sep {
  width: 1px;
  height: 1.4rem;
  background: var(--border);
}
button, select, input[type="text"] {
  font: inherit;
  border-radius: .35rem;
}
button {
  color: #143b52;
  background: var(--accent-soft);
  border: 1px solid #728fa3;
  padding: .34rem .72rem;
  font-weight: 600;
  cursor: pointer;
}
button:hover:not(:disabled) { filter: brightness(.96); }
button:disabled { cursor: default; opacity: .55; }
button.primary { background: var(--accent); color: #fff; border-color: var(--accent); }
.launcher { max-width: 54rem; }
.launcher h1 { color: var(--accent); }
.launcher .enter-review {
  background: var(--accent);
  color: #fff;
  border-radius: .35rem;
  padding: .34rem .72rem;
  font-weight: 600;
  text-decoration: none;
}
.launcher .enter-review:hover { filter: brightness(.96); }
button.push-btn { background: #166534; color: #fff; border-color: #166534; }
.hunk-push-footer { display: flex; flex-wrap: wrap; align-items: center; gap: .45rem; margin-top: .55rem; }
.hunk-push-footer [hidden] { display: none; }
.hunk-push-footer .badge[data-push-lifecycle="waiting"] { background: #fef3c7; color: #854d0e; }
.hunk-push-footer .badge[data-push-lifecycle="replied"] { background: #ccfbf1; color: #115e59; }
.hunk-push-footer .badge[data-push-lifecycle="confirmed"] { background: #dcfce7; color: #166534; }
button.filter-pill { background: var(--control-bg); border-color: var(--border); color: var(--muted); font-weight: 500; }
button.filter-pill.active { background: var(--accent); color: #fff; border-color: var(--accent); font-weight: 650; }
select, input[type="text"] {
  border: 1px solid #8aa0b0;
  background: #fff;
  color: var(--text);
  padding: .32rem .55rem;
}
.status-line { font-size: .88rem; font-weight: 650; color: var(--muted); }
.status-line[data-unsaved="true"] { color: #8b3b18; }
.status-line[data-error="true"] { color: #9e261d; }
.status-line[data-ok="true"] { color: #166534; }

.live-push-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: .5rem .65rem;
  padding-top: .55rem;
  border-top: 1px dashed var(--border);
  font-size: .9rem;
}
.hub-badge {
  display: inline-flex;
  align-items: center;
  gap: .35rem;
  padding: .2rem .55rem;
  border-radius: 999px;
  font-size: .82rem;
  font-weight: 650;
  background: #edf2f6;
  color: var(--muted);
}
.hub-badge.online { background: #dcfce7; color: #166534; }
.hub-badge.offline { background: #fee2e2; color: #991b1b; }
#push-refresh {
  padding: .1rem .4rem;
  border-color: transparent;
  background: transparent;
  color: var(--muted);
}
#push-refresh:hover { background: var(--control-bg); color: var(--accent); }

.review-group { margin-top: 1.6rem; }
.review-section {
  margin-bottom: .95rem;
  padding: .95rem 1.05rem;
  border: 1px solid var(--border);
  border-radius: .48rem;
  background: var(--card);
  scroll-margin-top: 3.5rem;
}
.review-section.hidden { display: none; }
.hunk-header {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: .4rem 1rem;
}
.hunk-badges { display: flex; flex-wrap: wrap; gap: .35rem; align-items: center; }
.badge {
  display: inline-block;
  padding: .1rem .5rem;
  border-radius: 999px;
  font-size: .78rem;
  font-weight: 650;
  background: #edf2f6;
  color: #334e68;
}
.badge.status-approved { background: #dcfce7; color: #166534; }
.badge.status-revise { background: #fee2e2; color: #991b1b; }
.badge.status-hold { background: #fef3c7; color: #92400e; }

.lane-grid {
  display: grid;
  grid-template-columns: var(--lane-template, minmax(0, 5fr) minmax(0, 4fr) minmax(0, 3fr));
  align-items: start;
  gap: .65rem;
  margin-top: .7rem;
}
.panel {
  min-width: 0;
  border: 1px solid #ced7de;
  border-radius: .34rem;
  background: #fff;
}
.panel.col-hidden { display: none; }
.panel-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: .4rem;
  padding: .34rem .65rem;
  font-size: .9rem;
  font-weight: 700;
  background: var(--source-head);
  border-bottom: 1px solid #dce4ea;
  border-radius: .28rem .28rem 0 0;
}
.panel[data-col-role="notes"] .panel-heading { background: var(--notes-head); }
.panel[data-col-role="proposal"] .panel-heading { background: var(--proposal-head); }
.panel[data-variant-idx="1"] .panel-heading, .col-toggle.on[data-variant-idx="1"] { background: var(--proposal-alt-1); }
.panel[data-variant-idx="2"] .panel-heading, .col-toggle.on[data-variant-idx="2"] { background: var(--proposal-alt-2); }
.panel[data-variant-idx="3"] .panel-heading, .col-toggle.on[data-variant-idx="3"] { background: var(--proposal-alt-3); }
.panel[data-col-role="comment"] .panel-heading { background: var(--comment-head); }
.panel.is-chosen {
  border-color: #166534;
  box-shadow: 0 0 0 2px rgba(22, 101, 52, .16);
}
.chosen-pill {
  font-size: .74rem;
  padding: .05rem .42rem;
  border-radius: 999px;
  background: #166534;
  color: #fff;
  display: none;
}
.panel.is-chosen .chosen-pill { display: inline-block; }

.panel-content { padding: .65rem; }
.panel-content p { white-space: pre-wrap; }
.panel-content p + p { margin-top: .5rem; }

.hunk-feedback { margin-bottom: .65rem; }
.hunk-feedback:not(:has(> :not([hidden]))) { display: none; }
.hunk-feedback > :not([hidden]) ~ :not([hidden]) { margin-top: .4rem; }
.agent-reply {
  padding: .5rem .65rem;
  border: 1px solid #99e0d8;
  border-radius: .34rem;
  background: #f0fdfa;
  color: #115e59;
}
.hunk-feedback details {
  padding: .35rem .55rem;
  border: 1px solid var(--border);
  border-radius: .34rem;
  background: #f8fafc;
}
.hunk-feedback summary { cursor: pointer; }
.hunk-feedback details[open] summary { margin-bottom: .35rem; }
.hunk-feedback ol { padding-inline-start: 1.4rem; }
.hunk-feedback li + li { margin-top: .45rem; }
.hunk-feedback small { margin-inline-start: .5rem; color: var(--muted); }

.proposal-figure {
  margin: .5rem 0;
  padding: .5rem;
  border: 1px solid #d9e2ec;
  border-radius: .34rem;
  background: #f8fafc;
}
.proposal-figure img { display: block; max-width: 100%; height: auto; }
.proposal-figure figcaption { margin-top: .25rem; color: #4b5f71; font-size: .82rem; }
[data-col-role="proposal"] :is(del, ins) { padding: .05rem .22rem; border-radius: .2rem; }
[data-col-role="proposal"] del { background: #fee2e2; color: #991b1b; }
[data-col-role="proposal"] ins {
  background: #dcfce7;
  color: #166534;
  text-decoration: none;
  border-bottom: 1px solid #86efac;
}

.source-location, .source-table caption {
  color: #435665;
  font-size: .8rem;
  font-weight: 650;
  text-align: start;
}
.source-location { margin-bottom: .28rem; }
.word-figure { display: block; max-width: 100%; height: auto; border-radius: .25rem; border: 1px solid #d9e2ec; margin: .35rem 0; }
.source-quote {
  border-inline-start: 2px solid #9aafbd;
  padding-inline-start: .55rem;
  tab-size: 4;
}
.source-quote p { min-height: 1lh; }
.source-block + .source-block { margin-top: .75rem; }
.table-scroll { max-width: 100%; overflow-x: auto; padding: 1px; }
.source-table { border-collapse: collapse; width: 100%; font-size: .86rem; }
.source-table caption { padding-bottom: .28rem; }
.source-table td, .source-table th {
  min-width: 4rem;
  border: 1px solid #c5d1da;
  padding: .24rem .35rem;
  text-align: start;
  vertical-align: top;
  white-space: pre-wrap;
  tab-size: 4;
}
.source-table .row-number { min-width: 2.4rem; background: #edf2f6; color: #435665; }
.source-table .source-header td { background: #f1f5f8; font-weight: 600; }

.proposal-table-wrap { margin: .5rem 0; }
.proposal-table { border-collapse: collapse; width: 100%; font-size: .86rem; background: #fff; }
.proposal-table caption {
  color: #435665;
  font-size: .8rem;
  font-weight: 650;
  text-align: start;
  padding-bottom: .28rem;
}
.proposal-table th, .proposal-table td {
  min-width: 3.6rem;
  border: 1px solid #c5d1da;
  padding: .24rem .38rem;
  text-align: start;
  vertical-align: top;
  white-space: pre-wrap;
  tab-size: 4;
}
.proposal-table thead th { background: #edf5f0; font-weight: 650; color: #192733; }
.proposal-table tbody tr:nth-child(even) td { background: #fafcfb; }

.editor-note {
  border-inline-start: 3px solid var(--warn-border);
  background: var(--warn-bg);
  margin-top: .65rem;
  padding: .5rem .6rem;
  font-size: .88rem;
}
.editor-note:first-child { margin-top: 0; }
.editor-note h4 { font-size: .88rem; margin-bottom: .25rem; }

.decision-controls {
  display: flex;
  flex-wrap: wrap;
  gap: .45rem;
  margin-bottom: .5rem;
}
.decision-controls label {
  display: flex;
  flex-direction: column;
  gap: .15rem;
  font-size: .78rem;
  color: var(--muted);
  flex: 1 1 7.5rem;
}
textarea {
  display: block;
  width: 100%;
  min-height: 7.5rem;
  resize: vertical;
  color: inherit;
  background: #fff;
  border: 1px solid #8aa0b0;
  border-radius: .28rem;
  font: inherit;
  padding: .5rem;
}

.pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .65rem; margin-top: .65rem; }
.pair > div { min-width: 0; border: 1px solid #ced7de; border-radius: .3rem; }
.pair dt { padding: .3rem .6rem; font-size: .86rem; font-weight: 700; background: #eaf0f4; }
.pair > div + div dt { background: #e3f0ea; }
.pair dd { padding: .48rem .6rem; }
.references { margin-top: 1.8rem; }
.references ul { margin: .4rem 0 0; padding-inline-start: 1.35rem; }
.references li + li { margin-top: .25rem; }

/* Floating Column Dock */
.column-dock {
  position: fixed;
  right: 1.1rem;
  bottom: 1.1rem;
  z-index: 60;
  background: rgba(255, 255, 255, .97);
  border: 1px solid #728fa3;
  border-radius: .65rem;
  box-shadow: 0 10px 28px rgba(15, 23, 42, .18);
  max-width: min(92vw, 34rem);
  backdrop-filter: blur(6px);
}
.dock-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: .65rem;
  padding: .48rem .75rem;
  background: #164e72;
  color: #fff;
  border-radius: .58rem .58rem 0 0;
  cursor: pointer;
  user-select: none;
  font-size: .88rem;
  font-weight: 650;
}
.column-dock.collapsed .dock-header { border-radius: .58rem; }
.column-dock.collapsed .dock-body { display: none; }
.dock-body {
  padding: .65rem .75rem .75rem;
  display: flex;
  flex-direction: column;
  gap: .55rem;
}
.dock-toggles {
  display: flex;
  flex-wrap: wrap;
  gap: .4rem;
}
.col-toggle {
  display: inline-flex;
  align-items: center;
  gap: .35rem;
  padding: .28rem .58rem;
  border-radius: 999px;
  border: 1px solid #9ab0c0;
  background: var(--control-bg);
  color: var(--muted);
  font-size: .84rem;
  font-weight: 600;
  cursor: pointer;
}
.col-toggle.on {
  background: var(--proposal-head);
  border-color: #166534;
  color: #14532d;
}
.col-toggle[data-role="source"].on { background: var(--source-head); border-color: #334e68; color: var(--text); }
.col-toggle[data-role="notes"].on { background: var(--notes-head); border-color: #aa6c25; color: #7c4a12; }
.col-toggle[data-role="comment"].on { background: var(--comment-head); border-color: #b45309; color: #78350f; }
.col-dot {
  width: .55rem;
  height: .55rem;
  border-radius: 50%;
  background: #94a3b8;
}
.col-toggle.on .col-dot { background: currentColor; }
.dock-presets {
  display: flex;
  flex-wrap: wrap;
  gap: .35rem;
  padding-top: .45rem;
  border-top: 1px solid #e2e8f0;
  font-size: .8rem;
}
.dock-presets button {
  padding: .2rem .5rem;
  font-size: .8rem;
  font-weight: 600;
}

.context-mode { font-size: .82rem; gap: .25rem; }
.context-mode .filter-pill { padding: .18rem .55rem; border-radius: 999px; }
.context-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: .25rem .6rem;
  margin-top: .55rem;
  padding: .28rem .55rem;
  background: var(--control-bg);
  border: 1px dashed var(--border);
  border-radius: .3rem;
  color: var(--muted);
  font-size: .82rem;
}
.context-bar button {
  padding: 0 .25rem;
  border-color: transparent;
  background: transparent;
  color: var(--accent);
}
.context-bar button:hover:not(:disabled) { text-decoration: underline; }
.context-bar button:disabled { color: var(--muted); opacity: 1; font-weight: 500; }
.context-row { margin-top: .35rem; align-items: stretch; }
.context-row:not(:has(.context-entry:not(.col-hidden))), .context-slot.col-hidden { display: none; }
.context-entry {
  min-width: 0;
  padding: .4rem .6rem;
  background: #f7f9fb;
  color: var(--muted);
  border-inline-start: 2px dashed #b6c6d2;
  border-radius: .28rem;
  font-size: .92rem;
}
.context-entry p { white-space: pre-wrap; }
.context-source-linked { background: #fff4e6; border-inline-start: 3px solid #d97706; color: var(--text); }
.context-proposal-linked { background: #ecfdf5; border-inline-start: 3px solid #059669; color: var(--text); }
.context-entry header { display: flex; flex-wrap: wrap; gap: .25rem .4rem; align-items: center; margin-bottom: .2rem; }
.context-entry .source-location { margin: 0; }
.context-entry .badge { background: #fef3c7; color: #92400e; }
.context-preview + .context-preview { margin-top: .4rem; }

@media screen and (max-width: 58rem) {
  .lane-grid { grid-template-columns: minmax(0, 1fr) !important; }
  .context-slot:empty { display: none; }
  .pair { grid-template-columns: minmax(0, 1fr); }
}
@media print {
  .toolbar-card, .column-dock, .reload-banner, nav.toc { display: none !important; }
  .lane-grid { grid-template-columns: minmax(0, 1fr) !important; }
}
"""

APP_SCRIPT = r"""
(() => {
  const cfg = JSON.parse(document.getElementById("coedit-config").textContent);
  const columns = cfg.columns;
  const serverMode = Boolean(cfg.server_mode);
  const apiUrl = endpoint => `${cfg.url_prefix}/api/${endpoint}`;
  const workspaceStorageKey = key => `coedit:${cfg.workspace_storage_id}:${cfg.workspace_id}:${key}`;
  const storageKey = workspaceStorageKey(`state:${cfg.review_revision.slice(0, 12)}`);
  const colPrefKey = workspaceStorageKey("columns");
  const dockPrefKey = workspaceStorageKey("dock");

  const hunks = Array.from(document.querySelectorAll("article.review-section[data-hunk-id]"));
  const stateStatus = document.getElementById("state-status");
  const actionMsg = document.getElementById("action-message");
  const exportBtn = document.getElementById("export-json");
  const importBtn = document.getElementById("import-json");
  const importPicker = document.getElementById("import-json-file");
  const dock = document.getElementById("column-dock");
  const dockToggleBtn = document.getElementById("dock-toggle");
  const dockCount = document.getElementById("dock-count");
  try { dock.classList.toggle("collapsed", localStorage.getItem(dockPrefKey) === "collapsed"); } catch {}

  const reviewControls = document.querySelectorAll("select[data-field], textarea[data-field]");
  const sessionManual = document.getElementById("push-session-manual");
  const pushWatermarks = new Map();
  const pushesInFlight = new Set();
  const archivesInFlight = new Set();
  const pushCooldowns = new Set();
  let stateReady = !serverMode;
  let refreshContextVisibility;
  let refreshContextPreview;

  let visibleCols = new Set(columns.filter(c => c.default_visible !== false).map(c => c.id));
  try {
    const savedCols = JSON.parse(localStorage.getItem(colPrefKey) || "null");
    if (Array.isArray(savedCols) && savedCols.length > 0) {
      const valid = savedCols.filter(id => columns.some(c => c.id === id));
      if (valid.length > 0) visibleCols = new Set(valid);
    }
  } catch {}

  let stateVersion = 0;
  let queuedVersion = 0;
  let saveQueue = Promise.resolve(true);
  let saveTimer = null;

  function report(text, kind = "info") {
    actionMsg.textContent = text;
    actionMsg.dataset.error = String(kind === "error");
    actionMsg.dataset.ok = String(kind === "ok");
  }

  function applyColumnVisibility() {
    const activeCols = columns.filter(c => visibleCols.has(c.id));
    const template = activeCols.length
      ? activeCols.map(c => `minmax(0, ${Number(c.weight) || 4}fr)`).join(" ")
      : "minmax(0, 1fr)";
    document.documentElement.style.setProperty("--lane-template", template);

    document.querySelectorAll(".panel[data-col-id], .context-slot[data-col-id]").forEach(panel => {
      panel.classList.toggle("col-hidden", !visibleCols.has(panel.dataset.colId));
    });
    document.querySelectorAll(".col-toggle[data-col-id]").forEach(btn => {
      const on = visibleCols.has(btn.dataset.colId);
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", String(on));
    });
    dockCount.textContent = `${activeCols.length}/${columns.length}`;
    refreshContextVisibility?.();
    try {
      localStorage.setItem(colPrefKey, JSON.stringify(Array.from(visibleCols)));
    } catch {}
  }

  document.querySelectorAll(".col-toggle[data-col-id]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.colId;
      if (visibleCols.has(id)) {
        if (visibleCols.size <= 1) {
          report("至少保留 1 个可见栏位。", "error");
          return;
        }
        visibleCols.delete(id);
      } else {
        visibleCols.add(id);
      }
      applyColumnVisibility();
    });
  });

  document.getElementById("preset-default")?.addEventListener("click", () => {
    visibleCols = new Set(columns.filter(c => c.default_visible !== false).map(c => c.id));
    applyColumnVisibility();
  });
  document.getElementById("preset-compare")?.addEventListener("click", () => {
    const proposals = columns.filter(c => c.role === "proposal").map(c => c.id);
    const commentCol = columns.find(c => c.role === "comment");
    const next = new Set(proposals);
    if (commentCol) next.add(commentCol.id);
    if (next.size > 0) {
      visibleCols = next;
      applyColumnVisibility();
    }
  });
  document.getElementById("preset-all")?.addEventListener("click", () => {
    visibleCols = new Set(columns.map(c => c.id));
    applyColumnVisibility();
  });
  dockToggleBtn.addEventListener("click", () => {
    const collapsed = dock.classList.toggle("collapsed");
    try { localStorage.setItem(dockPrefKey, collapsed ? "collapsed" : "expanded"); } catch {}
  });

  function reviewFields(card) {
    return {
      status: card.querySelector("select[data-field='status']")?.value || "pending",
      choice: card.querySelector("select[data-field='choice']")?.value || "",
      comment: card.querySelector("textarea[data-field='comment']")?.value || ""
    };
  }

  function readUiState() {
    const items = Object.create(null);
    for (const card of hunks) {
      const id = card.dataset.hunkId;
      items[id] = { ...pushWatermarks.get(id), ...reviewFields(card) };
    }
    return {
      schema: "coedit-state/v1",
      workspace_id: cfg.workspace_id,
      source_sha256: cfg.source_sha256,
      review_revision: cfg.review_revision,
      updated_at: new Date().toISOString(),
      items
    };
  }

  function pushLifecycle(card) {
    const row = pushWatermarks.get(card.dataset.hunkId);
    if (!row?.pushed_at) return "idle";
    const updated = row.pushed_hunk_hash !== card.dataset.hunkHash || Number(card.dataset.round) > row.pushed_round;
    if (!updated) return "waiting";
    return row.ack_hunk_hash === card.dataset.hunkHash ? "confirmed" : "replied";
  }

  function needsApproval(card) {
    return pushLifecycle(card) !== "waiting"
      && pushWatermarks.get(card.dataset.hunkId)?.ack_hunk_hash !== card.dataset.hunkHash;
  }

  function refreshPushControls(card) {
    const button = card.querySelector("[data-hunk-push]");
    if (!button) return;
    const id = card.dataset.hunkId;
    const { status, choice, comment } = reviewFields(card);
    const hasFeedback = status !== "pending" || choice || comment.trim();
    const hasTarget = Boolean(sessionManual.value.trim());
    button.disabled = !stateReady || !hasFeedback || !hasTarget || pushesInFlight.has(id) || pushCooldowns.has(id);
    button.title = !hasFeedback ? "请先选择方案、修改状态或填写批注"
      : !hasTarget ? "请先选择会话或填写 Session ID" : "";
    const lifecycle = pushLifecycle(card);
    const badge = card.querySelector("[data-push-lifecycle]");
    const text = {
      idle: "",
      waiting: "已推送 · 等待 Agent 处理中…",
      replied: `Agent 已更新 · 第 ${card.dataset.round} 轮待复核`,
      confirmed: "已确认"
    };
    badge.dataset.pushLifecycle = lifecycle;
    badge.textContent = text[lifecycle];
    badge.hidden = lifecycle === "idle";
    badge.title = lifecycle === "waiting" ? pushWatermarks.get(id).pushed_at : "";
    const reapprove = card.querySelector("[data-hunk-reapprove]");
    reapprove.hidden = !(stateReady && status === "approved" && needsApproval(card));
  }

  function acknowledgeVersion(card, approved) {
    const id = card.dataset.hunkId;
    const row = pushWatermarks.get(id) || {};
    if (approved) row.ack_hunk_hash = card.dataset.hunkHash;
    else delete row.ack_hunk_hash;
    pushWatermarks.set(id, row);
  }

  function refreshCardBadges(card) {
    const statusSel = card.querySelector("select[data-field='status']");
    const choiceSel = card.querySelector("select[data-field='choice']");
    const badge = card.querySelector(".js-decision-badge");
    const statusVal = statusSel ? statusSel.value : "pending";
    const statusLabels = { pending: "待审阅", approved: "已同意", revise: "需修改", hold: "搁置" };
    if (badge) {
      badge.textContent = statusLabels[statusVal] || statusVal;
      badge.className = `badge js-decision-badge status-${statusVal}`;
    }
    const chosenCol = choiceSel ? choiceSel.value : "";
    card.querySelectorAll(".panel[data-col-role='proposal']").forEach(panel => {
      panel.classList.toggle("is-chosen", Boolean(chosenCol) && panel.dataset.colId === chosenCol);
    });
    refreshPushControls(card);
    applyCardFilter(card);
  }

  function archivePushedComment(card) {
    const id = card.dataset.hunkId;
    if (!serverMode || !stateReady || pushesInFlight.has(id) || archivesInFlight.has(id)) return;
    const lifecycle = pushLifecycle(card);
    if (lifecycle !== "replied" && lifecycle !== "confirmed") return;
    const textarea = card.querySelector("textarea[data-field='comment']");
    const receipt = pushWatermarks.get(id);
    const sent = receipt?.pushed_comment;
    if (!textarea || textarea === document.activeElement || !sent?.trim() || textarea.value !== sent) return;

    const expected = { ack_hunk_hash: "", ...receipt, ...reviewFields(card) };
    const stillMatches = () => {
      if (textarea === document.activeElement || pushesInFlight.has(id) || pushLifecycle(card) === "waiting") {
        return false;
      }
      const row = { ack_hunk_hash: "", ...pushWatermarks.get(id), ...reviewFields(card) };
      return Object.entries(expected).every(([key, value]) => row[key] === value);
    };
    archivesInFlight.add(id);
    // Serialize with this tab's saves, but never trigger a whole-workspace save for a passive update.
    saveQueue = saveQueue.then(async saved => {
      const hunk_hash = card.dataset.hunkHash;
      try {
        if (!stillMatches()) return saved;
        const res = await fetch(apiUrl("state/archive"), {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ hunk_id: id, hunk_hash, expected })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        if ((await res.json()).archived && stillMatches()) {
          const archive = card.querySelector("[data-archived-comment]");
          archive.querySelector("p").textContent = sent;
          archive.hidden = false;
          textarea.value = "";
          const status = card.querySelector("select[data-field='status']");
          if (status.value === "revise") status.value = "pending";
          refreshCardBadges(card);
        }
      } catch (err) {
        report(`未能归档已推送批注：${err.message}`, "error");
      } finally {
        archivesInFlight.delete(id);
        if (card.dataset.hunkHash !== hunk_hash) archivePushedComment(card);
      }
      return saved;
    });
  }

  function applyStateToUi(payload) {
    const items = (payload && payload.items) || {};
    for (const card of hunks) {
      const id = card.dataset.hunkId;
      const row = items[id] || {};
      const watermarks = pushWatermarks.get(id) || {};
      for (const key of ["pushed_at", "pushed_hunk_hash", "pushed_comment", "ack_hunk_hash"]) {
        if (typeof row[key] === "string") watermarks[key] = row[key];
      }
      if (Number.isInteger(row.pushed_round)) watermarks.pushed_round = row.pushed_round;
      if (typeof row.status === "string" && row.status !== "approved") delete watermarks.ack_hunk_hash;
      pushWatermarks.set(id, watermarks);
      const statusSel = card.querySelector("select[data-field='status']");
      const choiceSel = card.querySelector("select[data-field='choice']");
      const commentEl = card.querySelector("textarea[data-field='comment']");
      if (statusSel && typeof row.status === "string") statusSel.value = row.status;
      if (choiceSel && typeof row.choice === "string") choiceSel.value = row.choice;
      if (commentEl && typeof row.comment === "string") commentEl.value = row.comment;
      refreshCardBadges(card);
    }
  }

  function editState() {
    if (!stateReady) return;
    stateVersion++;
    try {
      localStorage.setItem(storageKey, JSON.stringify(readUiState()));
    } catch {}

    stateStatus.dataset.unsaved = "true";
    stateStatus.dataset.ok = "false";
    stateStatus.dataset.error = "false";
    if (!serverMode) {
      stateStatus.textContent = "离线模式：已暂存浏览器缓存，点击「导出批注 JSON」保存文件。";
      return;
    }

    stateStatus.textContent = "正在保存…";
    clearTimeout(saveTimer);
    saveTimer = setTimeout(queueSave, 450);
  }

  function queueSave() {
    if (!stateReady) return Promise.resolve(false);
    clearTimeout(saveTimer);
    const version = stateVersion;
    if (version === queuedVersion) return saveQueue;
    queuedVersion = version;

    // Finish any older write before sending the next one; skip snapshots superseded in the queue.
    saveQueue = saveQueue.then(async () => {
      if (version !== stateVersion) return false;
      try {
        const res = await fetch(apiUrl("state"), {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(readUiState())
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
      } catch (err) {
        if (version === queuedVersion) queuedVersion = -1;
        if (version === stateVersion) {
          stateStatus.dataset.unsaved = "true";
          stateStatus.dataset.error = "true";
          stateStatus.textContent = `自动保存失败：${err.message}`;
        }
        return false;
      }
      if (version === stateVersion) {
        stateStatus.dataset.unsaved = "false";
        stateStatus.dataset.error = "false";
        stateStatus.dataset.ok = "true";
        stateStatus.textContent = `已自动保存到磁盘 (${new Date().toLocaleTimeString()})`;
      }
      return true;
    });
    return saveQueue;
  }

  async function flushState() {
    let version, saved;
    do {
      version = stateVersion;
      saved = await queueSave();
    } while (version !== stateVersion);
    return saved;
  }

  for (const card of hunks) {
    const onChange = event => {
      if (!stateReady) return;
      if (event.target.dataset.field === "status") {
        acknowledgeVersion(card, event.target.value === "approved");
      }
      refreshCardBadges(card);
      editState();
    };
    card.querySelectorAll("select[data-field], textarea[data-field]").forEach(el => {
      el.addEventListener(el.tagName === "SELECT" ? "change" : "input", onChange);
    });
    card.querySelector("[data-hunk-reapprove]")?.addEventListener("click", () => {
      if (!stateReady || !needsApproval(card)) return;
      acknowledgeVersion(card, true);
      refreshCardBadges(card);
      editState();
    });
  }

  // Group / status filters
  let activeGroup = "ALL";
  let activeStateFilter = "ALL";
  function applyCardFilter(card) {
    const grpOk = activeGroup === "ALL" || card.dataset.group === activeGroup;
    const {status, choice, comment} = reviewFields(card);
    let stOk = true;
    if (activeStateFilter === "OPEN") stOk = status !== "approved" || needsApproval(card);
    else if (activeStateFilter === "COMMENTED") stOk = Boolean(comment.trim() || choice) || status !== "pending";
    card.classList.toggle("hidden", !(grpOk && stOk));
  }

  function applyFilters() {
    hunks.forEach(applyCardFilter);
  }
  document.querySelectorAll("[data-group-filter]").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-group-filter]").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      activeGroup = btn.dataset.groupFilter;
      applyFilters();
    });
  });
  document.querySelectorAll("[data-state-filter]").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-state-filter]").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      activeStateFilter = btn.dataset.stateFilter;
      applyFilters();
    });
  });

  function initContext() {
    const modeButtons = document.querySelectorAll("[data-context-mode]");
    if (!modeButtons.length) return;
    const prefKey = workspaceStorageKey("context-mode");
    let mode = "simple";
    try { if (localStorage.getItem(prefKey) === "linked") mode = "linked"; } catch {}
    let sourceVisible;
    const displays = [];
    const refreshers = [];
    const patchers = [];
    const recentPreviews = new Map();
    let previewVersion = 0;
    const updateModeButtons = () => {
      for (const button of modeButtons) {
        const active = button.dataset.contextMode === mode;
        button.classList.toggle("active", active);
        button.setAttribute("aria-pressed", String(active));
      }
    };
    updateModeButtons();

    function jumpBadge(hunkId) {
      const link = document.createElement("a");
      const id = `hunk-${hunkId}`;
      link.className = "badge";
      link.textContent = `关联修订: ${hunkId} ↗`;
      link.href = `#${encodeURIComponent(id)}`;
      link.addEventListener("click", event => {
        if (event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return;
        const target = document.getElementById(id);
        if (!target) return;
        event.preventDefault();
        if (target.classList.contains("hidden")) {
          document.querySelector('[data-group-filter="ALL"]').click();
          document.querySelector('[data-state-filter="ALL"]').click();
        }
        history.pushState(null, "", link.hash);
        target.focus({preventScroll: true});
        const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
        target.scrollIntoView({behavior: reduced ? "auto" : "smooth"});
      });
      return link;
    }

    function updatePreview(preview, revision, column) {
      preview.scope.textContent = `整项方案预览 · ${revision.anchors.join("、")}`;
      const hasProposal = Object.hasOwn(revision.proposals, column);
      preview.body.classList.toggle("review-meta", !hasProposal);
      if (hasProposal) {
        if (preview.body.innerHTML !== revision.proposals[column]) preview.body.innerHTML = revision.proposals[column];
      } else {
        preview.body.textContent = "（该方案未修改此审阅项）";
      }
    }

    function renderEntry(entry, previews, seen, rendered) {
      const row = document.createElement("div");
      row.className = "lane-grid context-row";
      const revisions = mode === "linked" ? entry.revisions : [];
      const firstRevisions = revisions.filter(hunkId => {
        if (seen.has(hunkId)) return false;
        seen.add(hunkId);
        return true;
      });
      for (const col of columns) {
        const cell = document.createElement("div");
        cell.className = "context-slot";
        cell.dataset.colId = col.id;
        cell.dataset.colRole = col.role;
        cell.classList.toggle("col-hidden", !visibleCols.has(col.id));
        if (col.role === "source") {
          cell.classList.add("context-entry");
          cell.classList.toggle("context-source-linked", Boolean(revisions.length));
          const heading = document.createElement("header");
          const location = document.createElement("code");
          location.className = "source-location";
          location.textContent = entry.anchor;
          heading.append(location, ...revisions.map(jumpBadge));
          const original = document.createElement("div");
          original.innerHTML = entry.html;
          cell.append(heading, original);
        } else if (col.role === "proposal" && firstRevisions.length) {
          cell.classList.add("context-entry", "context-proposal-linked");
          for (const hunkId of firstRevisions) {
            const preview = document.createElement("div");
            preview.className = "context-preview";
            const heading = document.createElement("header");
            const scope = document.createElement("span");
            scope.className = "review-meta";
            const body = document.createElement("div");
            const parts = {scope, body};
            if (!rendered.has(hunkId)) rendered.set(hunkId, new Map());
            rendered.get(hunkId).set(col.id, parts);
            updatePreview(parts, previews.get(hunkId), col.id);
            heading.append(jumpBadge(hunkId), scope);
            preview.append(heading, body);
            cell.append(preview);
          }
        }
        row.append(cell);
      }
      return row;
    }

    for (const expand of document.querySelectorAll("button[data-context-direction]")) {
      const bar = expand.closest(".context-bar");
      const output = document.getElementById(expand.getAttribute("aria-controls"));
      const collapse = bar.querySelector(".context-collapse");
      const status = bar.querySelector(".context-status");
      const direction = expand.dataset.contextDirection;
      const before = direction === "before";
      const initial = Number(expand.dataset.anchorIndex);
      const bodySize = Number(expand.dataset.bodySize);
      const available = () => before ? cursor - 1 : bodySize - cursor;
      let cursor = initial;
      let hasMore = available() > 0;
      const entries = [];
      const previews = new Map();
      const rendered = new Map();
      let loading = false;
      let loadFailed = false;
      const requestCount = () => Math.min(cfg.context_count, available());
      const display = () => {
        expand.disabled = loading || !sourceVisible || !hasMore;
        expand.textContent = hasMore
          ? `${before ? "▲ 向上" : "▼ 向下"}展开 ${requestCount()} 段`
          : before ? "已到文首" : "已到文末";
        expand.setAttribute("aria-expanded", String(sourceVisible && Boolean(entries.length)));
        output.hidden = !sourceVisible;
        collapse.hidden = !sourceVisible || !entries.length;
        collapse.disabled = loading;
        const countLabel = entries.length ? `已展开${before ? "上方" : "下方"} ${entries.length} 段` : "";
        if (!sourceVisible) {
          status.textContent = hasMore || entries.length ? "请先在栏位控制中显示原文栏，再查看上下文。" : "";
        } else if (loading) {
          status.textContent = "正在加载原文…";
        } else {
          status.textContent = loadFailed ? `${countLabel} 原文上下文加载失败，请重试。`.trim() : countLabel;
        }
      };
      displays.push(display);
      const render = () => {
        const seen = new Set();
        rendered.clear();
        output.replaceChildren(...entries.map(entry => renderEntry(entry, previews, seen, rendered)));
      };
      refreshers.push(render);
      patchers.push((id, preview) => {
        if (!previews.has(id)) return;
        previews.set(id, preview);
        for (const [column, parts] of rendered.get(id) || []) updatePreview(parts, preview, column);
      });

      expand.addEventListener("click", async () => {
        loading = true;
        loadFailed = false;
        display();
        try {
          const query = new URLSearchParams({direction, anchor_index: String(cursor), count: String(requestCount())});
          const requestedAt = previewVersion;
          const response = await fetch(`${apiUrl("context")}?${query}`);
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          const page = await response.json();
          const elements = page.elements;
          if (elements.length) {
            for (const [id, preview] of Object.entries(page.previews)) {
              const current = recentPreviews.get(id);
              previews.set(id, current?.version > requestedAt ? current.preview : preview);
            }
            if (before) {
              cursor = elements[0].body_index;
              entries.unshift(...elements);
            } else {
              cursor = elements.at(-1).body_index;
              entries.push(...elements);
            }
            render();
          }
          hasMore = page.has_more;
        } catch {
          loadFailed = true;
        } finally {
          loading = false;
          display();
        }
      });
      collapse.addEventListener("click", () => {
        entries.length = 0;
        previews.clear();
        rendered.clear();
        loadFailed = false;
        cursor = initial;
        hasMore = available() > 0;
        output.replaceChildren();
        display();
        expand.focus();
      });
    }

    for (const button of modeButtons) {
      button.addEventListener("click", () => {
        mode = button.dataset.contextMode;
        try { localStorage.setItem(prefKey, mode); } catch {}
        updateModeButtons();
        refreshers.forEach(refresh => refresh());
      });
    }
    return {
      refreshVisibility() {
        sourceVisible = columns.some(col => col.role === "source" && visibleCols.has(col.id));
        displays.forEach(display => display());
      },
      patchPreview(id, preview) {
        recentPreviews.set(id, {version: ++previewVersion, preview});
        patchers.forEach(patch => patch(id, preview));
      }
    };
  }

  // Export / Import JSON
  exportBtn.addEventListener("click", () => {
    if (!stateReady) return;
    const payload = readUiState();
    const blob = new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${cfg.workspace_id}-coedit-state.json`;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    if (!serverMode) stateStatus.dataset.unsaved = "false";
    report("已导出审阅状态 JSON。", "ok");
  });

  importBtn.addEventListener("click", () => importPicker.click());
  importPicker.addEventListener("change", async () => {
    const file = importPicker.files[0];
    importPicker.value = "";
    if (!stateReady || !file) return;
    try {
      const data = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
      if (!data || typeof data !== "object") throw new Error("无效 JSON");
      // Support both coedit-state/v1 and legacy tender-review-comments/v1
      if (data.schema === "tender-review-comments/v1" && Array.isArray(data.comments)) {
        const items = {};
        for (const row of data.comments) {
          items[row.id] = { status: "pending", choice: "", comment: row.text || "" };
        }
        applyStateToUi({ items });
      } else if (data.items && typeof data.items === "object") {
        applyStateToUi(data);
      } else {
        throw new Error("不支持的批注文件格式");
      }
      editState();
      if (serverMode && !await flushState()) throw new Error("未能保存到磁盘");
      report(`已导入「${file.name}」。`, "ok");
    } catch (err) {
      report(`导入失败：${err.message}`, "error");
    }
  });

  function patchHunk(card, patch) {
    // The context controls and expanded previews are siblings of the lane grid.
    const lanes = ".lane-grid > .panel:is([data-col-role='source'], [data-col-role='notes'], [data-col-role='proposal'])";
    for (const lane of card.querySelectorAll(`${lanes} > .panel-content`)) {
      const id = lane.parentElement.dataset.colId;
      if (Object.hasOwn(patch.lanes, id) && lane.innerHTML !== patch.lanes[id]) lane.innerHTML = patch.lanes[id];
    }
    card.dataset.hunkHash = patch.hunk_hash;
    card.dataset.round = String(patch.round);
    card.querySelector("[data-hunk-status]").innerHTML = patch.status_badge;

    const round = card.querySelector("[data-hunk-round]");
    if (round) {
      round.textContent = `第 ${patch.round} 轮`;
      const reply = card.querySelector("[data-agent-reply]");
      reply.querySelector("p").textContent = patch.agent_reply;
      reply.hidden = !patch.agent_reply;
      const history = card.querySelector("[data-reply-history]");
      history.querySelector("summary").textContent = `查看历史轮次 (${patch.reply_history.length})`;
      history.querySelector("ol").replaceChildren(...patch.reply_history.map(entry => {
        const line = (tag, text) => {
          const el = document.createElement(tag);
          el.textContent = text;
          return el;
        };
        const item = document.createElement("li");
        item.append(line("strong", `第 ${entry.round} 轮`));
        if (entry.at) item.append(line("small", entry.at));
        if (entry.comment) item.append(line("p", `批注：${entry.comment}`));
        item.append(line("p", `回复：${entry.reply}`));
        return item;
      }));
      history.hidden = !patch.reply_history.length;
    }

    if (refreshContextPreview) {
      const {anchors, proposal_columns} = patch.preview;
      const proposals = Object.fromEntries(proposal_columns.map(id => [id, patch.lanes[id]]));
      refreshContextPreview(card.dataset.hunkId, {anchors, proposals});
    }
    archivePushedComment(card);
    refreshCardBadges(card);
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
      card.animate([{ boxShadow: "0 0 0 3px #5eead4" }, { boxShadow: "0 0 0 3px transparent" }],
        { duration: 1050, easing: "ease-out" });
    }
  }

  function subscribeWorkspace(updateSessions) {
    const es = new EventSource(apiUrl("events"));
    const cards = new Map(hunks.map(card => [card.dataset.hunkId, card]));
    const banner = document.getElementById("reload-banner");
    const revisionLabel = document.querySelector("[data-review-revision]");
    const pending = new Set();
    let requested;
    let reloadRequired = false;
    function showReload() {
      reloadRequired = true;
      pending.clear();
      banner.classList.add("visible");
    }
    function setRevision(revision) {
      if (cfg.review_revision === revision) return;
      cfg.review_revision = revision;
      revisionLabel.textContent = revision.slice(0, 12);
    }
    async function fetchChanges() {
      if (requested) return;
      // One fetch at a time; any ID notified during it is fetched again rather than patched from an older response.
      while (pending.size && !reloadRequired) {
        requested = new Set(pending);
        pending.clear();
        try {
          const ids = [...requested].map(encodeURIComponent).join(",");
          const res = await fetch(`${apiUrl("hunks")}?ids=${ids}&structure=${cfg.structural_fingerprint}`);
          if (res.status === 409) {
            showReload();
            return;
          }
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const data = await res.json();
          if (reloadRequired) return;
          if (!pending.size) setRevision(data.review_revision);
          for (const id of requested) {
            if (pending.has(id)) continue;
            const card = cards.get(id);
            const patch = data.hunks[id];
            if (card.dataset.hunkHash !== patch.hunk_hash) patchHunk(card, patch);
          }
          if (!pending.size) banner.classList.remove("visible");
        } catch {
          if (reloadRequired) return;
          const newerNotification = pending.size > 0;
          for (const id of requested) pending.add(id);
          banner.classList.add("visible");
          // Keep failed IDs for the next notification or reconnect instead of silently losing them.
          if (!newerNotification) return;
        } finally {
          requested = null;
        }
      }
    }
    es.addEventListener("sessions", event => updateSessions(JSON.parse(event.data)));
    es.addEventListener("reload", showReload);
    es.addEventListener("workspace", event => {
      if (reloadRequired) return;
      const data = JSON.parse(event.data);
      if (data.structural_fingerprint !== cfg.structural_fingerprint) {
        showReload();
        return;
      }
      for (const [id, card] of cards) {
        if (requested?.has(id) || card.dataset.hunkHash !== data.hunk_hashes[id]) pending.add(id);
      }
      if (!pending.size) setRevision(data.review_revision);
      fetchChanges();
    });
    es.addEventListener("hunks_updated", event => {
      if (reloadRequired) return;
      for (const id of JSON.parse(event.data).hunk_ids) pending.add(id);
      fetchChanges();
    });
  }

  // Load state and listen for changes independently of the live-push Hub.
  async function initBackend() {
    if (!serverMode) {
      try {
        const cached = JSON.parse(localStorage.getItem(storageKey) || "null");
        if (cached) applyStateToUi(cached);
      } catch {}
      return;
    }

    const updateSessions = initLivePush();
    try { subscribeWorkspace(updateSessions); } catch {}

    const retry = document.getElementById("retry-state");
    async function loadDiskState() {
      retry.hidden = true;
      stateStatus.dataset.error = "false";
      stateStatus.textContent = "正在读取已保存的审阅状态…";
      try {
        const res = await fetch(apiUrl("state"));
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const diskState = await res.json();
        if (diskState?.schema !== "coedit-state/v1" || !diskState.items || typeof diskState.items !== "object"
            || Array.isArray(diskState.items)) {
          throw new Error("无效的审阅状态");
        }
        applyStateToUi(diskState);
      } catch (err) {
        stateStatus.dataset.error = "true";
        stateStatus.textContent = `无法读取已保存的审阅状态：${err.message}。审阅编辑和推送已暂停。`;
        retry.hidden = false;
        return;
      }
      stateReady = true;
      for (const control of reviewControls) control.disabled = false;
      exportBtn.disabled = importBtn.disabled = false;
      stateStatus.textContent = "已连接本地服务，修改自动保存。";
      for (const card of hunks) {
        archivePushedComment(card);
        refreshCardBadges(card);
      }
    }
    retry.addEventListener("click", loadDiskState);
    await loadDiskState();
  }

  function initLivePush() {
    const hubBadge = document.getElementById("hub-badge");
    const sessionSelect = document.getElementById("push-session-select");
    const refreshSessBtn = document.getElementById("push-refresh");
    const targetKey = workspaceStorageKey("live-push-target");
    const configuredId = sessionManual.defaultValue;
    let target = { session_id: configuredId };
    let sessionInputDirty = false;
    let sessionSnapshot;
    let refreshNumber = 0;
    const retiredEpochs = new Set();
    try {
      const previous = JSON.parse(localStorage.getItem(targetKey));
      if (typeof previous?.session_id === "string") {
        target = { session_id: previous.session_id, harness: previous.harness };
        sessionManual.value = target.session_id;
        sessionInputDirty = !target.harness && target.session_id !== configuredId;
      }
    } catch {}

    function syncSelection() {
      if (sessionInputDirty) {
        sessionSelect.value = "";
        return;
      }
      const options = Array.from(sessionSelect.options).slice(1);
      const current = JSON.stringify(target);
      const exact = options.find(opt => opt.value === current);
      const configured = target.session_id === configuredId
        ? options.find(opt => JSON.parse(opt.value).session_id === configuredId)
        : null;
      sessionSelect.value = (exact || configured)?.value || "";
      if (sessionSelect.value) target = JSON.parse(sessionSelect.value);
    }
    syncSelection();

    function rememberTarget(next) {
      target = next;
      syncSelection();
      try { localStorage.setItem(targetKey, JSON.stringify(target)); } catch {}
      hunks.forEach(refreshPushControls);
    }

    sessionManual.addEventListener("input", () => {
      sessionInputDirty = true;
      rememberTarget({ session_id: sessionManual.value.trim() });
    });
    sessionSelect.addEventListener("change", () => {
      sessionInputDirty = !sessionSelect.value;
      if (sessionSelect.value) {
        const selected = JSON.parse(sessionSelect.value);
        sessionManual.value = selected.session_id;
        rememberTarget(selected);
      } else {
        rememberTarget({ session_id: sessionManual.value.trim() });
      }
    });

    function updateSessions(data, requestedAt = sessionSnapshot) {
      const epoch = data.sessions_epoch;
      if (retiredEpochs.has(epoch)) return;
      if (sessionSnapshot) {
        if (epoch === sessionSnapshot.sessions_epoch) {
          if (data.sessions_version < sessionSnapshot.sessions_version) return;
        } else {
          if (requestedAt !== sessionSnapshot) return;
          retiredEpochs.add(sessionSnapshot.sessions_epoch);
        }
      }
      sessionSnapshot = data;
      const sessions = data.sessions;
      if (data.hub_online && !data.warning && !data.error) {
        hubBadge.textContent = `live-push 在线 (${sessions.length} 会话)`;
        hubBadge.className = "hub-badge online";
      } else {
        hubBadge.textContent = data.warning || data.error || "live-push 离线";
        hubBadge.className = "hub-badge offline";
      }
      function appendOption(value, label) {
        sessionSelect.append(new Option(label, JSON.stringify(value)));
      }
      sessionSelect.length = 1;
      if (configuredId && !sessions.some(s => s.session_id === configuredId)) {
        appendOption({ session_id: configuredId },
          `当前配置会话 (${configuredId.slice(0, 12)} · 待校验，推送时按需验证)`);
      }
      for (const s of sessions) {
        const label = `[${s.harness}] ${s.title || s.session_id.slice(0, 12)} · 已验证在线`;
        appendOption({ session_id: s.session_id, harness: s.harness }, s.cwd ? `${label} (${s.cwd})` : label);
      }
      // Session updates only touch the options, never the live manual input (even when focused).
      syncSelection();
    }

    refreshSessBtn.addEventListener("click", async () => {
      const refresh = ++refreshNumber;
      const requestedAt = sessionSnapshot;
      try {
        const res = await fetch(apiUrl("live-push/sessions?refresh=1"));
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        if (refresh === refreshNumber) updateSessions(data, requestedAt);
      } catch {
        if (refresh !== refreshNumber || requestedAt !== sessionSnapshot) return;
        hubBadge.textContent = "live-push 不可达";
        hubBadge.className = "hub-badge offline";
      }
    });

    for (const card of hunks) {
      const push = card.querySelector("[data-hunk-push]");
      push?.addEventListener("click", async () => {
        if (!stateReady || push.disabled) return;
        const { session_id: sessionId, harness } = target;
        const id = card.dataset.hunkId;
        const oldAck = pushWatermarks.get(id)?.ack_hunk_hash;
        let delivered = false;
        pushesInFlight.add(id);
        pushCooldowns.add(id);
        refreshPushControls(card);
        setTimeout(() => {
          pushCooldowns.delete(id);
          refreshPushControls(card);
        }, 1500);
        try {
          if (!await flushState()) throw new Error("审阅状态未保存，未推送");
          const res = await fetch(apiUrl("live-push/send"), {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ session_id: sessionId, harness, hunk_id: id })
          });
          const out = await res.json();
          if (!res.ok || !out.ok) throw new Error(out.error || `HTTP ${res.status}`);

          // Merge the receipt into current state; the reviewer may have kept typing during delivery.
          const row = pushWatermarks.get(id) || {};
          row.pushed_at = out.pushed_at;
          row.pushed_hunk_hash = out.pushed_hunk_hash;
          row.pushed_round = out.pushed_round;
          row.pushed_comment = out.pushed_comment;
          if (row.ack_hunk_hash === oldAck) delete row.ack_hunk_hash;
          pushWatermarks.set(id, row);
          delivered = true;
        } catch (err) {
          report(`推送失败：${err.message}`, "error");
          return;
        } finally {
          pushesInFlight.delete(id);
          if (!delivered) archivePushedComment(card);
          refreshCardBadges(card);
        }
        // Persist the receipt before the conditional archive can reconcile a reply that raced delivery.
        editState();
        if (await flushState()) {
          archivePushedComment(card);
          report(`已推送此条意见到会话 ${sessionId.slice(0, 12)}…`, "ok");
        } else {
          report("已推送此条意见，但未能将推送记录保存到磁盘。", "error");
        }
      });
    }

    return updateSessions;
  }

  if (serverMode) {
    const context = initContext();
    refreshContextVisibility = context?.refreshVisibility;
    refreshContextPreview = context?.patchPreview;
  }
  applyColumnVisibility();
  initBackend();
})();
"""


def _paragraphs_html(values: list[str]) -> str:
    return "".join(f"<p>{escape(v)}</p>" for v in values)


_SOURCE_TAGS = frozenset({
    "b", "blockquote", "br", "caption", "code", "div", "em", "figure", "figcaption", "h1", "h2", "h3", "h4", "h5",
    "h6", "hr", "i", "li", "ol", "p", "pre", "s", "small", "span", "strong", "sub", "sup", "table", "tbody", "td",
    "tfoot", "th", "thead", "tr", "u", "ul",
})
_SOURCE_VOID_TAGS = frozenset({"br", "hr"})
_DIFF_TAG = re.compile(r"&lt;(/?(?:del|ins))&gt;")


class _SourceMarkup(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.open_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SOURCE_TAGS:
            self.parts.append(f"<{tag}>")
            if tag not in _SOURCE_VOID_TAGS:
                self.open_tags.append(tag)
        else:
            self.parts.append(escape(self.get_starttag_text() or ""))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag in _SOURCE_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in _SOURCE_VOID_TAGS:
            return
        if tag not in _SOURCE_TAGS or tag not in self.open_tags:
            self.parts.append(escape(f"</{tag}>"))
            return
        while self.open_tags:
            current = self.open_tags.pop()
            self.parts.append(f"</{current}>")
            if current == tag:
                break

    def handle_data(self, data: str) -> None:
        self.parts.append(escape(data))


def sanitize_source_html(value: str) -> str:
    """Render inline source formatting without active tags or attributes."""
    parser = _SourceMarkup()
    try:
        parser.feed(value)
        parser.close()
    except AssertionError:
        # HTMLParser asserts on unrecognized marked sections.
        return escape(value)
    parser.parts.extend(f"</{tag}>" for tag in reversed(parser.open_tags))
    return "".join(parser.parts)


@dataclass(frozen=True)
class ProposalFigure:
    """A proposal image with a URL already resolved by the workspace loader."""

    src: str
    reference: str
    content_sha256: str
    caption: str = ""
    alt: str = ""


@dataclass(frozen=True)
class ProposalTable:
    """A structured table rendered in a proposal lane."""

    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    caption: str = ""


_MD_SEP_CELL = re.compile(r"^:?-{2,}:?$")


def _diff_inline(value: str) -> str:
    return _DIFF_TAG.sub(r"<\1>", escape(value))


def _diff_paragraph(value: str) -> str:
    return f"<p>{_diff_inline(value)}</p>"


def _split_md_row(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|") or len(stripped) < 3:
        return None
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def _is_md_separator(line: str, expected_cols: int) -> bool:
    cells = _split_md_row(line)
    if cells is None or len(cells) != expected_cols:
        return False
    return all(_MD_SEP_CELL.fullmatch(cell) is not None for cell in cells)


def _render_proposal_table(table: ProposalTable) -> str:
    caption = f"<caption>{_diff_inline(table.caption)}</caption>" if table.caption else ""
    head_html = ""
    if table.headers:
        ths = "".join(f"<th>{_diff_inline(h)}</th>" for h in table.headers)
        head_html = f"<thead><tr>{ths}</tr></thead>"
    body_rows = []
    for row in table.rows:
        tds = "".join(f"<td>{_diff_inline(cell)}</td>" for cell in row)
        body_rows.append(f"<tr>{tds}</tr>")
    return (
        '<div class="table-scroll proposal-table-wrap">'
        f'<table class="proposal-table">{caption}{head_html}'
        f'<tbody>{"".join(body_rows)}</tbody></table></div>'
    )


def render_proposal_body(values: list[str | ProposalFigure | ProposalTable]) -> str:
    if not values:
        return '<p class="review-meta">本栏暂无内容。</p>'
    wording, pending = [], []
    i = 0
    n = len(values)
    while i < n:
        value = values[i]
        if isinstance(value, ProposalFigure):
            caption = f"<figcaption>{escape(value.caption)}</figcaption>" if value.caption else ""
            wording.append(
                f'<figure class="proposal-figure"><img src="{escape(value.src)}" alt="{escape(value.alt)}"'
                f' loading="lazy">{caption}</figure>'
            )
            i += 1
            continue
        if isinstance(value, ProposalTable):
            wording.append(_render_proposal_table(value))
            i += 1
            continue
        # Detect consecutive Markdown pipe-table rows: header + separator + body rows
        header_cells = _split_md_row(value)
        if (
            header_cells is not None
            and i + 1 < n
            and isinstance(separator := values[i + 1], str)
            and _is_md_separator(separator, len(header_cells))
        ):
            rows: list[tuple[str, ...]] = []
            j = i + 2
            while j < n:
                row = values[j]
                if not isinstance(row, str):
                    break
                row_cells = _split_md_row(row)
                if row_cells is None:
                    break
                if len(row_cells) < len(header_cells):
                    row_cells.extend([""] * (len(header_cells) - len(row_cells)))
                rows.append(tuple(row_cells[: len(header_cells)]))
                j += 1
            wording.append(_render_proposal_table(ProposalTable(headers=tuple(header_cells), rows=tuple(rows))))
            i = j
            continue
        label, closed, _ = value.partition("】")
        if closed and label.startswith("【") and ("不入正文" in label or label.startswith("【待")):
            pending.append(_diff_paragraph(value))
        else:
            wording.append(_diff_paragraph(value))
        i += 1
    html_out = (
        f'<div class="proposal-text">{"".join(wording)}</div>'
        if wording
        else '<p class="review-meta">本处暂不提供替换文字。</p>'
    )
    if pending:
        html_out += (
            '<aside class="editor-note"><h4>待核提示（不入正文）</h4>'
            f'{"".join(pending)}</aside>'
        )
    return html_out


def render_launcher(entries: list[tuple[str, str, str]]) -> str:
    """Render (workspace URL, title, optional source filename) as a navigable index."""
    cards = []
    for url, title, source in entries:
        link = escape(url)
        cards.append(
            '<article class="review-section"><div class="hunk-header">'
            f'<div><h2>{escape(title)}</h2><span class="badge">{link}</span> '
            f'<span class="badge">{escape(source) if source else "纯文本"}</span></div>'
            f'<a class="enter-review" href="{link}">进入审阅 →</a></div></article>'
        )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>co-edit 审阅工作区</title>
<style>{STYLE}</style>
</head>
<body><main class="launcher">
<header class="top-header"><h1>co-edit 审阅工作区</h1></header>
<section class="review-group" aria-label="工作区">{"".join(cards)}</section>
</main></body>
</html>"""


def _context_controls(card_id: str, direction: str, anchor_index: int, body_size: int) -> str:
    window_id = f"{card_id}-context-{direction}"
    return (
        '<div class="context-bar">'
        f'<button type="button" data-context-direction="{direction}" data-anchor-index="{anchor_index}"'
        f' data-body-size="{body_size}" aria-controls="{window_id}" aria-expanded="false" disabled>原文上下文</button>'
        '<span class="context-status" role="status"></span>'
        f'<button type="button" class="context-collapse" aria-controls="{window_id}" hidden>收起</button>'
        f'</div><div id="{window_id}" hidden></div>'
    )


def _session_options(configured_id: str, sessions: list[dict[str, str]]) -> str:
    options = []
    selected = False

    def add_option(target: dict[str, str], label: str) -> None:
        nonlocal selected
        match = not selected and target["session_id"] == configured_id
        selected = selected or match
        value = escape(json.dumps(target, ensure_ascii=False, separators=(",", ":")))
        options.append(f'<option value="{value}"{" selected" if match else ""}>{escape(label)}</option>')

    if configured_id and not any(row["session_id"] == configured_id for row in sessions):
        add_option(
            {"session_id": configured_id},
            f"当前配置会话 ({configured_id[:12]} · 待校验，推送时按需验证)",
        )
    for row in sessions:
        session_id, harness = row["session_id"], row["harness"]
        label = f'[{harness}] {row.get("title") or session_id[:12]} · 已验证在线'
        if cwd := row.get("cwd"):
            label += f" ({cwd})"
        add_option({"session_id": session_id, "harness": harness}, label)
    return "".join(options)


def render_hunk_payload(hunk: dict, columns: list[dict]) -> dict:
    """Render an agent-owned hunk's replaceable lanes and feedback, excluding reviewer state."""
    lanes: dict[str, str] = {}
    proposal_columns: list[str] = []
    for col in columns:
        column_id, role = col["id"], col["role"]
        if role == "source":
            lanes[column_id] = hunk["source_html"]
        elif role == "notes":
            notes = hunk["notes"]
            lanes[column_id] = (
                f'<aside class="editor-note">{_paragraphs_html(notes)}</aside>'
                if notes
                else '<p class="review-meta">本项无额外评注。</p>'
            )
        elif role == "proposal":
            blocks = hunk["proposals"].get(column_id, [])
            lanes[column_id] = render_proposal_body(blocks)
            if blocks:
                proposal_columns.append(column_id)
    status = hunk["status"]
    return {
        "hunk_hash": hunk["hunk_hash"],
        "round": hunk["round"],
        "agent_reply": hunk["agent_reply"],
        "reply_history": hunk["reply_history"],
        "lanes": lanes,
        "status_badge": f'<span class="badge">{escape(status)}</span>' if status else "",
        "preview": {"anchors": hunk["context_anchors"], "proposal_columns": proposal_columns},
    }


def _render_hunk_feedback(payload: dict) -> str:
    entries = []
    for entry in payload["reply_history"]:
        at = f'<small>{escape(entry["at"])}</small>' if entry["at"] else ""
        comment = f'<p>批注：{escape(entry["comment"])}</p>' if entry["comment"] else ""
        entries.append(
            f'<li><strong>第 {entry["round"]} 轮</strong>{at}{comment}<p>回复：{escape(entry["reply"])}</p></li>'
        )
    reply = payload["agent_reply"]
    return (
        '<div class="hunk-feedback">'
        '<details data-archived-comment hidden><summary>上轮已推送批注</summary><p></p></details>'
        f'<aside class="agent-reply" data-agent-reply{" hidden" if not reply else ""}>'
        f'<strong>Agent 回应</strong><p>{escape(reply)}</p></aside>'
        f'<details data-reply-history{" hidden" if not entries else ""}>'
        f'<summary>查看历史轮次 ({len(entries)})</summary><ol>{"".join(entries)}</ol></details>'
        '</div>'
    )


def render_page(
    *,
    workspace_id: str,
    workspace_storage_id: str,
    title: str,
    intro: str,
    source_name: str,
    source_sha: str,
    review_revision: str,
    structural_fingerprint: str,
    columns: list[dict],
    groups: list[dict],
    references: list[str],
    history: list[dict],
    server_mode: bool,
    context_count: int,
    default_session_id: str = "",
    session_rows: list[dict[str, str]] | None = None,
    url_prefix: str = "",
) -> str:
    proposal_cols = [c for c in columns if c["role"] == "proposal"]
    proposal_variants = {col["id"]: index % 4 for index, col in enumerate(proposal_cols)}
    multi_scheme = len(proposal_cols) > 1
    pending_state = " disabled" if server_mode else ""
    push_footer = (
        '<div class="hunk-push-footer">'
        '<button type="button" class="push-btn" data-hunk-push disabled'
        ' title="请先选择方案、修改状态或填写批注">推送此条意见</button>'
        '<span class="badge" data-push-lifecycle="idle" role="status" hidden></span>'
        '<button type="button" data-hunk-reapprove hidden>确认此版本</button>'
        '</div>'
    ) if server_mode else ""

    # Group nav + filter pills
    nav_links = [
        f'<a href="#grp-{escape(g["id"])}">{escape(g["title"])}（{len(g["hunks"])}）</a>'
        for g in groups
    ]
    if history:
        nav_links.append('<a href="#history">历史口径参考</a>')
    if references:
        nav_links.append('<a href="#references">参考资料</a>')

    group_pills = ['<button type="button" class="filter-pill active" data-group-filter="ALL">全部分组</button>']
    for g in groups:
        group_pills.append(
            f'<button type="button" class="filter-pill" data-group-filter="{escape(g["id"])}">'
            f'{escape(g["title"])}（{len(g["hunks"])}）</button>'
        )

    # Render groups and hunk cards
    group_sections: list[str] = []
    expandable_context = False
    for g in groups:
        cards_html: list[str] = []
        for h in g["hunks"]:
            hid = escape(h["id"])
            card_id = f"hunk-{hid}"
            payload = render_hunk_payload(h, columns)
            panels_html: list[str] = []
            for col in columns:
                cid = escape(col["id"])
                role = col["role"]
                label = escape(col["label"])
                if role in ("source", "notes", "proposal"):
                    variant = chosen = ""
                    if role == "proposal":
                        variant = f' data-variant-idx="{proposal_variants[col["id"]]}"'
                        chosen = '<span class="chosen-pill">已选定</span>'
                    panels_html.append(
                        f'<div class="panel" data-col-id="{cid}" data-col-role="{role}"{variant}>'
                        f'<h4 class="panel-heading"><span>{label}</span>{chosen}</h4>'
                        f'<div class="panel-content">{payload["lanes"][col["id"]]}</div></div>'
                    )
                elif role == "comment":
                    choice_control = ""
                    if multi_scheme:
                        opts = ['<option value="">未选定方案</option>']
                        for pc in proposal_cols:
                            opts.append(f'<option value="{escape(pc["id"])}">{escape(pc["label"])}</option>')
                        opts.append('<option value="__keep_source__">保留原文</option>')
                        opts.append('<option value="__custom__">按批注另写</option>')
                        choice_control = (
                            '<label>选定方案'
                            f'<select data-field="choice"{pending_state}>{"".join(opts)}</select></label>'
                        )
                    panels_html.append(
                        f'<div class="panel" data-col-id="{cid}" data-col-role="comment">'
                        f'<h4 class="panel-heading"><span>{label}</span>'
                        f'<span class="badge" data-hunk-round>第 {payload["round"]} 轮</span></h4>'
                        '<div class="panel-content">'
                        f'{_render_hunk_feedback(payload)}'
                        '<div class="decision-controls">'
                        '<label>审阅状态'
                        f'<select data-field="status"{pending_state}>'
                        '<option value="pending">待审阅</option>'
                        '<option value="approved">已同意</option>'
                        '<option value="revise">需修改</option>'
                        '<option value="hold">搁置</option>'
                        '</select></label>'
                        f'{choice_control}'
                        '</div>'
                        f'<textarea id="{card_id}-comment" data-field="comment"{pending_state}'
                        ' placeholder="填写修改意见、补充依据或口径决定…"></textarea>'
                        f'{push_footer}'
                        '</div></div>'
                    )

            before_controls = after_controls = ""
            if bounds := h.get("context_bounds"):
                if server_mode:
                    first, last, body_size = bounds
                    before_controls = _context_controls(card_id, "before", first, body_size)
                    after_controls = _context_controls(card_id, "after", last, body_size)
                    expandable_context = True
                else:
                    after_controls = '<p class="context-bar">离线页面不包含可展开的原文上下文；请通过本地审阅服务查看。</p>'
            cards_html.append(
                f'<article class="review-section" id="{card_id}" tabindex="-1"'
                f' data-hunk-id="{hid}" data-group="{escape(g["id"])}"'
                f' data-hunk-hash="{payload["hunk_hash"]}" data-round="{payload["round"]}">'
                '<div class="hunk-header">'
                f'<h3>{escape(h["title"])}</h3>'
                f'<div class="hunk-badges"><span data-hunk-status>{payload["status_badge"]}</span>'
                '<span class="badge js-decision-badge">待审阅</span></div>'
                '</div>'
                f'{before_controls}<div class="lane-grid">{"".join(panels_html)}</div>{after_controls}'
                '</article>'
            )
        group_sections.append(
            f'<section class="review-group" id="grp-{escape(g["id"])}">'
            f'<h2>{escape(g["title"])}</h2>'
            f'{"".join(cards_html)}'
            '</section>'
        )

    context_mode = ""
    if expandable_context:
        context_mode = (
            '<div class="toolbar-row context-mode" role="group" aria-label="展开视图">'
            '<span>展开视图：</span>'
            '<button type="button" class="filter-pill active" data-context-mode="simple"'
            ' aria-pressed="true">简洁上下文</button>'
            '<button type="button" class="filter-pill" data-context-mode="linked"'
            ' aria-pressed="false">修订联动高亮</button></div>'
        )

    history_html = ""
    if history:
        h_cards = []
        for row in history:
            h_cards.append(
                '<article class="review-section">'
                f'<h3>{escape(row.get("title", ""))}</h3>'
                f'<p class="review-meta"><strong>状态：</strong>{escape(row.get("status", ""))} ｜ <strong>来源：</strong>{escape(row.get("source", ""))}</p>'
                '<dl class="pair">'
                f'<div><dt>旧口径</dt><dd>{_paragraphs_html(row.get("before", []))}</dd></div>'
                f'<div><dt>后续修订／核对结果</dt><dd>{_paragraphs_html(row.get("after", []))}</dd></div>'
                '</dl></article>'
            )
        history_html = f'<section class="review-group" id="history"><h2>历史口径参考（只读）</h2>{"".join(h_cards)}</section>'

    refs_html = ""
    if references:
        items = "".join(f"<li>{escape(r)}</li>" for r in references)
        refs_html = f'<section class="references" id="references"><h2>参考资料</h2><ul>{items}</ul></section>'

    # Floating dock column toggles
    dock_toggles = []
    for col in columns:
        variant = f' data-variant-idx="{proposal_variants[col["id"]]}"' if col["role"] == "proposal" else ""
        dock_toggles.append(
            f'<button type="button" class="col-toggle" data-col-id="{escape(col["id"])}"'
            f' data-role="{escape(col["role"])}"{variant}>'
            f'<span class="col-dot"></span><span>{escape(col["label"])}</span></button>'
        )

    live_push_bar = ""
    if server_mode:
        live_push_bar = f"""
        <div class="live-push-bar">
          <span id="hub-badge" class="hub-badge">检测 live-push…</span>
          <select id="push-session-select" aria-label="选择目标 Agent 会话">
            <option value="">选择活跃会话（或右侧粘贴 Session ID）</option>
            {_session_options(default_session_id, session_rows or [])}
          </select>
          <input type="text" id="push-session-manual" value="{escape(default_session_id)}" placeholder="或粘贴 /live-push-id" size="26">
          <button type="button" id="push-refresh" title="立即刷新会话列表" aria-label="立即刷新会话列表">↻</button>
        </div>
        """

    config_json = json.dumps(
        {
            "workspace_id": workspace_id,
            "workspace_storage_id": workspace_storage_id,
            "source_sha256": source_sha,
            "review_revision": review_revision,
            "structural_fingerprint": structural_fingerprint,
            "columns": columns,
            "server_mode": server_mode,
            "context_count": context_count,
            "url_prefix": url_prefix,
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c")

    source_meta = (
        f"源文档：{escape(source_name)} ｜ SHA-256：<code>{escape(source_sha[:16])}…</code>"
        if source_name
        else "模式：纯文本 / 多方案对比（未绑定 .docx 原件）"
    )
    state_message = (
        "正在读取已保存的审阅状态…" if server_mode else "离线模式：批注暂存浏览器，可导出 JSON。"
    )
    retry_state = (
        '<button type="button" id="retry-state" hidden>重试读取审阅状态</button>' if server_mode else ""
    )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{STYLE}</style>
</head>
<body>
<div class="reload-banner" id="reload-banner" role="status">
  <span>Agent 已更新磁盘上的建议稿或配置。刷新前请确认批注已保存。</span>
  <button type="button" onclick="location.reload()">刷新页面</button>
</div>
<main>
<header class="top-header">
  <h1>{escape(title)}</h1>
  <p class="intro">{escape(intro)}</p>
  <p class="review-meta">{source_meta} ｜ 审阅版本：<code data-review-revision>{escape(review_revision[:12])}</code></p>
  <nav class="toc" aria-label="章节导航">{"".join(nav_links)}</nav>
</header>

<section class="toolbar-card" aria-label="审阅操作栏">
  <div class="toolbar-row">
    {"".join(group_pills)}
    <span class="toolbar-sep"></span>
    <button type="button" class="filter-pill active" data-state-filter="ALL">全部状态</button>
    <button type="button" class="filter-pill" data-state-filter="OPEN">仅未同意</button>
    <button type="button" class="filter-pill" data-state-filter="COMMENTED">已有批注/操作</button>
  </div>
  {context_mode}
  <div class="toolbar-row">
    <button type="button" class="primary" id="export-json"{pending_state}>导出批注 JSON</button>
    <button type="button" id="import-json"{pending_state}>导入批注 JSON</button>
    <input type="file" id="import-json-file" accept=".json,application/json" hidden>
    <span class="status-line" id="state-status" role="status">{state_message}</span>
    {retry_state}
    <span class="status-line" id="action-message"></span>
  </div>
  {live_push_bar}
</section>

{"".join(group_sections)}
{history_html}
{refs_html}
</main>

<aside class="column-dock" id="column-dock" aria-label="浮动栏位开关">
  <div class="dock-header" id="dock-toggle">
    <span>栏位控制</span>
    <span id="dock-count"></span>
  </div>
  <div class="dock-body">
    <div class="dock-toggles">{"".join(dock_toggles)}</div>
    <div class="dock-presets">
      <button type="button" id="preset-default">默认视图</button>
      <button type="button" id="preset-compare">仅对比方案+批注</button>
      <button type="button" id="preset-all">全部展开</button>
    </div>
  </div>
</aside>

<script id="coedit-config" type="application/json">{config_json}</script>
<script>{APP_SCRIPT}</script>
</body>
</html>
"""
