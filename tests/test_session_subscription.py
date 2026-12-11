import http.client
import json
import os
import tempfile
import threading
import unittest
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from typing import Any
from unittest.mock import patch

from co_edit.live_push import live_push_announce, live_push_sessions
from co_edit.server import WorkspaceServer, create_server
from tests.test_core_cli import ReviewMarkup
from tests.test_workspace_server import write_json


class SessionSubscriptionTests(unittest.TestCase):
    def setUp(self) -> None:
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.token = "server-side-subscription-secret"
        (self.root / "token").write_text(self.token, encoding="utf-8")
        self.requests: Queue[tuple[str, str | None, dict | None]] = Queue()
        self.responses: dict[str, tuple[int, dict]] = {
            "/healthz": (200, {"ok": True, "service": "live-push-hub", "pid": 701}),
            "/sessions": (200, {"sessions": []}),
            "/internal/announce": (202, {"ok": True}),
        }
        requests, responses = self.requests, self.responses

        class Hub(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                pass

            def respond(self, body: dict | None = None) -> None:
                status, payload = responses.get(self.path, (404, {}))
                requests.put((self.path, self.headers.get("Authorization"), body))
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode())

            def do_GET(self) -> None:
                self.respond()

            def do_POST(self) -> None:
                self.respond(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

        hub = ThreadingHTTPServer(("127.0.0.1", 0), Hub)
        worker = threading.Thread(target=hub.serve_forever)
        worker.start()
        self.addCleanup(hub.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(hub.shutdown)
        environ = patch.dict(os.environ, {"LIVE_PUSH_HOME": str(self.root), "LIVE_PUSH_PORT": str(hub.server_port)})
        environ.start()
        self.addCleanup(environ.stop)

    def start(
        self, *workspaces: Path, session_poll_interval: float, default_session_id: str = "",
    ) -> WorkspaceServer:
        server = create_server(
            workspaces, default_session_id=default_session_id, session_poll_interval=session_poll_interval,
        )
        self.port = server.server_port
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(server.shutdown)
        return server

    def get(self, path: str) -> bytes:
        with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)) as connection:
            connection.request("GET", path)
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            return response.read()

    def test_adapter_returns_hub_pid_and_announces_with_server_credentials(self) -> None:
        self.responses["/sessions"] = (200, {"sessions": [
            {"session_id": "known", "harness": "omp", "title": self.token},
        ]})
        snapshot = live_push_sessions()
        self.assertEqual(snapshot, {
            "hub_online": True, "hub_pid": 701,
            "sessions": [{"session_id": "known", "harness": "omp", "title": "[redacted]"}],
        })
        self.assertTrue(live_push_announce("configured", [str(self.root)], str(self.root)))
        self.assertEqual(self.requests.get_nowait(), ("/healthz", None, None))
        self.assertEqual(self.requests.get_nowait(), ("/sessions", f"Bearer {self.token}", None))
        self.assertEqual(self.requests.get_nowait(), ("/internal/announce", f"Bearer {self.token}", {
            "session_id": "configured", "workspace_paths": [str(self.root)], "cwd": str(self.root),
        }))
        self.responses["/internal/announce"] = (503, {"error": self.token})
        self.assertFalse(live_push_announce("configured", [str(self.root)]))

    def test_poller_announces_once_per_configured_id_and_hub_pid(self) -> None:
        first = self.root / "first"
        second = self.root / "second"
        write_json(first / "coedit.json", {"session_id": "configured"})
        write_json(second / "coedit.json", {})
        self.start(first, second, default_session_id="configured", session_poll_interval=0.05)

        def next_announce() -> tuple[str, str | None, dict | None]:
            for _ in range(12):
                request = self.requests.get(timeout=3)
                if request[0] == "/internal/announce":
                    return request
            self.fail("the session poller did not announce the configured session")

        expected = ("/internal/announce", f"Bearer {self.token}", {
            "session_id": "configured", "workspace_paths": [str(first.resolve()), str(second.resolve())],
            "cwd": str(first.resolve()),
        })
        self.assertEqual(next_announce(), expected)
        for _ in range(3):
            self.assertEqual(self.requests.get(timeout=3)[0], "/healthz")
            self.assertEqual(self.requests.get(timeout=3)[0], "/sessions")
        self.responses["/healthz"] = (200, {"ok": True, "service": "live-push-hub", "pid": 702})
        self.assertEqual(next_announce(), expected)
        for _ in range(3):
            self.assertEqual(self.requests.get(timeout=3)[0], "/healthz")
            self.assertEqual(self.requests.get(timeout=3)[0], "/sessions")

    def test_session_routes_share_cache_until_an_explicit_refresh(self) -> None:
        workspace = self.root / "review"
        write_json(workspace / "coedit.json", {})
        self.start(workspace, session_poll_interval=60)
        root = "/api/live-push/sessions"
        mounted = "/w/review/api/live-push/sessions"

        def get(path: str) -> dict:
            return json.loads(self.get(path))

        initial = get(root)
        epoch = initial["sessions_epoch"]
        self.assertTrue(epoch)
        self.assertEqual(initial, {
            "hub_online": True, "hub_pid": 701, "sessions": [], "sessions_epoch": epoch, "sessions_version": 1,
        })
        self.assertEqual(self.requests.get_nowait()[0], "/healthz")
        self.assertEqual(self.requests.get_nowait()[0], "/sessions")
        online = {"session_id": "verified", "harness": "antigravity"}
        self.responses["/sessions"] = (200, {"sessions": [online]})
        self.assertEqual(get(mounted), initial)
        self.assertTrue(self.requests.empty())

        refreshed = {**initial, "sessions": [online], "sessions_version": 2}
        self.assertEqual(get(f"{mounted}?refresh=1"), refreshed)
        self.assertEqual(self.requests.get_nowait()[0], "/healthz")
        self.assertEqual(self.requests.get_nowait()[0], "/sessions")
        self.assertEqual(get(root), refreshed)
        self.assertTrue(self.requests.empty())

    def test_new_server_instance_starts_a_distinct_session_epoch(self) -> None:
        workspace = self.root / "review"
        write_json(workspace / "coedit.json", {})
        path = "/api/live-push/sessions"
        self.start(workspace, session_poll_interval=60)
        before = json.loads(self.get(path))

        self.start(workspace, session_poll_interval=60)
        after = json.loads(self.get(path))
        self.assertNotEqual(after["sessions_epoch"], before["sessions_epoch"])
        self.assertEqual(after["sessions_version"], 1)

    def test_sse_sends_initial_and_changed_snapshots_to_all_open_tabs(self) -> None:
        workspace = self.root / "review"
        write_json(workspace / "coedit.json", {})
        self.start(workspace, session_poll_interval=0.05)

        def connect() -> http.client.HTTPResponse:
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
            self.addCleanup(connection.close)
            connection.request("GET", "/w/review/api/events")
            response = connection.getresponse()
            self.addCleanup(response.close)
            self.assertEqual(response.status, 200)
            self.assertIn("text/event-stream", response.headers["Content-Type"])
            return response

        def next_snapshot(response: http.client.HTTPResponse) -> dict:
            for _ in range(4):
                line = response.readline()
                if line.startswith(b":"):
                    self.assertEqual(response.readline(), b"\n")
                    continue
                self.assertEqual(line, b"event: sessions\n")
                data = response.readline()
                self.assertTrue(data.startswith(b"data: "))
                self.assertEqual(response.readline(), b"\n")
                return json.loads(data.removeprefix(b"data: "))
            self.fail("no session update was received on the open event stream")

        tabs = (connect(), connect())
        initial = json.loads(self.get("/api/live-push/sessions"))
        self.assertEqual(initial["sessions_version"], 1)
        for tab in tabs:
            self.assertEqual(next_snapshot(tab), initial)
            self.assertEqual(tab.readline(), b"event: workspace\n")
            data = tab.readline()
            self.assertTrue(data.startswith(b"data: "))
            self.assertEqual(json.loads(data.removeprefix(b"data: "))["hunk_hashes"], {})
            self.assertEqual(tab.readline(), b"\n")
        online = {"session_id": "verified", "harness": "antigravity"}
        self.responses["/sessions"] = (200, {"sessions": [online]})
        for tab in tabs:
            self.assertEqual(next_snapshot(tab), {**initial, "sessions": [online], "sessions_version": 2})
        self.responses["/healthz"] = (200, {"ok": True, "service": "live-push-hub", "pid": 702})
        for tab in tabs:
            self.assertEqual(
                next_snapshot(tab), {**initial, "hub_pid": 702, "sessions": [online], "sessions_version": 3}
            )
        self.responses["/healthz"] = (503, {})
        for tab in tabs:
            self.assertEqual(next_snapshot(tab), {
                **initial, "hub_online": False, "hub_pid": None, "sessions_version": 4,
            })

    def test_page_shows_configured_target_before_and_after_verification(self) -> None:
        workspace = self.root / "review"
        write_json(workspace / "coedit.json", {"session_id": "configured-123456789"})
        write_json(workspace / "hunks/main.json", [{"id": "intro", "proposal": "Proposed opening"}])
        self.start(workspace, session_poll_interval=60)
        page = self.get("/w/review/").decode()
        markup = ReviewMarkup(page)
        [configured] = [attrs for attrs in markup.attributes("option") if "configured-" in (attrs.get("value") or "")]
        self.assertEqual(json.loads(configured["value"] or ""), {"session_id": "configured-123456789"})
        self.assertIn("当前配置会话 (configured-1 · 待校验，推送时按需验证)", page)
        [refresh] = [attrs for attrs in markup.attributes("button") if attrs.get("id") == "push-refresh"]
        self.assertEqual(refresh["title"], "立即刷新会话列表")
        self.assertIn('aria-label="立即刷新会话列表">↻</button>', page)

        verified = {"session_id": "configured-123456789", "harness": "antigravity", "title": "Review"}
        self.responses["/sessions"] = (200, {"sessions": [verified]})
        self.get("/w/review/api/live-push/sessions?refresh=1")
        page = self.get("/w/review/").decode()
        [configured] = [
            attrs for attrs in ReviewMarkup(page).attributes("option") if "configured-" in (attrs.get("value") or "")
        ]
        self.assertEqual(json.loads(configured["value"] or ""), {
            "session_id": "configured-123456789", "harness": "antigravity",
        })
        self.assertIn("[antigravity] Review · 已验证在线", page)
        self.assertNotIn("当前配置会话 (configured-1 · 待校验，推送时按需验证)", page)