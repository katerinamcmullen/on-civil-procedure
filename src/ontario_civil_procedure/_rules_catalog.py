"""Editorial grouping for an ordered authority provision catalog."""

from __future__ import annotations

import re
from collections.abc import Hashable
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal, Self, TypeVar, cast

from pydantic import Field, HttpUrl, model_validator

from ._artifacts import text_sha256
from ._rule_structure import (
    RULE_NUMBER_PATTERN,
    RuleAddressPart,
    RuleSubdivisionKind,
    amendment_identity_parts,
    amendment_text_matches,
    rule_passage_heading_matches,
    rule_passage_id,
    rule_subdivision_key,
    rule_subdivision_pinpoint,
    subdivision_labels_overlap,
    subdivision_text_matches,
    subtree_text,
)
from .model import (
    Authority,
    ContractModel,
    NonEmptyText,
    Provision,
    ProvisionCatalogMetadata,
    ProvisionStatus,
    RecordId,
    RuleNumber,
    VerificationStatus,
    VerifiedRecord,
    provision_order_key,
)

RulePassageKey = Annotated[
    str,
    Field(
        min_length=1,
        max_length=128,
        pattern=r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$",
    ),
]
RuleSourceLine = Annotated[int, Field(ge=1)]
_RULE_PINPOINT = re.compile(
    rf"^rule (?P<number>{RULE_NUMBER_PATTERN})(?:\s|,|$)"
)


class RuleGroupPassage(ContractModel):
    key: RulePassageKey
    kind: Literal[
        "subrule",
        "clause",
        "subclause",
        "paragraph",
        "definition",
        "amendment",
    ]
    label: NonEmptyText | None = None
    parent_key: RulePassageKey | None = None
    pinpoint: NonEmptyText
    heading: NonEmptyText | None = None
    heading_source_line: RuleSourceLine | None = None
    text: NonEmptyText
    text_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    source_lines: Annotated[tuple[RuleSourceLine, ...], Field(min_length=1)]
    effective_on: date | None = None

    @model_validator(mode="after")
    def check_passage(self) -> Self:
        if self.text_sha256 != text_sha256(self.text):
            raise ValueError("text_sha256 does not match stored passage text")
        if self.source_lines != tuple(sorted(set(self.source_lines))):
            raise ValueError("passage source lines must be unique and ordered")
        if len(self.source_lines) != len(self.text.splitlines()):
            raise ValueError("each passage text line requires one source line")
        if (self.kind == "amendment") != (self.effective_on is not None):
            raise ValueError("only an amendment passage requires effective_on")
        if (self.heading is None) != (self.heading_source_line is None):
            raise ValueError("a source heading requires its source line")
        if self.heading is not None and not rule_passage_heading_matches(self.heading):
            raise ValueError("source heading has an unsupported shape")
        if not self.key.startswith(f"{self.kind}-") and (
            self.parent_key is None
            or not self.key.startswith(
                f"{self.parent_key}.{self.kind}-"
            )
        ):
            raise ValueError("passage key must agree with passage kind")
        if self.kind == "amendment":
            if any(
                value is not None
                for value in (
                    self.label,
                    self.parent_key,
                    self.heading,
                    self.heading_source_line,
                )
            ):
                raise ValueError("an amendment is not a current subdivision")
            identity = amendment_identity_parts(self.key, self.pinpoint)
            if (
                identity is None
                or self.effective_on is None
                or identity[1] != self.effective_on.isoformat()
                or not amendment_text_matches(
                    self.text,
                    identity[3],
                    identity[1],
                )
            ):
                raise ValueError("amendment identity does not match visible text")
        elif self.label is None or not subdivision_text_matches(
            _pinpoint_rule_number(self.pinpoint),
            self.kind,
            self.label,
            self.text,
        ):
            raise ValueError("subdivision identity does not match visible text")
        return self


