"""Immutable source and compiled-release records."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from ._artifacts import text_sha256
from ._rule_structure import RULE_NUMBER_PATTERN

RecordId = Annotated[
    str,
    Field(
        min_length=1,
        max_length=160,
        pattern=r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$",
    ),
]
NonEmptyText = Annotated[str, Field(min_length=1)]
RuleNumber = Annotated[str, Field(pattern=rf"^{RULE_NUMBER_PATTERN}$")]
JsonScalar = str | int | float | bool | None


def _duplicates(values: tuple[str, ...]) -> set[str]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        else:
            seen.add(value)
    return duplicates


class ContractModel(BaseModel):
    """Base for exact, immutable contract values."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
    )


class VerificationStatus(StrEnum):
    VERIFIED = "verified"
    NEEDS_REVIEW = "needs_review"


class ProvisionStatus(StrEnum):
    IN_FORCE = "in_force"
    REVOKED = "revoked"


class CoverageStatus(StrEnum):
    SKELETON = "skeleton"
    PARTIAL = "partial"
    REVIEWED = "reviewed"


class AuthorityKind(StrEnum):
    RULES = "rules"
    REGULATION = "regulation"
    STATUTE = "statute"
    PRACTICE_DIRECTION = "practice_direction"
    COURT_GUIDANCE = "court_guidance"
    COURT_FORM_INSTRUCTIONS = "court_form_instructions"
    JUDICIAL_DECISION = "judicial_decision"


class PropositionRole(StrEnum):
    GOVERNING = "governing"
    SUPPORTING = "supporting"
    LIMITING = "limiting"
    CONTRARY = "contrary"
    EXCEPTION = "exception"
    CONTEXT = "context"


class ClaimDetermination(StrEnum):
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    CONDITIONALLY_CORRECT = "conditionally_correct"
    NOT_DETERMINED = "not_determined"
    OUT_OF_SCOPE = "out_of_scope"


class PalaceRelation(StrEnum):
    PART_OF = "part_of"
    PREREQUISITE_FOR = "prerequisite_for"
    ALTERNATIVE_TO = "alternative_to"
    EXCEPTION_TO = "exception_to"
    AFFECTS = "affects"
    REMEDY_FOR = "remedy_for"
    GOVERNED_BY = "governed_by"
    SUPPORTED_BY = "supported_by"
    USES_FORM = "uses_form"
    TRIGGERS_DEADLINE = "triggers_deadline"


class TargetKind(StrEnum):
    ISSUE = "issue"
    AUTHORITY = "authority"
    PROVISION = "provision"
    PROPOSITION = "proposition"
    FORM = "form"
    DEADLINE = "deadline"


class ReleaseContentKind(StrEnum):
    SYNTHETIC = "synthetic"
    LEGAL = "legal"


class Direction(StrEnum):
    BEFORE = "before"
    AFTER = "after"


class CountingConvention(StrEnum):
    CALENDAR_DAYS = "calendar_days"
    BUSINESS_DAYS = "business_days"
    COURT_DAYS = "court_days"
    CLEAR_DAYS = "clear_days"


class RollRule(StrEnum):
    NONE = "none"
    NEXT_BUSINESS_DAY = "next_business_day"
    PREVIOUS_BUSINESS_DAY = "previous_business_day"


class VerifiedRecord(ContractModel):
    as_of_date: date
    verified_on: date
    verification_status: VerificationStatus
    official_source: HttpUrl
    effective_on: date | None = None
    effective_until: date | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )

    @model_validator(mode="after")
    def check_verification_dates(self) -> Self:
        if self.as_of_date > self.verified_on:
            raise ValueError("as_of_date cannot be later than verified_on")
        if (
            self.effective_on is not None
            and self.effective_until is not None
            and self.effective_on > self.effective_until
        ):
            raise ValueError("effective_on cannot be later than effective_until")
        return self


