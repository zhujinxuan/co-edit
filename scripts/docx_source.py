"""OOXML (.docx) anchor reader and HTML renderer for co-edit.

Refactored from kangping/2026-12-06-wind-tender-review/store/wind-edit-review-1ffbe06c
with externalized media asset support (avoiding base64 HTML bloat when desired).
"""

from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path, PurePosixPath
from posixpath import normpath
from xml.etree import ElementTree as ET
from zipfile import ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
BLIP_TAG = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
EMBED_ATTR = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"

WORD_RUN_BREAKS = {
    W + "tab": "\t",
    W + "ptab": "\t",
    W + "br": "\n",
    W + "cr": "\n",
    W + "noBreakHyphen": "\u2011",
    W + "softHyphen": "\u00ad",
}

IMAGE_MIMES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def index_label(numbers: list[int]) -> str:
    if not numbers:
        return ""
    ranges: list[str] = []
    start = end = numbers[0]
    for number in numbers[1:]:
        if number == end + 1:
            end = number
        else:
            ranges.append(f"{start}–{end}" if start != end else str(start))
            start = end = number
    ranges.append(f"{start}–{end}" if start != end else str(start))
    return "、".join(ranges)


def _at(elements: list[ET.Element], index: int, where: str) -> ET.Element:
    if type(index) is not int or not 1 <= index <= len(elements):
        raise ValueError(
            f"{where} must be a 1-based integer within 1–{len(elements)}; got {index!r}"
        )
    return elements[index - 1]


def _indexed(elements: list[ET.Element], indices: list[int], where: str):
    if not isinstance(indices, list) or not indices:
        raise ValueError(f"{where} must be a nonempty array of 1-based integers")
    seen: set[int] = set()
    for index in indices:
        node = _at(elements, index, where)
        if index in seen:
            raise ValueError(f"{where} repeats index {index}")
        seen.add(index)
        yield index, node