class RuleGroupProvision(ContractModel):
    number: RuleNumber
    title: NonEmptyText
    order: Annotated[int, Field(ge=1)]
    status: ProvisionStatus
    text: NonEmptyText
    text_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    official_locator: HttpUrl
    root_source_lines: tuple[RuleSourceLine, ...] = ()
    passages: tuple[RuleGroupPassage, ...] = ()

    @model_validator(mode="after")
    def check_text_digest(self) -> Self:
        if self.text_sha256 != text_sha256(self.text):
            raise ValueError("text_sha256 does not match stored provision text")
        if self.root_source_lines != tuple(sorted(set(self.root_source_lines))):
            raise ValueError("root source lines must be unique and ordered")
        keys = tuple(passage.key for passage in self.passages)
        if len(keys) != len(set(keys)):
            raise ValueError("a provision cannot repeat a passage key")
        amendment_ordinals: dict[date, int] = {}
        addresses: dict[str, tuple[RuleAddressPart, ...]] = {}
        parenthetical_siblings: dict[str | None, list[str]] = {}
        previous_start = 0
        parent_lines = self.text.splitlines()
        claimed_lines = [*self.root_source_lines]
        for passage in self.passages:
            start = min(
                passage.source_lines[0],
                passage.heading_source_line or passage.source_lines[0],
            )
            if start <= previous_start:
                raise ValueError("passages must appear in source-start order")
            previous_start = start
            if passage.source_lines[-1] > len(parent_lines):
                raise ValueError("passage source line exceeds parent text")
            if any(
                parent_lines[position - 1] != line
                for position, line in zip(
                    passage.source_lines,
                    passage.text.splitlines(),
                    strict=True,
                )
            ):
                raise ValueError("passage text must match its parent source lines")
            claimed_lines.extend(passage.source_lines)
            if passage.heading_source_line is not None:
                assert passage.heading is not None
                if (
                    passage.heading_source_line + 1 != passage.source_lines[0]
                    or parent_lines[passage.heading_source_line - 1] != passage.heading
                ):
                    raise ValueError(
                        "source heading must immediately precede its subdivision"
                    )
                claimed_lines.append(passage.heading_source_line)
            if passage.kind == "amendment":
                identity = amendment_identity_parts(
                    passage.key,
                    passage.pinpoint,
                )
                if identity is None or passage.effective_on is None:
                    raise ValueError(
                        "amendment passage identity must be complete"
                    )
                expected = amendment_ordinals.get(passage.effective_on, 0) + 1
                if identity[0] != self.number or identity[2] != expected:
                    raise ValueError(
                        "amendment target and source ordinal must agree "
                        "with its parent Rule"
                    )
                amendment_ordinals[passage.effective_on] = expected
                if passage.source_lines != tuple(
                    range(passage.source_lines[0], passage.source_lines[-1] + 1)
                ):
                    raise ValueError("an amendment passage must be contiguous")
                continue
            assert passage.label is not None
            parent_address: tuple[RuleAddressPart, ...] = ()
            if passage.parent_key is not None:
                try:
                    parent_address = addresses[passage.parent_key]
                except KeyError as error:
                    raise ValueError(
                        "a subdivision parent must precede its child"
                    ) from error
            _check_subdivision_parent(
                parent_address[-1] if parent_address else None,
                passage,
            )
            kind = passage.kind
            if kind in {"subrule", "clause", "subclause"}:
                siblings = parenthetical_siblings.setdefault(
                    passage.parent_key,
                    [],
                )
                if any(
                    subdivision_labels_overlap(label, passage.label)
                    for label in siblings
                ):
                    raise ValueError(
                        "a provision cannot contain overlapping sibling "
                        "subdivisions"
                    )
                siblings.append(passage.label)
            if passage.key != rule_subdivision_key(
                passage.parent_key,
                kind,
                passage.label,
            ):
                raise ValueError("subdivision key does not match its address")
            address = (*parent_address, RuleAddressPart(kind, passage.label))
            if passage.pinpoint != rule_subdivision_pinpoint(self.number, address):
                raise ValueError("subdivision pinpoint does not match its address")
            addresses[passage.key] = address
        if not self.passages:
            if self.root_source_lines:
                raise ValueError("an unstructured provision has implicit root text")
            return self
        if sorted(claimed_lines) != list(range(1, len(parent_lines) + 1)):
            raise ValueError("structure must own every parent source line once")
        return self


class RuleGroup(VerifiedRecord):
    """One review-sized source record; compiled into ordinary provisions."""

    rule_group_id: RecordId
    authority_id: RecordId
    number: RuleNumber
    title: NonEmptyText
    order: Annotated[int, Field(ge=1)]
    status: ProvisionStatus
    official_locator: HttpUrl
    provisions: tuple[RuleGroupProvision, ...]

    @model_validator(mode="after")
    def check_provisions(self) -> Self:
        if not self.provisions:
            raise ValueError("a rule group requires at least one provision")
        numbers = tuple(item.number for item in self.provisions)
        if len(set(numbers)) != len(numbers):
            raise ValueError("a rule group cannot repeat a provision number")
        orders = tuple(item.order for item in self.provisions)
        if len(set(orders)) != len(orders):
            raise ValueError("a rule group cannot repeat a provision order")
        if orders != tuple(sorted(orders)):
            raise ValueError("rule group provisions must appear in official order")
        if any(
            passage.kind == "amendment"
            and passage.effective_on is not None
            and passage.effective_on <= self.as_of_date
            for provision in self.provisions
            for passage in provision.passages
        ):
            raise ValueError(
                "an amendment passage must be prospective to the source currency"
            )
        return self

    def materialize(self, provision_id_prefix: str) -> tuple[Provision, ...]:
        provisions: list[Provision] = []
        for item in self.provisions:
            parent_id = f"{provision_id_prefix}-{item.number.casefold()}"
            provisions.append(
                Provision(
                    provision_id=parent_id,
                    authority_id=self.authority_id,
                    pinpoint=f"rule {item.number}",
                    text=item.text,
                    text_sha256=item.text_sha256,
                    official_locator=item.official_locator,
                    catalog=ProvisionCatalogMetadata(
                        order=item.order,
                        rule_number=self.number,
                        rule_title=self.title,
                        rule_status=self.status,
                        rule_official_locator=self.official_locator,
                        title=item.title,
                        status=item.status,
                    ),
                    as_of_date=self.as_of_date,
                    verified_on=self.verified_on,
                    verification_status=self.verification_status,
                    official_source=item.official_locator,
                    effective_on=self.effective_on,
                )
            )
            provisions.extend(
                _materialized_passage(
                    item,
                    passage,
                    parent_id=parent_id,
                    authority_id=self.authority_id,
                    as_of_date=self.as_of_date,
                    verified_on=self.verified_on,
                    verification_status=self.verification_status,
                    default_effective_on=self.effective_on,
                )
                for passage in item.passages
            )
        return tuple(provisions)


