"""Build the official Family Law Rules and their navigation records."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

import yaml

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._elaws import (
    ELAWS_CURRENCY_URL,
    ELAWS_FAMILY_RULES_IDENTITY,
    ELAWS_FAMILY_RULES_URL,
    ElawsDocument,
    read_elaws_document,
)
from ontario_civil_procedure._elaws_rules import parse_rules_catalog
from ontario_civil_procedure._official_rules import OfficialRulesCatalog
from ontario_civil_procedure._rules_source_binding import rules_catalog_files
from ontario_civil_procedure._source_fetch import (
    SourceFetchBudget,
    SourceFetchPolicy,
    SourceSnapshot,
    fetch_https_source,
)
from ontario_civil_procedure.model import (
    Authority,
    AuthorityKind,
    CoverageStatus,
    IssueRoom,
    ReleaseContentKind,
    ReleaseManifest,
    VerificationStatus,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "ontario" / "ontario-family-procedure-v1"
FAMILY_RULES_URL = "https://www.ontario.ca/laws/regulation/990114"
RULES_AUTHORITY_ID = "authority.family-law-rules"
RULES_PROVISION_PREFIX = "provision.family-rules"
RULE_GROUP_ID_PREFIX = "rule-group.family-rules"
EXPECTED_RULE_GROUPS = 56
EXPECTED_PROVISIONS = 56
_RULES_MANIFEST_PATH = "manifests/family-rules-source-v1.json"
_NAVIGATION_PATH = "palace/generated-family-rule-navigation.yaml"
_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontario.ca"}),
    accepted_content_types=frozenset({"application/json"}),
    max_redirects=3,
    max_attempts=2,
)


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True


def _represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_string)


@dataclass(frozen=True, slots=True)
class _Generated:
    files: tuple[tuple[str, bytes], ...]
    catalog: OfficialRulesCatalog


def _yaml(value: object) -> bytes:
    return yaml.dump(
        value,
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        width=100,
    ).encode("utf-8")


def _fetch_sources() -> tuple[SourceSnapshot, SourceSnapshot]:
    budget = SourceFetchBudget(
        max_requests=16,
        max_bytes=64 * 1024 * 1024,
        timeout_seconds=180,
    )
    return (
        fetch_https_source(
            ELAWS_FAMILY_RULES_URL,
            policy=_POLICY,
            budget=budget,
        ),
        fetch_https_source(
            ELAWS_CURRENCY_URL,
            policy=_POLICY,
            budget=budget,
        ),
    )


def _authority(
    document: ElawsDocument,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    return Authority.model_validate(
        {
            "authority_id": RULES_AUTHORITY_ID,
            "provision_id_prefix": RULES_PROVISION_PREFIX,
            "authority_kind": AuthorityKind.RULES,
            "title": "Family Law Rules",
            "citation": ELAWS_FAMILY_RULES_IDENTITY.citation,
            "official_url": FAMILY_RULES_URL,
            "consolidation_from": document.consolidation_from,
            "currency_date": document.currency_date,
            "last_amendment": document.last_amendment,
            "as_of_date": document.currency_date,
            "verified_on": verified_on,
            "verification_status": verification_status,
            "official_source": FAMILY_RULES_URL,
        }
    )


def _navigation(
    catalog: OfficialRulesCatalog,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[IssueRoom, ...]:
    return tuple(
        IssueRoom.model_validate(
            {
                "issue_id": f"issue.family-rule-{group.number}",
                "name": f"Family Law Rule {group.number} — {group.title}",
                "scope": (
                    f"Source navigation for Family Law Rule {group.number}: "
                    f"{group.title}."
                ),
                "rule_groups": (group.number,),
                "limits": (
                    "Rule-heading navigation only; retrieve the exact provision or "
                    "subdivision before relying on the text.",
                ),
                "coverage": CoverageStatus.SKELETON,
                "as_of_date": verified_on,
                "verified_on": verified_on,
                "verification_status": verification_status,
                "official_source": group.official_locator,
            }
        )
        for group in catalog.groups
    )


def _manifest(
    snapshots: tuple[SourceSnapshot, SourceSnapshot],
    catalog: OfficialRulesCatalog,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    if catalog.consolidation_from is None:
        raise RuntimeError("Family Law Rules have no consolidation date")
    return canonical_bytes(
        {
            "schema_version": "1",
            "verified_on": verified_on.isoformat(),
            "verification_status": verification_status.value,
            "source_snapshots": [item.provenance_value() for item in snapshots],
            "source_identity": {
                "consolidation_from": catalog.consolidation_from.isoformat(),
                "currency_date": catalog.currency_date.isoformat(),
                "last_amendment": catalog.last_amendment,
                "catalog_sha256": catalog.digest,
                "content_sha256": catalog.content_digest,
            },
            "record_counts": {
                "rule_groups": len(catalog.groups),
                "provisions": catalog.provision_count,
                "passages": catalog.passage_count,
            },
        }
    ) + b"\n"


def _generate(
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> _Generated:
    snapshots = _fetch_sources()
    document = read_elaws_document(
        snapshots[0],
        snapshots[1],
        expected=ELAWS_FAMILY_RULES_IDENTITY,
    )
    catalog = parse_rules_catalog(
        document.content,
        consolidation_from=document.consolidation_from,
        last_amendment=document.last_amendment,
        currency_date=document.currency_date,
        rules_url=FAMILY_RULES_URL,
    )
    if len(catalog.groups) != EXPECTED_RULE_GROUPS:
        raise RuntimeError(
            f"expected {EXPECTED_RULE_GROUPS} Rule headings; "
            f"found {len(catalog.groups)}"
        )
    if catalog.provision_count != EXPECTED_PROVISIONS:
        raise RuntimeError(
            f"expected {EXPECTED_PROVISIONS} provisions; "
            f"found {catalog.provision_count}"
        )

    authority = _authority(
        document,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    release = ReleaseManifest(
        schema_version="1",
        release_id="release.ontario-family-procedure-v1",
        title="Ontario family procedure release",
        description=(
            "Ontario Family Law Rules and every version in the official Family "
            "Law Rules forms catalogue, plus reviewed official court and ministry "
            "procedure guidance, with exact source navigation and no caselaw."
        ),
        jurisdiction="Ontario, Canada",
        content_kind=ReleaseContentKind.LEGAL,
        created_on=date(2026, 8, 30),
    )
    rooms = _navigation(
        catalog,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    groups = rules_catalog_files(
        catalog,
        verified_on=verified_on,
        verification_status=verification_status.value,
        authority_id=RULES_AUTHORITY_ID,
        rule_group_id_prefix=RULE_GROUP_ID_PREFIX,
    )
    files: list[tuple[str, bytes]] = [
        ("release.yaml", _yaml(release.model_dump(mode="json"))),
        (
            "authorities/family-law-rules.yaml",
            _yaml(authority.model_dump(mode="json", exclude_none=True)),
        ),
        (
            _NAVIGATION_PATH,
            _yaml(
                [
                    room.model_dump(mode="json", exclude_none=True)
                    for room in rooms
                ]
            ),
        ),
        (
            _RULES_MANIFEST_PATH,
            _manifest(
                snapshots,
                catalog,
                verified_on=verified_on,
                verification_status=verification_status,
            ),
        ),
    ]
    files.extend(
        (f"rule_groups/{name}", content.encode("utf-8"))
        for name, content in sorted(groups.items())
    )
    return _Generated(files=tuple(files), catalog=catalog)


def _differences(
    source_root: Path,
    generated: Iterable[tuple[str, bytes]],
) -> tuple[str, ...]:
    expected = dict(generated)
    differences = []
    for relative, content in expected.items():
        path = source_root / relative
        if not path.is_file():
            differences.append(f"missing generated file: {relative}")
        elif path.read_bytes() != content:
            differences.append(f"generated file differs: {relative}")
    expected_groups = {
        Path(relative).name
        for relative in expected
        if relative.startswith("rule_groups/")
    }
    actual_groups = {
        path.name for path in (source_root / "rule_groups").glob("*.yaml")
    }
    differences.extend(
        f"unexpected generated file: rule_groups/{name}"
        for name in sorted(actual_groups - expected_groups)
    )
    return tuple(differences)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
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
    generated = _generate(
        verified_on=arguments.verified_on,
        verification_status=VerificationStatus(arguments.verification_status),
    )
    if arguments.check:
        differences = _differences(arguments.source_root, generated.files)
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        for relative, content in generated.files:
            path = arguments.source_root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    print(
        f"{len(generated.catalog.groups)} Family Law Rules; "
        f"{generated.catalog.provision_count} provisions; "
        f"{generated.catalog.passage_count} recursive passages"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
