"""Resolve read-only workspace and mounted assets for offline and HTTP reviews."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import quote

_ALIAS = re.compile(r"[a-zA-Z0-9_-]+")


def normalize_asset_mounts(workspace_dir: Path, raw: object) -> dict[str, Path]:
    """Convert the optional manifest map to named absolute roots."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("asset_mounts must map URL-safe aliases to directory paths")
    mounts = {}
    for alias, directory in raw.items():
        if not isinstance(alias, str) or not _ALIAS.fullmatch(alias):
            raise ValueError(f"invalid asset_mounts alias: {alias!r}")
        if not isinstance(directory, str) or not directory.strip():
            raise ValueError(f"asset_mounts.{alias} must name a directory path")
        mounts[alias] = (workspace_dir / directory).resolve()
    return mounts


def resolve_asset_reference(
    reference: str, *, assets_dir: Path, asset_mounts: Mapping[str, Path],
) -> Path | None:
    """Resolve an already decoded assets/<rel> or mounts/<alias>/<rel> file reference."""
    namespace, _, tail = reference.partition("/")
    if namespace == "assets":
        root = assets_dir
    elif namespace == "mounts":
        alias, _, tail = tail.partition("/")
        mount = asset_mounts.get(alias)
        if mount is None:
            return None
        root = mount
    else:
        return None

    parts = tail.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    if ":" in tail or "\\" in tail or any(ord(char) < 32 or ord(char) == 127 for char in tail):
        return None
    try:
        root = root.resolve()
        target = root.joinpath(*parts).resolve(strict=True)
        if target.is_relative_to(root) and target.is_file():
            return target
    except (OSError, RuntimeError, ValueError):
        # Missing paths, symlink loops, invalid names and inaccessible files are not assets.
        return None
    return None


def static_asset_url(target: Path, output_dir: Path) -> str:
    """Make a URL relative to the output page, including when it lives outside the workspace."""
    try:
        return quote(Path(os.path.relpath(target, output_dir)).as_posix())
    except ValueError:
        # Windows cannot express a relative path between volumes.
        return target.absolute().as_uri()
