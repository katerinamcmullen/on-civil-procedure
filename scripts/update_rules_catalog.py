"""Fetch and stage the official Ontario Rules catalog source records."""

from __future__ import annotations

import argparse
import os
import re
import stat
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from ontario_civil_procedure._elaws import (
    ELAWS_CURRENCY_URL,
    ELAWS_RULES_IDENTITY,
    ELAWS_RULES_URL,
    read_elaws_document,
)
from ontario_civil_procedure._elaws_rules import (
    RULES_URL,
    OfficialTariffItem,
    parse_rules_catalog,
    parse_tariff_a_item_29,
)
from ontario_civil_procedure._rules_source_binding import (
    RULES_AUTHORITY_ID as AUTHORITY_ID,
)
from ontario_civil_procedure._rules_source_binding import (
    rules_catalog_files as _catalog_files,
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
DEFAULT_SOURCE_ROOT = (
    ROOT / "data" / "ontario" / "ontario-civil-procedure-v1"
)
OFFICIAL_SOURCE_HOSTS = frozenset({"www.ontario.ca"})
SOURCE_FETCH_POLICY = SourceFetchPolicy(
    allowed_hosts=OFFICIAL_SOURCE_HOSTS,
    accepted_content_types=frozenset({"application/json"}),
    max_redirects=3,
    max_attempts=2,
)
SOURCE_FETCH_REQUEST_LIMIT = (
    2
    * SOURCE_FETCH_POLICY.max_attempts
    * (SOURCE_FETCH_POLICY.max_redirects + 1)
)
SOURCE_FETCH_BYTE_LIMIT = 64 * 1024 * 1024
SOURCE_FETCH_TIMEOUT_SECONDS = 180.0
RULE_GROUP_FILENAME = re.compile(r"[0-9]{3}-rule-[0-9-]+\.yaml")
_RULES_AUTHORITY_IDENTITY = {
    "authority_id": AUTHORITY_ID,
    "provision_id_prefix": "provision.rules",
    "authority_kind": "rules",
    "title": "Rules of Civil Procedure",
    "citation": ELAWS_RULES_IDENTITY.citation,
    "official_url": RULES_URL,
    "official_source": RULES_URL,
}
_TARIFF_A_ITEM_29_ID = "provision.rules-tariff-a-part-ii-item-29"


@dataclass(frozen=True, slots=True)
class _GeneratedRules:
    files: tuple[tuple[str, bytes], ...]
    source_snapshots: tuple[SourceSnapshot, SourceSnapshot]
    source_identity: _RulesSourceIdentity
    tariff_item: OfficialTariffItem
    summary: str


@dataclass(frozen=True, slots=True)
class _RulesSourceIdentity:
    consolidation_from: date
    currency_date: date
    last_amendment: str


@dataclass(frozen=True, slots=True)
class _ExpectedCounts:
    rules: int
    provisions: int


def _is_regular_directory(path: Path) -> bool:
    try:
        status = os.stat(path, follow_symlinks=False)
    except OSError:
        return False
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    attributes = getattr(status, "st_file_attributes", 0)
    is_junction = getattr(path, "is_junction", lambda: False)()
    return bool(
        stat.S_ISDIR(status.st_mode)
        and not stat.S_ISLNK(status.st_mode)
        and not (reparse_flag and attributes & reparse_flag)
        and not is_junction
    )


def _check_files(output: Path, expected: dict[str, bytes]) -> tuple[str, ...]:
    expected_names = set(expected)
    differences: list[str] = []
    actual_names: set[str] = set()
    if not _is_regular_directory(output):
        return ("unsafe rule_groups directory",)
    try:
        entries = sorted(os.scandir(output), key=lambda entry: entry.name)
    except OSError:
        return ("unreadable rule_groups directory",)
    for entry in entries:
        if entry.name not in expected_names:
            suffix = "/" if entry.is_dir(follow_symlinks=False) else ""
            differences.append(f"unexpected {entry.name}{suffix}")
            continue
        if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
            differences.append(f"unsafe {entry.name}")
            continue
        actual_names.add(entry.name)
    differences.extend(
        f"missing {name}" for name in sorted(expected_names - actual_names)
    )
    for name in sorted(actual_names & expected_names):
        try:
            content = read_source_candidate_file(output / name)
        except ValueError:
            differences.append(f"unsafe {name}")
            continue
        if content != expected[name]:
            differences.append(f"changed {name}")
    return tuple(differences)


def _fetch_sources() -> tuple[SourceSnapshot, SourceSnapshot]:
    budget = SourceFetchBudget(
        max_requests=SOURCE_FETCH_REQUEST_LIMIT,
        max_bytes=SOURCE_FETCH_BYTE_LIMIT,
        timeout_seconds=SOURCE_FETCH_TIMEOUT_SECONDS,
    )
    rules = fetch_https_source(
        ELAWS_RULES_URL,
        policy=SOURCE_FETCH_POLICY,
        budget=budget,
    )
    currency = fetch_https_source(
        ELAWS_CURRENCY_URL,
        policy=SOURCE_FETCH_POLICY,
        budget=budget,
    )
    return rules, currency


def _generate_rules(
    *,
    verified_on: date,
    verification_status: str,
    expected: _ExpectedCounts,
) -> _GeneratedRules:
    snapshots = _fetch_sources()
    document = read_elaws_document(
        snapshots[0],
        snapshots[1],
        expected=ELAWS_RULES_IDENTITY,
    )
    catalog = parse_rules_catalog(
        document.content,
        consolidation_from=document.consolidation_from,
        last_amendment=document.last_amendment,
        currency_date=document.currency_date,
    )
    tariff_item = parse_tariff_a_item_29(document.content)
    if len(catalog.groups) != expected.rules:
        raise RuntimeError(
            f"expected {expected.rules} Rule headings; found {len(catalog.groups)}"
        )
    if catalog.provision_count != expected.provisions:
        raise RuntimeError(
            f"expected {expected.provisions} provisions; "
            f"found {catalog.provision_count}"
        )
    files = tuple(
        (
            f"rule_groups/{name}",
            content.encode("utf-8"),
        )
        for name, content in sorted(
            _catalog_files(
                catalog,
                verified_on=verified_on,
                verification_status=verification_status,
            ).items()
        )
    )
    summary = (
        f"{len(catalog.groups)} Rules, {catalog.provision_count} provisions, "
        f"{catalog.passage_count} passages, "
        f"currency {catalog.currency_date.isoformat()}, "
        f"catalog sha256:{catalog.digest}"
    )
    if catalog.consolidation_from is None:
        raise RuntimeError("Rules of Civil Procedure have no consolidation date")
    if catalog.last_amendment is None:
        raise RuntimeError("Rules of Civil Procedure have no last amendment")
    return _GeneratedRules(
        files=files,
        source_snapshots=snapshots,
        source_identity=_RulesSourceIdentity(
            consolidation_from=catalog.consolidation_from,
            currency_date=catalog.currency_date,
            last_amendment=catalog.last_amendment,
        ),
        tariff_item=tariff_item,
        summary=summary,
    )


def _committed_generation_metadata(output: Path) -> tuple[date, str]:
    if not _is_regular_directory(output):
        raise RuntimeError("--check found no safe committed Rule groups")
    try:
        entries = sorted(os.scandir(output), key=lambda entry: entry.name)
    except OSError as error:
        raise RuntimeError("--check could not inspect committed Rule groups") from error
    for entry in entries:
        if (
            RULE_GROUP_FILENAME.fullmatch(entry.name) is None
            or entry.is_symlink()
            or not entry.is_file(follow_symlinks=False)
        ):
            continue
        try:
            content = read_source_candidate_file(Path(entry.path))
            lines = content.decode("utf-8").splitlines()
            reviewed_values = [
                line.removeprefix("verified_on: ")
                for line in lines
                if line.startswith("verified_on: ")
            ]
            status_values = [
                line.removeprefix("verification_status: ")
                for line in lines
                if line.startswith("verification_status: ")
            ]
            if len(reviewed_values) != 1 or len(status_values) != 1:
                continue
            verified_on = date.fromisoformat(reviewed_values[0])
            verification_status = status_values[0]
        except (UnicodeDecodeError, ValueError):
            continue
        if verification_status in {"needs_review", "verified"}:
            return verified_on, verification_status
    raise RuntimeError(
        "--check could not infer committed Rule review metadata; pass "
        "--verified-on and --verification-status"
    )


def _authority_document(content: bytes) -> dict[str, Any]:
    try:
        value = yaml.safe_load(content.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("Rules authority candidate is not an object")
    except (UnicodeDecodeError, ValueError, yaml.YAMLError) as error:
        raise ValueError("Rules authority candidate is invalid") from error
    return value


def _normalized_authority_dates(value: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(value)
    for field in ("consolidation_from", "currency_date", "as_of_date", "verified_on"):
        if field in normalized:
            normalized[field] = str(normalized[field])
    provisions = normalized.get("provisions")
    if isinstance(provisions, list):
        normalized["provisions"] = [
            {
                **provision,
                **{
                    field: str(provision[field])
                    for field in ("as_of_date", "verified_on")
                    if field in provision
                },
            }
            if isinstance(provision, dict)
            else provision
            for provision in provisions
        ]
    return normalized


def _authority_source_identity(content: bytes) -> _RulesSourceIdentity:
    value = _authority_document(content)
    try:
        consolidation = value["consolidation_from"]
        currency = value["currency_date"]
        last_amendment = value["last_amendment"]
        as_of = value["as_of_date"]
        if not isinstance(consolidation, date):
            consolidation = date.fromisoformat(str(consolidation))
        if not isinstance(currency, date):
            currency = date.fromisoformat(str(currency))
        if not isinstance(as_of, date):
            as_of = date.fromisoformat(str(as_of))
    except (
        KeyError,
        UnicodeDecodeError,
        TypeError,
        ValueError,
        yaml.YAMLError,
    ) as error:
        raise ValueError("Rules authority candidate has invalid source identity") from error
    if any(
        value.get(field) != expected
        for field, expected in _RULES_AUTHORITY_IDENTITY.items()
    ):
        raise ValueError("Rules authority candidate has invalid canonical identity")
    if as_of != currency:
        raise ValueError("Rules authority candidate has inconsistent currency metadata")
    if not isinstance(last_amendment, str) or not last_amendment:
        raise ValueError("Rules authority candidate has invalid source identity")
    return _RulesSourceIdentity(
        consolidation_from=consolidation,
        currency_date=currency,
        last_amendment=last_amendment,
    )


def _validate_authority_candidate(
    content: bytes,
    baseline_content: bytes,
    generated: _GeneratedRules,
    *,
    verified_on: date,
    verification_status: str,
) -> None:
    value = _normalized_authority_dates(_authority_document(content))
    baseline = _normalized_authority_dates(_authority_document(baseline_content))
    provisions = value.get("provisions")
    if not isinstance(provisions, list):
        raise ValueError("Rules authority candidate has no provisions")
    tariff_items = tuple(
        provision
        for provision in provisions
        if isinstance(provision, dict)
        and provision.get("provision_id") == _TARIFF_A_ITEM_29_ID
    )
    if len(tariff_items) != 1:
        raise ValueError(
            "Rules authority candidate must contain one Tariff A Part II item 29"
        )
    tariff_item = tariff_items[0]
    expected_tariff: dict[str, Any] = {
        "provision_id": _TARIFF_A_ITEM_29_ID,
        "authority_id": AUTHORITY_ID,
        "pinpoint": generated.tariff_item.pinpoint,
        "text": generated.tariff_item.text,
        "text_sha256": generated.tariff_item.text_sha256,
        "official_locator": generated.tariff_item.official_locator,
        "as_of_date": generated.source_identity.currency_date.isoformat(),
        "verified_on": verified_on.isoformat(),
        "verification_status": verification_status,
        "official_source": generated.tariff_item.official_locator,
    }
    if tariff_item != expected_tariff:
        raise ValueError(
            "Rules authority candidate Tariff A Part II item 29 differs from e-Laws"
        )
    if (
        str(value.get("verified_on")) != verified_on.isoformat()
        or value.get("verification_status") != verification_status
    ):
        raise ValueError(
            "Rules authority candidate review metadata does not match staging"
        )
    for provision in provisions:
        if not isinstance(provision, dict):
            raise ValueError("Rules authority candidate provision is invalid")
        if (
            str(provision.get("as_of_date"))
            != generated.source_identity.currency_date.isoformat()
        ):
            raise ValueError(
                "Rules authority candidate provision dates do not match e-Laws"
            )
        if (
            str(provision.get("verified_on")) != verified_on.isoformat()
            or provision.get("verification_status") != verification_status
        ):
            raise ValueError(
                "Rules authority candidate review metadata does not match staging"
            )

    baseline_provisions = baseline.get("provisions")
    if not isinstance(baseline_provisions, list):
        raise ValueError("Rules authority baseline has no provisions")
    expected_provisions: list[dict[str, Any]] = []
    baseline_tariff_count = 0
    for provision in baseline_provisions:
        if not isinstance(provision, dict):
            raise ValueError("Rules authority baseline provision is invalid")
        if provision.get("provision_id") == _TARIFF_A_ITEM_29_ID:
            baseline_tariff_count += 1
            expected_provisions.append(expected_tariff)
            continue
        expected_provisions.append(
            {
                **provision,
                "as_of_date": generated.source_identity.currency_date.isoformat(),
                "verified_on": verified_on.isoformat(),
                "verification_status": verification_status,
            }
        )
    if baseline_tariff_count > 1:
        raise ValueError("Rules authority baseline has repeated Tariff companion")
    if baseline_tariff_count == 0:
        expected_provisions.append(expected_tariff)

    expected = {
        **baseline,
        "consolidation_from": generated.source_identity.consolidation_from.isoformat(),
        "currency_date": generated.source_identity.currency_date.isoformat(),
        "last_amendment": generated.source_identity.last_amendment,
        "as_of_date": generated.source_identity.currency_date.isoformat(),
        "verified_on": verified_on.isoformat(),
        "verification_status": verification_status,
        "provisions": expected_provisions,
    }
    if value != expected:
        raise ValueError(
            "Rules authority candidate changes existing companion provisions"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository-root", type=Path, default=ROOT)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--proposal-output", type=Path)
    parser.add_argument("--generated-at", type=datetime.fromisoformat)
    parser.add_argument("--rules-authority-candidate", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verified-on", type=date.fromisoformat)
    parser.add_argument(
        "--verification-status",
        choices=("needs_review", "verified"),
    )
    parser.add_argument("--expected-rule-count", type=int, default=90)
    parser.add_argument("--expected-provision-count", type=int, default=679)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    output = args.output or args.source_root / "rule_groups"
    verified_on = args.verified_on
    verification_status = args.verification_status
    if args.check:
        if (
            args.proposal_output is not None
            or args.generated_at is not None
            or args.rules_authority_candidate is not None
        ):
            parser.error("--check does not accept proposal transaction options")
        if verified_on is None or verification_status is None:
            committed_date, committed_status = _committed_generation_metadata(output)
            verified_on = verified_on or committed_date
            verification_status = verification_status or committed_status
    else:
        if args.output is not None:
            parser.error("direct output paths are available only with --check")
        if args.proposal_output is None or args.generated_at is None:
            parser.error("staging requires --proposal-output and --generated-at")
        if verified_on is None or verification_status is None:
            parser.error(
                "staging requires --verified-on and --verification-status"
            )
    if verified_on is None or verification_status is None:
        raise AssertionError("Rules generation metadata is unresolved")
    generated = _generate_rules(
        verified_on=verified_on,
        verification_status=verification_status,
        expected=_ExpectedCounts(
            rules=args.expected_rule_count,
            provisions=args.expected_provision_count,
        ),
    )
    files = {
        relative.removeprefix("rule_groups/"): content
        for relative, content in generated.files
    }
    if args.check:
        authority_path = (
            args.source_root / "authorities" / "rules-of-civil-procedure.yaml"
        )
        try:
            baseline_authority = read_source_candidate_file(authority_path)
            authority_matches = (
                _authority_source_identity(baseline_authority)
                == generated.source_identity
            )
            if authority_matches:
                authority_value = _authority_document(baseline_authority)
                authority_verified_on = date.fromisoformat(
                    str(authority_value.get("verified_on"))
                )
                authority_verification_status = str(
                    authority_value.get("verification_status")
                )
                if authority_verification_status not in {
                    "needs_review",
                    "verified",
                }:
                    raise ValueError("Rules authority review metadata is invalid")
                _validate_authority_candidate(
                    baseline_authority,
                    baseline_authority,
                    generated,
                    verified_on=authority_verified_on,
                    verification_status=authority_verification_status,
                )
        except ValueError:
            authority_matches = False
        differences = (
            *_check_files(output, files),
            *(
                ()
                if authority_matches
                else ("changed Rules authority identity or companion",)
            ),
        )
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        if args.proposal_output is None or args.generated_at is None:
            raise AssertionError("Rules proposal inputs are unresolved")
        authority_path = (
            args.source_root / "authorities" / "rules-of-civil-procedure.yaml"
        )
        try:
            baseline_authority = read_source_candidate_file(authority_path)
        except ValueError as error:
            raise RuntimeError("Rules authority baseline could not be read") from error
        candidate_files = dict(generated.files)
        if args.rules_authority_candidate is None:
            if (
                _authority_source_identity(baseline_authority)
                != generated.source_identity
            ):
                raise RuntimeError(
                    "a changed Rules source identity requires "
                    "--rules-authority-candidate"
                )
        else:
            try:
                authority_candidate = read_source_candidate_file(
                    args.rules_authority_candidate
                )
            except ValueError as error:
                raise RuntimeError("Rules authority candidate could not be read") from error
            if (
                _authority_source_identity(authority_candidate)
                != generated.source_identity
            ):
                raise ValueError(
                    "Rules authority candidate identity does not match e-Laws"
                )
            _validate_authority_candidate(
                authority_candidate,
                baseline_authority,
                generated,
                verified_on=verified_on,
                verification_status=verification_status,
            )
            candidate_files[
                "authorities/rules-of-civil-procedure.yaml"
            ] = authority_candidate
        proposal = stage_source_proposal(
            repository_root=args.repository_root,
            source_root=args.source_root,
            destination=args.proposal_output,
            family_id="rules-catalogue",
            candidate_files=candidate_files,
            source_snapshots=generated.source_snapshots,
            generated_at=args.generated_at,
            reviewed_on=verified_on,
            verification_status=VerificationStatus(verification_status),
        )
        print(f"proposal: {proposal.proposal_digest} ({proposal.directory})")
    print(generated.summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