class ProvisionCatalogMetadata(ContractModel):
    order: Annotated[int, Field(ge=1)]
    rule_number: RuleNumber
    rule_title: NonEmptyText
    rule_status: ProvisionStatus
    rule_official_locator: HttpUrl
    title: NonEmptyText
    status: ProvisionStatus


class Provision(VerifiedRecord):
    provision_id: RecordId
    authority_id: RecordId
    parent_provision_id: RecordId | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    pinpoint: NonEmptyText
    heading: NonEmptyText | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    text: NonEmptyText | None = None
    text_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    official_locator: HttpUrl | None = None
    catalog: ProvisionCatalogMetadata | None = None

    @model_validator(mode="after")
    def check_text_or_locator(self) -> Self:
        if self.parent_provision_id == self.provision_id:
            raise ValueError("a provision cannot contain itself")
        if self.text is None and self.official_locator is None:
            raise ValueError("a provision requires text or an official_locator")
        if self.text is not None and self.text_sha256 is None:
            raise ValueError("stored provision text requires text_sha256")
        if self.text is None and self.text_sha256 is not None:
            raise ValueError("text_sha256 cannot be supplied without text")
        if (
            self.text is not None
            and self.text_sha256 is not None
            and self.text_sha256 != text_sha256(self.text)
        ):
            raise ValueError("text_sha256 does not match stored provision text")
        return self


class RuleGroupMetadata(ContractModel):
    authority_id: RecordId
    number: RuleNumber
    title: NonEmptyText
    status: ProvisionStatus
    official_locator: HttpUrl


class CatalogRuleGroup(RuleGroupMetadata):
    provisions: Annotated[tuple[Provision, ...], Field(min_length=1)]

    def metadata(self) -> RuleGroupMetadata:
        return RuleGroupMetadata.model_validate(self.model_dump(exclude={"provisions"}))


def provision_order_key(provision: Provision) -> tuple[int, int, str]:
    if provision.catalog is not None:
        return (0, provision.catalog.order, provision.provision_id)
    return (1, 0, provision.provision_id)


class AuthorityMetadata(VerifiedRecord):
    authority_id: RecordId
    provision_id_prefix: RecordId | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    rule_query_prefixes: tuple[NonEmptyText, ...] = Field(
        default=(),
        exclude_if=lambda value: not value,
    )
    authority_kind: AuthorityKind
    title: NonEmptyText
    citation: NonEmptyText
    official_url: HttpUrl
    consolidation_from: date | None = None
    currency_date: date | None = None
    last_amendment: NonEmptyText | None = None

    @model_validator(mode="after")
    def check_source_dates(self) -> Self:
        normalized_prefixes = tuple(
            " ".join(prefix.casefold().split())
            for prefix in self.rule_query_prefixes
        )
        if _duplicates(normalized_prefixes):
            raise ValueError("rule_query_prefixes must be unique")
        if (
            self.rule_query_prefixes
            and self.authority_kind is not AuthorityKind.RULES
        ):
            raise ValueError("rule_query_prefixes require a rules authority")
        if self.consolidation_from is not None and self.currency_date is None:
            raise ValueError("consolidation_from requires currency_date")
        if self.currency_date is not None:
            if self.as_of_date != self.currency_date:
                raise ValueError("authority as_of_date must equal currency_date")
            if self.currency_date > self.verified_on:
                raise ValueError("currency_date cannot be later than verified_on")
        if (
            self.consolidation_from is not None
            and self.currency_date is not None
            and self.consolidation_from > self.currency_date
        ):
            raise ValueError("consolidation_from cannot be later than currency_date")
        return self


class Authority(AuthorityMetadata):
    provisions: tuple[Provision, ...] = ()

    @model_validator(mode="after")
    def check_provisions(self) -> Self:
        provision_ids = tuple(item.provision_id for item in self.provisions)
        duplicates = _duplicates(provision_ids)
        if duplicates:
            raise ValueError(
                f"duplicate provision ids: {', '.join(sorted(duplicates))}"
            )
        wrong_parent = tuple(
            item.provision_id
            for item in self.provisions
            if item.authority_id != self.authority_id
        )
        if wrong_parent:
            raise ValueError(
                "provisions name a different authority_id: " + ", ".join(wrong_parent)
            )
        return self


