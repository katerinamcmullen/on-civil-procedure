"""Serialize Rule catalogs and validate the e-Laws civil-rules binding."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

import yaml

from ._elaws import (
    ELAWS_CURRENCY_URL,
    ELAWS_RULES_IDENTITY,
    ELAWS_RULES_URL,
    read_elaws_document,
)
from ._elaws_rules import parse_rules_catalog
from ._official_rules import OfficialRulesCatalog
from ._source_fetch import SourceSnapshot

RULES_AUTHORITY_ID = "authority.rules-of-civil-procedure"


class _Dumper(yaml.SafeDumper):
    pass


def _represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_string)


def rules_catalog_files(
    catalog: OfficialRulesCatalog,
    *,
    verified_on: date,
    verification_status: str,
    authority_id: str = RULES_AUTHORITY_ID,
    rule_group_id_prefix: str = "rule-group.rules",
    filename_label: str = "rule",
) -> dict[str, str]:
    """Serialize one parsed Rules catalog into its canonical review files."""

    files = {}
    for group in catalog.groups:
        id_number = group.number.casefold()
        value = {
            "rule_group_id": f"{rule_group_id_prefix}-{id_number}",
            "authority_id": authority_id,
            "number": group.number,
            "title": group.title,
            "order": group.order,
            "status": group.status.value,
            "official_locator": group.official_locator,
            "provisions": [
                {
                    "number": provision.number,
                    "title": provision.title,
                    "order": provision.order,
                    "status": provision.status.value,
                    "text": provision.text,
                    "text_sha256": provision.text_sha256,
                    "official_locator": provision.official_locator,
                    **(
                        {"root_source_lines": list(provision.root_source_lines)}
                        if provision.root_source_lines
                        else {}
                    ),
                    **(
                        {
                            "passages": [
                                {
                                    "key": passage.key,
                                    "kind": passage.kind,
                                    **(
                                        {"label": passage.label}
                                        if passage.label is not None
                                        else {}
                                    ),
                                    **(
                                        {"parent_key": passage.parent_key}
                                        if passage.parent_key is not None
                                        else {}
                                    ),
                                    "pinpoint": passage.pinpoint,
                                    **(
                                        {
                                            "heading": passage.heading,
                                            "heading_source_line": (
                                                passage.heading_source_line
                                            ),
                                        }
                                        if passage.heading is not None
                                        else {}
                                    ),
                                    "text": passage.text,
                                    "text_sha256": passage.text_sha256,
                                    "source_lines": list(passage.source_lines),
                                    **(
                                        {"effective_on": passage.effective_on}
                                        if passage.effective_on is not None
                                        else {}
                                    ),
                                }
                                for passage in provision.passages
                            ]
                        }
                        if provision.passages
                        else {}
                    ),
                }
                for provision in group.provisions
            ],
            "as_of_date": catalog.currency_date,
            "verified_on": verified_on,
            "verification_status": verification_status,
            "official_source": group.official_locator,
        }
        filename = (
            f"{group.order:03d}-{filename_label}-"
            f"{id_number.replace('.', '-')}.yaml"
        )
        files[filename] = yaml.dump(
            value,
            Dumper=_Dumper,
            allow_unicode=True,
            sort_keys=False,
            width=100,
        )
    return files


def validate_rules_candidate_source(
    candidate_files: Mapping[str, bytes],
    source_snapshots: tuple[SourceSnapshot, ...],
    *,
    reviewed_on: date,
    verification_status: str,
) -> None:
    """Require exact Rule-group bytes regenerated from the supplied snapshots."""

    snapshots = {item.requested_url: item for item in source_snapshots}
    if set(snapshots) != {ELAWS_RULES_URL, ELAWS_CURRENCY_URL}:
        raise ValueError("Rules source snapshots are incomplete")
    document = read_elaws_document(
        snapshots[ELAWS_RULES_URL],
        snapshots[ELAWS_CURRENCY_URL],
        expected=ELAWS_RULES_IDENTITY,
    )
    catalog = parse_rules_catalog(
        document.content,
        consolidation_from=document.consolidation_from,
        last_amendment=document.last_amendment,
        currency_date=document.currency_date,
    )
    expected = {
        f"rule_groups/{name}": content.encode("utf-8")
        for name, content in rules_catalog_files(
            catalog,
            verified_on=reviewed_on,
            verification_status=verification_status,
        ).items()
    }
    observed = {
        path: content
        for path, content in candidate_files.items()
        if path.startswith("rule_groups/")
    }
    if observed != expected:
        raise ValueError(
            "candidate Rule groups differ from the supplied source snapshots"
        )
