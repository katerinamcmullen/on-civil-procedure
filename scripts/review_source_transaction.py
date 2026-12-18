"""Approve or prepare one exact generated-source proposal."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._source_review import (
    approve_source_proposal,
    prepare_source_change,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    approve = commands.add_parser("approve", help="approve an exact proposal")
    approve.add_argument("--repository-root", type=Path, required=True)
    approve.add_argument("--proposal", type=Path, required=True)
    approve.add_argument("--destination", type=Path, required=True)
    approve.add_argument("--expected-proposal-digest", required=True)
    approve.add_argument("--reviewer-id", required=True)
    approve.add_argument("--reviewer-kind", required=True)
    approve.add_argument("--reviewed-on", type=date.fromisoformat, required=True)

    prepare = commands.add_parser(
        "prepare",
        help="prepare an approved proposal in a detached worktree",
    )
    prepare.add_argument("--repository-root", type=Path, required=True)
    prepare.add_argument("--approved", type=Path, required=True)
    prepare.add_argument("--destination", type=Path, required=True)
    prepare.add_argument("--expected-approval-digest", required=True)
    prepare.add_argument("--target-ref", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if arguments.command == "approve":
        approved = approve_source_proposal(
            arguments.proposal.absolute(),
            arguments.destination.absolute(),
            repository_root=arguments.repository_root.absolute(),
            expected_proposal_digest=arguments.expected_proposal_digest,
            reviewer_id=arguments.reviewer_id,
            reviewer_kind=arguments.reviewer_kind,
            reviewed_on=arguments.reviewed_on,
        )
        value = {
            "approval_digest": approved.approval_digest,
            "directory": str(approved.directory),
        }
    else:
        prepared = prepare_source_change(
            arguments.approved.absolute(),
            arguments.destination.absolute(),
            repository_root=arguments.repository_root.absolute(),
            expected_approval_digest=arguments.expected_approval_digest,
            target_ref=arguments.target_ref,
        )
        value = {
            "approval_digest": prepared.approval_digest,
            "base_commit": prepared.base_commit,
            "directory": str(prepared.directory),
            "target_ref": prepared.target_ref,
            "tree_object": prepared.tree_object,
        }
    sys.stdout.buffer.write(canonical_bytes(value) + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
