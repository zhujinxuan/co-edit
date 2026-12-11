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
from tempfile import NamedTemporaryFile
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


def _publish_image(path: Path, raw: bytes) -> None:
    # A second renderer or an asset request must never see a partially written image.
    tmp = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".docx-", suffix=".tmp", delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(raw)
        try:
            tmp.replace(path)
        except PermissionError:
            # On Windows an asset reader can hold open an identical file published by another renderer.
            if not path.is_file():
                raise
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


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
            self.paragraphs: list[ET.Element] = []
            self.tables: list[ET.Element] = []
            self._body: list[tuple[str, int, ET.Element]] = []
            self._positions: dict[tuple[str, int], int] = {}
            for node in body:
                if node.tag == W + "p":
                    kind, elements = "p", self.paragraphs
                elif node.tag == W + "tbl":
                    kind, elements = "tbl", self.tables
                else:
                    continue
                elements.append(node)
                index = len(elements)
                self._body.append((kind, index, node))
                self._positions[kind, index] = len(self._body)
            self.images: dict[str, str] = {}
            self._media_bytes: dict[str, bytes] = {}
            try:
                rels = zf.read("word/_rels/document.xml.rels")
            except KeyError:
                # A document without relationships need not have this part.
                return
            for rel in ET.fromstring(rels):
                if rel.get("Type", "").endswith("/image") and rel.get("TargetMode") != "External":
                    target = rel.attrib["Target"]
                    member = normpath(target if target.startswith("/") else f"/word/{target}").lstrip("/")
                    self.images[rel.attrib["Id"]] = member
            for member in set(self.images.values()):
                try:
                    self._media_bytes[member] = zf.read(member)
                except KeyError:
                    continue

    @property
    def body_size(self) -> int:
        return len(self._body)

    def anchor_positions(self, anchor: dict) -> list[int]:
        """Translate a hunk anchor to one-based positions in mixed body order."""
        if "p" in anchor:
            return [self._positions["p", index] for index in anchor["p"]]
        return [self._positions["tbl", anchor["tbl"]]]

    def context_window(self, direction: str, anchor_index: int, count: int) -> tuple[list[dict], bool]:
        """Render up to count neighbors in document order, excluding the cursor."""
        if not 1 <= anchor_index <= self.body_size:
            raise IndexError(f"anchor_index must be between 1 and {self.body_size}")
        if direction == "before":
            start, stop = max(1, anchor_index - count), anchor_index
            has_more = start > 1
        else:
            start, stop = anchor_index + 1, min(self.body_size + 1, anchor_index + count + 1)
            has_more = stop <= self.body_size
        result = []
        for position in range(start, stop):
            kind, index, node = self._body[position - 1]
            html = (
                f"<p>{self.paragraph_html(node)}</p>"
                if kind == "p" else self.render_table(node, index, {}, f"context[{position}]")
            )
            result.append({"body_index": position, "anchor": f"/body/{kind}[{index}]", "html": html})
        return result, has_more

    def _image_src(self, member: str) -> str | None:
        if member in self._extracted:
            return self._extracted[member]
        raw = self._media_bytes.get(member)
        if raw is None:
            return None
        ext = PurePosixPath(member).suffix.lower()
        if ext == ".jpeg":
            ext = ".jpg"
        mime = IMAGE_MIMES.get(ext)
        if not mime:
            return None
        if self.inline_assets:
            encoded = b64encode(raw).decode("ascii")
            src = f"data:{mime};base64,{encoded}"
        elif self.assets_dir is not None:
            self.assets_dir.mkdir(parents=True, exist_ok=True)
            filename = f"docx-{sha256(raw).hexdigest()}{ext}"
            out_path = self.assets_dir / filename
            if not out_path.exists():
                _publish_image(out_path, raw)
            src = f"{self.assets_url_prefix}/{filename}"
        else:
            return None
        self._extracted[member] = src
        return src

    def drawing_html(self, drawing: ET.Element) -> str:
        figures: list[str] = []
        for image in drawing.iter(BLIP_TAG):
            member = self.images.get(image.get(EMBED_ATTR, ""))
            if not member:
                continue
            src = self._image_src(member)
            if not src:
                continue
            figures.append(
                f'<img class="word-figure" src="{escape(src, quote=True)}"'
                ' loading="lazy" alt="原件内嵌图片">'
            )
        return "".join(figures) or '<span class="source-location">［原件有图形，此处未显示］</span>'

    def paragraph_html(self, paragraph: ET.Element) -> str:
        parts: list[str] = []
        text: list[str] = []

        def flush_text(underlined: bool) -> None:
            if text:
                value = escape("".join(text))
                parts.append(f"<u>{value}</u>" if underlined else value)
                text.clear()

        for run in paragraph.iter(W + "r"):
            underline = run.find(f"{W}rPr/{W}u")
            underlined = underline is not None and underline.get(W + "val") not in ("none", "0", "false")
            for child in run:
                if child.tag == W + "drawing":
                    flush_text(underlined)
                    parts.append(self.drawing_html(child))
                else:
                    value = (child.text or "") if child.tag == W + "t" else WORD_RUN_BREAKS.get(child.tag, "")
                    if value:
                        text.append(value)
            flush_text(underlined)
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
            flag = row.find(f"{W}trPr/{W}tblHeader")
            is_header = flag is not None and flag.get(W + "val") not in ("0", "false", "off")
            header = ' class="source-header"' if is_header else ""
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