def _materialized_passage(
    provision: RuleGroupProvision,
    passage: RuleGroupPassage,
    *,
    parent_id: str,
    authority_id: str,
    as_of_date: date,
    verified_on: date,
    verification_status: VerificationStatus,
    default_effective_on: date | None,
) -> Provision:
    structural_parent_id = parent_id
    text = passage.text
    if passage.kind != "amendment":
        if passage.parent_key is not None:
            structural_parent_id = rule_passage_id(parent_id, passage.parent_key)
        text = subtree_text(
            provision.text,
            passage.key,
            tuple(
                candidate
                for candidate in provision.passages
                if candidate.kind != "amendment"
            ),
            lambda candidate: (
                (candidate.heading_source_line,)
                if candidate.heading_source_line is not None
                else ()
            ),
        )
    return Provision(
        provision_id=rule_passage_id(parent_id, passage.key),
        authority_id=authority_id,
        parent_provision_id=structural_parent_id,
        pinpoint=passage.pinpoint,
        heading=passage.heading,
        text=text,
        text_sha256=text_sha256(text),
        official_locator=provision.official_locator,
        as_of_date=as_of_date,
        verified_on=verified_on,
        verification_status=verification_status,
        official_source=provision.official_locator,
        effective_on=passage.effective_on or default_effective_on,
    )


@dataclass(frozen=True, slots=True)
class RuleCatalogIssue:
    code: str
    source: str
    record_id: str
    field: str
    message: str


UniqueValueT = TypeVar("UniqueValueT", bound=Hashable)


def _pinpoint_rule_number(pinpoint: str) -> str:
    matched = _RULE_PINPOINT.match(pinpoint)
    return matched.group("number") if matched is not None else ""


def _check_subdivision_parent(
    parent: RuleAddressPart | None,
    passage: RuleGroupPassage,
) -> None:
    parent_kind = parent.kind if parent is not None else None
    allowed: dict[RuleSubdivisionKind, set[RuleSubdivisionKind | None]] = {
        "subrule": {None},
        "clause": {None, "subrule", "definition"},
        "subclause": {"clause", "subclause"},
        "paragraph": {None, "subrule", "clause", "paragraph"},
        "definition": {None, "subrule"},
    }
    kind = cast(RuleSubdivisionKind, passage.kind)
    if parent_kind not in allowed[kind]:
        raise ValueError(
            f"{kind} cannot be nested beneath {parent_kind or 'the rule root'}"
        )