class WordSource:
    """Read-only OOXML body extractor supporting /body/p[n] and /body/tbl[n]."""

    def __init__(
        self,
        docx_path: Path,
        assets_dir: Path | None = None,
        assets_url_prefix: str = "assets",
        inline_assets: bool = False,
    ):
        self.docx_path = docx_path
        self.assets_dir = assets_dir
        self.assets_url_prefix = assets_url_prefix.rstrip("/")
        self.inline_assets = inline_assets
        self._extracted: dict[str, str] = {}

        with ZipFile(docx_path, "r") as zf:
            body = ET.fromstring(zf.read("word/document.xml")).find(W + "body")
            if body is None:
                raise ValueError(f"{docx_path} has no Word document body")
            self.paragraphs = body.findall(W + "p")
            self.tables = body.findall(W + "tbl")
            rels = ET.fromstring(zf.read("word/_rels/document.xml.rels"))
            self.images = {
                rel.attrib["Id"]: rel.attrib["Target"]
                for rel in rels
                if rel.attrib.get("Type", "").endswith("/image")
                and rel.get("TargetMode") != "External"
            }
            self._media_bytes: dict[str, bytes] = {}
            for target in set(self.images.values()):
                member = normpath(target if target.startswith("/") else f"/word/{target}").lstrip("/")
                if member in zf.namelist():
                    self._media_bytes[member] = zf.read(member)

    def _image_src(self, member: str, ext: str) -> str | None:
        raw = self._media_bytes.get(member)
        if raw is None:
            return None
        mime = IMAGE_MIMES.get(ext)
        if not mime:
            return None
        if self.inline_assets or self.assets_dir is None:
            encoded = b64encode(raw).decode("ascii")
            return f"data:{mime};base64,{encoded}"
        if member not in self._extracted:
            self.assets_dir.mkdir(parents=True, exist_ok=True)
            digest = sha256(raw).hexdigest()[:10]
            stem = PurePosixPath(member).stem
            filename = f"docx-{stem}-{digest}{ext}"
            out_path = self.assets_dir / filename
            if not out_path.exists():
                out_path.write_bytes(raw)
            self._extracted[member] = f"{self.assets_url_prefix}/{filename}"
        return self._extracted[member]

    def drawing_html(self, drawing: ET.Element) -> str:
        figures: list[str] = []
        for image in drawing.iter(BLIP_TAG):
            target = self.images.get(image.get(EMBED_ATTR, ""), "")
            if not target:
                continue
            ext = PurePosixPath(target).suffix.lower()
            member = normpath(target if target.startswith("/") else f"/word/{target}").lstrip("/")
            src = self._image_src(member, ext)
            if not src:
                continue
            figures.append(
                f'<img class="word-figure" src="{escape(src, quote=True)}"'
                ' loading="lazy" alt="原件内嵌图片">'
            )
        return "".join(figures) or '<span class="source-location">［原件有图形，此处未显示］</span>'

    def paragraph_html(self, paragraph: ET.Element) -> str:
        parts: list[str] = []
        for run in paragraph.iter(W + "r"):
            value = "".join(
                (child.text or "") if child.tag == W + "t" else WORD_RUN_BREAKS.get(child.tag, "")
                for child in run
            )
            if value:
                escaped = escape(value)
                underline = run.find(f"{W}rPr/{W}u")
                if underline is not None and underline.get(W + "val") not in ("none", "0", "false"):
                    escaped = f"<u>{escaped}</u>"
                parts.append(escaped)
            for drawing in run.findall(W + "drawing"):
                parts.append(self.drawing_html(drawing))
        return "".join(parts)

    def render_table(self, table: ET.Element, table_index: int, anchor: dict, where: str) -> str:
        rows = table.findall(W + "tr")
        location = f"/body/tbl[{table_index}]"
        if "rows" in anchor:
            chosen = list(_indexed(rows, anchor["rows"], f"{where}.rows"))
            selected = index_label([i for i, _ in chosen])
            omitted = "；未列行已省略" if len(chosen) != len(rows) else ""
            scope = f"显示原表第 {selected} 行（共 {len(rows)} 行{omitted}）"
        else:
            chosen = list(enumerate(rows, 1))
            scope = f"全表，共 {len(rows)} 行"

        rendered_rows: list[str] = []
        for row_index, row in chosen:
            cells: list[str] = []
            for cell in row.findall(W + "tc"):
                span = cell.find(f"{W}tcPr/{W}gridSpan")
                colspan = "" if span is None else f' colspan="{int(span.attrib[W + "val"])}"'
                content = "".join(f"<p>{self.paragraph_html(p)}</p>" for p in cell.findall(W + "p"))
                cells.append(f"<td{colspan}>{content}</td>")
            header = ' class="source-header"' if row.find(f"{W}trPr/{W}tblHeader") is not None else ""
            rendered_rows.append(
                f'<tr{header} data-source-row="{row_index}">'
                f'<th scope="row" class="row-number" aria-label="原表第 {row_index} 行">{row_index}</th>'
                f'{"".join(cells)}</tr>'
            )
        return (
            f'<div class="source-block table-scroll" tabindex="0" role="region"'
            f' aria-label="原件表格 {location}">'
            f'<table class="source-table" data-source-table="{table_index}">'
            f'<caption>原件表格 · {location} · {scope}</caption>'
            f'<tbody>{"".join(rendered_rows)}</tbody></table></div>'
        )

    def render_anchor(self, anchor: dict, where: str) -> str:
        if not isinstance(anchor, dict):
            raise ValueError(f"{where} must be an object")
        keys = set(anchor)
        if keys == {"p"}:
            chosen = list(_indexed(self.paragraphs, anchor["p"], f"{where}.p"))
            location = f"/body/p[{index_label([i for i, _ in chosen])}]"
            content = "".join(
                f'<p data-source-paragraph="{i}">{self.paragraph_html(p)}</p>' for i, p in chosen
            )
            return (
                f'<figure class="source-block"><figcaption class="source-location">'
                f'原件段落 · {location}</figcaption><blockquote class="source-quote">{content}</blockquote></figure>'
            )
        if keys in ({"tbl"}, {"tbl", "rows"}):
            idx = anchor["tbl"]
            return self.render_table(_at(self.tables, idx, f"{where}.tbl"), idx, anchor, where)
        raise ValueError(f"{where} must select paragraphs via 'p' or a table via 'tbl' (+ optional 'rows')")
