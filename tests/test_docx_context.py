import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from co_edit.server import create_server
from tests.test_core_cli import PNG, ReviewMarkup, write_docx
from tests.test_workspace_server import write_json


class DocxContextTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.docx = root / "docx"
        self.docx.mkdir()
        self.baseline = write_docx(self.docx / "baseline.docx", images=True)
        self.plain = root / "plain"
        write_json(self.plain / "coedit.json", {"groups": [{
            "id": "text", "hunks": [{"id": "text", "source": "inline text"}],
        }]})

    def configure(self, hunks: list[dict], **manifest: object) -> None:
        write_json(self.docx / "coedit.json", {
            "baseline_docx": "baseline.docx", "groups": [{"id": "revisions", "file": "hunks/revisions.json"}],
            **manifest,
        })
        write_json(self.docx / "hunks/revisions.json", hunks)

    def start(self) -> None:
        server = create_server((f"draft={self.docx}", f"text={self.plain}"))
        self.origin = f"http://127.0.0.1:{server.server_address[1]}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def get(self, path: str) -> tuple[int, bytes]:
        try:
            with urlopen(self.origin + path, timeout=3) as response:
                return response.status, response.read()
        except HTTPError as error:
            with error:
                return error.code, error.read()

    def context(self, *, name: str = "draft", status: int = 200, **params: Any) -> dict[str, Any]:
        code, data = self.get(f"/w/{name}/api/context?{urlencode(params)}")
        self.assertEqual(code, status, data)
        return json.loads(data)

    def test_context_pages_in_mixed_body_order_and_stops_at_document_edges(self) -> None:
        self.configure([])
        self.start()

        first = self.context(direction="before", anchor_index=4, count=2)
        self.assertTrue(first["has_more"])
        self.assertEqual([item["anchor"] for item in first["elements"]], ["/body/tbl[1]", "/body/p[2]"])
        self.assertIn("Merged header", first["elements"][0]["html"])
        self.assertIn("Second body paragraph", first["elements"][1]["html"])
        earliest = first["elements"][0]["body_index"]
        second = self.context(direction="before", anchor_index=earliest, count=2)
        self.assertEqual([item["anchor"] for item in second["elements"]], ["/body/p[1]"])
        self.assertIn("<u>Original &amp; underlined</u>", second["elements"][0]["html"])
        self.assertFalse(second["has_more"])

        forward = self.context(direction="after", anchor_index=2, count=10)
        self.assertEqual([item["anchor"] for item in forward["elements"]], ["/body/p[2]", "/body/p[3]"])
        self.assertFalse(forward["has_more"])
        image = ReviewMarkup(forward["elements"][1]["html"]).attributes("img")[0]["src"]
        assert image is not None
        self.assertTrue(image.startswith("/w/draft/assets/docx-"))
        self.assertEqual(self.get(image), (200, PNG))
        self.assertEqual((self.docx / "baseline.docx").read_bytes(), self.baseline)
        for direction, index in (("before", 1), ("after", 4)):
            with self.subTest(direction=direction):
                self.assertEqual(self.context(direction=direction, anchor_index=index), {
                    "elements": [], "has_more": False, "previews": {},
                })

    def test_missing_baseline_is_empty_and_invalid_requests_report_400(self) -> None:
        self.configure([])
        self.start()
        self.assertEqual(self.context(name="text", direction="after", anchor_index=2), {
            "elements": [], "has_more": False, "previews": {},
        })
        for params in (
            {"direction": "sideways", "anchor_index": 2},
            {"direction": "before"},
            {"direction": "before", "anchor_index": 0},
            {"direction": "before", "anchor_index": 5},
            {"direction": "after", "anchor_index": 2, "count": 0},
            {"direction": "after", "anchor_index": 2, "count": 21},
        ):
            with self.subTest(params=params):
                self.assertIn("error", self.context(status=400, **params))

    def test_single_proposal_previews_annotate_each_overlapping_hunk(self) -> None:
        self.configure([
            {"id": "rewrite", "anchors": [{"p": [1]}], "proposal": "<del>old</del> <ins>updated</ins>"},
            {"id": "another", "anchors": [{"p": [1]}], "proposal": ["Second reading"]},
            {"id": "unrelated", "anchors": [{"p": [3]}], "proposal": "Unrelated"},
        ])
        self.start()
        page = self.context(direction="before", anchor_index=3)
        paragraph, table = page["elements"]
        self.assertEqual(paragraph["anchor"], "/body/p[1]")
        self.assertEqual(paragraph["revisions"], ["rewrite", "another"])
        self.assertIn("<del>old</del> <ins>updated</ins>", page["previews"]["rewrite"]["proposals"]["proposal"])
        self.assertIn("Second reading", page["previews"]["another"]["proposals"]["proposal"])
        self.assertEqual(table["revisions"], [])

    def test_context_returns_one_hunk_preview_for_separated_anchors(self) -> None:
        self.configure([
            {"id": "rewrite", "anchors": [{"p": [1]}, {"p": [2]}], "proposal": ["Combined rewrite"]},
            {"id": "middle", "anchors": [{"tbl": 1}], "proposal": "Separate table revision"},
        ])
        self.start()
        page = self.context(direction="before", anchor_index=4, count=3)
        self.assertEqual([element["revisions"] for element in page["elements"]], [
            ["rewrite"], ["middle"], ["rewrite"],
        ])
        preview = page["previews"]["rewrite"]
        self.assertEqual(preview["anchors"], ["/body/p[1]", "/body/p[2]"])
        self.assertEqual(preview["proposals"]["proposal"].count("<p>Combined rewrite</p>"), 1)
        self.assertEqual(page["previews"]["middle"]["anchors"], ["/body/tbl[1]"])

    def test_context_and_page_reject_the_same_invalid_anchors(self) -> None:
        self.configure([])
        self.start()
        for anchor in ({"p": [True]}, {"p": [1, 1]}, {"tbl": 1, "rows": [False]}, {"tbl": 1, "x": 0}):
            with self.subTest(anchor=anchor):
                self.configure([{"id": "wrong", "anchors": [anchor], "proposal": "Not a valid edit"}])
                self.assertEqual(self.get("/w/draft/")[0], 500)
                self.assertIn("revisions[0].anchors[0]", self.context(
                    status=500, direction="before", anchor_index=4,
                )["error"])

    def test_multi_scheme_previews_keep_missing_schemes_and_table_overlaps_distinct(self) -> None:
        (self.docx / "assets").mkdir()
        (self.docx / "assets/plot.png").write_bytes(PNG)
        self.configure([
            {"id": "table-a", "anchors": [{"tbl": 1, "rows": [1]}], "proposals": {
                "scheme-a": ["<script>no</script>", {"type": "figure", "src": "assets/plot.png"}],
                "scheme-b": ["New header"],
            }},
            {"id": "table-b", "anchors": [{"tbl": 1, "rows": [3]}], "proposals": {"scheme-b": ["New last row"]}},
        ])
        self.start()
        page = self.context(direction="after", anchor_index=1, count=1)
        table = page["elements"][0]
        self.assertEqual(table["anchor"], "/body/tbl[1]")
        self.assertIn("Omitted row", table["html"])  # Context shows the original whole table.
        self.assertEqual(table["revisions"], ["table-a", "table-b"])
        first, second = (page["previews"][hunk_id] for hunk_id in table["revisions"])
        self.assertEqual(first["anchors"], ["/body/tbl[1]（第 1 行）"])
        self.assertEqual(second["anchors"], ["/body/tbl[1]（第 3 行）"])
        self.assertIn("&lt;script&gt;no&lt;/script&gt;", first["proposals"]["scheme-a"])
        self.assertIn('src="/w/draft/assets/plot.png?v=', first["proposals"]["scheme-a"])
        self.assertIn("New header", first["proposals"]["scheme-b"])
        self.assertIn("New last row", second["proposals"]["scheme-b"])
        self.assertNotIn("scheme-a", second["proposals"])

    def test_hunk_patch_and_linked_context_share_the_revised_preview(self) -> None:
        other = {"id": "second", "anchors": [{"p": [1]}], "proposal": "Unchanged context"}
        self.configure([
            {"id": "target", "anchors": [{"tbl": 1, "rows": [1]}], "proposal": "Original title"}, other,
        ])
        self.start()
        before = self.context(direction="before", anchor_index=4)

        self.configure([
            {"id": "target", "anchors": [{"tbl": 1, "rows": [3]}], "proposal": "Revised total"}, other,
        ])
        status, raw = self.get("/w/draft/api/hunks?ids=target")
        self.assertEqual(status, 200)
        patch = json.loads(raw)["hunks"]["target"]
        self.assertEqual(
            patch["preview"], {"anchors": ["/body/tbl[1]（第 3 行）"], "proposal_columns": ["proposal"]}
        )
        self.assertIn("Revised total", patch["lanes"]["proposal"])
        preview = {"anchors": ["/body/tbl[1]（第 3 行）"], "proposals": {"proposal": patch["lanes"]["proposal"]}}
        after = self.context(direction="before", anchor_index=4)
        self.assertEqual(after["previews"], {"target": preview, "second": before["previews"]["second"]})

    def test_revision_context_previews_show_complete_structured_and_pipe_tables(self) -> None:
        self.configure([{
            "id": "access-table",
            "anchors": [{"tbl": 1, "rows": [3]}],
            "proposals": {
                "structured": [{
                    "type": "table",
                    "caption": "Access & inspection",
                    "headers": ["Route", "<del>Interval</del><ins>Frequency</ins>"],
                    "rows": [
                        ["North", "<del>Monthly</del><ins>Weekly</ins>"],
                        ["South", "Quarterly"],
                    ],
                }],
                "pipe": [
                    "| Route | <del>Interval</del><ins>Schedule</ins> |",
                    "| --- | --- |",
                    "| North | <del>Monthly</del><ins>Daily</ins> |",
                    "| South | Quarterly |",
                ],
            },
        }])
        self.start()

        page = self.context(direction="after", anchor_index=1, count=1)
        element, = page["elements"]
        self.assertEqual(element["anchor"], "/body/tbl[1]")
        self.assertIn("Omitted row", element["html"])
        self.assertEqual(element["revisions"], ["access-table"])
        self.assertEqual(set(page["previews"]), {"access-table"})
        preview = page["previews"]["access-table"]
        self.assertEqual(preview["anchors"], ["/body/tbl[1]（第 3 行）"])
        self.assertEqual(set(preview["proposals"]), {"structured", "pipe"})
        for scheme, caption, header, frequency in (
            ("structured", "<caption>Access &amp; inspection</caption>", "Frequency", "Weekly"),
            ("pipe", "", "Schedule", "Daily"),
        ):
            with self.subTest(scheme=scheme):
                self.assertIn(
                    f'<table class="proposal-table">{caption}'
                    f"<thead><tr><th>Route</th><th><del>Interval</del><ins>{header}</ins></th></tr></thead>"
                    f"<tbody><tr><td>North</td><td><del>Monthly</del><ins>{frequency}</ins></td></tr>"
                    "<tr><td>South</td><td>Quarterly</td></tr></tbody></table>",
                    preview["proposals"][scheme],
                )

    def test_live_controls_use_outer_anchors_independently_and_skip_inline_hunks(self) -> None:
        self.configure([
            {"id": "mixed", "anchors": [{"p": [2]}, {"tbl": 1}], "proposal": "Mixed rewrite"},
            {"id": "at-start", "anchors": [{"p": [1]}]},
            {"id": "at-end", "anchors": [{"p": [3]}]},
            {"id": "text", "source": "Inline text"},
        ])
        self.start()
        status, data = self.get("/w/draft/")
        self.assertEqual(status, 200, data)
        html = data.decode()
        markup = ReviewMarkup(html)
        controls = [
            (attrs["data-context-direction"], attrs["data-anchor-index"])
            for attrs in markup.attributes("button") if "data-context-direction" in attrs
        ]
        self.assertEqual(controls, [
            ("before", "2"), ("after", "3"),
            ("before", "1"), ("after", "1"),
            ("before", "4"), ("after", "4"),
        ])
        self.assertEqual([
            attrs["data-context-mode"] for attrs in markup.attributes("button") if "data-context-mode" in attrs
        ], ["simple", "linked"])
        text_markup = ReviewMarkup(self.get("/w/text/")[1].decode())
        self.assertFalse(any("data-context-direction" in attrs for attrs in text_markup.attributes("button")))

    def test_static_docx_review_keeps_controls_and_explains_offline_context_limit(self) -> None:
        self.configure([{"id": "mixed", "anchors": [{"tbl": 1}], "proposal": "Offline rewrite"}])
        console = Path(sys.executable).with_name("co-edit.exe" if os.name == "nt" else "co-edit")
        subprocess.run([str(console), "render", str(self.docx)], check=True, capture_output=True, timeout=15)
        html = (self.docx / "review.html").read_text(encoding="utf-8")
        visible_html = html.partition("<script>")[0]
        self.assertIn("离线页面不包含可展开的原文上下文", visible_html)
        self.assertIn("Offline rewrite", visible_html)
        self.assertIn("导出批注 JSON", visible_html)
        self.assertNotIn("data-context-direction", visible_html)
