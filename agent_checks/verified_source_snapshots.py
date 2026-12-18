"""Load reviewed page and document snapshots from source manifests."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urldefrag

from .mcp_web_comparison import OfficialPageSnapshot, OfficialRawSnapshot


@dataclass(frozen=True, slots=True)
class VerifiedSourceSnapshots:
    pages: dict[str, OfficialPageSnapshot]
    raw: dict[str, OfficialRawSnapshot]


def load_verified_source_snapshots(
    paths: tuple[Path, ...],
) -> VerifiedSourceSnapshots:
    """Collect every hash-bound official source in verified manifests."""

    pages: dict[str, OfficialPageSnapshot] = {}
    raw: dict[str, OfficialRawSnapshot] = {}
    for path in paths:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if (
            not isinstance(manifest, dict)
            or manifest.get("verification_status") != "verified"
        ):
            raise ValueError(f"source manifest is not verified: {path.name}")
        _collect(manifest, pages=pages, raw=raw, source=path.name)
    return VerifiedSourceSnapshots(pages=pages, raw=raw)


def source_url_key(url: str) -> str:
    return urldefrag(url).url.rstrip("/")


def _collect(
    value: object,
    *,
    pages: dict[str, OfficialPageSnapshot],
    raw: dict[str, OfficialRawSnapshot],
    source: str,
) -> None:
    if isinstance(value, list):
        for item in value:
            _collect(item, pages=pages, raw=raw, source=source)
        return
    if not isinstance(value, dict):
        return

    url = value.get("requested_url", value.get("url"))
    if isinstance(url, str):
        visible_digest = value.get(
            "visible_content_sha256",
            value.get("official_page_sha256"),
        )
        if isinstance(visible_digest, str):
            _add(
                pages,
                source_url_key(url),
                OfficialPageSnapshot(url, visible_digest),
                source,
            )
        raw_digest = value.get("raw_sha256")
        content_type = value.get("content_type")
        if isinstance(raw_digest, str) and isinstance(content_type, str):
            _add(
                raw,
                source_url_key(url),
                OfficialRawSnapshot(url, content_type, raw_digest),
                source,
            )
    for item in value.values():
        if isinstance(item, (dict, list)):
            _collect(item, pages=pages, raw=raw, source=source)


def _add(
    target: dict[str, Any],
    key: str,
    snapshot: Any,
    source: str,
) -> None:
    existing = target.get(key)
    if existing is not None and existing != snapshot:
        raise ValueError(f"conflicting source snapshots in {source}: {snapshot.url}")
    target[key] = snapshot
