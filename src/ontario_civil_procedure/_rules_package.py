"""Materialize one parsed court-rules catalog as a release package."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from ._court_rules import OfficialCourtRules
from ._rules_source_binding import rules_catalog_files
from .model import (
    Authority,
    AuthorityKind,
    CoverageStatus,
    IssueRoom,
    VerificationStatus,
)


@dataclass(frozen=True, slots=True)
class RulesPackageSpec:
    authority_id: str
    provision_prefix: str
    rule_group_id_prefix: str
    authority_path: str
    navigation_path: str
    title: str
    citation: str
    official_url: str
    official_source: str
    rule_query_prefixes: tuple[str, ...]
    issue_id_prefix: str
    issue_name_prefix: str
    filename_label: str = "rule"
    effective_on: date | None = None


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True


def _represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_string)


def yaml_bytes(value: object) -> bytes:
    return yaml.dump(
        value,
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        width=100,
    ).encode()


def rules_package_files(
    parsed: OfficialCourtRules,
    spec: RulesPackageSpec,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[tuple[str, bytes], ...]:
    """Return authority, navigation, and recursive Rule-group files."""

    catalog = parsed.catalog
    authority = Authority.model_validate(
        {
            "authority_id": spec.authority_id,
            "provision_id_prefix": spec.provision_prefix,
            "rule_query_prefixes": spec.rule_query_prefixes,
            "authority_kind": AuthorityKind.RULES,
            "title": spec.title,
            "citation": spec.citation,
            "official_url": spec.official_url,
            "consolidation_from": catalog.consolidation_from,
            "currency_date": catalog.currency_date,
            "last_amendment": catalog.last_amendment,
            "as_of_date": catalog.currency_date,
            "verified_on": verified_on,
            "verification_status": verification_status,
            "official_source": spec.official_source,
            "effective_on": spec.effective_on,
        }
    )
    navigation = tuple(
        IssueRoom.model_validate(
            {
                "issue_id": f"{spec.issue_id_prefix}{group.number.casefold()}",
                "name": (
                    f"{spec.issue_name_prefix} {group.number} — {group.title}"
                ),
                "scope": (
                    f"Source navigation for {spec.issue_name_prefix} "
                    f"{group.number}: {group.title}."
                ),
                "rule_authority_id": spec.authority_id,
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
    groups = rules_catalog_files(
        catalog,
        verified_on=verified_on,
        verification_status=verification_status.value,
        authority_id=spec.authority_id,
        rule_group_id_prefix=spec.rule_group_id_prefix,
        filename_label=spec.filename_label,
    )
    return (
        (
            spec.authority_path,
            yaml_bytes(authority.model_dump(mode="json", exclude_none=True)),
        ),
        (
            spec.navigation_path,
            yaml_bytes(
                [item.model_dump(mode="json", exclude_none=True) for item in navigation]
            ),
        ),
        *(
            (f"rule_groups/{name}", content.encode())
            for name, content in sorted(groups.items())
        ),
    )


def rules_package_differences(
    source_root: Path,
    generated: tuple[tuple[str, bytes], ...],
) -> tuple[str, ...]:
    """Report byte drift and stale generated Rule-group files."""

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
