"""Load per-draft manifests, grouped hunks, and review metadata from disk."""

from __future__ import annotations

import hashlib
import json
import os
import re
from base64 import b64encode
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.parse import quote

from .assets import normalize_asset_mounts, resolve_asset_reference, static_asset_url
from .docx_source import AnchorSelection, WordSource
from .ui_template import (
    ProposalFigure,
    ProposalTable,
    _paragraphs_html,
    render_hunk_payload,
    render_page,
    render_proposal_body,
    sanitize_source_html,
)

DEFAULT_CONTEXT_COUNT = 3

FileStamp = tuple[Path, int, int, int, int]


def file_stamp(path: Path | None) -> FileStamp | None:
    if path is None:
        return None
    try:
        info = path.stat()
    except OSError:
        return None
    return (path, info.st_mtime_ns, info.st_ctime_ns, info.st_size, info.st_ino)


_UNSAFE_SLUG_CHARS = re.compile(r"[^a-zA-Z0-9_-]+")
_FIGURE_MIMES = {
    ".gif": "image/gif",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}


@dataclass(frozen=True)
class WorkspaceSnapshot:
    """Normalized workspace data for full-page, push, and incremental review requests."""

    workspace_id: str
    manifest_path: Path
    title: str
    intro: str
    source_name: str
    source_sha256: str
    review_revision: str
    structural_fingerprint: str
    columns: list[dict]
    groups: list[dict]
    hunks: dict[str, dict]
    references: list[str]
    history: list[dict]
    asset_mounts: dict[str, Path]
    hunk_anchor_metadata: dict[str, dict]
    default_session_id: str
    word_source: WordSource | None
    context_links: dict[int, list[str]]

    def context_window(self, direction: str, anchor_index: int, count: int) -> dict:
        if self.word_source is None:
            return {"elements": [], "has_more": False, "previews": {}}
        elements, has_more = self.word_source.context_window(direction, anchor_index, count)
        previews = {}
        for element in elements:
            element["revisions"] = self.context_links.get(element["body_index"], [])
            for hunk_id in element["revisions"]:
                if hunk_id not in previews:
                    patch = self.hunk_payload(hunk_id)
                    preview = patch["preview"]
                    previews[hunk_id] = {
                        "anchors": preview["anchors"],
                        "proposals": {column: patch["lanes"][column] for column in preview["proposal_columns"]},
                    }
        return {"elements": elements, "has_more": has_more, "previews": previews}

    @property
    def hunk_hashes(self) -> dict[str, str]:
        """Return the per-hunk content identities in workspace display order."""
        return {hunk_id: hunk["hunk_hash"] for hunk_id, hunk in self.hunks.items()}

    def hunk_payload(self, hunk_id: str) -> dict:
        """Render one hunk for a patch; raise KeyError if the ID is unknown."""
        return render_hunk_payload(self.hunks[hunk_id], self.columns)


def default_workspace_slug(directory: Path) -> str:
    name = directory.name
    if name and not _UNSAFE_SLUG_CHARS.search(name):
        return name
    slug = _UNSAFE_SLUG_CHARS.sub("-", name).strip("-")
    return slug or f"workspace-{hashlib.sha256(os.fsencode(name)).hexdigest()[:12]}"


def checked_workspace_slug(name: object) -> str:
    if not isinstance(name, str) or not name or _UNSAFE_SLUG_CHARS.search(name):
        raise ValueError(f"invalid workspace name {name!r}: use letters, numbers, '-' or '_'")
    return name


def manifest_workspace_slug(directory: Path, manifest: dict) -> str:
    if "workspace_id" in manifest:
        return checked_workspace_slug(manifest["workspace_id"])
    return default_workspace_slug(directory)


def configured_session_id(manifest: dict, default_session_id: str) -> str:
    value = manifest.get("session_id")
    return (value.strip() if isinstance(value, str) else "") or default_session_id.strip()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _json_proposal_block(block: object) -> tuple:
    if isinstance(block, ProposalTable):
        return ("table", block.caption, block.headers, block.rows)
    if isinstance(block, ProposalFigure):
        return ("figure", block.reference, block.content_sha256, block.caption, block.alt)
    raise TypeError(f"{type(block).__name__} is not a JSON value or proposal block")


