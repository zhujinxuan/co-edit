import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch

from co_edit.server import WorkspaceServer, create_server
from tests.test_core_cli import PNG, write_docx
from tests.test_rich_proposals import ReviewMarkup


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def get_config(html: str) -> dict[str, Any]:
    marker = '<script id="coedit-config" type="application/json">'
    return json.loads(html.partition(marker)[2].partition("</script>")[0])


class WorkspaceServerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.first = self.root / "first"
        self.second = self.root / "second"
        for directory, title in ((self.first, "First <review>"), (self.second, "Second review")):
            write_json(directory / "coedit.json", {
                "workspace_id": "review",
                "title": title,
                "groups": [{"id": "main", "file": "sections/revisions.json"}],
            })
            write_json(directory / "sections/revisions.json", [{"id": "intro", "proposal": title}])

    def start(self, *workspaces: str | Path) -> tuple[WorkspaceServer, threading.Thread]:
        server = create_server(workspaces)
        self.port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        return server, thread

    def request(
        self, method: str, path: str, body: object | None = None, *, headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        request_headers = dict(headers or {})
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            if body is not None:
                request_headers["Content-Type"] = "application/json"
            connection.request(method, path, json.dumps(body) if body is not None else None, headers=request_headers)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def events(self, directory: str) -> http.client.HTTPResponse:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        self.addCleanup(connection.close)
        connection.request("GET", f"/w/{directory}/api/events")
        response = connection.getresponse()
        self.addCleanup(response.close)
        self.assertEqual(response.status, 200)
        self.assertIn("text/event-stream", response.headers["Content-Type"])
        self.assertEqual(self.event_frame(response), b": connected\n")
        return response

    def event_frame(self, response: http.client.HTTPResponse) -> bytes:
        lines = []
        while (line := response.readline()) not in (b"", b"\n"):
            lines.append(line)
        return b"".join(lines)

    def expect_reload(self, response: http.client.HTTPResponse) -> None:
        for _ in range(3):
            frame = self.event_frame(response)
            if not frame.startswith(b":"):
                self.assertEqual(frame, b"event: reload\ndata: {}\n")
                return
        self.fail("expected a reload event")

    def test_single_workspace_redirects_to_a_live_page(self) -> None:
        server, _ = self.start(self.first)
        self.assertEqual(server.server_address[0], "127.0.0.1")
        status, headers, _ = self.request("GET", "/")
        self.assertEqual((status, headers["Location"]), (302, "/w/review/"))
        status, headers, initial = self.request("GET", "/w/review/")
        self.assertEqual((status, headers["Cache-Control"]), (200, "no-store"))
        config = get_config(initial.decode())
        self.assertEqual((config["workspace_id"], config["url_prefix"], config["server_mode"]),
                         ("review", "/w/review", True))
        write_json(self.first / "sections/revisions.json", [{"id": "intro", "proposal": "Fresh revision"}])
        status, _, current = self.request("GET", "/w/review/index.html")
        self.assertEqual(status, 200)
        self.assertIn(b"Fresh revision", current)
        self.assertNotEqual(config["review_revision"], get_config(current.decode())["review_revision"])

    def test_launcher_and_named_workspaces_render_independently(self) -> None:
        write_docx(self.second / "baseline.docx")
        manifest = self.second / "coedit.json"
        write_json(manifest, {**json.loads(manifest.read_text(encoding="utf-8")), "baseline_docx": "baseline.docx"})
        self.start(f"north={self.first}", f"south={self.second}")
        status, _, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        html = body.decode()
        links = [attrs.get("href") for attrs in ReviewMarkup(html).attributes("a")]
        self.assertEqual(links, ["/w/north/", "/w/south/"])
        for label in ("First &lt;review&gt;", "Second review", "baseline.docx", "纯文本"):
            self.assertIn(label, html)
        for name in ("north", "south"):
            status, _, body = self.request("GET", f"/w/{name}/")
            self.assertEqual(status, 200)
            self.assertEqual(get_config(body.decode())["workspace_id"], name)
            self.assertEqual(get_config(body.decode())["url_prefix"], f"/w/{name}")
        self.assertEqual(self.request("GET", "/w/unknown/")[0], 404)

    def test_cli_rejects_invalid_and_duplicate_workspace_names(self) -> None:
        for args, reason in (
            ([f"not a slug={self.first}"], "invalid workspace name"),
            ([str(self.first), str(self.second)], "duplicate workspace name"),
            ([str(self.first), f"also-first={self.first}"], "duplicate workspace directory"),
        ):
            with self.subTest(args=args):
                result = subprocess.run(
                    [sys.executable, "-m", "co_edit.cli", "serve", *args], capture_output=True, text=True, timeout=5,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)

    def test_concurrent_page_loads_serve_complete_docx_images(self) -> None:
        write_docx(self.first / "baseline.docx", images=True)
        manifest = self.first / "coedit.json"
        write_json(manifest, {**json.loads(manifest.read_text(encoding="utf-8")), "baseline_docx": "baseline.docx"})
        write_json(self.first / "sections/revisions.json", [{"id": "intro", "anchors": [{"p": [3]}]}])
        self.start(self.first)
        barrier = threading.Barrier(4)

        def load_image() -> tuple[str, bytes]:
            barrier.wait(timeout=3)
            status, _, page = self.request("GET", "/w/review/")
            self.assertEqual(status, 200)
            url = ReviewMarkup(page.decode()).attributes("img")[0]["src"] or ""
            status, _, image = self.request("GET", url)
            self.assertEqual(status, 200)
            return url, image

        with ThreadPoolExecutor(max_workers=4) as pool:
            pending = [pool.submit(load_image) for _ in range(4)]
            images = [result.result() for result in pending]
        self.assertEqual(len({url for url, _ in images}), 1)
        self.assertEqual([data for _, data in images], [PNG] * 4)

    def test_scoped_assets_and_mounts_are_read_only_and_sandboxed(self) -> None:
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'
        for directory in (self.first, self.second):
            external = self.root / f"{directory.name}-external"
            external.mkdir()
            (external / "plot.svg").write_bytes(svg)
            (external / "active.html").write_text("<script>active()</script>", encoding="utf-8")
            manifest = directory / "coedit.json"
            write_json(manifest, {**json.loads(manifest.read_text(encoding="utf-8")),
                                  "asset_mounts": {"charts": f"../{external.name}"}})
            (directory / "assets").mkdir()
            (directory / "assets/local #.png").write_bytes(PNG if directory == self.first else b"other file")
        write_json(self.first / "sections/revisions.json", [{"id": "intro", "proposal": [
            {"type": "figure", "src": "assets/local #.png"},
            {"type": "figure", "src": "mounts/charts/plot.svg"},
        ]}])
        self.start(f"north={self.first}", f"south={self.second}")
        _, _, body = self.request("GET", "/w/north/")
        sources = [attrs.get("src") for attrs in ReviewMarkup(body.decode()).attributes("img")]
        self.assertEqual(sources, ["/w/north/assets/local%20%23.png", "/w/north/mounts/charts/plot.svg"])
        self.assertEqual(self.request("GET", sources[0] or "")[2], PNG)
        self.assertEqual(self.request("GET", "/w/south/assets/local%20%23.png")[2], b"other file")
        status, headers, body = self.request("GET", "/w/north/mounts/charts/plot.svg")
        self.assertEqual((status, headers["Content-Type"], body), (200, "image/svg+xml", svg))
        status, headers, _ = self.request("GET", "/w/north/mounts/charts/active.html")
        self.assertEqual(status, 200)
        self.assertIn("sandbox", headers["Content-Security-Policy"].split(";")[0])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        for path in ("assets/../coedit.json", "assets/%2E%2E/coedit.json", "assets/..%5ccoedit.json",
                     "mounts/charts/%2e%2e/%2e%2e/second/coedit.json", "mounts/unknown/plot.svg",
                     "mounts/charts/missing.svg", "assets/missing.png"):
            self.assertEqual(self.request("GET", f"/w/north/{path}")[0], 404, path)
        self.assertEqual(self.request("POST", "/w/north/mounts/charts/plot.svg", {})[0], 404)

    def test_asset_symlinks_cannot_escape_either_root(self) -> None:
        assets = self.first / "assets"
        assets.mkdir()
        try:
            (assets / "escaped.json").symlink_to(self.second / "coedit.json")
        except OSError as exc:
            self.skipTest(f"symlinks not available: {exc}")
        manifest = self.first / "coedit.json"
        write_json(manifest, {**json.loads(manifest.read_text(encoding="utf-8")), "asset_mounts": {"local": "assets"}})
        self.start(self.first)
        self.assertEqual(self.request("GET", "/w/review/assets/escaped.json")[0], 404)
        self.assertEqual(self.request("GET", "/w/review/mounts/local/escaped.json")[0], 404)

    def test_token_routes_reject_nonlocal_host_and_foreign_browser_origin(self) -> None:
        self.start(self.first)
        for method, route in (("GET", "/api/live-push/sessions"),
                              ("GET", "/w/review/api/live-push/sessions"),
                              ("POST", "/w/review/api/live-push/send"),
                              ("POST", "/w/review/api/state")):
            for headers in ({"Host": f"review.example:{self.port}"}, {"Origin": "http://other.example"},
                            {"Origin": "null"}, {"Origin": "http://127.0.0.1:1"}):
                with self.subTest(route=route, headers=headers):
                    self.assertEqual(self.request(method, route, headers=headers)[0], 403)
        self.assertEqual(self.request("POST", "/w/review/api/live-push/send", {}, headers={
            "Origin": f"http://127.0.0.1:{self.port}",
        })[0], 400)
        self.assertFalse((self.first / "state.json").exists())

    def test_bridge_does_not_follow_hub_redirects_or_return_the_bearer_token(self) -> None:
        token = "test-server-side-secret"
        (self.root / "token").write_text(token, encoding="utf-8")
        redirect = threading.Event()
        redirected = threading.Event()

        class Hub(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                if self.path == "/sessions" and redirect.is_set():
                    self.send_response(302)
                    self.send_header("Location", "/redirected")
                    self.end_headers()
                    return
                if self.path == "/redirected":
                    redirected.set()
                authorization = self.headers.get("Authorization")
                body = json.dumps({"ok": True, "sessions": [{"session_id": authorization}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        hub = ThreadingHTTPServer(("127.0.0.1", 0), Hub)
        worker = threading.Thread(target=hub.serve_forever)
        worker.start()
        self.addCleanup(hub.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(hub.shutdown)
        with patch.dict(os.environ, {"LIVE_PUSH_HOME": str(self.root), "LIVE_PUSH_PORT": str(hub.server_address[1])}):
            self.start(self.first)
            status, _, body = self.request("GET", "/api/live-push/sessions")
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["hub_online"])
            self.assertNotIn(token.encode(), body)
            redirect.set()
            status, _, body = self.request("GET", "/w/review/api/live-push/sessions")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["sessions"], [])
            self.assertFalse(redirected.is_set())

    def test_concurrent_state_requests_read_whole_snapshots_and_do_not_cross_workspaces(self) -> None:
        self.start(f"north={self.first}", f"south={self.second}")
        empty = {"schema": "coedit-state/v1", "items": {}}
        north_path = "/w/north/api/state"
        south_path = "/w/south/api/state"
        self.assertEqual(json.loads(self.request("GET", north_path)[2]), empty)
        states = [{"schema": "coedit-state/v1", "items": {"intro": {"comment": str(idx) * 4000}}}
                  for idx in range(8)]
        self.assertEqual(self.request("POST", south_path, states[0])[0], 200)
        with ThreadPoolExecutor(max_workers=8) as pool:
            writes = [pool.submit(self.request, "POST", north_path, state) for state in states[1:]]
            reads = [pool.submit(self.request, "GET", north_path) for _ in states]
            for write in writes:
                self.assertEqual(write.result()[0], 200)
            for read in reads:
                status, _, body = read.result()
                self.assertEqual(status, 200)
                self.assertIn(json.loads(body), [empty, *states[1:]])
        last = json.loads(self.request("GET", north_path)[2])
        self.assertIn(last, states[1:])
        self.assertEqual(last, json.loads((self.first / "state.json").read_text(encoding="utf-8")))
        self.assertEqual(json.loads(self.request("GET", south_path)[2]), states[0])
        self.assertEqual(self.request("POST", north_path, {"schema": "unversioned", "items": {}})[0], 400)
        self.assertEqual(json.loads(self.request("GET", north_path)[2]), last)

    def test_sse_ignores_state_temp_and_unrelated_files_and_stops_on_shutdown(self) -> None:
        server, thread = self.start(f"north={self.first}", f"south={self.second}")
        north = self.events("north")
        south = self.events("south")
        self.assertEqual(self.request("POST", "/w/north/api/state", {"schema": "coedit-state/v1", "items": {}})[0], 200)
        write_json(self.first / "sections/revisions.json.tmp", [])
        write_json(self.first / "unrelated.json", {})
        write_json(self.second / "sections/revisions.json", [{"id": "intro", "proposal": "Only south changed"}])
        self.expect_reload(south)
        self.assertTrue(self.event_frame(north).startswith(b":"))
        write_json(self.first / "sections/revisions.json", [{"id": "intro", "proposal": "A longer north revision"}])
        self.expect_reload(north)
        self.assertTrue(self.event_frame(south).startswith(b":"))
        write_json(self.first / "replacement.json", [])
        write_json(self.first / "coedit.json", {"groups": [{"id": "main", "file": "replacement.json"}]})
        self.expect_reload(north)
        write_json(self.first / "replacement.json", [{"id": "live manifest change"}])
        self.expect_reload(north)
        server.shutdown()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        for response in (north, south):
            self.assertTrue(all(not line or line.startswith(b":") for line in response.read().splitlines()))