class AuthorityAnchor(ContractModel):
    authority_id: RecordId
    provision_id: RecordId | None = None
    pinpoint: NonEmptyText | None = None

    @model_validator(mode="after")
    def check_exact_anchor(self) -> Self:
        if self.provision_id is None and self.pinpoint is None:
            raise ValueError("an authority anchor requires a provision_id or pinpoint")
        return self


class Proposition(VerifiedRecord):
    proposition_id: RecordId
    statement: NonEmptyText
    role: PropositionRole
    authority_refs: tuple[AuthorityAnchor, ...]
    issue_ids: tuple[RecordId, ...]

    @model_validator(mode="after")
    def check_refs(self) -> Self:
        if not self.authority_refs:
            raise ValueError("a proposition requires at least one authority_ref")
        if not self.issue_ids:
            raise ValueError("a proposition requires at least one issue_id")
        duplicates = _duplicates(self.issue_ids)
        if duplicates:
            raise ValueError(f"duplicate issue ids: {', '.join(sorted(duplicates))}")
        return self


class PremiseCondition(ContractModel):
    fact_key: RecordId
    operator: Annotated[str, Field(pattern=r"^equals$")] = "equals"
    expected_value: JsonScalar


class PremiseCheck(VerifiedRecord):
    premise_id: RecordId
    practitioner_phrasings: tuple[NonEmptyText, ...]
    public_phrasings: tuple[NonEmptyText, ...]
    determination: ClaimDetermination
    conditions: tuple[PremiseCondition, ...] = ()
    issue_ids: tuple[RecordId, ...]
    governing_proposition_ids: tuple[RecordId, ...]
    limiting_proposition_ids: tuple[RecordId, ...] = ()
    contrary_proposition_ids: tuple[RecordId, ...] = ()
    exception_proposition_ids: tuple[RecordId, ...] = ()
    boundary: NonEmptyText

    @property
    def accepted_phrasings(self) -> tuple[str, ...]:
        return self.practitioner_phrasings + self.public_phrasings

    @property
    def proposition_ids(self) -> tuple[str, ...]:
        return (
            self.governing_proposition_ids
            + self.limiting_proposition_ids
            + self.contrary_proposition_ids
            + self.exception_proposition_ids
        )

    @model_validator(mode="after")
    def check_premise(self) -> Self:
        if not self.practitioner_phrasings or not self.public_phrasings:
            raise ValueError(
                "a premise check requires practitioner and public phrasings"
            )
        normalized = tuple(
            " ".join(phrase.casefold().split()) for phrase in self.accepted_phrasings
        )
        if self.accepted_phrasings != normalized:
            raise ValueError("premise phrasings must be normalized and lowercase")
        duplicates = _duplicates(normalized)
        if duplicates:
            raise ValueError(
                f"duplicate premise phrasings: {', '.join(sorted(duplicates))}"
            )
        if not self.issue_ids:
            raise ValueError("a premise check requires at least one issue_id")
        if not self.governing_proposition_ids:
            raise ValueError("a premise check requires a governing proposition")
        if (
            self.determination is ClaimDetermination.CONDITIONALLY_CORRECT
            and not self.conditions
        ):
            raise ValueError("conditionally_correct requires at least one condition")
        condition_keys = tuple(condition.fact_key for condition in self.conditions)
        duplicate_keys = _duplicates(condition_keys)
        if duplicate_keys:
            raise ValueError(
                f"duplicate premise condition keys: {', '.join(sorted(duplicate_keys))}"
            )
        duplicate_props = _duplicates(self.proposition_ids)
        if duplicate_props:
            raise ValueError(
                "proposition ids cannot appear in multiple premise roles: "
                + ", ".join(sorted(duplicate_props))
            )
        return self


