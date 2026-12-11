import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from co_edit.workspace import load_workspace

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aB9kAAAAASUVORK5CYII="
)


def write_docx(path: Path, *, images: bool = False) -> bytes:
    drawings = ""
    if images:
        drawings = """<w:p><w:r>
            <w:t>Before image</w:t><w:drawing><a:blip r:embed="rId1"/></w:drawing>
            <w:t>Between images</w:t><w:drawing><a:blip r:embed="rId2"/></w:drawing>
            <w:t>After images</w:t>
        </w:r></w:p>"""
    document = f"""<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
      xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <w:body>
        <w:p><w:r><w:rPr><w:u w:val="single"/></w:rPr><w:t>Original &amp; underlined</w:t></w:r></w:p>
        <w:tbl>
          <w:tr><w:trPr><w:tblHeader/></w:trPr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>
            <w:p><w:r><w:t>Merged header</w:t></w:r></w:p></w:tc></w:tr>
          <w:tr><w:tc><w:p><w:r><w:t>Omitted row</w:t></w:r></w:p></w:tc></w:tr>
          <w:tr><w:trPr><w:tblHeader w:val="0"/></w:trPr>
            <w:tc><w:p><w:r><w:t>Included row</w:t></w:r></w:p></w:tc></w:tr>
        </w:tbl>
        <w:p><w:r><w:t>Second body paragraph</w:t></w:r></w:p>
        {drawings}
      </w:body>
    </w:document>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as docx:
        docx.writestr("word/document.xml", document)
        if images:
            docx.writestr(
                "word/_rels/document.xml.rels",
                """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
                <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
                  Target="media/diagram.png"/>
                <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
                  Target="media/copy.png"/>
                </Relationships>""",
            )
            docx.writestr("word/media/diagram.png", PNG)
            docx.writestr("word/media/copy.png", PNG)
    raw = buffer.getvalue()
    path.write_bytes(raw)
    return raw


class ImageSources(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.urls: list[str] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "img":
            src = dict(attrs).get("src")
            if src is not None:
                self.urls.append(src)


class CoreCliTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = self.root / "review-workspace"
        self.console = Path(sys.executable).with_name("co-edit.exe" if os.name == "nt" else "co-edit")

    def cli(self, *args: str | Path, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.console), *(str(arg) for arg in args)],
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            check=check,
            timeout=15,
        )

    def write_json(self, relative: str, data: Any) -> None:
        (self.workspace / relative).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def render(self, *args: str | Path, output: Path | None = None) -> str:
        if output is not None:
            self.cli("render", self.workspace, *args, "--out", output)
        else:
            output = self.workspace / "review.html"
            self.cli("render", self.workspace, *args)
        return output.read_text(encoding="utf-8")

    def assert_standalone_review(self, html: str) -> None:
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertTrue(html.rstrip().endswith("</html>"))
        self.assertIn('id="coedit-config" type="application/json"', html)
        for label in (
            "待审阅", "已同意", "需修改", "搁置", "栏位控制", "默认视图", "仅对比方案+批注", "全部展开",
            "全部分组", "全部状态", "仅未同意", "已有批注/操作", "导出批注 JSON", "导入批注 JSON",
        ):
            with self.subTest(label=label):
                self.assertIn(label, html)
        for control in (
            'data-field="status"', 'data-field="comment"', 'data-group-filter="main"',
            'data-state-filter="OPEN"', 'data-state-filter="COMMENTED"',
            'id="column-dock"', 'id="dock-toggle"',
        ):
            with self.subTest(control=control):
                self.assertIn(control, html)

    def test_init_and_render_single_proposal_without_session(self) -> None:
        self.cli("init", self.workspace)
        manifest = json.loads((self.workspace / "coedit.json").read_text(encoding="utf-8"))
        self.assertNotIn("session_id", manifest)
        self.assertEqual(manifest["workspace_id"], self.workspace.name)
        self.assertEqual([col["role"] for col in manifest["columns"]], ["source", "notes", "proposal", "comment"])
        self.assertFalse(manifest["columns"][1]["default_visible"])
        html = self.render()
        self.assert_standalone_review(html)
        self.assertIn("建议改文示例段落。", html)
        self.assertNotIn('select data-field="choice"', html)
        for column in ("source", "notes", "proposal", "comment"):
            self.assertIn(f'class="col-toggle" data-col-id="{column}"', html)

    def test_init_and_render_multiple_schemes_with_workspace_session(self) -> None:
        self.cli("init", self.workspace, "--schemes", "方案 A, 方案 B", "--session-id", "session-two")
        manifest = json.loads((self.workspace / "coedit.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["session_id"], "session-two")
        proposals = [col for col in manifest["columns"] if col["role"] == "proposal"]
        self.assertEqual([(col["id"], col["label"]) for col in proposals], [
            ("scheme_1", "方案 A"), ("scheme_2", "方案 B"),
        ])
        html = self.render()
        self.assert_standalone_review(html)
        self.assertIn('select data-field="choice"', html)
        self.assertIn('value="scheme_1">方案 A</option>', html)
        self.assertIn('value="scheme_2">方案 B</option>', html)
        self.assertIn("方案 A 的建议正文示例。", html)
        self.assertIn("方案 B 的建议正文示例。", html)
        self.assertIn("保留原文", html)
        self.assertIn("按批注另写", html)
        for column in ("scheme_1", "scheme_2"):
            self.assertIn(f'class="col-toggle" data-col-id="{column}"', html)

    def test_render_inline_source_with_no_docx(self) -> None:
        self.cli("init", self.workspace, "--title", "Inline & review")
        self.write_json("hunks/main.json", [
            {"id": "one", "source": "A & B < C", "proposal": "Revision one"},
            {"id": "two", "source": ["First line", "Second line"], "source_html": "<em>Authored HTML</em>"},
        ])
        html = self.render()
        self.assert_standalone_review(html)
        self.assertIn("<title>Inline &amp; review</title>", html)
        self.assertIn("<p>A &amp; B &lt; C</p>", html)
        self.assertIn("<p>First line</p><p>Second line</p>", html)
        self.assertIn("<em>Authored HTML</em>", html)
        self.assertIn("Revision one", html)
        self.assertIn("未绑定 .docx 原件", html)

    def test_render_docx_paragraphs_and_table_subset_without_modifying_source(self) -> None:
        self.cli("init", self.workspace, "--docx", "baseline.docx")
        path = self.workspace / "baseline.docx"
        baseline = write_docx(path)
        self.write_json("hunks/main.json", [{
            "id": "original", "anchors": [{"p": [1, 2]}, {"tbl": 1, "rows": [1, 3]}],
        }])
        html = self.render()
        self.assertIn("/body/p[1–2]", html)
        self.assertIn("<u>Original &amp; underlined</u>", html)
        self.assertIn("Second body paragraph", html)
        self.assertIn("/body/tbl[1]", html)
        self.assertIn('<tr class="source-header" data-source-row="1">', html)
        self.assertIn('<td colspan="2"><p>Merged header</p></td>', html)
        self.assertIn('<tr data-source-row="3">', html)
        self.assertIn("Included row", html)
        self.assertNotIn("Omitted row", html)

        self.write_json("hunks/main.json", [{"id": "full-table", "anchors": [{"tbl": 1}]}])
        self.assertIn("Omitted row", self.render())
        self.assertEqual(path.read_bytes(), baseline)

    def test_rejects_invalid_docx_anchor_indices(self) -> None:
        self.cli("init", self.workspace, "--docx", "baseline.docx")
        write_docx(self.workspace / "baseline.docx")
        for anchor, message in (
            ({"p": [0]}, ".p must be a 1-based integer within 1–2; got 0"),
            ({"p": [3]}, ".p must be a 1-based integer within 1–2; got 3"),
            ({"p": [1, 1]}, ".p repeats index 1"),
            ({"tbl": 2}, ".tbl must be a 1-based integer within 1–1; got 2"),
            ({"tbl": 1, "rows": [4]}, ".rows must be a 1-based integer within 1–3; got 4"),
            ({"tbl": 1, "rows": [3, 3]}, ".rows repeats index 3"),
        ):
            with self.subTest(anchor=anchor):
                self.write_json("hunks/main.json", [{"id": "invalid", "anchors": [anchor]}])
                result = self.cli("render", self.workspace, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"main[0].anchors[0]{message}", result.stderr)
                self.assertFalse((self.workspace / "review.html").exists())

    def test_render_docx_images_as_deduplicated_workspace_assets(self) -> None:
        self.cli("init", self.workspace, "--docx", "baseline.docx")
        write_docx(self.workspace / "baseline.docx", images=True)
        self.write_json("hunks/main.json", [{"id": "images", "anchors": [{"p": [3]}]}])
        for output in (self.workspace / "review.html", self.root / "export with spaces" / "review.html"):
            with self.subTest(output=output):
                html = self.render(output=output)
                urls = ImageSources(html).urls
                self.assertEqual(len(urls), 2)
                self.assertEqual(urls[0], urls[1])
                self.assertNotIn("data:image/", html)
                assets = list((self.workspace / "assets").iterdir())
                self.assertEqual(len(assets), 1)
                self.assertEqual((output.parent / unquote(urls[0])).resolve(), assets[0].resolve())
                self.assertEqual(assets[0].read_bytes(), PNG)
                self.assertRegex(html, r"Before image<img[^>]+>Between images<img[^>]+>After images")

    def test_inline_assets_requires_opt_in_and_does_not_extract_files(self) -> None:
        self.cli("init", self.workspace, "--docx", "baseline.docx")
        write_docx(self.workspace / "baseline.docx", images=True)
        self.write_json("hunks/main.json", [{"id": "images", "anchors": [{"p": [3]}]}])
        html = self.render("--inline-assets")
        uri = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")
        self.assertEqual(ImageSources(html).urls, [uri, uri])
        self.assertFalse((self.workspace / "assets").exists())

    def test_loader_preserves_optional_anchor_metadata_without_requiring_it(self) -> None:
        self.cli("init", self.workspace, "--docx", "baseline.docx")
        write_docx(self.workspace / "baseline.docx")
        metadata = {"para_id": "00A1B2C3", "anchor_meta": {"origin": "Word", "indices": [1], "verified": False}}
        self.write_json("hunks/main.json", [
            {"id": "annotated", "anchors": [{"p": [1]}], **metadata},
            {"id": "unannotated", "anchors": [{"p": [2]}]},
        ])
        html, meta = load_workspace(self.workspace, assets_dir=None)
        self.assertEqual(meta["hunk_anchor_metadata"], {"annotated": metadata})
        self.assertIn("Original &amp; underlined", html)
        self.assertIn("Second body paragraph", html)

    def test_render_legacy_review_with_history_without_migration(self) -> None:
        self.workspace.mkdir()
        write_docx(self.workspace / "baseline.docx")
        self.write_json("review.json", {"title": "Legacy wind review", "baseline_docx": "baseline.docx"})
        self.write_json("hunks-first.json", [{"id": "first", "anchors": [{"p": [2]}], "proposal": ["Legacy edit"]}])
        self.write_json("hunks-second.json", [{"id": "second", "source": ["Other legacy source"]}])
        self.write_json("history.json", [
            {"title": "Earlier decision", "before": ["Old wording"], "after": ["Updated"]},
        ])
        originals = {path: path.read_bytes() for path in self.workspace.iterdir()}
        html = self.render()
        for text in (
            "Legacy wind review", "Second body paragraph", "Legacy edit", "Other legacy source",
            "历史口径参考（只读）", "Earlier decision", "Old wording", "Updated",
        ):
            self.assertIn(text, html)
        self.assertEqual(set(self.workspace.iterdir()), {*originals, self.workspace / "review.html"})
        self.assertEqual({path: path.read_bytes() for path in originals}, originals)
