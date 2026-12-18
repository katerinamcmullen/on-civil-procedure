"""Fetch and stage reviewed Ontario statute and regulation authorities."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import yaml

from ontario_civil_procedure._elaws import ELAWS_CURRENCY_URL
from ontario_civil_procedure._legislation_source_binding import (
    LEGISLATION_PATHS,
    LEGISLATION_SOURCES,
    legislation_authority_files,
)
from ontario_civil_procedure._source_fetch import (
    SourceFetchBudget,
    SourceFetchPolicy,
    SourceSnapshot,
    fetch_https_source,
)
from ontario_civil_procedure._source_review import (
    read_source_candidate_file,
    stage_source_proposal,
)
from ontario_civil_procedure.model import VerificationStatus

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "ontario" / "ontario-civil-procedure-v1"
SOURCE_FETCH_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontario.ca"}),
    accepted_content_types=frozenset({"application/json"}),
    max_redirects=3,
    max_attempts=2,
    max_response_bytes=20_000_000,
)
SOURCE_FETCH_REQUEST_LIMIT = (
    (len(LEGISLATION_SOURCES) + 1)
    * SOURCE_FETCH_POLICY.max_attempts
    * (SOURCE_FETCH_POLICY.max_redirects + 1)
)
SOURCE_FETCH_BYTE_LIMIT = 192 * 1024 * 1024
SOURCE_FETCH_TIMEOUT_SECONDS = 300.0


@dataclass(frozen=True, slots=True)
class _GeneratedLegislation:
    files: dict[str, bytes]
    source_snapshots: tuple[SourceSnapshot, ...]


def _fetch_sources() -> tuple[SourceSnapshot, ...]:
    budget = SourceFetchBudget(
        max_requests=SOURCE_FETCH_REQUEST_LIMIT,
        max_bytes=SOURCE_FETCH_BYTE_LIMIT,
        timeout_seconds=SOURCE_FETCH_TIMEOUT_SECONDS,
    )
    return (
        fetch_https_source(
            ELAWS_CURRENCY_URL,
            policy=SOURCE_FETCH_POLICY,
            budget=budget,
        ),
        *(
            fetch_https_source(
                source.spec.identity.source_url,
                policy=SOURCE_FETCH_POLICY,
                budget=budget,
            )
            for source in LEGISLATION_SOURCES
        ),
    )


def _generate_legislation(
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> _GeneratedLegislation:
    snapshots = _fetch_sources()
    return _GeneratedLegislation(
        files=legislation_authority_files(
            snapshots,
            verified_on=verified_on,
            verification_status=verification_status,
        ),
        source_snapshots=snapshots,
    )


def _committed_review_metadata(source_root: Path) -> tuple[date, VerificationStatus]:
    path = source_root / LEGISLATION_PATHS[-1]
    try:
        value = yaml.safe_load(read_source_candidate_file(path).decode())
        if not isinstance(value, dict):
            raise ValueError
        return (
            date.fromisoformat(str(value["verified_on"])),
            VerificationStatus(str(value["verification_status"])),
        )
    except (KeyError, UnicodeError, ValueError, yaml.YAMLError) as error:
        raise RuntimeError(
            "--check could not infer committed legislation review metadata"
        ) from error


def _differences(source_root: Path, expected: dict[str, bytes]) -> tuple[str, ...]:
    differences: list[str] = []
    for relative in LEGISLATION_PATHS:
        try:
            observed = read_source_candidate_file(source_root / relative)
        except ValueError:
            differences.append(f"missing or unsafe {relative}")
            continue
        if observed != expected[relative]:
            differences.append(f"changed {relative}")
    return tuple(differences)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository-root", type=Path, default=ROOT)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--proposal-output", type=Path)
    parser.add_argument("--generated-at", type=datetime.fromisoformat)
    parser.add_argument("--verified-on", type=date.fromisoformat)
    parser.add_argument(
        "--verification-status",
        choices=tuple(status.value for status in VerificationStatus),
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    if args.check:
        if args.proposal_output is not None or args.generated_at is not None:
            parser.error("--check does not accept proposal transaction options")
        committed_date, committed_status = _committed_review_metadata(args.source_root)
        verified_on = args.verified_on or committed_date
        verification_status = (
            VerificationStatus(args.verification_status)
            if args.verification_status is not None
            else committed_status
        )
    else:
        if args.proposal_output is None or args.generated_at is None:
            parser.error("staging requires --proposal-output and --generated-at")
        if args.verified_on is None or args.verification_status is None:
            parser.error(
                "staging requires --verified-on and --verification-status"
            )
        verified_on = args.verified_on
        verification_status = VerificationStatus(args.verification_status)

    generated = _generate_legislation(
        verified_on=verified_on,
        verification_status=verification_status,
    )
    if args.check:
        differences = _differences(args.source_root, generated.files)
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        if args.proposal_output is None or args.generated_at is None:
            raise AssertionError("legislation proposal inputs are unresolved")
        proposal = stage_source_proposal(
            repository_root=args.repository_root,
            source_root=args.source_root,
            destination=args.proposal_output,
            family_id="legislation-catalogue",
            candidate_files=generated.files,
            source_snapshots=generated.source_snapshots,
            generated_at=args.generated_at,
            reviewed_on=verified_on,
            verification_status=verification_status,
        )
        print(f"proposal: {proposal.proposal_digest} ({proposal.directory})")
    total_bytes = sum(len(content) for content in generated.files.values())
    print(f"{len(generated.files)} authorities, {total_bytes} source bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
