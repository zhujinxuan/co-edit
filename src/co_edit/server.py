"""Loopback HTTP transport for named draft workspaces."""

from __future__ import annotations

import json
import mimetypes
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from shutil import copyfileobj
from threading import Event, Lock, Thread
from time import monotonic
from typing import Any
from urllib.parse import parse_qs, unquote, unquote_plus
from uuid import uuid4
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from . import live_push
from .assets import normalize_asset_mounts, resolve_asset_reference
from .ui_template import render_launcher
from .workspace import (
    DEFAULT_CONTEXT_COUNT,
    FileStamp,
    WorkspaceSnapshot,
    atomic_write_json,
    checked_workspace_slug,
    configured_session_id,
    file_stamp,
    group_file_path,
    load_workspace_snapshot,
    manifest_path,
    manifest_workspace_slug,
    read_json,
    read_manifest,
    render_workspace,
    workspace_groups,
)

_STATE_SCHEMA = "coedit-state/v1"
_MAX_CONTEXT_COUNT = 20
_WORKSPACE_READ_ERRORS = (
    OSError, ValueError, KeyError, TypeError, AttributeError, BadZipFile, ParseError, RuntimeError,
)


_STATE_TEXT_FIELDS = (
    "status", "choice", "comment", "pushed_at", "pushed_hunk_hash", "pushed_comment", "ack_hunk_hash",
)

_ARCHIVE_TEXT_FIELDS = ("status", "choice", "comment", "pushed_at", "pushed_hunk_hash", "pushed_comment")
_InputStamps = tuple[tuple[FileStamp, ...], tuple[FileStamp | None, ...]]


@dataclass(frozen=True)
class _ReviewVersion:
    inputs: _InputStamps
    snapshot: WorkspaceSnapshot | None
    event: dict
    error: str = ""


def _valid_state(payload: object) -> bool:
    if not isinstance(payload, dict) or payload.get("schema") != _STATE_SCHEMA:
        return False
    items = payload.get("items")
    return isinstance(items, dict) and all(
        isinstance(row, dict)
        and all(isinstance(row.get(key, ""), str) for key in _STATE_TEXT_FIELDS)
        and ("pushed_round" not in row or type(row["pushed_round"]) is int)
        for row in items.values()
    )


