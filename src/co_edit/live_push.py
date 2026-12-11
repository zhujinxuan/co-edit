"""Server-side bridge to the local live-push Hub."""

from __future__ import annotations

import json
import os
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from typing import Any


def _live_push_config() -> tuple[int, str]:
    home = Path(os.environ.get("LIVE_PUSH_HOME") or (Path.home() / ".live-push"))
    port = int(os.environ.get("LIVE_PUSH_PORT") or "17321")
    if not 0 < port <= 65535:
        raise ValueError("invalid live-push port")
    try:
        token = (home / "token").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        token = ""
    return port, token


def _redact_token(value: Any, token: str) -> Any:
    if isinstance(value, str):
        return value.replace(token, "[redacted]")
    if isinstance(value, list):
        return [_redact_token(item, token) for item in value]
    if isinstance(value, dict):
        return {_redact_token(key, token): _redact_token(item, token) for key, item in value.items()}
    return value


def _hub_json(
    port: int, route: str, *, timeout: float, token: str = "", payload: dict | None = None,
) -> tuple[int, dict]:
    # A direct connection keeps the credential out of environment proxies and redirects.
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        if payload is None:
            connection.request("GET", route, headers=headers)
        else:
            headers["Content-Type"] = "application/json"
            connection.request("POST", route, json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers)
        response = connection.getresponse()
        if 300 <= response.status < 400:
            raise ValueError("unexpected live-push redirect")
        data = json.loads(response.read())
        if not isinstance(data, dict):
            raise ValueError("expected live-push response object")
        return response.status, _redact_token(data, token) if token else data
    finally:
        connection.close()


def live_push_sessions() -> dict:
    try:
        port, token = _live_push_config()
        status, health = _hub_json(port, "/healthz", timeout=1.5)
        if status != 200 or not health.get("ok"):
            return {"hub_online": False, "sessions": []}
    except (OSError, ValueError, HTTPException, RecursionError):
        return {"hub_online": False, "sessions": []}

    if not token:
        return {"hub_online": True, "sessions": [], "warning": "missing ~/.live-push/token"}
    try:
        status, data = _hub_json(port, "/sessions", timeout=2.0, token=token)
        if status == 200 and isinstance(data.get("sessions"), list):
            return {"hub_online": True, "sessions": data["sessions"]}
    except (OSError, ValueError, HTTPException, RecursionError):
        pass
    return {"hub_online": True, "sessions": [], "error": "无法读取 live-push 会话"}


def live_push_send(session_id: str, message: str, title: str, harness: str | None = None) -> tuple[int, dict]:
    try:
        port, token = _live_push_config()
    except ValueError:
        return 503, {"ok": False, "error": "live-push 端口配置错误"}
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
    try:
        return _hub_json(port, "/send", timeout=12.0, token=token, payload=payload)
    except (OSError, ValueError, HTTPException, RecursionError):
        return 502, {"ok": False, "error": "live-push Hub 不可达或响应无效"}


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
