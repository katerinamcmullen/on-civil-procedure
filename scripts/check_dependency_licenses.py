"""Check that the reviewed licence inventory covers the universal lock."""

from __future__ import annotations

import argparse
import re
import tomllib
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).parents[1]
LOCK = ROOT / "uv.lock"
INVENTORY = ROOT / "docs" / "release" / "dependency-licenses.md"


def _canonical_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).casefold()


def _locked_packages() -> dict[tuple[str, str], tuple[str, str]]:
    lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
    packages: dict[tuple[str, str], tuple[str, str]] = {}
    for package in lock["package"]:
        if package.get("source", {}).get("editable") == ".":
            continue
        name = str(package["name"])
        version = str(package["version"])
        packages[(_canonical_name(name), version)] = (name, version)
    return packages


def _reviewed_packages() -> dict[tuple[str, str], tuple[str, str]]:
    packages: dict[tuple[str, str], tuple[str, str]] = {}
    for line in INVENTORY.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != 2 or cells[0] in {"Licence", "---"}:
            continue
        for item in cells[1].split(";"):
            matched = re.fullmatch(
                r"([A-Za-z][A-Za-z0-9_.-]*)\s+([^\s(]+)(?:\s+\(.*\))?",
                item.strip(),
            )
            if matched is None:
                raise SystemExit(f"unparseable dependency inventory entry: {item!r}")
            name, version = matched.groups()
            identity = (_canonical_name(name), version)
            if identity in packages:
                raise SystemExit(
                    f"duplicate dependency inventory entry: {name} {version}"
                )
            packages[identity] = (name, version)
    return packages


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--audit-requirements",
        type=Path,
        help="write every locked third-party name/version for platform-neutral audit",
    )
    arguments = parser.parse_args(argv)
    locked = _locked_packages()
    reviewed = _reviewed_packages()
    missing = sorted(locked[key] for key in locked.keys() - reviewed.keys())
    extra = sorted(reviewed[key] for key in reviewed.keys() - locked.keys())
    if missing or extra:
        details = []
        if missing:
            details.append(
                "missing: " + ", ".join(f"{name} {version}" for name, version in missing)
            )
        if extra:
            details.append(
                "not locked: "
                + ", ".join(f"{name} {version}" for name, version in extra)
            )
        raise SystemExit("dependency licence inventory is stale; " + "; ".join(details))
    if arguments.audit_requirements is not None:
        requirements = "".join(
            f"{name}=={version}\n" for name, version in sorted(locked.values())
        )
        arguments.audit_requirements.write_text(requirements, encoding="utf-8")
    print(f"dependency licence inventory covers {len(locked)} locked packages")


if __name__ == "__main__":
    main()
