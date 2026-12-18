"""Command-line update shell for reviewed official guidance families."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from ._official_guidance import GuidanceFamilySpec, generate_guidance_family
from .model import VerificationStatus


def run_guidance_update(
    family: GuidanceFamilySpec,
    *,
    default_source_root: Path,
    source_label: str,
    argv: list[str] | None = None,
) -> int:
    """Write or compare one configured family of official guidance records."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, default=default_source_root)
    parser.add_argument("--verified-on", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--verification-status",
        choices=tuple(item.value for item in VerificationStatus),
        default=VerificationStatus.VERIFIED.value,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)

    generated = generate_guidance_family(
        family,
        verified_on=arguments.verified_on,
        verification_status=VerificationStatus(arguments.verification_status),
    )
    if arguments.check:
        differences = []
        for relative, content in generated.files:
            path = arguments.source_root / relative
            if not path.is_file():
                differences.append(f"missing generated file: {relative}")
            elif path.read_bytes() != content:
                differences.append(f"changed generated file: {relative}")
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        for relative, content in generated.files:
            path = arguments.source_root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    print(
        f"{len(family.sources)} official {source_label} sources; "
        f"{len(generated.snapshots)} pages; {generated.total_records} records"
    )
    return 0
