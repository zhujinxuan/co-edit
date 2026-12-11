import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from typing import Any
from unittest.mock import patch

from co_edit.server import WorkspaceServer, create_server
from co_edit.workspace import atomic_write_json
from tests.test_core_cli import PNG, ReviewMarkup, write_docx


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

    def start(
        self, *workspaces: str | Path, default_session_id: str = "",
    ) -> tuple[WorkspaceServer, threading.Thread]:
        server = create_server(workspaces, default_session_id=default_session_id, session_poll_interval=60)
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

    def events(self, directory: str, *, initial_workspace: bool = True) -> http.client.HTTPResponse:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        self.addCleanup(connection.close)
        connection.request("GET", f"/w/{directory}/api/events")
        response = connection.getresponse()
        self.addCleanup(response.close)
        self.assertEqual(response.status, 200)
        self.assertIn("text/event-stream", response.headers["Content-Type"])
        self.assertEqual(self.event_frame(response), b": connected\n")
        self.assertTrue(self.event_frame(response).startswith(b"event: sessions\n"))
        if initial_workspace:
            self.expect_event(response, "workspace")
        return response

    def event_frame(self, response: http.client.HTTPResponse) -> bytes:
        lines = []
        while (line := response.readline()) not in (b"", b"\n"):
            lines.append(line)
        return b"".join(lines)

    def expect_event(self, response: http.client.HTTPResponse, name: str) -> dict:
        for _ in range(4):
            frame = self.event_frame(response)
            if not frame.startswith(b":"):
                event, _, data = frame.partition(b"\n")
                self.assertEqual(event, f"event: {name}".encode())
                self.assertTrue(data.startswith(b"data: "))
                return json.loads(data.removeprefix(b"data: "))
        self.fail(f"expected a {name} event")

    def expect_reload(self, response: http.client.HTTPResponse) -> None:
        self.assertEqual(self.expect_event(response, "reload"), {"reason": "structure"})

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
        markup = ReviewMarkup(initial.decode())
        review_selects = [attrs for attrs in markup.attributes("select") if attrs.get("data-field") == "status"]
        self.assertEqual(len(review_selects), 1)
        self.assertIn("disabled", review_selects[0])
        buttons = {attrs.get("id"): attrs for attrs in markup.attributes("button")}
        for control in ("export-json", "import-json"):
            self.assertIn("disabled", buttons[control])
        self.assertIn("hidden", buttons["retry-state"])
        self.assertNotIn("push-send", buttons)
        self.assertNotIn("推送审阅意见给 Agent".encode(), initial)
        [push] = [attrs for attrs in markup.attributes("button") if "data-hunk-push" in attrs]
        self.assertIn("disabled", push)
        self.assertIn("推送此条意见".encode(), initial)
        [badge] = [attrs for attrs in markup.attributes("span") if "data-push-lifecycle" in attrs]
        self.assertIn("hidden", badge)
        write_json(self.first / "sections/revisions.json", [{"id": "intro", "proposal": "Fresh revision"}])
        status, _, current = self.request("GET", "/w/review/index.html")
        self.assertEqual(status, 200)
        self.assertIn(b"Fresh revision", current)
        self.assertNotEqual(config["review_revision"], get_config(current.decode())["review_revision"])
        self.assertEqual(config["workspace_storage_id"], get_config(current.decode())["workspace_storage_id"])

    def test_hunk_endpoint_returns_only_requested_lane_payloads(self) -> None:
        manifest = self.first / "coedit.json"
        write_json(manifest, {**json.loads(manifest.read_text(encoding="utf-8")), "columns": [
            {"id": "source", "role": "source", "label": "Source"},
            {"id": "notes", "role": "notes", "label": "Notes"},
            {"id": "option-a", "role": "proposal", "label": "A"},
            {"id": "option-b", "role": "proposal", "label": "B"},
            {"id": "comment", "role": "comment", "label": "Review"},
        ]})
        history = [{"round": 1, "comment": "Clarify", "reply": "First reply", "at": "2026-11-30"}]
        write_json(self.first / "sections/revisions.json", [
            {
                "id": "intro", "source": "Original", "notes": ["Reviewer guide"], "status": "Agent <ready>",
                "proposals": {"option-a": "New draft", "option-b": "Alternative"},
                "round": 2, "agent_reply": "I clarified it.", "reply_history": history,
            },
            {"id": "other", "proposal": "Another hunk"},
            {"id": "part, one", "proposal": "Includes a delimiter in the stable hunk ID"},
        ])
        self.start(self.first)
        status, _, raw = self.request("GET", "/w/review/api/hunks?ids=intro")
        self.assertEqual(status, 200)
        payload = json.loads(raw)
        page = self.request("GET", "/w/review/")[2].decode()
        self.assertEqual(payload["review_revision"], get_config(page)["review_revision"])
        self.assertEqual(list(payload["hunks"]), ["intro"])
        hunk = payload["hunks"]["intro"]
        [card] = [attrs for attrs in ReviewMarkup(page).attributes("article") if attrs.get("data-hunk-id") == "intro"]
        self.assertRegex(hunk["hunk_hash"], r"^[a-f0-9]{64}$")
        self.assertEqual(hunk["hunk_hash"], card["data-hunk-hash"])
        self.assertEqual(
            (hunk["round"], hunk["agent_reply"], hunk["reply_history"]),
            (2, "I clarified it.", history),
        )
        self.assertEqual(hunk["status_badge"], '<span class="badge">Agent &lt;ready&gt;</span>')
        self.assertEqual(set(hunk["lanes"]), {"source", "notes", "option-a", "option-b"})
        for lane, text in (("source", "Original"), ("notes", "Reviewer guide"),
                           ("option-a", "New draft"), ("option-b", "Alternative")):
            self.assertIn(text, hunk["lanes"][lane])
        for query in ("", "?ids=", "?ids=,", "?ids=%2C", "?ids=intro,", "?ids=intro&ids=other"):
            with self.subTest(query=query):
                self.assertEqual(self.request("GET", f"/w/review/api/hunks{query}")[0], 400)
        self.assertEqual(self.request("GET", "/w/review/api/hunks?ids=intro,missing")[0], 404)
        both = self.request("GET", "/w/review/api/hunks?ids=other,intro")
        self.assertEqual(both[0], 200)
        self.assertEqual(list(json.loads(both[2])["hunks"]), ["other", "intro"])
        status, _, raw = self.request("GET", "/w/review/api/hunks?ids=part%2C%20one,intro")
        self.assertEqual(status, 200)
        self.assertEqual(list(json.loads(raw)["hunks"]), ["part, one", "intro"])
        self.assertEqual(self.request("GET", "/w/review/api/hunks?ids=other%2Cintro")[0], 200)

    def test_page_shows_round_reply_and_collapsed_history_as_text_above_review_input(self) -> None:
        write_json(self.first / "sections/revisions.json", [{
            "id": "intro", "round": 3, "agent_reply": "Corrected <total>.",
            "reply_history": [{"round": 2, "comment": "Check <sum>", "reply": "Used <source>."}],
        }])
        self.start(self.first)
        page = self.request("GET", "/w/review/")[2].decode()
        card = page[page.index('<article class="review-section" id="hunk-intro"'):page.index("</article>")]
        comment_lane = card[card.index('data-col-role="comment"'):card.index("</textarea>")]
        self.assertIn('data-hunk-round>第 3 轮</span>', comment_lane)
        self.assertIn("Corrected &lt;total&gt;.", comment_lane)
        self.assertIn("<summary>查看历史轮次 (1)</summary>", comment_lane)
        self.assertIn("Check &lt;sum&gt;", comment_lane)
        self.assertIn("Used &lt;source&gt;.", comment_lane)
        [history] = [
            attrs for attrs in ReviewMarkup(comment_lane).attributes("details") if "data-reply-history" in attrs
        ]
        self.assertNotIn("open", history)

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

    def test_serves_generated_slugs_when_native_or_legacy_manifest_has_no_name(self) -> None:
        native = self.root / "draft space"
        legacy = self.root / "older draft"
        write_json(native / "coedit.json", {"title": "Native draft"})
        write_json(legacy / "review.json", {"title": "Legacy draft"})
        self.start(native, legacy)
        for slug in ("draft-space", "older-draft"):
            with self.subTest(slug=slug):
                code, _, html = self.request("GET", f"/w/{slug}/")
                self.assertEqual(code, 200)
                self.assertEqual(get_config(html.decode())["workspace_id"], slug)

    def test_group_inputs_cannot_follow_another_workspace(self) -> None:
        write_json(self.first / "coedit.json", {
            "groups": [
                {"id": "foreign", "file": "../second/sections/revisions.json"},
                {"id": "local", "file": "sections/revisions.json"},
            ],
        })
        self.start(f"north={self.first}", f"south={self.second}")
        self.assertEqual(self.request("GET", "/w/north/")[0], 500)
        self.assertEqual(self.request("GET", "/w/north/api/hunks?ids=intro")[0], 500)
        north = self.events("north", initial_workspace=False)
        self.expect_reload(north)
        south = self.events("south")
        atomic_write_json(self.second / "sections/revisions.json", [{"id": "intro", "proposal": "Foreign edit"}])
        self.assertEqual(self.expect_event(south, "hunks_updated")["hunk_ids"], ["intro"])
        self.assertEqual(self.event_frame(north), b": keep-alive\n")
        atomic_write_json(self.first / "sections/revisions.json", [{"id": "intro", "proposal": "Local edit"}])
        self.expect_reload(north)

    def test_cli_rejects_invalid_and_duplicate_workspace_names(self) -> None:
        invalid_manifest = self.root / "invalid"
        write_json(invalid_manifest / "coedit.json", {"workspace_id": "not a slug"})
        for args, reason in (
            ([f"not a slug={self.first}"], "invalid workspace name"),
            ([str(invalid_manifest)], "invalid workspace name"),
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
        self.assertEqual(
            [src.split("?")[0] for src in sources if src],
            ["/w/north/assets/local%20%23.png", "/w/north/mounts/charts/plot.svg"],
        )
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

    def test_figure_bytes_invalidate_only_referencing_hunks_without_a_page_reload(self) -> None:
        assets = self.first / "assets"
        assets.mkdir()
        plot = assets / "plot.svg"
        initial = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'
        revised = initial.replace(b'width="1"', b'width="2"')
        plot.write_bytes(initial)
        write_json(self.first / "sections/revisions.json", [
            {"id": "intro", "proposal": [{"type": "figure", "src": "assets/plot.svg"}]},
            {"id": "unrelated", "proposal": "No figure"},
        ])
        self.start(self.first)
        stream = self.events("review", initial_workspace=False)
        before = self.expect_event(stream, "workspace")

        replacement = plot.with_suffix(".tmp")
        replacement.write_bytes(revised)
        replacement.replace(plot)
        updated = self.expect_event(stream, "hunks_updated")
        self.assertEqual(updated["hunk_ids"], ["intro"])
        self.assertNotEqual(updated["review_revision"], before["review_revision"])
        patch_url = f"/w/review/api/hunks?ids=intro&structure={before['structural_fingerprint']}"
        status, _, raw = self.request("GET", patch_url)
        self.assertEqual(status, 200)
        patch = json.loads(raw)["hunks"]["intro"]
        self.assertNotEqual(patch["hunk_hash"], before["hunk_hashes"]["intro"])
        image_url = ReviewMarkup(patch["lanes"]["proposal"]).attributes("img")[0]["src"] or ""
        self.assertEqual(self.request("GET", image_url)[2], revised)

        status, _, page = self.request("GET", "/w/review/")
        self.assertEqual(status, 200)
        markup = ReviewMarkup(page.decode())
        self.assertEqual(markup.attributes("img")[0]["src"], image_url)
        self.assertEqual(markup.attributes("article")[0]["data-hunk-hash"], patch["hunk_hash"])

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

    def start_hub(
        self, responses: dict[str, tuple[int, dict]], *, send_release: threading.Event | None = None,
    ) -> Queue[tuple[str, str | None, dict | None]]:
        requests: Queue[tuple[str, str | None, dict | None]] = Queue()

        class Hub(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                pass

            def respond(self, data: dict | None = None) -> None:
                requests.put((self.path, self.headers.get("Authorization"), data))
                if self.path == "/send" and send_release is not None:
                    send_release.wait(3)
                status, payload = responses.get(self.path, (404, {}))
                body = json.dumps(payload).encode()
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/redirected")
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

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
        environ = patch.dict(
            os.environ, {"LIVE_PUSH_HOME": str(self.root), "LIVE_PUSH_PORT": str(hub.server_address[1])},
        )
        environ.start()
        self.addCleanup(environ.stop)
        return requests

    def test_session_discovery_authenticates_without_exposing_the_token(self) -> None:
        token = "test-server-side-secret"
        auth = f"Bearer {token}"
        (self.root / "token").write_text(token, encoding="utf-8")
        responses: dict[str, tuple[int, dict]] = {
            "/healthz": (200, {"ok": True, "service": "live-push-hub"}),
            "/sessions": (200, {"sessions": [
                {"session_id": "review-session", "harness": "omp", "title": f"Review {token}", "cwd": "draft"},
                {"session_id": auth, "harness": "omp"},
                None,
            ]}),
        }
        requests = self.start_hub(responses)
        self.start(self.first)
        self.assertNotIn(token.encode(), self.request("GET", "/w/review/")[2])
        for route in ("/api/live-push/sessions", "/w/review/api/live-push/sessions"):
            status, _, body = self.request("GET", route)
            self.assertEqual(status, 200)
            self.assertNotIn(token.encode(), body)
            result = json.loads(body)
            self.assertTrue(result["hub_online"])
            self.assertEqual(len(result["sessions"]), 1)
            self.assertEqual(result["sessions"][0]["session_id"], "review-session")
        self.assertEqual(requests.get_nowait(), ("/healthz", None, None))
        self.assertEqual(requests.get_nowait(), ("/sessions", auth, None))
        self.assertTrue(requests.empty())

        responses["/sessions"] = (302, {})
        status, _, body = self.request("GET", "/w/review/api/live-push/sessions?refresh=1")
        self.assertEqual((status, json.loads(body)["sessions"]), (200, []))
        self.assertEqual(requests.get_nowait(), ("/healthz", None, None))
        self.assertEqual(requests.get_nowait(), ("/sessions", auth, None))
        self.assertTrue(requests.empty())

    def test_discovery_degrades_when_the_hub_or_credentials_are_unavailable(self) -> None:
        route = "/api/live-push/sessions"
        with socket.socket() as offline:
            offline.bind(("127.0.0.1", 0))
            with patch.dict(os.environ, {
                "LIVE_PUSH_HOME": str(self.root), "LIVE_PUSH_PORT": str(offline.getsockname()[1]),
            }):
                self.start(self.first)
                status, _, body = self.request("GET", route)
        initial = json.loads(body)
        self.assertEqual(status, 200)
        self.assertTrue(initial["sessions_epoch"])
        self.assertEqual(initial, {
            "hub_online": False, "hub_pid": None, "sessions": [],
            "sessions_epoch": initial["sessions_epoch"], "sessions_version": 1,
        })

        responses = {"/healthz": (200, {"ok": True, "service": "other-service"})}
        requests = self.start_hub(responses)
        status, _, body = self.request("GET", f"{route}?refresh=1")
        self.assertEqual((status, json.loads(body)), (200, initial))
        self.assertEqual(requests.get_nowait(), ("/healthz", None, None))
        responses["/healthz"] = (200, {"ok": True, "service": "live-push-hub"})
        status, _, body = self.request("GET", f"{route}?refresh=1")
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertTrue(result["hub_online"])
        self.assertEqual(result["sessions"], [])
        self.assertTrue(result["warning"])
        self.assertEqual(requests.get_nowait(), ("/healthz", None, None))
        status, _, body = self.request("POST", "/w/review/api/live-push/send", {
            "session_id": "manual", "hunk_id": "intro",
        })
        self.assertEqual((status, json.loads(body)["ok"]), (503, False))
        self.assertTrue(requests.empty())

    def test_each_workspace_wakes_its_own_target_with_one_saved_hunk(self) -> None:
        token = "test-server-side-secret"
        (self.root / "token").write_text(token, encoding="utf-8")
        responses = {"/send": (200, {"ok": True, "request_id": token})}
        requests = self.start_hub(responses)
        cases = {
            "north": (self.first, "north-session", "omp", "北区批注"),
            "south": (self.second, "fallback-session", "antigravity", "南区批注"),
        }
        manifest = self.first / "coedit.json"
        for directory, _, _, _ in cases.values():
            write_json(directory / "sections/revisions.json", [
                {"id": "intro", "title": "Target opening", "proposal": "Full proposal", "round": 3},
                {"id": "other-hunk", "title": "Excluded title", "proposal": "Excluded draft"},
            ])
        write_json(manifest, {**json.loads(manifest.read_text(encoding="utf-8")), "session_id": "north-session"})
        self.start(f"north={self.first}", f"south={self.second}", default_session_id="fallback-session")
        self.assertEqual(requests.get(timeout=3), ("/healthz", None, None))
        configs = {}
        for name, (_, target, _, comment) in cases.items():
            status, _, page = self.request("GET", f"/w/{name}/")
            self.assertEqual(status, 200)
            self.assertNotIn(token.encode(), page)
            configs[name] = get_config(page.decode())
            page_markup = ReviewMarkup(page.decode())
            [manual] = [
                attrs for attrs in page_markup.attributes("input")
                if attrs.get("id") == "push-session-manual"
            ]
            self.assertEqual(manual["value"], target)
            self.assertEqual(sum("data-hunk-push" in attrs for attrs in page_markup.attributes("button")), 2)
            for version in ("过期批注", comment):
                state = {"schema": "coedit-state/v1", "items": {
                    "intro": {"status": "revise", "choice": "__keep_source__", "comment": version},
                    "other-hunk": {"status": "revise", "choice": "", "comment": "不得放入推送"},
                    "untouched": {"status": "pending", "choice": "", "comment": " "},
                }}
                self.assertEqual(self.request("POST", f"/w/{name}/api/state", state)[0], 200)

        def send(name: str) -> tuple[int, dict[str, str], bytes]:
            _, target, harness, _ = cases[name]
            return self.request("POST", f"/w/{name}/api/live-push/send", {
                "session_id": target, "harness": harness, "hunk_id": "intro",
            })

        with ThreadPoolExecutor(max_workers=2) as pool:
            for name, (status, _, body) in zip(cases, pool.map(send, cases), strict=True):
                result = json.loads(body)
                self.assertEqual((status, result["ok"], result["hunk_id"]), (200, True, "intro"))
                self.assertEqual((result["pushed_round"], result["pushed_comment"]), (3, cases[name][3]))
                self.assertRegex(result["pushed_hunk_hash"], r"^[0-9a-f]{64}$")
                self.assertRegex(result["pushed_at"], r"^\d{4}-\d\d-\d\dT.*\+00:00$")
                self.assertNotIn(token.encode(), body)
        sent = {}
        for _ in cases:
            path, auth, payload = requests.get_nowait()
            self.assertEqual((path, auth), ("/send", f"Bearer {token}"))
            assert payload is not None
            sent[payload["session_id"]] = payload
        self.assertEqual(set(sent), {"north-session", "fallback-session"})
        for name, (directory, target, harness, comment) in cases.items():
            payload = sent[target]
            self.assertEqual((payload["deliver_as"], payload["harness"]), ("auto", harness))
            digest = payload["message"]
            for text in (
                f"工作区：{name}", str(directory.resolve()), str(directory.resolve() / "state.json"),
                str(directory.resolve() / "sections/revisions.json"), configs[name]["review_revision"],
                "Target opening", "需修改", "保留原文", comment, "agent_reply", "round", "仅修订", "完整", "原子",
            ):
                self.assertIn(text, digest)
            for text in ("过期批注", "other-hunk", "Excluded title", "不得放入推送", "untouched",
                         "南区批注" if name == "north" else "北区批注"):
                self.assertNotIn(text, digest)

        for invalid in ({}, {"session_id": "valid"}, {"session_id": "valid", "hunk_id": " "},
                        {"session_id": "valid", "hunk_id": 123}, {"session_id": " ", "hunk_id": "intro"},
                        {"session_id": 123, "hunk_id": "intro"},
                        {"session_id": "valid", "hunk_id": "intro", "harness": []}):
            status, _, body = self.request("POST", "/w/north/api/live-push/send", invalid)
            self.assertEqual((status, json.loads(body)["ok"]), (400, False))
        status, _, body = self.request("POST", "/w/north/api/live-push/send", {
            "session_id": "valid", "hunk_id": "unknown",
        })
        self.assertEqual((status, json.loads(body)["ok"]), (404, False))
        self.assertTrue(requests.empty())

        status, _, body = self.request("POST", "/w/north/api/live-push/send", {
            "session_id": " pasted-session ", "hunk_id": "intro",
        })
        self.assertEqual((status, json.loads(body)["ok"]), (200, True))
        path, _, payload = requests.get_nowait()
        self.assertEqual(path, "/send")
        assert payload is not None
        self.assertEqual(payload["session_id"], "pasted-session")
        self.assertNotIn("harness", payload)

        responses["/send"] = (409, {"ok": False, "error": f"Bearer {token}", "detail": "private Hub detail"})
        status, _, body = send("north")
        self.assertEqual((status, json.loads(body)["ok"]), (409, False))
        self.assertNotIn(token.encode(), body)
        self.assertNotIn(b"private Hub detail", body)

    def test_inline_push_receipt_describes_the_digest_sent_before_concurrent_edits(self) -> None:
        (self.root / "token").write_text("test-token", encoding="utf-8")
        release = threading.Event()
        requests = self.start_hub({"/send": (200, {"ok": True})}, send_release=release)
        manifest_path = self.first / "coedit.json"
        hunk = {"id": "intro", "title": "Inline opening", "proposal": "Old draft", "round": 1}
        manifest = {"workspace_id": "review", "groups": [{"id": "main", "hunks": [hunk]}]}
        write_json(manifest_path, manifest)
        self.start(self.first)
        self.assertEqual(requests.get(timeout=3), ("/healthz", None, None))
        status, _, body = self.request("GET", "/w/review/")
        self.assertEqual(status, 200)
        html = body.decode()
        [card] = ReviewMarkup(html).attributes("article")
        sent_comment = "  批注原文\n多行  "
        items = {"intro": {"comment": sent_comment}}
        state = {"schema": "coedit-state/v1", "items": items}
        state_route = "/w/review/api/state"
        self.assertEqual(self.request("POST", state_route, state)[0], 200)
        with ThreadPoolExecutor() as pool:
            result = pool.submit(
                self.request, "POST", "/w/review/api/live-push/send", {"session_id": "target", "hunk_id": "intro"},
            )
            try:
                path, _, payload = requests.get(timeout=3)
                self.assertEqual(path, "/send")
                assert payload is not None
                digest = payload["message"]
                self.assertIn(f"目标 hunk 文件：{manifest_path.resolve()}", digest)
                self.assertIn(get_config(html)["review_revision"], digest)
                self.assertIn(sent_comment, digest)
                self.assertNotIn("新打字", digest)
                hunk.update(proposal="New draft", round=2)
                write_json(manifest_path, manifest)
                items["intro"]["comment"] = "新打字"
                self.assertEqual(self.request("POST", state_route, state)[0], 200)
            finally:
                release.set()
            status, _, body = result.result()
        receipt = json.loads(body)
        self.assertEqual((status, receipt["pushed_hunk_hash"]), (200, card["data-hunk-hash"]))
        self.assertEqual((receipt["pushed_round"], receipt["pushed_comment"]), (1, sent_comment))
        self.assertEqual(json.loads(self.request("GET", state_route)[2]), state)

    def test_unreadable_review_inputs_never_wake_the_agent(self) -> None:
        (self.root / "token").write_text("test-token", encoding="utf-8")
        requests = self.start_hub({"/send": (200, {"ok": True})})
        self.start(self.first)
        self.assertEqual(requests.get(timeout=3), ("/healthz", None, None))
        route = "/w/review/api/live-push/send"
        target = {"session_id": "target", "hunk_id": "intro"}
        write_json(self.first / "state.json", {"schema": "invalid"})
        status, _, body = self.request("POST", route, target)
        self.assertEqual((status, json.loads(body)["ok"]), (500, False))
        self.assertTrue(requests.empty())

        write_json(self.first / "sections/revisions.json", [{
            "id": "intro", "title": "Draft opening", "proposal": [{"type": "figure", "src": "assets/missing.png"}],
        }])
        self.assertEqual(self.request("GET", "/w/review/")[0], 500)
        state = {"schema": "coedit-state/v1", "items": {"intro": {"comment": "Ready for another draft"}}}
        self.assertEqual(self.request("POST", "/w/review/api/state", state)[0], 200)
        status, _, body = self.request("POST", route, target)
        self.assertEqual((status, json.loads(body)["ok"]), (500, False))
        self.assertNotIn("pushed_hunk_hash", json.loads(body))
        self.assertEqual(json.loads(self.request("GET", "/w/review/api/state")[2]), state)
        self.assertTrue(requests.empty())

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

    def test_state_push_watermarks_round_trip_without_breaking_v1_state(self) -> None:
        self.start(self.first)
        state_url = "/w/review/api/state"
        state_file = self.first / "state.json"
        schema = {"schema": "coedit-state/v1"}
        legacy = {"comment": "Legacy comment"}
        write_json(state_file, {**schema, "items": {"old": legacy}})
        self.assertEqual(json.loads(self.request("GET", state_url)[2])["items"], {"old": legacy})

        watermarks = {
            "pushed_at": "2026-12-11T09:00:00Z",
            "pushed_hunk_hash": "a" * 64,
            "pushed_round": 2,
            "pushed_comment": "Check this unit",
            "ack_hunk_hash": "b" * 64,
        }
        row = {"status": "revise", "choice": "proposal", "comment": "Check this unit", **watermarks}
        payload = {**schema, "items": {"old": legacy, "intro": row}}
        self.assertEqual(self.request("POST", state_url, payload)[0], 200)
        self.assertEqual(json.loads(self.request("GET", state_url)[2]), payload)
        self.assertEqual(json.loads(state_file.read_text(encoding="utf-8")), payload)

        for field, bad_value in (
            ("pushed_at", None),
            ("pushed_hunk_hash", 12),
            ("pushed_round", "2"),
            ("pushed_round", True),
            ("pushed_comment", []),
            ("ack_hunk_hash", {}),
        ):
            with self.subTest(field=field, bad_value=bad_value):
                invalid = {**schema, "items": {"intro": {**row, field: bad_value}}}
                self.assertEqual(self.request("POST", state_url, invalid)[0], 400)
        self.assertEqual(json.loads(self.request("GET", state_url)[2]), payload)

    def test_passive_archive_compares_one_receipt_without_replacing_other_state(self) -> None:
        revisions = self.first / "sections/revisions.json"
        self.start(self.first)
        state_url = "/w/review/api/state"
        archive_url = state_url + "/archive"
        hunk_url = "/w/review/api/hunks?ids=intro"
        original = json.loads(self.request("GET", hunk_url)[2])["hunks"]["intro"]
        sent = {
            "status": "revise", "choice": "proposal", "comment": "Exact sent comment",
            "pushed_at": "2026-12-11T09:00:00Z", "pushed_hunk_hash": original["hunk_hash"],
            "pushed_round": original["round"], "pushed_comment": "Exact sent comment",
        }
        items = {"intro": sent, "other": {"comment": "New in another tab"}}
        state = {"schema": "coedit-state/v1", "items": items}
        self.assertEqual(self.request("POST", state_url, state)[0], 200)
        archive = {"hunk_id": "intro", "hunk_hash": original["hunk_hash"], "expected": sent}

        def attempt(archived: bool) -> None:
            status, _, body = self.request("POST", archive_url, archive)
            self.assertEqual((status, json.loads(body)["archived"]), (200, archived))

        attempt(False)
        atomic_write_json(revisions, [{"id": "intro", "proposal": "Revised", "round": 2}])
        attempt(False)
        archive["hunk_hash"] = json.loads(self.request("GET", hunk_url)[2])["hunks"]["intro"]["hunk_hash"]
        for newer in ({"comment": "Fresh draft"}, {"choice": "__keep_source__"}, {"pushed_at": "new receipt"}):
            with self.subTest(newer=newer):
                changed = {**state, "items": {**items, "intro": {**sent, **newer}}}
                self.assertEqual(self.request("POST", state_url, changed)[0], 200)
                attempt(False)
                self.assertEqual(json.loads(self.request("GET", state_url)[2]), changed)

        self.assertEqual(self.request("POST", state_url, state)[0], 200)
        attempt(True)
        saved = json.loads(self.request("GET", state_url)[2])
        self.assertEqual(saved["items"]["intro"], {**sent, "status": "pending", "comment": ""})
        self.assertEqual(saved["items"]["other"], items["other"])
        attempt(True)
        self.assertEqual(json.loads(self.request("GET", state_url)[2]), saved)

        newer = {**saved["items"]["intro"], "pushed_at": "different receipt"}
        changed = {**saved, "items": {**saved["items"], "intro": newer}}
        self.assertEqual(self.request("POST", state_url, changed)[0], 200)
        attempt(False)
        self.assertEqual(json.loads(self.request("GET", state_url)[2]), changed)

    def test_state_get_rejects_malformed_saved_snapshots_and_recovers_after_repair(self) -> None:
        self.start(self.first)
        state_file = self.first / "state.json"
        state_url = "/w/review/api/state"
        for invalid in (
            '{"schema":', '{"schema":"coedit-state/v1","items":[]}',
            '{"schema":"coedit-state/v1","items":{"intro":{"comment":123}}}',
        ):
            with self.subTest(invalid=invalid):
                state_file.write_text(invalid, encoding="utf-8")
                response, _, _ = self.request("GET", state_url)
                self.assertEqual(response, 500)
                self.assertEqual(state_file.read_text(encoding="utf-8"), invalid)
        valid = {"schema": "coedit-state/v1", "items": {"intro": {"comment": "Saved review"}}}
        write_json(state_file, valid)
        response, _, body = self.request("GET", state_url)
        self.assertEqual((response, json.loads(body)), (200, valid))

    def test_sse_syncs_current_hashes_on_each_connection(self) -> None:
        self.start(self.first)
        original = get_config(self.request("GET", "/w/review/")[2].decode())
        revisions = self.first / "sections/revisions.json"
        atomic_write_json(revisions, [{"id": "intro", "proposal": "Written before subscribing", "round": 2}])
        first = self.events("review", initial_workspace=False)
        before = self.expect_event(first, "workspace")
        self.assertEqual(before["structural_fingerprint"], original["structural_fingerprint"])
        self.assertNotEqual(before["review_revision"], original["review_revision"])
        first.close()

        atomic_write_json(revisions, [{"id": "intro", "proposal": "Written while disconnected", "round": 3}])
        reconnected = self.events("review", initial_workspace=False)
        after = self.expect_event(reconnected, "workspace")
        self.assertEqual(after["structural_fingerprint"], before["structural_fingerprint"])
        self.assertNotEqual(after["review_revision"], before["review_revision"])
        self.assertNotEqual(after["hunk_hashes"]["intro"], before["hunk_hashes"]["intro"])
        patch_url = f"/w/review/api/hunks?ids=intro&structure={after['structural_fingerprint']}"
        status, _, raw = self.request("GET", patch_url)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["hunks"]["intro"]["hunk_hash"], after["hunk_hashes"]["intro"])

        manifest = self.first / "coedit.json"
        atomic_write_json(manifest, {**json.loads(manifest.read_text(encoding="utf-8")), "columns": [
            {"id": "proposal", "role": "proposal", "label": "Draft"},
            {"id": "comment", "role": "comment", "label": "Review"},
        ]})
        self.assertEqual(self.request("GET", patch_url)[0], 409)
        self.expect_reload(reconnected)

    def test_sse_reports_only_changed_hunk_then_reload_for_reorder_or_parse_failure(self) -> None:
        revisions = self.first / "hunks/main.json"
        write_json(self.first / "coedit.json", {"workspace_id": "review"})
        intro = {"id": "intro", "proposal": "Before"}
        other = {"id": "other", "proposal": "Unchanged"}
        write_json(revisions, [intro, other])
        self.start(self.first)
        stream = self.events("review")
        revised = {
            **intro, "proposal": "After", "round": 2, "agent_reply": "Updated",
            "reply_history": [{"round": 1, "reply": "First draft"}],
        }
        atomic_write_json(revisions, [revised, other])
        event = self.expect_event(stream, "hunks_updated")
        self.assertEqual(event["hunk_ids"], ["intro"])
        status, _, raw = self.request("GET", "/w/review/api/hunks?ids=intro")
        self.assertEqual(status, 200)
        payload = json.loads(raw)
        self.assertEqual(payload["review_revision"], event["review_revision"])
        self.assertIn("After", payload["hunks"]["intro"]["lanes"]["proposal"])
        atomic_write_json(revisions, [other, revised])
        self.expect_reload(stream)
        revisions.write_text("[", encoding="utf-8")
        self.expect_reload(stream)

    def test_sse_reloads_when_the_bound_baseline_changes(self) -> None:
        manifest = self.first / "coedit.json"
        baseline = self.first / "baseline.docx"
        write_docx(baseline)
        write_json(manifest, {**json.loads(manifest.read_text(encoding="utf-8")), "baseline_docx": baseline.name})
        self.start(self.first)
        stream = self.events("review")
        replacement = self.first / "replacement.docx"
        write_docx(replacement, images=True)
        replacement.replace(baseline)
        self.expect_reload(stream)

    def test_sse_ignores_state_temp_and_unrelated_files_and_stops_on_shutdown(self) -> None:
        server, thread = self.start(f"north={self.first}", f"south={self.second}")
        north = self.events("north")
        south = self.events("south")
        self.assertEqual(self.request("POST", "/w/north/api/state", {"schema": "coedit-state/v1", "items": {}})[0], 200)
        write_json(self.first / "sections/revisions.json.tmp", [])
        write_json(self.first / "unrelated.json", {})
        atomic_write_json(self.second / "sections/revisions.json", [{"id": "intro", "proposal": "Only south changed"}])
        self.assertEqual(self.expect_event(south, "hunks_updated")["hunk_ids"], ["intro"])
        self.assertTrue(self.event_frame(north).startswith(b":"))
        atomic_write_json(
            self.first / "sections/revisions.json", [{"id": "intro", "proposal": "A longer north revision"}]
        )
        self.assertEqual(self.expect_event(north, "hunks_updated")["hunk_ids"], ["intro"])
        self.assertTrue(self.event_frame(south).startswith(b":"))
        write_json(self.first / "replacement.json", [])
        atomic_write_json(self.first / "coedit.json", {"groups": [{"id": "main", "file": "replacement.json"}]})
        self.expect_reload(north)
        atomic_write_json(self.first / "replacement.json", [{"id": "live manifest change"}])
        self.expect_reload(north)
        server.shutdown()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        for response in (north, south):
            self.assertTrue(all(not line or line.startswith(b":") for line in response.read().splitlines()))