def _sha256_json(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=_json_proposal_block)
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with NamedTemporaryFile(
            mode="w", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", encoding="utf-8", delete=False,
        ) as stream:
            tmp = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _normalize_columns(raw_columns: list[dict] | None, has_multi_proposals: list[str], has_notes: bool) -> list[dict]:
    if raw_columns:
        cols = []
        for col in raw_columns:
            cols.append({
                "id": str(col["id"]),
                "label": str(col["label"]),
                "role": str(col["role"]),
                "default_visible": col.get("default_visible", True),
                "weight": col.get("weight", 4),
            })
        return cols

    cols = [
        {"id": "source", "label": "原文上下文", "role": "source", "default_visible": True, "weight": 5},
    ]
    if has_notes:
        cols.append({"id": "notes", "label": "编辑评注", "role": "notes", "default_visible": False, "weight": 3})
    if has_multi_proposals:
        for key in has_multi_proposals:
            cols.append({"id": key, "label": key, "role": "proposal", "default_visible": True, "weight": 4})
    else:
        cols.append({"id": "proposal", "label": "建议改文", "role": "proposal", "default_visible": True, "weight": 4})
    cols.append({"id": "comment", "label": "我的批注", "role": "comment", "default_visible": True, "weight": 3})
    return cols


def manifest_path(workspace_dir: Path) -> Path:
    native = workspace_dir / "coedit.json"
    legacy = workspace_dir / "review.json"
    return legacy if not native.is_file() and legacy.is_file() else native


def _hunk_files(directory: Path, pattern: str) -> list[Path]:
    return sorted(
        p for p in directory.glob(pattern)
        if not p.name.startswith(".") and not p.name.endswith(".tmp.json") and p.is_file()
    )


