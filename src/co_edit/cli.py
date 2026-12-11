"""co-edit CLI: multi-column document review renderer & local live-push server.

Zero external dependencies (Python 3.10+ stdlib).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import mimetypes
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from base64 import b64encode
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlparse

from .assets import normalize_asset_mounts, resolve_asset_reference, static_asset_url
from .docx_source import WordSource
from .ui_template import ProposalFigure, _paragraphs_html, render_page, sanitize_source_html

_FIGURE_MIMES = {
    ".gif": "image/gif",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _normalize_columns(raw_columns: list[dict] | None, has_multi_proposals: list[str], has_notes: bool) -> list[dict]:
    if raw_columns:
        cols = []
        for col in raw_columns:
            cols.append({
                "id": str(col["id"]),
                "label": str(col["label"]),
                "role": str(col["role"]),
                "default_visible": col.get("default_visible", True),
                "weight": col.get("weight", 4),
            })
        return cols

    cols = [
        {"id": "source", "label": "原文上下文", "role": "source", "default_visible": True, "weight": 5},
    ]
    if has_notes:
        cols.append({"id": "notes", "label": "编辑评注", "role": "notes", "default_visible": False, "weight": 3})
    if has_multi_proposals:
        for key in has_multi_proposals:
            cols.append({"id": key, "label": key, "role": "proposal", "default_visible": True, "weight": 4})
    else:
        cols.append({"id": "proposal", "label": "建议改文", "role": "proposal", "default_visible": True, "weight": 4})
    cols.append({"id": "comment", "label": "我的批注", "role": "comment", "default_visible": True, "weight": 3})
    return cols


def load_workspace(
    workspace_dir: Path,
    *,
    assets_dir: Path | None,
    assets_url_prefix: str = "assets",
    mounts_url_prefix: str = "/mounts",
    output_dir: Path | None = None,
    inline_assets: bool = False,
    server_mode: bool = False,
    default_session_id: str = "",
) -> tuple[str, dict]:
    """Load coedit.json (or legacy review.json) and render full HTML + metadata."""
    manifest_path = workspace_dir / "coedit.json"
    if manifest_path.is_file():
        manifest = _read_json(manifest_path)
    elif (workspace_dir / "review.json").is_file():
        # Legacy kangping wind-edit-review compatibility
        legacy = _read_json(workspace_dir / "review.json")
        hunk_files = sorted(p.name for p in workspace_dir.glob("hunks-*.json"))
        manifest = {
            "workspace_id": workspace_dir.name,
            "title": legacy.get("title") or workspace_dir.name,
            "intro": legacy.get("intro", ""),
            "baseline_docx": legacy.get("baseline_docx", ""),
            "groups": [{"id": Path(f).stem, "title": Path(f).stem, "file": f} for f in hunk_files],
            "history_file": "history.json" if (workspace_dir / "history.json").is_file() else "",
            "refs": legacy.get("refs", []),
        }
    else:
        raise FileNotFoundError(f"No coedit.json (or review.json) found in {workspace_dir}")

    workspace_id = str(manifest.get("workspace_id") or workspace_dir.name)
    title = str(manifest.get("title") or workspace_id)
    intro = str(manifest.get("intro") or "")
    asset_mounts = normalize_asset_mounts(workspace_dir, manifest.get("asset_mounts"))
    local_assets_dir = assets_dir if assets_dir is not None else workspace_dir / "assets"
    static_dir = output_dir if output_dir is not None else workspace_dir

    def proposal_blocks(value: object, where: str) -> list[str | ProposalFigure]:
        if isinstance(value, str):
            return [value]
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError(f"{where} must be text or a list of paragraphs and figures")

        blocks: list[str | ProposalFigure] = []
        for index, block in enumerate(value):
            if isinstance(block, str):
                blocks.append(block)
                continue
            at = f"{where}[{index}]"
            if not isinstance(block, dict) or block.get("type") != "figure":
                raise ValueError(f"{at} must be a paragraph or a figure block")
            src, alt, caption = block.get("src"), block.get("alt", ""), block.get("caption", "")
            if not isinstance(src, str):
                raise ValueError(f"{at}.src must be an assets/<file> or mounts/<alias>/<file> reference")
            if not isinstance(alt, str) or not isinstance(caption, str):
                raise ValueError(f"{at}.alt and {at}.caption must be text")
            target = resolve_asset_reference(src, assets_dir=local_assets_dir, asset_mounts=asset_mounts)
            mime = _FIGURE_MIMES.get(target.suffix.lower()) if target is not None else None
            if target is None or mime is None:
                raise ValueError(f"{at}.src does not resolve to a supported image: {src!r}")
            if inline_assets:
                encoded = b64encode(target.read_bytes()).decode("ascii")
                url = f"data:{mime};base64,{encoded}"
            elif server_mode:
                namespace, _, tail = src.partition("/")
                prefix = assets_url_prefix if namespace == "assets" else mounts_url_prefix
                url = f"{prefix.rstrip('/')}/{quote(tail)}"
            else:
                url = static_asset_url(target, static_dir)
            blocks.append(ProposalFigure(src=url, alt=alt, caption=caption))
        return blocks

    baseline_raw = manifest.get("baseline_docx") or ""
    source_name = ""
    source_sha = ""
    word_source: WordSource | None = None
    if baseline_raw:
        docx_path = Path(baseline_raw)
        if not docx_path.is_absolute():
            docx_path = (workspace_dir / docx_path).resolve()
        if not docx_path.is_file():
            raise FileNotFoundError(f"baseline_docx not found: {docx_path}")
        source_name = docx_path.name
        source_sha = _sha256_file(docx_path)
        word_source = WordSource(
            docx_path,
            assets_dir=local_assets_dir,
            assets_url_prefix=assets_url_prefix if server_mode else static_asset_url(local_assets_dir, static_dir),
            inline_assets=inline_assets,
        )

    raw_groups = manifest.get("groups")
    if not raw_groups:
        hunk_paths = sorted((workspace_dir / "hunks").glob("*.json")) if (workspace_dir / "hunks").is_dir() else []
        raw_groups = [{"id": p.stem, "title": p.stem, "file": f"hunks/{p.name}"} for p in hunk_paths]

    all_proposal_keys: list[str] = []
    has_any_notes = False
    loaded_groups: list[dict] = []
    hunk_anchor_metadata: dict[str, dict] = {}
    rev_hasher = hashlib.sha256()
    rev_hasher.update(source_sha.encode("utf-8"))
    rev_hasher.update(json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8"))

    for g in raw_groups:
        gid = str(g["id"])
        gtitle = str(g.get("title") or gid)
        if "hunks" in g:
            rows = g["hunks"]
        else:
            hfile = workspace_dir / g["file"]
            raw_bytes = hfile.read_bytes()
            rev_hasher.update(raw_bytes)
            rows = json.loads(raw_bytes.decode("utf-8-sig"))

        hunks_out: list[dict] = []
        for idx, row in enumerate(rows):
            hid = str(row["id"])
            where = f"{gid}[{idx}]"
            notes = list(row.get("notes") or [])
            if notes:
                has_any_notes = True

            # Build source HTML from DOCX anchors and/or inline source text
            source_parts: list[str] = []
            if row.get("anchors"):
                if word_source is None:
                    raise ValueError(f"{where} declares 'anchors' but baseline_docx is not configured")
                for j, anchor in enumerate(row["anchors"]):
                    source_parts.append(word_source.render_anchor(anchor, f"{where}.anchors[{j}]"))
            if row.get("source"):
                src_val = row["source"]
                if isinstance(src_val, list):
                    source_parts.append(f'<blockquote class="source-quote">{_paragraphs_html(src_val)}</blockquote>')
                elif isinstance(src_val, str):
                    source_parts.append(f'<blockquote class="source-quote">{_paragraphs_html([src_val])}</blockquote>')
            if row.get("source_html"):
                source_parts.append(sanitize_source_html(str(row["source_html"])))
            source_html = "".join(source_parts) or '<p class="review-meta">（无原文内容）</p>'

            # Normalize proposals: dict (multi-scheme) or list (single proposal)
            proposals: dict[str, list[str | ProposalFigure]] = {}
            if isinstance(row.get("proposals"), dict):
                for k, v in row["proposals"].items():
                    if k not in all_proposal_keys:
                        all_proposal_keys.append(k)
                    proposals[k] = proposal_blocks(v, f"{where}.proposals[{k!r}]")
            elif "proposal" in row:
                proposals["proposal"] = proposal_blocks(row["proposal"], f"{where}.proposal")

            anchor_metadata = {key: row[key] for key in ("para_id", "anchor_meta") if key in row}
            if anchor_metadata:
                hunk_anchor_metadata[hid] = anchor_metadata
            hunks_out.append({
                "id": hid,
                "title": str(row.get("title") or hid),
                "status": str(row.get("status") or ""),
                "source_html": source_html,
                "notes": notes,
                "proposals": proposals,
                **anchor_metadata,
            })
        loaded_groups.append({"id": gid, "title": gtitle, "hunks": hunks_out})

    columns = _normalize_columns(manifest.get("columns"), all_proposal_keys, has_any_notes)
    history: list[dict] = []
    if manifest.get("history_file"):
        hp = workspace_dir / manifest["history_file"]
        if hp.is_file():
            history = _read_json(hp)
    elif isinstance(manifest.get("history"), list):
        history = manifest["history"]

    refs = list(manifest.get("refs") or [])
    review_revision = rev_hasher.hexdigest()

    html = render_page(
        workspace_id=workspace_id,
        title=title,
        intro=intro,
        source_name=source_name,
        source_sha=source_sha,
        review_revision=review_revision,
        columns=columns,
        groups=loaded_groups,
        references=refs,
        history=history,
        server_mode=server_mode,
        default_session_id=default_session_id,
    )
    meta = {
        "workspace_id": workspace_id,
        "title": title,
        "source_name": source_name,
        "source_sha256": source_sha,
        "review_revision": review_revision,
        "columns": columns,
        "asset_mounts": asset_mounts,
        "hunk_titles": {h["id"]: h["title"] for g in loaded_groups for h in g["hunks"]},
        "hunk_anchor_metadata": hunk_anchor_metadata,
    }
    return html, meta


# --- live-push helpers (server-side only; token never exposed to browser) ---

def _live_push_config() -> tuple[str, str | None]:
    home = Path(os.environ.get("LIVE_PUSH_HOME") or (Path.home() / ".live-push"))
    port = os.environ.get("LIVE_PUSH_PORT") or "17321"
    token_path = home / "token"
    token = token_path.read_text(encoding="utf-8").strip() if token_path.is_file() else None
    return f"http://127.0.0.1:{port}", token


def live_push_sessions() -> dict:
    base_url, token = _live_push_config()
    try:
        with urllib.request.urlopen(f"{base_url}/healthz", timeout=1.5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        if not health.get("ok"):
            return {"hub_online": False, "sessions": []}
    except Exception:
        return {"hub_online": False, "sessions": []}

    if not token:
        return {"hub_online": True, "sessions": [], "warning": "missing ~/.live-push/token"}
    req = urllib.request.Request(
        f"{base_url}/sessions",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {"hub_online": True, "sessions": data.get("sessions", [])}
    except Exception as exc:
        return {"hub_online": True, "sessions": [], "error": str(exc)}


def live_push_send(session_id: str, message: str, title: str, harness: str | None = None) -> tuple[int, dict]:
    base_url, token = _live_push_config()
    if not token:
        return 503, {"ok": False, "error": "未找到 ~/.live-push/token，请确认 live-push Hub 已启动"}
    payload: dict = {
        "session_id": session_id,
        "message": message,
        "title": title,
        "deliver_as": "auto",
        "timeout_ms": 10000,
    }
    if harness:
        payload["harness"] = harness
    req = urllib.request.Request(
        f"{base_url}/send",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            return err.code, json.loads(raw)
        except Exception:
            return err.code, {"ok": False, "error": raw}
    except Exception as exc:
        return 502, {"ok": False, "error": str(exc)}


def format_push_message(workspace_dir: Path, state_path: Path, meta: dict, state: dict) -> str:
    items = state.get("items") or {}
    hunk_titles = meta.get("hunk_titles") or {}
    col_labels = {c["id"]: c["label"] for c in meta.get("columns", [])}
    status_zh = {"pending": "待审阅", "approved": "已同意", "revise": "需修改", "hold": "搁置"}

    lines = [
        f"[co-edit 审阅反馈] {meta.get('title', workspace_dir.name)}",
        f"工作区：{workspace_dir}",
        f"状态文件：{state_path}",
        "",
    ]
    active_count = 0
    for hid, row in items.items():
        st = row.get("status", "pending")
        ch = row.get("choice", "")
        cmt = (row.get("comment") or "").strip()
        if st == "pending" and not ch and not cmt:
            continue
        active_count += 1
        title = hunk_titles.get(hid, hid)
        parts = [f"- `{hid}` ({title})：[{status_zh.get(st, st)}]"]
        if ch:
            ch_label = {"__keep_source__": "保留原文", "__custom__": "按批注另写"}.get(ch, col_labels.get(ch, ch))
            parts.append(f"选定={ch_label}")
        if cmt:
            parts.append(f"批注：{cmt}")
        lines.append(" ｜ ".join(parts))

    if active_count == 0:
        lines.append("（目前尚未填写具体批注或状态变更，请检查 state.json。）")
    else:
        lines.append("")
        lines.append(
            "请读取上述 state.json，按批注和选定方案更新 hunks/*.json"
            "（页面会自动提示刷新），待我确认后再回写 .docx。"
        )
    return "\n".join(lines)


# --- Local HTTP Server ---

def _workspace_mtime_fingerprint(workspace_dir: Path) -> str:
    entries: list[str] = []
    for p in sorted(workspace_dir.rglob("*.json")):
        if p.name == "state.json" or p.name.endswith(".tmp"):
            continue
        try:
            st = p.stat()
            entries.append(f"{p.relative_to(workspace_dir)}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            pass
    return hashlib.sha256("\n".join(entries).encode("utf-8")).hexdigest()


def run_server(workspace_dir: Path, port: int, default_session_id: str, open_browser: bool) -> None:
    workspace_dir = workspace_dir.resolve()
    assets_dir = workspace_dir / "assets"
    state_path = workspace_dir / "state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            pass

        def _send_json(self, code: int, body: dict) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/" or path == "/index.html":
                try:
                    html, _ = load_workspace(
                        workspace_dir,
                        assets_dir=assets_dir,
                        assets_url_prefix="/assets",
                        inline_assets=False,
                        server_mode=True,
                        default_session_id=default_session_id,
                    )
                    raw = html.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(raw)
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if path.startswith(("/assets/", "/mounts/")):
                try:
                    reference = unquote(path[1:], errors="strict")
                    manifest_path = workspace_dir / "coedit.json"
                    mounts = {}
                    if reference.startswith("mounts/") and manifest_path.is_file():
                        mounts = normalize_asset_mounts(workspace_dir, _read_json(manifest_path).get("asset_mounts"))
                    target = resolve_asset_reference(reference, assets_dir=assets_dir, asset_mounts=mounts)
                    if target is None:
                        self.send_error(HTTPStatus.NOT_FOUND)
                        return
                    raw = target.read_bytes()
                except (OSError, RuntimeError, ValueError):
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                ctype = _FIGURE_MIMES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0]
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", ctype or "application/octet-stream")
                self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/api/state":
                if state_path.is_file():
                    try:
                        self._send_json(200, _read_json(state_path))
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": str(exc)})
                else:
                    self._send_json(200, {"schema": "coedit-state/v1", "items": {}})
                return

            if path == "/api/live-push/sessions":
                self._send_json(200, live_push_sessions())
                return

            if path == "/api/events":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                last_fp = _workspace_mtime_fingerprint(workspace_dir)
                try:
                    self.wfile.write(b": connected\n\n")
                    self.wfile.flush()
                    while True:
                        time.sleep(1.2)
                        cur_fp = _workspace_mtime_fingerprint(workspace_dir)
                        if cur_fp != last_fp:
                            last_fp = cur_fp
                            self.wfile.write(b"event: reload\ndata: {}\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length") or "0")
            body_raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body_raw.decode("utf-8"))
            except Exception:
                self._send_json(400, {"ok": False, "error": "invalid json"})
                return

            if parsed.path == "/api/state":
                _atomic_write_json(state_path, payload)
                self._send_json(200, {"ok": True, "path": str(state_path)})
                return

            if parsed.path == "/api/live-push/send":
                session_id = str(payload.get("session_id") or "").strip()
                harness = payload.get("harness") or None
                if not session_id:
                    self._send_json(400, {"ok": False, "error": "session_id is required"})
                    return
                try:
                    _, meta = load_workspace(
                        workspace_dir,
                        assets_dir=assets_dir,
                        assets_url_prefix="/assets",
                        server_mode=True,
                    )
                    cur_state = _read_json(state_path) if state_path.is_file() else {"items": {}}
                    msg = format_push_message(workspace_dir, state_path, meta, cur_state)
                    code, resp = live_push_send(
                        session_id=session_id,
                        message=msg,
                        title=f"co-edit: {meta['title']}",
                        harness=harness,
                    )
                    self._send_json(code, resp)
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            self.send_error(HTTPStatus.NOT_FOUND)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    print(f"co-edit server running: {url}", flush=True)
    print(f"workspace: {workspace_dir}", flush=True)
    if open_browser:
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nco-edit server stopped.", flush=True)
    finally:
        server.server_close()


# --- CLI commands ---

def cmd_init(args: argparse.Namespace) -> None:
    ws = Path(args.workspace).resolve()
    (ws / "hunks").mkdir(parents=True, exist_ok=True)
    schemes = [s.strip() for s in (args.schemes or "").split(",") if s.strip()]

    columns = [
        {"id": "source", "label": "原文上下文", "role": "source", "default_visible": True, "weight": 5},
        {"id": "notes", "label": "编辑评注", "role": "notes", "default_visible": False, "weight": 3},
    ]
    if schemes:
        for i, label in enumerate(schemes, 1):
            columns.append(
                {"id": f"scheme_{i}", "label": label, "role": "proposal", "default_visible": True, "weight": 4}
            )
    else:
        columns.append(
            {"id": "proposal", "label": "建议改文", "role": "proposal", "default_visible": True, "weight": 4}
        )
    columns.append({"id": "comment", "label": "我的批注", "role": "comment", "default_visible": True, "weight": 3})

    manifest = {
        "workspace_id": ws.name,
        "title": args.title or ws.name,
        "intro": "在右下角「栏位控制」浮动面板中可随时开关原文、编辑评注或各对比方案栏位。",
        "baseline_docx": args.docx or "",
        "columns": columns,
        "groups": [{"id": "main", "title": "正文修订", "file": "hunks/main.json"}],
        "refs": [],
    }
    if args.session_id:
        manifest["session_id"] = args.session_id
    _atomic_write_json(ws / "coedit.json", manifest)

    sample_hunk: dict = {
        "id": "item-01",
        "title": "示例条目 1",
        "status": "待审阅",
        "source": ["此处为原文示例段落（如已配置 baseline_docx，可改用 anchors: [{\"p\": [1, 2]}]）。"],
        "notes": ["此处放修改依据或编辑评注，默认可在浮动栏位中按需开启。"],
    }
    if schemes:
        sample_hunk["proposals"] = {f"scheme_{i}": [f"{label} 的建议正文示例。"] for i, label in enumerate(schemes, 1)}
    else:
        sample_hunk["proposal"] = ["建议改文示例段落。"]

    _atomic_write_json(ws / "hunks" / "main.json", [sample_hunk])
    print(f"Initialized co-edit workspace at: {ws}")


def cmd_render(args: argparse.Namespace) -> None:
    ws = Path(args.workspace).resolve()
    out_path = Path(args.out).resolve() if args.out else (ws / "review.html")
    assets_dir = ws / "assets"
    html, meta = load_workspace(
        ws,
        assets_dir=assets_dir,
        output_dir=out_path.parent,
        inline_assets=args.inline_assets,
        server_mode=False,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8", newline="\n")
    print(f"Rendered {out_path} ({out_path.stat().st_size:,} bytes, rev={meta['review_revision'][:12]})")


def cmd_serve(args: argparse.Namespace) -> None:
    run_server(
        Path(args.workspace),
        port=args.port,
        default_session_id=args.session_id or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", ""),
        open_browser=args.open,
    )


def main() -> None:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="co-edit", description="Multi-column document co-edit CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Scaffold a new co-edit workspace")
    p_init.add_argument("workspace", help="Workspace directory path")
    p_init.add_argument("--docx", default="", help="Optional baseline .docx path")
    p_init.add_argument("--title", default="", help="Review title")
    p_init.add_argument("--schemes", default="", help="Comma-separated scheme names for multi-scheme comparison")
    p_init.add_argument("--session-id", default="", help="Optional workspace live-push session ID")
    p_init.set_defaults(func=cmd_init)

    p_render = sub.add_parser("render", help="Render standalone offline HTML")
    p_render.add_argument("workspace", help="Workspace directory path")
    p_render.add_argument("--out", default="", help="Output HTML path (default: <workspace>/review.html)")
    p_render.add_argument("--inline-assets", action="store_true", help="Embed images as base64")
    p_render.set_defaults(func=cmd_render)

    p_serve = sub.add_parser("serve", help="Run local co-edit server with auto-save & live-push")
    p_serve.add_argument("workspace", help="Workspace directory path")
    p_serve.add_argument("--port", type=int, default=0, help="Loopback port (0 = auto)")
    p_serve.add_argument("--session-id", default="", help="Pre-fill target live-push session ID")
    p_serve.add_argument("--open", action="store_true", help="Open browser automatically")
    p_serve.set_defaults(func=cmd_serve)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