class PalaceEdge(ContractModel):
    relation: PalaceRelation
    target_kind: TargetKind
    target_id: RecordId


class IssueRoom(VerifiedRecord):
    issue_id: RecordId
    name: NonEmptyText
    scope: NonEmptyText
    aliases: tuple[NonEmptyText, ...] = ()
    stages: tuple[NonEmptyText, ...] = ()
    postures: tuple[NonEmptyText, ...] = ()
    entry_cues: tuple[NonEmptyText, ...] = ()
    misconception_cues: tuple[NonEmptyText, ...] = ()
    governing_tests: tuple[NonEmptyText, ...] = ()
    factual_forks: tuple[NonEmptyText, ...] = ()
    remedies: tuple[NonEmptyText, ...] = ()
    procedural_consequences: tuple[NonEmptyText, ...] = ()
    rule_authority_id: RecordId | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    rule_groups: tuple[RuleNumber, ...] = ()
    edges: tuple[PalaceEdge, ...] = ()
    completeness_items: tuple[NonEmptyText, ...] = ()
    limits: tuple[NonEmptyText, ...]
    coverage: CoverageStatus

    @model_validator(mode="after")
    def check_room(self) -> Self:
        if not self.limits:
            raise ValueError("an issue room requires an express coverage limit")
        if self.coverage is not CoverageStatus.REVIEWED and self.completeness_items:
            raise ValueError("only reviewed issue rooms may contain completeness_items")
        if self.rule_authority_id is not None and not self.rule_groups:
            raise ValueError("a Rule authority requires at least one Rule group")
        duplicate_rule_groups = _duplicates(self.rule_groups)
        if duplicate_rule_groups:
            raise ValueError(
                "duplicate Rule groups: " + ", ".join(sorted(duplicate_rule_groups))
            )
        edge_keys = tuple(
            f"{edge.relation}:{edge.target_kind}:{edge.target_id}"
            for edge in self.edges
        )
        duplicates = _duplicates(edge_keys)
        if duplicates:
            raise ValueError(f"duplicate palace edges: {', '.join(sorted(duplicates))}")
        return self


class Form(VerifiedRecord):
    form_id: RecordId
    form_number: NonEmptyText
    title: NonEmptyText
    official_download_url: HttpUrl
    alternate_download_urls: tuple[HttpUrl, ...] = Field(
        default=(),
        exclude_if=lambda value: not value,
    )
    posted_on: date | None = None
    revised_on: date | None = None
    rule_refs: Annotated[tuple[AuthorityAnchor, ...], Field(min_length=1)]
    content_refs: tuple[AuthorityAnchor, ...] = Field(
        default=(),
        exclude_if=lambda value: not value,
    )
    issue_ids: tuple[RecordId, ...]
    language_availability: tuple[NonEmptyText, ...] = ()
    available_formats: Annotated[
        tuple[NonEmptyText, ...], Field(min_length=1)
    ]
    required_items: tuple[NonEmptyText, ...] = ()

    @model_validator(mode="after")
    def check_issue_refs(self) -> Self:
        if not self.issue_ids:
            raise ValueError("a form requires at least one issue_id")
        if not self.required_items and not self.content_refs:
            raise ValueError(
                "a form requires reviewed items or exact official content refs"
            )
        duplicate_issues = _duplicates(self.issue_ids)
        if duplicate_issues:
            raise ValueError(
                "duplicate form issue ids: "
                + ", ".join(sorted(duplicate_issues))
            )
        duplicate_formats = _duplicates(self.available_formats)
        if duplicate_formats:
            raise ValueError(
                "duplicate form formats: " + ", ".join(sorted(duplicate_formats))
            )
        download_urls = tuple(str(url) for url in self.alternate_download_urls)
        duplicate_download_urls = _duplicates(download_urls)
        if duplicate_download_urls:
            raise ValueError(
                "duplicate alternate form downloads: "
                + ", ".join(sorted(duplicate_download_urls))
            )
        if str(self.official_download_url) in download_urls:
            raise ValueError("primary form download is repeated as an alternate")
        duplicate_items = _duplicates(self.required_items)
        if duplicate_items:
            raise ValueError(
                "duplicate form required items: "
                + ", ".join(sorted(duplicate_items))
            )
        return self