def read_manifest(workspace_dir: Path) -> dict[str, Any]:
    path = manifest_path(workspace_dir)
    if not path.is_file():
        raise FileNotFoundError(f"No coedit.json (or review.json) found in {workspace_dir}")
    manifest = read_json(path)
    if not isinstance(manifest, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    if path.name == "coedit.json":
        return manifest
    # Legacy kangping wind-edit-review compatibility.
    return {
        "workspace_id": default_workspace_slug(workspace_dir),
        "title": manifest.get("title") or workspace_dir.name,
        "intro": manifest.get("intro", ""),
        "baseline_docx": manifest.get("baseline_docx", ""),
        "groups": [
            {"id": p.stem, "title": p.stem, "file": p.name} for p in _hunk_files(workspace_dir, "hunks-*.json")
        ],
        "history_file": "history.json" if (workspace_dir / "history.json").is_file() else "",
        "refs": manifest.get("refs", []),
    }


def workspace_groups(workspace_dir: Path, manifest: dict[str, Any]) -> list[dict]:
    groups = manifest.get("groups")
    if groups:
        return groups
    return [
        {"id": p.stem, "title": p.stem, "file": f"hunks/{p.name}"}
        for p in _hunk_files(workspace_dir / "hunks", "*.json")
    ]


def _proposal_reader(
    *,
    local_assets_dir: Path,
    asset_mounts: dict[str, Path],
    assets_url_prefix: str,
    mounts_url_prefix: str,
    static_dir: Path,
    inline_assets: bool,
    server_mode: bool,
    figure_inputs: dict[str, FileStamp | None],
    figure_digests: dict[str, str],
) -> Callable[[dict, str], dict[str, list[str | ProposalFigure | ProposalTable]]]:
    resolved: dict[str, tuple[Path, str, str]] = {}
    by_target: dict[Path, tuple[str, str]] = {}

    def read_figure(src: str, where: str) -> tuple[Path, str, str]:
        if src not in resolved:
            target = resolve_asset_reference(src, assets_dir=local_assets_dir, asset_mounts=asset_mounts)
            figure_inputs[src] = file_stamp(target)
            mime = _FIGURE_MIMES.get(target.suffix.lower()) if target is not None else None
            if target is None or mime is None:
                raise ValueError(f"{where}.src does not resolve to a supported image: {src!r}")
            if target not in by_target:
                if inline_assets:
                    raw = target.read_bytes()
                    digest = hashlib.sha256(raw).hexdigest()
                    url = f"data:{mime};base64,{b64encode(raw).decode('ascii')}"
                else:
                    digest, url = _sha256_file(target), ""
                by_target[target] = (digest, url)
            digest, url = by_target[target]
            figure_digests[src] = digest
            resolved[src] = (target, digest, url)
        return resolved[src]

    def proposal_blocks(value: object, where: str) -> list[str | ProposalFigure | ProposalTable]:
        if isinstance(value, str):
            return [value]
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError(f"{where} must be text or a list of paragraphs, tables, and figures")

        blocks: list[str | ProposalFigure | ProposalTable] = []
        for index, block in enumerate(value):
            if isinstance(block, str):
                blocks.append(block)
                continue
            at = f"{where}[{index}]"
            if not isinstance(block, dict):
                raise ValueError(f"{at} must be a paragraph, table, or figure block")
            btype = block.get("type")
            if btype == "table":
                headers = block.get("headers", [])
                rows = block.get("rows", [])
                caption = block.get("caption", "")
                if not isinstance(headers, list) or not all(isinstance(h, str) for h in headers):
                    raise ValueError(f"{at}.headers must be a list of strings")
                if not isinstance(rows, list) or not all(
                    isinstance(r, list) and all(isinstance(c, str) for c in r) for r in rows
                ):
                    raise ValueError(f"{at}.rows must be a list of string lists")
                if not isinstance(caption, str):
                    raise ValueError(f"{at}.caption must be text")
                blocks.append(
                    ProposalTable(
                        headers=tuple(headers),
                        rows=tuple(tuple(r) for r in rows),
                        caption=caption,
                    )
                )
                continue
            if btype != "figure":
                raise ValueError(f"{at} must be a paragraph, table, or figure block")
            src, alt, caption = block.get("src"), block.get("alt", ""), block.get("caption", "")
            if not isinstance(src, str):
                raise ValueError(f"{at}.src must be an assets/<file> or mounts/<alias>/<file> reference")
            if not isinstance(alt, str) or not isinstance(caption, str):
                raise ValueError(f"{at}.alt and {at}.caption must be text")
            target, digest, url = read_figure(src, at)
            if server_mode and not inline_assets:
                namespace, _, tail = src.partition("/")
                prefix = assets_url_prefix if namespace == "assets" else mounts_url_prefix
                url = f"{prefix.rstrip('/')}/{quote(tail)}?v={digest}"
            elif not inline_assets:
                url = static_asset_url(target, static_dir)
            blocks.append(ProposalFigure(src=url, reference=src, content_sha256=digest, alt=alt, caption=caption))
        return blocks

    def proposals_for(row: dict, where: str) -> dict[str, list[str | ProposalFigure | ProposalTable]]:
        if isinstance(row.get("proposals"), dict):
            return {k: proposal_blocks(v, f"{where}.proposals[{k!r}]") for k, v in row["proposals"].items()}
        if "proposal" in row:
            return {"proposal": proposal_blocks(row["proposal"], f"{where}.proposal")}
        return {}

    return proposals_for


def _baseline_path(workspace_dir: Path, manifest: dict) -> Path | None:
    baseline = manifest.get("baseline_docx")
    if not baseline:
        return None
    docx_path = Path(baseline)
    if not docx_path.is_absolute():
        docx_path = (workspace_dir / docx_path).resolve()
    if not docx_path.is_file():
        raise FileNotFoundError(f"baseline_docx not found: {docx_path}")
    return docx_path


def group_file_path(workspace_dir: Path, group: dict) -> Path | None:
    if "hunks" in group:
        return None
    workspace_dir = workspace_dir.resolve()
    relative = Path(group["file"])
    if relative.anchor:
        raise ValueError(f"group file must stay inside the workspace: {relative}")
    try:
        path = (workspace_dir / relative).resolve()
    except RuntimeError as exc:
        raise ValueError(f"cannot resolve group file: {relative}") from exc
    if not path.is_relative_to(workspace_dir):
        raise ValueError(f"group file must stay inside the workspace: {relative}")
    return path


def _read_group(workspace_dir: Path, group: dict) -> tuple[list[dict], bytes, Path | None]:
    path = group_file_path(workspace_dir, group)
    if path is None:
        return group["hunks"], b"", None
    raw = path.read_bytes()
    return json.loads(raw.decode("utf-8-sig")), raw, path


def _resolve_hunk_anchors(source: WordSource | None, row: dict, where: str) -> list[AnchorSelection]:
    anchors = row.get("anchors", [])
    if not isinstance(anchors, list):
        raise ValueError(f"{where}.anchors must be an array")
    if source is None:
        if anchors:
            raise ValueError(f"{where} declares 'anchors' but baseline_docx is not configured")
        return []
    return [source.resolve_anchor(anchor, f"{where}.anchors[{i}]") for i, anchor in enumerate(anchors)]


def _update_proposal_keys(keys: dict[str, None], row: dict) -> None:
    proposals = row.get("proposals")
    if isinstance(proposals, dict):
        for key in proposals:
            keys[key] = None


def _positive_round(value: object, where: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{where} must be a positive integer")
    return value


def _reply_text(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where} must be text")
    return value


def _round_feedback(row: dict, where: str) -> dict:
    round_number = _positive_round(row.get("round", 1), f"{where}.round")
    reply = _reply_text(row.get("agent_reply", ""), f"{where}.agent_reply")
    history = row.get("reply_history", [])
    if not isinstance(history, list):
        raise ValueError(f"{where}.reply_history must be an array")
    normalized_history = []
    for index, entry in enumerate(history):
        at = f"{where}.reply_history[{index}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{at} must be an object")
        normalized_history.append({
            "round": _positive_round(entry.get("round"), f"{at}.round"),
            "comment": _reply_text(entry.get("comment", ""), f"{at}.comment"),
            "reply": _reply_text(entry.get("reply"), f"{at}.reply"),
            "at": _reply_text(entry.get("at", ""), f"{at}.at"),
        })
    return {"round": round_number, "agent_reply": reply, "reply_history": normalized_history}


def load_workspace_snapshot(
    workspace_dir: Path,
    *,
    assets_dir: Path | None,
    assets_url_prefix: str = "assets",
    mounts_url_prefix: str = "/mounts",
    output_dir: Path | None = None,
    inline_assets: bool = False,
    server_mode: bool = False,
    default_session_id: str = "",
    workspace_name: str | None = None,
    figure_inputs: dict[str, FileStamp | None] | None = None,
) -> WorkspaceSnapshot:
    """Read a workspace without rendering the full page."""
    manifest = read_manifest(workspace_dir)
    workspace_id = workspace_name or manifest_workspace_slug(workspace_dir, manifest)
    title = str(manifest.get("title") or workspace_id)
    intro = str(manifest.get("intro") or "")
    asset_mounts = normalize_asset_mounts(workspace_dir, manifest.get("asset_mounts"))
    local_assets_dir = assets_dir if assets_dir is not None else workspace_dir / "assets"
    static_dir = output_dir if output_dir is not None else workspace_dir
    if figure_inputs is None:
        figure_inputs = {}
    figure_digests: dict[str, str] = {}
    proposals_for = _proposal_reader(
        local_assets_dir=local_assets_dir, asset_mounts=asset_mounts, assets_url_prefix=assets_url_prefix,
        mounts_url_prefix=mounts_url_prefix, static_dir=static_dir, inline_assets=inline_assets,
        server_mode=server_mode, figure_inputs=figure_inputs, figure_digests=figure_digests,
    )

    docx_path = _baseline_path(workspace_dir, manifest)
    source_name = ""
    source_sha = ""
    word_source: WordSource | None = None
    if docx_path is not None:
        source_name = docx_path.name
        source_sha = _sha256_file(docx_path)
        word_source = WordSource(
            docx_path,
            assets_dir=local_assets_dir,
            assets_url_prefix=assets_url_prefix if server_mode else static_asset_url(local_assets_dir, static_dir),
            inline_assets=inline_assets,
        )

    all_proposal_keys: dict[str, None] = {}
    has_any_notes = False
    hunks_by_id: dict[str, dict] = {}
    loaded_groups: list[dict] = []
    group_structure: list[dict] = []
    hunk_anchor_metadata: dict[str, dict] = {}
    context_links: dict[int, list[str]] = {}
    rev_hasher = hashlib.sha256()
    rev_hasher.update(source_sha.encode("utf-8"))
    rev_hasher.update(json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8"))

    for g in workspace_groups(workspace_dir, manifest):
        gid = str(g["id"])
        gtitle = str(g.get("title") or gid)
        rows, raw_bytes, group_file = _read_group(workspace_dir, g)
        rev_hasher.update(raw_bytes)
        hunk_structure: list[tuple] = []

        hunks_out: list[dict] = []
        for idx, row in enumerate(rows):
            hid = str(row["id"])
            where = f"{gid}[{idx}]"
            notes = list(row.get("notes") or [])
            if notes:
                has_any_notes = True

            # Build source HTML from DOCX anchors and/or inline source text
            source_parts: list[str] = []
            context_bounds = None
            positions: list[int] = []
            selections = _resolve_hunk_anchors(word_source, row, where)
            if word_source is not None and selections:
                positions = sorted({position for selection in selections for position in selection.positions})
                for position in positions:
                    context_links.setdefault(position, []).append(hid)
                context_bounds = (min(positions), max(positions), word_source.body_size)
                source_parts.extend(word_source.render_anchor(selection) for selection in selections)
            if row.get("source"):
                src_val = row["source"]
                if isinstance(src_val, list):
                    source_parts.append(f'<blockquote class="source-quote">{_paragraphs_html(src_val)}</blockquote>')
                elif isinstance(src_val, str):
                    source_parts.append(f'<blockquote class="source-quote">{_paragraphs_html([src_val])}</blockquote>')
            if row.get("source_html"):
                source_parts.append(sanitize_source_html(str(row["source_html"])))
            source_html = "".join(source_parts) or '<p class="review-meta">（无原文内容）</p>'

            proposals = proposals_for(row, where)
            _update_proposal_keys(all_proposal_keys, row)

            anchor_metadata = {key: row[key] for key in ("para_id", "anchor_meta") if key in row}
            if anchor_metadata:
                hunk_anchor_metadata[hid] = anchor_metadata
            hunk = {
                "id": hid,
                "title": str(row.get("title") or hid),
                "status": str(row.get("status") or ""),
                "source_html": source_html,
                "notes": notes,
                "proposals": proposals,
                "context_bounds": context_bounds,
                "context_anchors": [selection.label for selection in selections],
                **anchor_metadata,
                **_round_feedback(row, where),
                "anchors": row.get("anchors", []),
            }
            hunk["hunk_hash"] = _sha256_json(hunk)
            hunk["group_file"] = group_file
            # Titles and context controls sit outside the lanes that a hot patch replaces.
            hunk_structure.append((hid, hunk["title"], positions))
            hunks_by_id[hid] = hunk
            hunks_out.append(hunk)
        loaded_groups.append({"id": gid, "title": gtitle, "hunks": hunks_out})
        group_structure.append({
            "id": gid,
            "title": gtitle,
            "file": group_file.relative_to(workspace_dir.resolve()).as_posix() if group_file is not None else None,
            "hunks": hunk_structure,
        })

    columns = _normalize_columns(manifest.get("columns"), list(all_proposal_keys), has_any_notes)
    history: list[dict] = []
    if manifest.get("history_file"):
        hp = workspace_dir / manifest["history_file"]
        if hp.is_file():
            history = read_json(hp)
    elif isinstance(manifest.get("history"), list):
        history = manifest["history"]

    refs = list(manifest.get("refs") or [])
    if figure_digests:
        rev_hasher.update(_sha256_json(figure_digests).encode("ascii"))
    review_revision = rev_hasher.hexdigest()
    structural_fingerprint = _sha256_json({
        "manifest": {key: value for key, value in manifest.items() if key != "groups"},
        "groups": group_structure,
        "columns": columns,
        "baseline_sha256": source_sha,
        "history": history,
    })
    return WorkspaceSnapshot(
        workspace_id=workspace_id,
        manifest_path=manifest_path(workspace_dir),
        title=title,
        intro=intro,
        source_name=source_name,
        source_sha256=source_sha,
        review_revision=review_revision,
        structural_fingerprint=structural_fingerprint,
        columns=columns,
        groups=loaded_groups,
        hunks=hunks_by_id,
        references=refs,
        history=history,
        asset_mounts=asset_mounts,
        hunk_anchor_metadata=hunk_anchor_metadata,
        default_session_id=configured_session_id(manifest, default_session_id),
        word_source=word_source,
        context_links=context_links,
    )


def load_workspace(
    workspace_dir: Path,
    *,
    assets_dir: Path | None,
    assets_url_prefix: str = "assets",
    mounts_url_prefix: str = "/mounts",
    output_dir: Path | None = None,
    inline_assets: bool = False,
    server_mode: bool = False,
    default_session_id: str = "",
    session_rows: list[dict[str, str]] | None = None,
    workspace_name: str | None = None,
    url_prefix: str = "",
) -> tuple[str, dict]:
    """Load coedit.json (or legacy review.json) and render full HTML + metadata."""
    snapshot = load_workspace_snapshot(
        workspace_dir,
        assets_dir=assets_dir,
        assets_url_prefix=assets_url_prefix,
        mounts_url_prefix=mounts_url_prefix,
        output_dir=output_dir,
        inline_assets=inline_assets,
        server_mode=server_mode,
        default_session_id=default_session_id,
        workspace_name=workspace_name,
    )
    return render_workspace(
        snapshot, workspace_dir, server_mode=server_mode, default_session_id=default_session_id,
        session_rows=session_rows, url_prefix=url_prefix,
    )


def render_workspace(
    snapshot: WorkspaceSnapshot, workspace_dir: Path, *, server_mode: bool, default_session_id: str,
    session_rows: list[dict[str, str]] | None, url_prefix: str,
) -> tuple[str, dict]:
    """Render a normalized snapshot without rereading its inputs."""

    html = render_page(
        workspace_id=snapshot.workspace_id,
        workspace_storage_id=hashlib.sha256(os.fsencode(os.path.normcase(workspace_dir.resolve()))).hexdigest(),
        title=snapshot.title,
        intro=snapshot.intro,
        source_name=snapshot.source_name,
        source_sha=snapshot.source_sha256,
        review_revision=snapshot.review_revision,
        structural_fingerprint=snapshot.structural_fingerprint,
        columns=snapshot.columns,
        groups=snapshot.groups,
        references=snapshot.references,
        history=snapshot.history,
        server_mode=server_mode,
        context_count=DEFAULT_CONTEXT_COUNT,
        default_session_id=snapshot.default_session_id or default_session_id.strip(),
        session_rows=session_rows,
        url_prefix=url_prefix,
    )
    meta = {
        "workspace_id": snapshot.workspace_id,
        "title": snapshot.title,
        "source_name": snapshot.source_name,
        "source_sha256": snapshot.source_sha256,
        "review_revision": snapshot.review_revision,
        "columns": snapshot.columns,
        "asset_mounts": snapshot.asset_mounts,
        "hunk_titles": {hunk_id: hunk["title"] for hunk_id, hunk in snapshot.hunks.items()},
        "hunk_anchor_metadata": snapshot.hunk_anchor_metadata,
    }
    return html, meta