@dataclass
class WorkspaceMount:
    """One URL namespace and its corresponding on-disk draft."""

    name: str
    directory: Path
    _state_lock: Lock = field(default_factory=Lock, init=False, repr=False, compare=False)
    _snapshot_lock: Lock = field(default_factory=Lock, init=False, repr=False, compare=False)
    _review: _ReviewVersion | None = field(default=None, init=False, repr=False, compare=False)
    _figure_refs: tuple[str, ...] = field(default=(), init=False, repr=False, compare=False)

    @property
    def url_prefix(self) -> str:
        return f"/w/{self.name}"

    @property
    def assets_dir(self) -> Path:
        return self.directory / "assets"

    @property
    def state_path(self) -> Path:
        return self.directory / "state.json"

    def render(
        self, default_session_id: str = "", *, session_rows: list[dict[str, str]] | None = None,
    ) -> tuple[str, dict]:
        return render_workspace(
            self.snapshot(), self.directory, server_mode=True, default_session_id=default_session_id,
            session_rows=session_rows, url_prefix=self.url_prefix,
        )

    def snapshot(self) -> WorkspaceSnapshot:
        version = self._review_version()
        if version.snapshot is None:
            raise ValueError(version.error)
        return version.snapshot

    def _review_version(self) -> _ReviewVersion:
        with self._snapshot_lock:
            inputs = self._input_stamps()
            if self._review is not None and self._review.inputs == inputs:
                return self._review
            figure_inputs: dict[str, FileStamp | None] = {}
            try:
                snapshot = load_workspace_snapshot(
                    self.directory,
                    assets_dir=self.assets_dir,
                    assets_url_prefix=f"{self.url_prefix}/assets",
                    mounts_url_prefix=f"{self.url_prefix}/mounts",
                    server_mode=True,
                    workspace_name=self.name,
                    figure_inputs=figure_inputs,
                )
            except _WORKSPACE_READ_ERRORS as exc:
                version = _ReviewVersion((inputs[0], tuple(figure_inputs.values())), None, {}, str(exc))
            else:
                event = {
                    "review_revision": snapshot.review_revision,
                    "structural_fingerprint": snapshot.structural_fingerprint,
                    "hunk_hashes": snapshot.hunk_hashes,
                }
                version = _ReviewVersion((inputs[0], tuple(figure_inputs.values())), snapshot, event)
            # The parser recorded each figure before reading its bytes. A later request will
            # miss this cache if a file changed during the load, including a newly discovered figure.
            self._figure_refs = tuple(figure_inputs)
            self._review = version
            return version

    def read_state(self) -> dict:
        # On Windows the destination cannot be replaced while our own reader has it open.
        with self._state_lock:
            return self._read_state()

    def _read_state(self) -> dict:
        try:
            state = read_json(self.state_path)
        except FileNotFoundError:
            return {"schema": _STATE_SCHEMA, "items": {}}
        if not _valid_state(state):
            raise ValueError("state.json must contain coedit-state/v1 review items")
        return state

    def write_state(self, payload: dict) -> None:
        with self._state_lock:
            atomic_write_json(self.state_path, payload)

    def _archive_comment(self, hunk_id: str, hunk_hash: str, expected: dict) -> bool:
        with self._state_lock:
            hunk = self.snapshot().hunks.get(hunk_id)
            if (hunk is None or hunk["hunk_hash"] != hunk_hash
                    or (hunk_hash == expected["pushed_hunk_hash"] and hunk["round"] <= expected["pushed_round"])):
                return False
            state = self._read_state()
            row = state["items"].get(hunk_id)
            if row is None:
                return False
            cleared = {"comment": "", "status": "pending" if expected["status"] == "revise" else expected["status"]}
            if any(row.get(key, "") != value for key, value in expected.items()):
                # A second tab can reconcile the same receipt without touching the persisted state.
                archived = {**expected, **cleared}
                return all(row.get(key, "") == value for key, value in archived.items())
            row.update(cleared)
            state["updated_at"] = datetime.now(timezone.utc).isoformat()
            atomic_write_json(self.state_path, state)
            return True

    def _input_stamps(self) -> _InputStamps:
        paths = {manifest_path(self.directory)}
        mounts: dict[str, Path] = {}
        try:
            manifest = read_manifest(self.directory)
            if self._figure_refs:
                mounts = normalize_asset_mounts(self.directory, manifest.get("asset_mounts"))
            for key in ("baseline_docx", "history_file"):
                if isinstance(name := manifest.get(key), str) and name:
                    paths.add(self.directory / name)
            for group in workspace_groups(self.directory, manifest):
                try:
                    path = group_file_path(self.directory, group)
                except (KeyError, OSError, ValueError, TypeError):
                    continue
                if path is not None:
                    paths.add(path)
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
            # The manifest itself is still tracked while an editor is replacing or fixing it.
            pass
        files = tuple(
            stamp for path in sorted(paths)
            if path.name != "state.json" and not path.name.endswith((".tmp", ".tmp.json"))
            and (stamp := file_stamp(path)) is not None
        )
        figures = tuple(
            file_stamp(resolve_asset_reference(ref, assets_dir=self.assets_dir, asset_mounts=mounts))
            for ref in self._figure_refs
        )
        return files, figures


def _mount_workspaces(workspaces: Sequence[str | Path]) -> dict[str, WorkspaceMount]:
    mounts: dict[str, WorkspaceMount] = {}
    directories: set[Path] = set()
    for argument in workspaces:
        path = argument
        name = ""
        if isinstance(argument, str):
            prefix, separator, suffix = argument.partition("=")
            if separator:
                name = checked_workspace_slug(prefix)
                if not suffix:
                    raise ValueError(f"missing directory for workspace {name!r}")
                path = suffix
        directory = Path(path).resolve()
        manifest = read_manifest(directory)
        name = name or manifest_workspace_slug(directory, manifest)
        if name in mounts:
            raise ValueError(f"duplicate workspace name {name!r}")
        if directory in directories:
            raise ValueError(f"duplicate workspace directory: {directory}")
        mounts[name] = WorkspaceMount(name, directory)
        directories.add(directory)
    if not mounts:
        raise ValueError("at least one workspace is required")
    return mounts


