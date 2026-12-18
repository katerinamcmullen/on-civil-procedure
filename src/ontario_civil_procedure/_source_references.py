"""Derive copyable citations from exact accepted source records."""

from __future__ import annotations

import re

from ._rule_structure import RULE_NUMBER_PATTERN, is_rule_passage_id
from .model import Provision
from .packets import SourceReference
from .registry import Registry

_SINGLE_PARAGRAPH = re.compile(
    r"\bparagraph\s+(\d+(?:\.\d+)*(?:\(\d+(?:\.\d+)*\))*)(?=\s*(?:,|$))",
    re.I,
)
_RULE_PINPOINT = re.compile(rf"^rule\s+({RULE_NUMBER_PATTERN})$", re.I)
_RULE_PASSAGE_PINPOINT = re.compile(
    r"^rule\s+(.+)$",
    re.I,
)


def source_references(
    registry: Registry,
    provisions: tuple[Provision, ...],
) -> tuple[SourceReference, ...]:
    """Collapse curated slices into one canonical, source-ordered citation."""

    grouped: dict[tuple[str, str, str], list[Provision]] = {}
    canonical: dict[tuple[str, str, str], Provision] = {}
    for provision in provisions:
        citation_provision = (
            registry.provision(provision.parent_provision_id)
            if provision.parent_provision_id is not None
            and not is_rule_passage_id(
                provision.provision_id,
                provision.parent_provision_id,
            )
            else provision
        )
        key = (
            citation_provision.authority_id,
            _citation_pinpoint(citation_provision),
            str(
                citation_provision.official_locator
                or citation_provision.official_source
            ),
        )
        grouped.setdefault(key, []).append(provision)
        canonical.setdefault(key, citation_provision)

    references: list[SourceReference] = []
    for key, supporting in grouped.items():
        provision = canonical[key]
        authority = registry.authority(provision.authority_id)
        provision_ids = tuple(
            dict.fromkeys(
                (
                    provision.provision_id,
                    *(item.provision_id for item in supporting),
                )
            )
        )
        pinpoint = key[1]
        references.append(
            SourceReference(
                authority_id=authority.authority_id,
                source=authority.title,
                provision_ids=provision_ids,
                pinpoint=pinpoint,
                citation=_citation(authority.citation, provision, pinpoint),
                official_url=authority.official_url,
                official_locator=(
                    provision.official_locator or provision.official_source
                ),
                as_of_date=provision.as_of_date,
                verified_on=provision.verified_on,
            )
        )
    return tuple(references)


def _citation_pinpoint(provision: Provision) -> str:
    if provision.catalog is not None:
        rule = _RULE_PINPOINT.fullmatch(provision.pinpoint)
        return rule.group(1) if rule is not None else provision.pinpoint
    rule_passage = _RULE_PASSAGE_PINPOINT.fullmatch(provision.pinpoint)
    if rule_passage is not None:
        return rule_passage.group(1)
    if any(
        label in provision.pinpoint.casefold()
        for label in ("section ", "subsection ", "subparagraph ")
    ):
        return provision.pinpoint
    paragraph = _SINGLE_PARAGRAPH.search(provision.pinpoint)
    if paragraph is not None:
        return paragraph.group(1)
    return provision.pinpoint


def _citation(source: str, provision: Provision, pinpoint: str) -> str:
    if provision.catalog is not None or _RULE_PASSAGE_PINPOINT.fullmatch(
        provision.pinpoint
    ):
        return f"{source}, Rule {pinpoint}"
    if pinpoint != provision.pinpoint:
        return f"{source}, paragraph {pinpoint}"
    return f"{source}, {provision.pinpoint}"
