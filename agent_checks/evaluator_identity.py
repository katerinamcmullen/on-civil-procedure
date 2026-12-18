from __future__ import annotations

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).parents[1]
_PACKAGE_ROOT = _ROOT / "src" / "ontario_civil_procedure"
_SHARED_AGENT_FILES = (
    "codex.py",
    "evaluator_identity.py",
    "retrieval_evidence.py",
    "typed_mcp_results.py",
)
_SHARED_RUNTIME_FILES = (
    "_artifacts.py",
    "_json_scalar.py",
    "_rule_structure.py",
    "model.py",
    "packets.py",
)


def evaluator_manifest(agent_files: tuple[str, ...]) -> tuple[str, ...]:
    agent_labels = {
        f"agent_checks/{filename}" for filename in (*agent_files, *_SHARED_AGENT_FILES)
    }
    runtime_labels = {
        f"src/ontario_civil_procedure/{filename}"
        for filename in _SHARED_RUNTIME_FILES
    }
    return tuple(sorted(agent_labels | runtime_labels))


def evaluator_digest(
    version: str,
    *,
    agent_files: tuple[str, ...],
    policy: dict[str, Any] | None = None,
) -> str:
    digest = sha256(version.encode())
    if policy is not None:
        digest.update(b"policy\0")
        digest.update(
            json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()
        )
        digest.update(b"\0")
    for label in evaluator_manifest(agent_files):
        digest.update(label.encode())
        digest.update(b"\0")
        digest.update((_ROOT / label).read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def retrieval_source_digest() -> str:
    """Identify the local Python package source used by MCP retrieval."""

    digest = sha256()
    for path in sorted(_PACKAGE_ROOT.rglob("*.py")):
        digest.update(path.relative_to(_PACKAGE_ROOT).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def tracked_repository_identity() -> dict[str, str | bool]:
    """Identify the clean tracked repository state used for an evaluation."""

    try:
        commit = subprocess.run(
            ("git", "rev-parse", "HEAD"),
            cwd=_ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        status = subprocess.run(
            ("git", "status", "--porcelain", "--untracked-files=no"),
            cwd=_ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        tracked = subprocess.run(
            ("git", "ls-files", "-z"),
            cwd=_ROOT,
            check=True,
            capture_output=True,
        ).stdout.split(b"\0")
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("could not identify the tracked repository state") from error
    content = sha256()
    for raw_label in tracked:
        if not raw_label:
            continue
        label = raw_label.decode()
        content.update(raw_label)
        content.update(b"\0")
        path = _ROOT / label
        content.update(path.read_bytes() if path.is_file() else b"<missing>")
        content.update(b"\0")
    return {
        "commit": commit,
        "tracked_content_sha256": content.hexdigest(),
        "tracked_worktree_clean": not bool(status.strip()),
    }
