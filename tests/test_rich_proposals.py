import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

from tests.test_core_cli import PNG

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'


class ReviewMarkup(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))

    def attributes(self, tag: str) -> list[dict[str, str | None]]:
        return [attrs for name, attrs in self.tags if name == tag]


class RichProposalTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = self.root / "draft space"
        self.workspace.mkdir()
        self.console = Path(sys.executable).with_name("co-edit.exe" if os.name == "nt" else "co-edit")

    def manifest(self, hunks: list[dict], **fields: object) -> None:
        manifest = {"groups": [{"id": "main", "hunks": hunks}], **fields}
        (self.workspace / "coedit.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    def render(self, *flags: str, output: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.console), "render", str(self.workspace), "--out", str(output), *flags],
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            check=check,
            timeout=15,
        )

    def test_figures_resolve_from_the_output_and_inline_only_when_requested(self) -> None:
        local = self.workspace / "assets" / "plot #.png"
        mounted = self.root / "store space" / "plots" / "风%chart.svg"
        second_mount = self.root / "another store" / "chart.svg"
        for path, contents in ((local, PNG), (mounted, SVG), (second_mount, SVG)):
            path.parent.mkdir(parents=True)
            path.write_bytes(contents)
        self.manifest([{
            "id": "figures",
            "proposals": {
                "Scheme A": [
                    "Before figures",
                    {"type": "figure", "src": "assets/plot #.png", "caption": "Plot <sample>", "alt": 'Plot "A"'},
                    {"type": "figure", "src": "mounts/store/plots/风%chart.svg"},
                    "After figures",
                    "【待核】Check the assumptions.",
                ],
                "Scheme B": [{"type": "figure", "src": "mounts/absolute/chart.svg"}],
            },
        }], asset_mounts={"store": "../store space", "absolute": str(second_mount.parent)})
        output = self.root / "export" / "deep" / "review.html"

        self.render(output=output)
        html = output.read_text(encoding="utf-8")
        markup = ReviewMarkup(html)
        images = markup.attributes("img")
        self.assertEqual(len(markup.attributes("figure")), 3)
        self.assertEqual([image.get("alt") for image in images], ['Plot "A"', "", ""])
        self.assertEqual(len(markup.attributes("figcaption")), 1)
        self.assertIn("<figcaption>Plot &lt;sample&gt;</figcaption>", html)
        self.assertIn("待核提示（不入正文）", html)
        self.assertLess(html.index("Before figures"), html.index("<figure"))
        self.assertLess(html.index("<figure"), html.index("After figures"))
        self.assertNotIn("data:image/", html)
        urls = [image.get("src") or "" for image in images]
        self.assertTrue(all(url.startswith("../../") for url in urls), urls)
        self.assertIn("plot%20%23.png", urls[0])
        self.assertIn("%E9%A3%8E%25chart.svg", urls[1])
        self.assertEqual(
            [(output.parent / unquote(url)).resolve() for url in urls],
            [path.resolve() for path in (local, mounted, second_mount)],
        )

        self.render("--inline-assets", output=output)
        inline = ReviewMarkup(output.read_text(encoding="utf-8")).attributes("img")
        self.assertEqual([image.get("src") for image in inline], [
            f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
            for mime, data in (("image/png", PNG), ("image/svg+xml", SVG), ("image/svg+xml", SVG))
        ])
        self.assertEqual(list(local.parent.iterdir()), [local])
        self.assertEqual(list(mounted.parent.iterdir()), [mounted])
        self.assertEqual(list(second_mount.parent.iterdir()), [second_mount])
        self.assertEqual(mounted.read_bytes(), SVG)

    def test_diff_is_explicit_and_other_review_content_cannot_add_unsafe_markup(self) -> None:
        config_value = '</script><aside id="manifest-marker">unused</aside>'
        self.manifest([{
            "id": "markup",
            "title": '<img src="not-title">',
            "notes": ["This is a literal <ins>note</ins>."],
            "source_html": '<em onmouseover="probe">Source &amp; context</em><iframe>not a frame</iframe>',
            "proposal": [
                'Changed <del>原文 &amp;</del> to <ins>改文</ins> <script type="text/plain">plain</script>',
                '<del onpointerenter="probe">Not authored diff</del>',
                '【待核】<img src="not-pending"> <ins>marked</ins>',
            ],
        }], columns=[
            {"id": "source", "role": "source", "label": "Source"},
            {"id": "notes", "role": "notes", "label": "Notes"},
            {"id": "proposal", "role": "proposal", "label": config_value},
            {"id": "comment", "role": "comment", "label": "Comment"},
        ], refs=['Reference <img src="not-reference">'], history=[
            {"title": "Earlier <del>title</del>", "before": ['<img src="not-history">']},
        ])
        output = self.workspace / "review.html"
        self.render(output=output)
        html = output.read_text(encoding="utf-8")
        markup = ReviewMarkup(html)
        self.assertIn("<del>原文 &amp;amp;</del> to <ins>改文</ins>", html)
        self.assertIn("<ins>marked</ins>", html)
        self.assertIn("&lt;ins&gt;note&lt;/ins&gt;", html)
        self.assertIn("&lt;script type=&quot;text/plain&quot;&gt;plain&lt;/script&gt;", html)
        self.assertIn("&lt;del onpointerenter=&quot;probe&quot;&gt;", html)
        self.assertIn("<em>Source &amp; context</em>", html)
        self.assertIn("&lt;iframe&gt;not a frame&lt;/iframe&gt;", html)
        self.assertFalse(markup.attributes("iframe"))
        self.assertFalse(markup.attributes("img"))
        self.assertEqual(len(markup.attributes("script")), 2)
        self.assertFalse(any({"onmouseover", "onpointerenter"} & attrs.keys() for _, attrs in markup.tags))
        self.assertFalse(any(attrs.get("id") == "manifest-marker" for _, attrs in markup.tags))
        config = html.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(config)["columns"][2]["label"], config_value)

    def test_invalid_asset_references_are_rejected_instead_of_becoming_image_urls(self) -> None:
        assets_dir = self.workspace / "assets"
        assets_dir.mkdir()
        (assets_dir / "plot.png").write_bytes(PNG)
        (self.workspace / "outside.png").write_bytes(PNG)
        output = self.workspace / "review.html"
        for src in ("assets/../outside.png", "mounts/unknown/plot.png", "file:///outside.png"):
            with self.subTest(src=src):
                self.manifest([{"id": "invalid", "proposal": [{"type": "figure", "src": src}]}])
                result = self.render(output=output, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("main[0].proposal[0].src", result.stderr)
                self.assertFalse(output.exists())
