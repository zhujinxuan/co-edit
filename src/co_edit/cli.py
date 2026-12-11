"""co-edit CLI: multi-column document review renderer & local live-push server.

Zero external dependencies (Python 3.10+ stdlib).
"""

from __future__ import annotations

import argparse
import io
import sys
import threading
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from .server import create_server
from .workspace import atomic_write_json, default_workspace_slug, load_workspace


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
        "workspace_id": default_workspace_slug(ws),
        "title": args.title or ws.name,
        "intro": "在右下角「栏位控制」浮动面板中可随时开关原文、编辑评注或各对比方案栏位。",
        "baseline_docx": args.docx or "",
        "columns": columns,
        "groups": [{"id": "main", "title": "正文修订", "file": "hunks/main.json"}],
        "refs": [],
    }
    if args.session_id:
        manifest["session_id"] = args.session_id
    atomic_write_json(ws / "coedit.json", manifest)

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

    atomic_write_json(ws / "hunks" / "main.json", [sample_hunk])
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


def run_server(workspaces: Sequence[str | Path], port: int, default_session_id: str, open_browser: bool) -> None:
    with create_server(workspaces, port=port, default_session_id=default_session_id) as server:
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        print(f"co-edit server running: {url}", flush=True)
        if open_browser:
            timer = threading.Timer(0.3, webbrowser.open, args=(url,))
            timer.daemon = True
            timer.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nco-edit server stopped.", flush=True)


def cmd_serve(args: argparse.Namespace) -> None:
    try:
        run_server(
            args.workspace,
            port=args.port,
            default_session_id=args.session_id,
            open_browser=args.open,
        )
    except (OSError, ValueError) as exc:
        raise SystemExit(f"co-edit serve: {exc}") from None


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
    p_serve.add_argument("workspace", nargs="+", help="Workspace directory, optionally named: name=path")
    p_serve.add_argument("--port", type=int, default=0, help="Loopback port (0 = auto)")
    p_serve.add_argument("--session-id", default="", help="Pre-fill target live-push session ID")
    p_serve.add_argument("--open", action="store_true", help="Open browser automatically")
    p_serve.set_defaults(func=cmd_serve)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