def merge_rule_groups(
    authority_records: tuple[tuple[Authority, str], ...],
    rule_group_records: tuple[tuple[RuleGroup, str], ...],
) -> tuple[tuple[Authority, ...], tuple[RuleCatalogIssue, ...]]:
    """Attach source-grouped catalog entries to their runtime authorities."""

    issues: list[RuleCatalogIssue] = []
    authorities = {item.authority_id: item for item, _ in authority_records}
    additions: dict[str, list[Provision]] = {
        authority_id: [] for authority_id in authorities
    }
    provision_sources: dict[str, str] = {}
    catalog_prefix_sources: dict[str, str] = {}
    for authority, source in authority_records:
        if authority.provision_id_prefix is not None:
            _record_unique_value(
                catalog_prefix_sources,
                authority.provision_id_prefix,
                source,
                issues,
                record_id=authority.authority_id,
                field="provision_id_prefix",
                code="duplicate_catalog_prefix",
                label="catalog provision prefix",
            )
        for provision in authority.provisions:
            _record_unique_value(
                provision_sources,
                provision.provision_id,
                source,
                issues,
                record_id=provision.provision_id,
                field="provisions",
                code="duplicate_id",
                label="provision id",
            )

    group_numbers: dict[tuple[str, str], str] = {}
    group_orders: dict[tuple[str, int], str] = {}
    catalog_orders: dict[tuple[str, int], str] = {}
    for group, source in rule_group_records:
        catalog_authority = authorities.get(group.authority_id)
        if catalog_authority is None:
            issues.append(
                RuleCatalogIssue(
                    code="dangling_reference",
                    source=source,
                    record_id=group.rule_group_id,
                    field="authority_id",
                    message=f"unknown authority id: {group.authority_id}",
                )
            )
            continue
        _record_unique_value(
            group_numbers,
            (group.authority_id, group.number),
            source,
            issues,
            record_id=group.rule_group_id,
            field="number",
            code="duplicate_catalog_position",
            label="catalog value",
        )
        _record_unique_value(
            group_orders,
            (group.authority_id, group.order),
            source,
            issues,
            record_id=group.rule_group_id,
            field="order",
            code="duplicate_catalog_position",
            label="catalog value",
        )
        if (
            group.verification_status is VerificationStatus.VERIFIED
            and catalog_authority.verification_status is not VerificationStatus.VERIFIED
        ):
            issues.append(
                RuleCatalogIssue(
                    code="unverified_catalog_authority",
                    source=source,
                    record_id=group.rule_group_id,
                    field="verification_status",
                    message="a verified rule group requires a verified authority",
                )
            )
        if group.as_of_date != catalog_authority.as_of_date:
            issues.append(
                RuleCatalogIssue(
                    code="catalog_currency_mismatch",
                    source=source,
                    record_id=group.rule_group_id,
                    field="as_of_date",
                    message=(
                        "a rule group must use its authority's source currency "
                        f"date ({catalog_authority.as_of_date})"
                    ),
                )
            )
        if catalog_authority.provision_id_prefix is None:
            issues.append(
                RuleCatalogIssue(
                    code="missing_catalog_prefix",
                    source=source,
                    record_id=group.rule_group_id,
                    field="authority_id",
                    message="a catalog authority requires provision_id_prefix",
                )
            )
            continue
        for provision in group.materialize(catalog_authority.provision_id_prefix):
            if provision.catalog is not None:
                _record_unique_value(
                    catalog_orders,
                    (group.authority_id, provision.catalog.order),
                    source,
                    issues,
                    record_id=provision.provision_id,
                    field="provisions.order",
                    code="duplicate_catalog_position",
                    label="catalog order",
                )
            unique_id = _record_unique_value(
                provision_sources,
                provision.provision_id,
                source,
                issues,
                record_id=provision.provision_id,
                field="provisions",
                code="duplicate_id",
                label="provision id",
            )
            if unique_id:
                additions[group.authority_id].append(provision)

    merged = tuple(
        authority.model_copy(
            update={
                "provisions": _merged_provisions(
                    authority.provisions,
                    additions[authority.authority_id],
                )
            }
        )
        for authority, _ in authority_records
    )
    return merged, tuple(issues)


def _merged_provisions(
    authored: tuple[Provision, ...],
    additions: list[Provision],
) -> tuple[Provision, ...]:
    catalog = sorted(
        (
            *(provision for provision in authored if provision.catalog is not None),
            *(provision for provision in additions if provision.catalog is not None),
        ),
        key=provision_order_key,
    )
    generated_blocks: dict[str, list[Provision]] = {}
    current_root: str | None = None
    unplaced_passages: list[Provision] = []
    for provision in additions:
        if provision.catalog is not None:
            current_root = provision.provision_id
            generated_blocks[current_root] = [provision]
        elif current_root is None:
            unplaced_passages.append(provision)
        else:
            generated_blocks[current_root].append(provision)
    catalog_with_passages = tuple(
        provision
        for parent in catalog
        for provision in generated_blocks.pop(parent.provision_id, [parent])
    )
    unplaced_passages.extend(
        passage for block in generated_blocks.values() for passage in block
    )
    authored_non_catalog = tuple(
        provision for provision in authored if provision.catalog is None
    )
    return (*catalog_with_passages, *unplaced_passages, *authored_non_catalog)


def _record_unique_value(
    seen: dict[UniqueValueT, str],
    value: UniqueValueT,
    source: str,
    issues: list[RuleCatalogIssue],
    *,
    record_id: str,
    field: str,
    code: str,
    label: str,
) -> bool:
    first_source = seen.setdefault(value, source)
    if first_source == source:
        return True
    issues.append(
        RuleCatalogIssue(
            code=code,
            source=source,
            record_id=record_id,
            field=field,
            message=f"{label} was first declared in {first_source}",
        )
    )
    return False
