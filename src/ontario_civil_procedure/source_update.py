"""Safe checking and replacement of complete generated source families."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from ._artifacts import canonical_bytes
from .model import VerificationStatus

ReviewDateOption = Literal["--verified-on", "--reviewed-on"]
_OUTPUT_SUFFIXES = {
    "authorities": ".yaml",
    "forms": ".yaml",
    "manifests": ".json",
}


@dataclass(frozen=True, slots=True)
class GeneratedUpdate:
    files: tuple[tuple[str, bytes], ...]
    ownership_manifest: str
    summary: str
    legacy_owned_paths: tuple[str, ...] = ()


GeneratedUpdateBuilder = Callable[[Path, date, VerificationStatus], GeneratedUpdate]


def run_generated_update(
    argv: list[str] | None,
    *,
    default_source_root: Path,
    build: GeneratedUpdateBuilder,
    review_date_option: ReviewDateOption = "--verified-on",
) -> int:
    """Run the conventional check-or-write CLI for one generated family."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, default=default_source_root)
    parser.add_argument(
        review_date_option,
        dest="reviewed_on",
        type=date.fromisoformat,
        required=True,
    )
    parser.add_argument(
        "--verification-status",
        choices=tuple(item.value for item in VerificationStatus),
        default=VerificationStatus.VERIFIED.value,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)

    source_root = arguments.source_root.resolve()
    update = build(
        source_root,
        arguments.reviewed_on,
        VerificationStatus(arguments.verification_status),
    )
    return synchronize_generated_update(
        source_root,
        update,
        write=arguments.write,
    )


def synchronize_generated_update(
    source_root: Path,
    update: GeneratedUpdate,
    *,
    write: bool,
) -> int:
    """Compare or safely replace all outputs declared by one family."""

    source_root = source_root.resolve()
    files = _files_with_ownership(update)
    targets = {
        relative: _safe_target(source_root, relative) for relative in files
    }
    previous = _previous_owned_paths(source_root, update)
    previous_targets = {
        relative: _safe_target(source_root, relative) for relative in previous
    }
    stale = tuple(sorted(previous.difference(files)))
    differences = tuple(
        relative
        for relative, content in files.items()
        if not targets[relative].is_file()
        or targets[relative].read_bytes() != content
    )
    remaining = tuple(
        relative
        for relative in stale
        if previous_targets[relative].exists()
    )
    for relative in remaining:
        if not previous_targets[relative].is_file():
            raise RuntimeError(
                f"manifest-owned generated path is not a file: {relative}"
            )

    if not write:
        for relative in differences:
            print(
                f"generated file differs or is missing: {relative}",
                file=sys.stderr,
            )
        for relative in remaining:
            print(f"stale generated file remains: {relative}", file=sys.stderr)
        if differences or remaining:
            return 1
    else:
        for relative, content in files.items():
            if relative != update.ownership_manifest:
                _atomic_replace(targets[relative], content)
        for relative in remaining:
            previous_targets[relative].unlink()
        _atomic_replace(
            targets[update.ownership_manifest],
            files[update.ownership_manifest],
        )

    print(update.summary)
    return 0


def _files_with_ownership(update: GeneratedUpdate) -> dict[str, bytes]:
    files = dict(update.files)
    if len(files) != len(update.files):
        raise ValueError("generated update repeats an output path")
    manifest = files.get(update.ownership_manifest)
    if manifest is None:
        raise ValueError("generated update does not contain its ownership manifest")
    payload = _manifest_payload(manifest)
    payload["generated_paths"] = sorted(files)
    files[update.ownership_manifest] = canonical_bytes(payload) + b"\n"
    return files


def _previous_owned_paths(source_root: Path, update: GeneratedUpdate) -> set[str]:
    manifest = _safe_target(source_root, update.ownership_manifest)
    if not manifest.exists():
        return set(update.legacy_owned_paths)
    if not manifest.is_file():
        raise RuntimeError("existing ownership manifest is not a regular file")
    payload = _manifest_payload(manifest.read_bytes())
    paths = payload.get("generated_paths")
    if paths is None:
        return set(update.legacy_owned_paths)
    if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
        raise ValueError("generated_paths must be a list of relative paths")
    if len(paths) != len(set(paths)):
        raise ValueError("generated_paths contains duplicate paths")
    return set(paths)


def _manifest_payload(content: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("ownership manifest must be a UTF-8 JSON object") from error
    if not isinstance(payload, dict):
        raise ValueError("ownership manifest must be a UTF-8 JSON object")
    return payload


def _safe_target(source_root: Path, relative: str) -> Path:
    path = PurePosixPath(relative)
    suffix = _OUTPUT_SUFFIXES.get(path.parts[0]) if path.parts else None
    if (
        not relative
        or path.is_absolute()
        or path.as_posix() != relative
        or len(path.parts) != 2
        or suffix is None
        or path.suffix != suffix
        or "\\" in relative
        or ":" in relative
    ):
        raise ValueError(f"unsafe generated output path: {relative!r}")
    target = source_root.joinpath(*path.parts)
    current = source_root
    for part in path.parts:
        current /= part
        if current.is_symlink():
            raise RuntimeError(f"generated output path contains a symlink: {relative}")
    return target


def _atomic_replace(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
    )
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o644)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