class WorkspaceServer(ThreadingHTTPServer):
    """HTTP server with one Hub poller shared by all mounts and SSE streams."""

    daemon_threads = False

    def __init__(
        self, mounts: dict[str, WorkspaceMount], port: int, default_session_id: str, session_poll_interval: float,
    ):
        self.mounts = mounts
        self.default_session_id = default_session_id
        self.stopping = Event()
        self._sessions_lock = Lock()
        self._session_probe_lock = Lock()
        self._sessions: tuple[int, dict] | None = None
        self._sessions_epoch = uuid4().hex
        self._announced_keys: set[tuple[str, int]] = set()
        super().__init__(("127.0.0.1", port), WorkspaceRequestHandler)
        self._session_poller = Thread(
            target=self._poll_sessions, args=(session_poll_interval,), name="co-edit Hub poller", daemon=True,
        )
        self._session_poller.start()

    def _cached_sessions(self) -> tuple[int, dict] | None:
        with self._sessions_lock:
            return self._sessions

    def session_snapshot(self, *, refresh: bool = False) -> tuple[int, dict]:
        if not refresh and (cached := self._cached_sessions()) is not None:
            return cached
        # Serialize Hub probes, but let readers continue using the previous snapshot during a probe.
        with self._session_probe_lock:
            if not refresh and (cached := self._cached_sessions()) is not None:
                return cached
            snapshot = live_push.live_push_sessions()
            with self._sessions_lock:
                current = self._sessions
                if current is None or snapshot != current[1]:
                    current = (1 if current is None else current[0] + 1, snapshot)
                    self._sessions = current
                return current

    def _session_payload(self, version: int, snapshot: dict) -> dict:
        return {**snapshot, "sessions_epoch": self._sessions_epoch, "sessions_version": version}

    def _poll_sessions(self, interval: float) -> None:
        refresh = False
        while not self.stopping.is_set():
            _, snapshot = self.session_snapshot(refresh=refresh)
            self._announce_missing_sessions(snapshot)
            if self.stopping.wait(interval):
                return
            refresh = True

    def _announce_missing_sessions(self, snapshot: dict) -> None:
        pid = snapshot["hub_pid"]
        if not snapshot["hub_online"] or pid is None or snapshot.get("warning") or snapshot.get("error"):
            return
        active = {session["session_id"] for session in snapshot["sessions"]}
        missing: dict[str, list[str]] = {}
        for mount in self.mounts.values():
            try:
                manifest = read_manifest(mount.directory)
            except (OSError, ValueError, RecursionError):
                continue
            session_id = configured_session_id(manifest, self.default_session_id)
            if session_id and session_id not in active and (session_id, pid) not in self._announced_keys:
                missing.setdefault(session_id, []).append(str(mount.directory))
        for session_id, paths in missing.items():
            if self.stopping.is_set():
                return
            self._announced_keys.add((session_id, pid))
            live_push.live_push_announce(session_id, paths, cwd=paths[0])

    def shutdown(self) -> None:
        self.stopping.set()
        super().shutdown()
        self._session_poller.join()

    def server_close(self) -> None:
        self.stopping.set()
        self._session_poller.join()
        super().server_close()


def create_server(
    workspaces: Sequence[str | Path], *, port: int = 0, default_session_id: str = "",
    session_poll_interval: float = 4.0,
) -> WorkspaceServer:
    """Bind a loopback server without starting its request loop.

    Run serve_forever in a separate thread to later call shutdown, then server_close.
    Workspaces take the same directory or name=directory syntax as the CLI.
    """
    return WorkspaceServer(_mount_workspaces(workspaces), port, default_session_id, session_poll_interval)