class DeadlineFormula(VerifiedRecord):
    deadline_id: RecordId
    name: NonEmptyText
    governing_refs: tuple[AuthorityAnchor, ...]
    proposition_ids: tuple[RecordId, ...]
    issue_ids: tuple[RecordId, ...]
    trigger_kind: RecordId
    trigger_date_input: RecordId
    offset: Annotated[int, Field(ge=0, le=10000)]
    direction: Direction
    counting_convention: CountingConvention
    roll_rule: RollRule
    calendar_id: RecordId
    required_inputs: tuple[RecordId, ...] = ()
    conditions: tuple[PremiseCondition, ...] = ()
    exception_issue_ids: tuple[RecordId, ...] = ()
    calculation_allowed: bool

    @model_validator(mode="after")
    def check_formula(self) -> Self:
        if not self.governing_refs:
            raise ValueError("a deadline formula requires a governing_ref")
        if not self.proposition_ids:
            raise ValueError("a deadline formula requires a proposition_id")
        if not self.issue_ids:
            raise ValueError("a deadline formula requires an issue_id")
        duplicate_inputs = _duplicates(self.required_inputs)
        if duplicate_inputs:
            raise ValueError(
                f"duplicate required inputs: {', '.join(sorted(duplicate_inputs))}"
            )
        condition_keys = tuple(condition.fact_key for condition in self.conditions)
        duplicate_conditions = _duplicates(condition_keys)
        if duplicate_conditions:
            raise ValueError(
                "duplicate deadline conditions: "
                + ", ".join(sorted(duplicate_conditions))
            )
        return self


class CalculationCalendar(VerifiedRecord):
    calendar_id: RecordId
    name: NonEmptyText
    jurisdiction: NonEmptyText
    governing_refs: Annotated[tuple[AuthorityAnchor, ...], Field(min_length=1)]
    starts_on: date
    ends_on: date
    weekend_days: tuple[Annotated[int, Field(ge=0, le=6)], ...] = (5, 6)
    non_business_dates: tuple[date, ...] = ()

    @model_validator(mode="after")
    def check_range(self) -> Self:
        if self.starts_on > self.ends_on:
            raise ValueError("calendar starts_on cannot be later than ends_on")
        outside = tuple(
            item
            for item in self.non_business_dates
            if item < self.starts_on or item > self.ends_on
        )
        if outside:
            raise ValueError("non_business_dates must fall within calendar coverage")
        if len(set(self.weekend_days)) != len(self.weekend_days):
            raise ValueError("weekend_days cannot contain duplicates")
        if len(set(self.non_business_dates)) != len(self.non_business_dates):
            raise ValueError("non_business_dates cannot contain duplicates")
        return self


class ReleaseManifest(ContractModel):
    schema_version: Annotated[str, Field(pattern=r"^1$")]
    release_id: RecordId
    title: NonEmptyText
    description: NonEmptyText
    jurisdiction: NonEmptyText
    content_kind: ReleaseContentKind
    created_on: date


class CompiledRelease(ContractModel):
    """Accepted in-memory release returned by the compiler seam."""

    manifest: ReleaseManifest
    authorities: tuple[Authority, ...] = ()
    propositions: tuple[Proposition, ...] = ()
    premises: tuple[PremiseCheck, ...] = ()
    issues: tuple[IssueRoom, ...] = ()
    forms: tuple[Form, ...] = ()
    deadlines: tuple[DeadlineFormula, ...] = ()
    calendars: tuple[CalculationCalendar, ...] = ()