class WorkspaceRequestHandler(BaseHTTPRequestHandler):
    server: WorkspaceServer
    timeout = 5.0

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def _local_request(self) -> bool:
        # The bind address alone does not stop a browser from using a DNS-rebound Host.
        hosts = self.headers.get_all("Host") or []
        port = self.server.server_address[1]
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            allowed.update(("127.0.0.1", "localhost"))
        if len(hosts) == 1 and (host := hosts[0].lower()) in allowed:
            origins = self.headers.get_all("Origin") or []
            if not origins or (len(origins) == 1 and origins[0].lower() == f"http://{host}"):
                return True
        self.send_error(403, "Loopback Host and same-origin requests only")
        return False

    def _workspace_route(self, path: str) -> tuple[WorkspaceMount | None, str]:
        if path.startswith("/w/"):
            name, slash, route = path[3:].partition("/")
            if slash:
                return self.server.mounts.get(name), route
        return None, ""

    def _send(self, code: int, content_type: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, body: dict) -> None:
        self._send(code, "application/json; charset=utf-8", json.dumps(body, ensure_ascii=False).encode("utf-8"))

    def _send_html(self, html: str) -> None:
        self._send(200, "text/html; charset=utf-8", html.encode("utf-8"))

    def _launcher(self) -> None:
        if len(self.server.mounts) == 1:
            mount = next(iter(self.server.mounts.values()))
            self.send_response(302)
            self.send_header("Location", f"{mount.url_prefix}/")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        entries = []
        for mount in self.server.mounts.values():
            try:
                manifest = read_manifest(mount.directory)
            except (OSError, ValueError):
                # Keep the other drafts accessible while this draft is being edited.
                manifest = {}
            title = str(manifest.get("title") or mount.name)
            source = Path(str(manifest.get("baseline_docx") or "")).name
            entries.append((mount.url_prefix + "/", title, source))
        self._send_html(render_launcher(entries))

    def _send_asset(self, mount: WorkspaceMount, route: str) -> None:
        try:
            reference = unquote(route, errors="strict")
            mounts = {}
            if route.startswith("mounts/"):
                manifest = read_manifest(mount.directory)
                mounts = normalize_asset_mounts(mount.directory, manifest.get("asset_mounts"))
            target = resolve_asset_reference(reference, assets_dir=mount.assets_dir, asset_mounts=mounts)
            if target is None:
                self.send_error(404)
                return
            stream = target.open("rb")
        except (OSError, RuntimeError, ValueError):
            self.send_error(404)
            return
        with stream:
            length = os.fstat(stream.fileno()).st_size
            content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            # Content may also be opened as a top-level document rather than as an <img>.
            self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            copyfileobj(stream, self.wfile)

    def _send_context(self, mount: WorkspaceMount) -> None:
        try:
            query = parse_qs(self.path.partition("?")[2], keep_blank_values=True, max_num_fields=8)
            if any(len(values) != 1 for values in query.values()):
                raise ValueError("context parameters must appear once")
            direction = query.get("direction", [""])[0]
            if direction not in ("before", "after"):
                raise ValueError("direction must be before or after")
            anchor_index = int(query.get("anchor_index", [""])[0])
            count = int(query.get("count", [str(DEFAULT_CONTEXT_COUNT)])[0])
            if anchor_index < 1 or not 1 <= count <= _MAX_CONTEXT_COUNT:
                raise ValueError(f"anchor_index must be positive and count must be between 1 and {_MAX_CONTEXT_COUNT}")
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return
        try:
            context = mount.snapshot().context_window(direction, anchor_index, count)
        except IndexError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except (OSError, ValueError, KeyError, TypeError, BadZipFile, ParseError) as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})
        else:
            self._send_json(200, context)

    def _send_hunks(self, mount: WorkspaceMount) -> None:
        try:
            raw_query = self.path.partition("?")[2]
            query = parse_qs(raw_query, keep_blank_values=True, max_num_fields=8)
            raw_ids = [raw for key, _, raw in (field.partition("=") for field in raw_query.split("&"))
                       if unquote_plus(key) == "ids"]
            ids = [unquote_plus(part) for part in raw_ids[0].split(",")] if len(raw_ids) == 1 else []
            if not ids or any(not hunk_id.strip() for hunk_id in ids):
                raise ValueError("ids must be a comma-separated list of non-empty hunk IDs")
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return
        try:
            snapshot = mount.snapshot()
            if "structure" in query and query["structure"] != [snapshot.structural_fingerprint]:
                self._send_json(409, {"ok": False, "error": "workspace structure changed"})
                return
            # A literal comma delimits IDs; also accept clients encoding an entire CSV value.
            if len(ids) == 1 and ids[0] not in snapshot.hunks and "," in ids[0]:
                ids = ids[0].split(",")
                if any(not hunk_id.strip() for hunk_id in ids):
                    self._send_json(400, {"ok": False, "error": "ids must not contain empty hunk IDs"})
                    return
            if unknown := next((hunk_id for hunk_id in ids if hunk_id not in snapshot.hunks), None):
                self._send_json(404, {"ok": False, "error": f"unknown hunk ID: {unknown}"})
                return
            hunks = {hunk_id: snapshot.hunk_payload(hunk_id) for hunk_id in dict.fromkeys(ids)}
        except _WORKSPACE_READ_ERRORS as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})
        else:
            self._send_json(200, {"review_revision": snapshot.review_revision, "hunks": hunks})

    def _send_event(self, name: str, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False)
        self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode())

    def _events(self, mount: WorkspaceMount) -> None:
        reload_payload = {"reason": "structure"}
        sessions_version, snapshot = self.server.session_snapshot()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(b": connected\n\n")
            self._send_event("sessions", self.server._session_payload(sessions_version, snapshot))
            review = mount._review_version()
            # Every connection, including a reconnect, reconciles with the page's rendered hashes.
            if review.snapshot is None:
                self._send_event("reload", reload_payload)
            else:
                self._send_event("workspace", review.event)
            last_send = monotonic()
            while not self.server.stopping.wait(0.25):
                now = monotonic()
                version, snapshot = self.server.session_snapshot()
                if version != sessions_version:
                    self._send_event("sessions", self.server._session_payload(version, snapshot))
                    sessions_version = version
                    last_send = now
                updated = mount._review_version()
                if updated is not review:
                    if (updated.snapshot is None or review.snapshot is None
                            or updated.snapshot.structural_fingerprint != review.snapshot.structural_fingerprint):
                        self._send_event("reload", reload_payload)
                        last_send = now
                    else:
                        previous_hashes = review.event["hunk_hashes"]
                        changed = [hunk_id for hunk_id, hunk_hash in updated.event["hunk_hashes"].items()
                                   if previous_hashes.get(hunk_id) != hunk_hash]
                        if changed:
                            self._send_event("hunks_updated", {
                                "hunk_ids": changed, "review_revision": updated.snapshot.review_revision,
                            })
                            last_send = now
                    review = updated
                if now - last_send >= 1:
                    self.wfile.write(b": keep-alive\n\n")
                    last_send = now
        except OSError:
            # Disconnected or non-reading EventSource client.
            return

    def _send_sessions(self) -> None:
        refresh = parse_qs(self.path.partition("?")[2]).get("refresh") == ["1"]
        version, snapshot = self.server.session_snapshot(refresh=refresh)
        self._send_json(200, self.server._session_payload(version, snapshot))

    def do_GET(self) -> None:
        if not self._local_request():
            return
        path = self.path.partition("?")[0]
        if path == "/":
            self._launcher()
            return
        if path == "/api/live-push/sessions":
            self._send_sessions()
            return
        mount, route = self._workspace_route(path)
        if mount is None:
            self.send_error(404)
        else:
            self._get_workspace(mount, route)

    def _get_workspace(self, mount: WorkspaceMount, route: str) -> None:
        if route in ("", "index.html"):
            try:
                cached = self.server._cached_sessions()
                html, _ = mount.render(
                    self.server.default_session_id, session_rows=cached[1]["sessions"] if cached else None,
                )
            except (OSError, ValueError, KeyError, TypeError, BadZipFile, ParseError) as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            else:
                self._send_html(html)
        elif route.startswith(("assets/", "mounts/")):
            self._send_asset(mount, route)
        elif route == "api/context":
            self._send_context(mount)
        elif route == "api/hunks":
            self._send_hunks(mount)
        elif route == "api/state":
            try:
                state = mount.read_state()
            except (OSError, ValueError) as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            else:
                self._send_json(200, state)
        elif route == "api/events":
            self._events(mount)
        elif route == "api/live-push/sessions":
            self._send_sessions()
        else:
            self.send_error(404)

    def _read_payload(self) -> dict | None:
        if self.headers.get_content_type() != "application/json":
            self._send_json(415, {"ok": False, "error": "application/json required"})
            return None
        try:
            length = int(self.headers.get("Content-Length", ""))
            if length <= 0:
                raise ValueError("expected a body")
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError("incomplete request body")
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError("expected a JSON object")
        except (OSError, ValueError, OverflowError, RecursionError):
            self._send_json(400, {"ok": False, "error": "invalid JSON object"})
            return None
        return payload

    def _save_state(self, mount: WorkspaceMount, payload: dict) -> None:
        if not _valid_state(payload):
            self._send_json(400, {"ok": False, "error": "expected coedit-state/v1 with review items"})
            return
        try:
            mount.write_state(payload)
        except ValueError:
            self._send_json(400, {"ok": False, "error": "unsupported JSON value in review state"})
        except OSError as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})
        else:
            self._send_json(200, {"ok": True, "path": str(mount.state_path)})

    def _archive_review_comment(self, mount: WorkspaceMount, payload: dict) -> None:
        hunk_id, hunk_hash, expected = payload.get("hunk_id"), payload.get("hunk_hash"), payload.get("expected")
        if (not isinstance(hunk_id, str) or not hunk_id.strip()
                or not isinstance(hunk_hash, str) or not hunk_hash
                or not isinstance(expected, dict)
                or any(not isinstance(expected.get(key), str) for key in _ARCHIVE_TEXT_FIELDS)
                or not isinstance(expected.get("ack_hunk_hash", ""), str)
                or type(expected.get("pushed_round")) is not int
                or not expected["pushed_at"] or not expected["pushed_hunk_hash"]
                or not expected["comment"].strip() or expected["comment"] != expected["pushed_comment"]):
            self._send_json(400, {"ok": False, "error": "expected a hunk version and matching pushed review"})
            return
        fields = {key: expected[key] for key in (*_ARCHIVE_TEXT_FIELDS, "pushed_round")}
        fields["ack_hunk_hash"] = expected.get("ack_hunk_hash", "")
        try:
            archived = mount._archive_comment(hunk_id, hunk_hash, fields)
        except (OSError, ValueError, RecursionError) as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})
        else:
            self._send_json(200, {"ok": True, "archived": archived})

    def _send_review(self, mount: WorkspaceMount, payload: dict) -> None:
        session_id = payload.get("session_id")
        if not isinstance(session_id, str) or not session_id.strip():
            self._send_json(400, {"ok": False, "error": "session_id is required"})
            return
        hunk_id = payload.get("hunk_id")
        if not isinstance(hunk_id, str) or not hunk_id.strip():
            self._send_json(400, {"ok": False, "error": "hunk_id is required"})
            return
        harness = payload.get("harness")
        if harness is not None and harness not in live_push.HUB_HARNESSES:
            self._send_json(400, {"ok": False, "error": "unsupported live-push harness"})
            return
        try:
            snapshot = mount.snapshot()
            hunk = snapshot.hunks.get(hunk_id)
            if hunk is None:
                self._send_json(404, {"ok": False, "error": "找不到目标 hunk"})
                return
            review = mount.read_state()["items"].get(hunk_id, {})
            message = live_push.format_hunk_push_message(mount.directory, mount.state_path, snapshot, hunk_id, review)
            code, response = live_push.live_push_send(
                session_id=session_id.strip(),
                message=message,
                title=f"co-edit: {snapshot.title}",
                harness=harness,
            )
        except (OSError, ValueError, KeyError, TypeError, BadZipFile, ParseError, RecursionError):
            self._send_json(500, {"ok": False, "error": "无法读取工作区或已保存的审阅状态，未推送"})
            return
        if code == 200:
            response.update(
                hunk_id=hunk_id,
                pushed_at=datetime.now(timezone.utc).isoformat(),
                pushed_hunk_hash=hunk["hunk_hash"],
                pushed_round=hunk["round"],
                pushed_comment=review.get("comment", ""),
            )
        self._send_json(code, response)

    def do_POST(self) -> None:
        if not self._local_request():
            return
        mount, route = self._workspace_route(self.path.partition("?")[0])
        if mount is None or route not in ("api/state", "api/state/archive", "api/live-push/send"):
            self.send_error(404)
            return
        payload = self._read_payload()
        if payload is not None:
            if route == "api/state":
                self._save_state(mount, payload)
            elif route == "api/state/archive":
                self._archive_review_comment(mount, payload)
            else:
                self._send_review(mount, payload)
