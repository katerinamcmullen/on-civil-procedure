"""Grounded public result models."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, HttpUrl, model_validator

from ._json_scalar import json_scalars_equal
from .model import (
    AuthorityAnchor,
    AuthorityMetadata,
    CalculationCalendar,
    CatalogRuleGroup,
    ClaimDetermination,
    ContractModel,
    CountingConvention,
    CoverageStatus,
    Direction,
    Form,
    IssueRoom,
    JsonScalar,
    NonEmptyText,
    PalaceEdge,
    PalaceRelation,
    PremiseCheck,
    Proposition,
    PropositionRole,
    Provision,
    ProvisionStatus,
    RecordId,
    RollRule,
    RuleGroupMetadata,
    RuleNumber,
    VerificationStatus,
)


class LegalInformationNotice(StrEnum):
    REQUIRED = (
        "This information is not legal advice. Ontario court procedure is fact- "
        "and date-sensitive. The rules, authorities, forms, calculations, and "
        "procedural steps should be independently checked by a qualified lawyer "
        "before reliance or action. Ontario statutes and regulations reproduced "
        "here: © King's Printer for Ontario, 1990. These reproductions are not "
        "official versions."
    )


LEGAL_INFORMATION_NOTICE = LegalInformationNotice.REQUIRED


class Audience(StrEnum):
    PRACTITIONER = "practitioner"
    PUBLIC = "public"


class BasisKind(StrEnum):
    PREMISE = "premise"
    DEADLINE = "deadline"


class DeadlineResultStatus(StrEnum):
    CALCULATED = "calculated"
    NOT_DETERMINED = "not_determined"


class AnalysisRequest(ContractModel):
    query: Annotated[str, Field(min_length=1, max_length=1000)]
    issue_id: RecordId
    claims_to_check: Annotated[
        tuple[Annotated[str, Field(min_length=1, max_length=1000)], ...],
        Field(max_length=20),
    ] = ()
    facts: Annotated[dict[RecordId, JsonScalar], Field(max_length=40)] = Field(
        default_factory=dict
    )
    audience: Audience | None = None
    max_results: Annotated[int, Field(ge=1, le=20)] = 8
    max_adjacent_rooms: Annotated[int, Field(ge=0, le=10)] = 4


class SourceReference(ContractModel):
    authority_id: RecordId
    source: NonEmptyText
    provision_ids: Annotated[
        tuple[RecordId, ...],
        Field(min_length=1),
    ]
    pinpoint: NonEmptyText
    citation: NonEmptyText
    official_url: HttpUrl
    official_locator: HttpUrl
    as_of_date: date
    verified_on: date


class PalaceSearchMatch(ContractModel):
    record_kind: Literal["issue", "proposition", "form"]
    record_id: RecordId
    proposition_role: PropositionRole | None = None
    matched_fields: tuple[NonEmptyText, ...]

    @model_validator(mode="after")
    def check_record_shape(self) -> Self:
        if (self.record_kind == "proposition") != (
            self.proposition_role is not None
        ):
            raise ValueError("only a proposition match has a proposition role")
        return self


class SourceSearchHit(ContractModel):
    provision: Provision
    authority: AuthorityMetadata
    source_reference: SourceReference
    matched_fields: tuple[NonEmptyText, ...]
    rank: Annotated[int, Field(ge=1)]
    retrieval_score: float


class AuthoritySearchHit(ContractModel):
    authority: AuthorityMetadata
    matched_fields: tuple[NonEmptyText, ...]
    rank: Annotated[int, Field(ge=1)]
    retrieval_score: float


class GroundedSource(ContractModel):
    authority: AuthorityMetadata
    provisions: Annotated[tuple[Provision, ...], Field(min_length=1)]


class BasisRef(ContractModel):
    kind: BasisKind
    record_id: RecordId


class ResolvedCondition(ContractModel):
    fact_key: RecordId
    resolved_value: JsonScalar


class ClaimAssessment(ContractModel):
    claim: NonEmptyText
    determination: ClaimDetermination
    basis: tuple[BasisRef, ...] = ()
    candidate_premise_ids: tuple[RecordId, ...] = ()
    resolved_conditions: tuple[ResolvedCondition, ...] = ()
    controlling_branch: NonEmptyText | None = None
    unresolved_conditions: tuple[RecordId, ...] = ()

    @model_validator(mode="after")
    def check_basis(self) -> Self:
        definitive = {
            ClaimDetermination.SUPPORTED,
            ClaimDetermination.CONTRADICTED,
            ClaimDetermination.CONDITIONALLY_CORRECT,
        }
        if self.determination in definitive and not self.basis:
            raise ValueError("a definitive assessment requires an exact basis")
        if self.determination in definitive and self.unresolved_conditions:
            raise ValueError(
                "a definitive assessment cannot have unresolved conditions"
            )
        if self.determination is ClaimDetermination.CONDITIONALLY_CORRECT and (
            not self.resolved_conditions or self.controlling_branch is None
        ):
            raise ValueError(
                "conditionally_correct requires resolved conditions and a "
                "controlling branch"
            )
        resolved_keys = tuple(item.fact_key for item in self.resolved_conditions)
        if len(set(resolved_keys)) != len(resolved_keys):
            raise ValueError("resolved conditions cannot repeat a fact key")
        return self


class PropositionGroups(ContractModel):
    governing: tuple[Proposition, ...] = ()
    supporting: tuple[Proposition, ...] = ()
    limiting: tuple[Proposition, ...] = ()
    contrary: tuple[Proposition, ...] = ()
    exception: tuple[Proposition, ...] = ()
    context: tuple[Proposition, ...] = ()

    @model_validator(mode="after")
    def check_roles(self) -> Self:
        groups = {
            PropositionRole.GOVERNING: self.governing,
            PropositionRole.SUPPORTING: self.supporting,
            PropositionRole.LIMITING: self.limiting,
            PropositionRole.CONTRARY: self.contrary,
            PropositionRole.EXCEPTION: self.exception,
            PropositionRole.CONTEXT: self.context,
        }
        for expected_role, propositions in groups.items():
            wrong = tuple(
                item.proposition_id
                for item in propositions
                if item.role is not expected_role
            )
            if wrong:
                raise ValueError(
                    f"{expected_role.value} group contains propositions with another "
                    f"role: {', '.join(wrong)}"
                )
        return self


class PalaceSearchHit(ContractModel):
    issue_id: RecordId
    name: NonEmptyText
    scope: NonEmptyText
    limits: tuple[NonEmptyText, ...] = ()
    issue_routes: tuple[PalaceEdge, ...] = Field(
        default=(),
        description=(
            "Outgoing, non-hierarchical, non-exhaustive routes to other rooms."
        ),
    )
    matches: Annotated[tuple[PalaceSearchMatch, ...], Field(min_length=1)]
    propositions: PropositionGroups = Field(default_factory=PropositionGroups)
    forms: tuple[Form, ...] = ()
    source_references: tuple[SourceReference, ...] = ()
    rank: Annotated[int, Field(ge=1)]
    retrieval_score: float
    verification_status: VerificationStatus
    coverage_status: CoverageStatus
    as_of_date: date
    verified_on: date
    official_source: HttpUrl
    grounding_truncated: bool = False


class PalaceSearchResult(ContractModel):
    original_query: NonEmptyText
    normalized_query: NonEmptyText
    requested_limit: Annotated[int, Field(ge=1)]
    applied_limit: Annotated[int, Field(ge=1, le=5)]
    limit_capped: bool
    hits: tuple[PalaceSearchHit, ...] = ()
    grounded_sources: tuple[GroundedSource, ...] = ()
    grounded_sources_truncated: bool = False
    source_hits: tuple[SourceSearchHit, ...] = ()
    source_hits_truncated: bool = False
    authority_hits: tuple[AuthoritySearchHit, ...] = Field(
        default=(),
        description=(
            "Supported authority metadata matches: every meaningful query term "
            "must match title or citation. Partial titles are accepted. "
            "Use a returned authority_id with get_authority. "
            "An empty list means no authority metadata matched this search."
        ),
    )
    authority_hits_truncated: bool = False
    truncated: bool = False
    legal_information_notice: LegalInformationNotice = LEGAL_INFORMATION_NOTICE


class IssueMatch(ContractModel):
    issue: IssueRoom
    reasons: tuple[NonEmptyText, ...]

    @model_validator(mode="after")
    def check_reasons(self) -> Self:
        if not self.reasons:
            raise ValueError("an issue match requires at least one selection reason")
        return self


class DeadlineStepKind(StrEnum):
    COUNT = "count"
    SKIP_WEEKEND = "skip_weekend"
    SKIP_HOLIDAY = "skip_holiday"


class DeadlineStep(ContractModel):
    operation: DeadlineStepKind
    input_date: date
    output_date: date
    detail: NonEmptyText


class DeadlineConditionResult(ContractModel):
    condition_key: RecordId
    resolved_value: JsonScalar
    applies: bool
    effect: NonEmptyText


class VerificationStamp(ContractModel):
    record_id: RecordId
    as_of_date: date
    verified_on: date
    verification_status: VerificationStatus
    official_source: HttpUrl

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if self.as_of_date > self.verified_on:
            raise ValueError("as_of_date cannot be later than verified_on")
        return self


class DeadlineCheckResult(ContractModel):
    status: DeadlineResultStatus
    formula_id: RecordId | None = None
    governing_refs: tuple[AuthorityAnchor, ...] = ()
    proposition_ids: tuple[RecordId, ...] = ()
    trigger_kind: RecordId | None = None
    trigger_date: date | None = None
    conditions_considered: tuple[DeadlineConditionResult, ...] = ()
    offset: Annotated[int, Field(ge=0, le=10000)] | None = None
    direction: Direction | None = None
    counting_convention: CountingConvention | None = None
    roll_rule: RollRule | None = None
    calendar_id: RecordId | None = None
    calendar: CalculationCalendar | None = None
    final_date: date | None = None
    steps: tuple[DeadlineStep, ...] = ()
    verification: tuple[VerificationStamp, ...] = ()
    unresolved_inputs: tuple[RecordId, ...] = ()
    candidate_formula_ids: tuple[RecordId, ...] = ()
    reasons: tuple[NonEmptyText, ...] = ()
    legal_information_notice: LegalInformationNotice = LEGAL_INFORMATION_NOTICE

    @model_validator(mode="after")
    def check_result(self) -> Self:
        if self.status is DeadlineResultStatus.CALCULATED:
            if (
                self.formula_id is None
                or not self.governing_refs
                or not self.proposition_ids
                or self.trigger_kind is None
                or self.trigger_date is None
                or self.offset is None
                or self.direction is None
                or self.counting_convention is None
                or self.roll_rule is None
                or self.calendar_id is None
                or self.calendar is None
                or self.final_date is None
                or not self.steps
                or not self.verification
            ):
                raise ValueError(
                    "a calculated deadline requires its grounded formula, trigger, "
                    "parameters, calendar, result, steps, and verification"
                )
            if self.unresolved_inputs:
                raise ValueError("a calculated deadline cannot have unresolved inputs")
            if self.steps[0].input_date != self.trigger_date:
                raise ValueError("deadline steps must begin at the trigger date")
            for previous, current in zip(self.steps, self.steps[1:], strict=False):
                if previous.output_date != current.input_date:
                    raise ValueError("deadline steps must form one continuous sequence")
            if self.steps[-1].output_date != self.final_date:
                raise ValueError("deadline steps must end at the final date")
            if self.calendar.calendar_id != self.calendar_id:
                raise ValueError("deadline calendar does not match calendar_id")
            if any(
                stamp.verification_status is not VerificationStatus.VERIFIED
                for stamp in self.verification
            ):
                raise ValueError(
                    "a calculated deadline cannot rely on a needs_review record"
                )
            stamped_ids = {stamp.record_id for stamp in self.verification}
            if len(stamped_ids) != len(self.verification):
                raise ValueError("deadline verification cannot repeat a record")
            required_stamps = {
                self.formula_id,
                self.calendar_id,
                *self.proposition_ids,
                *(
                    anchor.provision_id or anchor.authority_id
                    for anchor in self.governing_refs
                ),
                *(
                    anchor.provision_id or anchor.authority_id
                    for anchor in self.calendar.governing_refs
                ),
            }
            missing_stamps = required_stamps - stamped_ids
            if missing_stamps:
                raise ValueError(
                    "deadline verification is missing records: "
                    + ", ".join(sorted(missing_stamps))
                )
        elif self.final_date is not None or self.steps or self.calendar is not None:
            raise ValueError(
                "a not_determined deadline cannot contain a date or counting steps"
            )
        elif not (self.unresolved_inputs or self.candidate_formula_ids or self.reasons):
            raise ValueError("a not_determined deadline requires a refusal reason")
        return self


class GroundedPacket(ContractModel):
    original_query: NonEmptyText
    normalized_task: NonEmptyText
    audience: Audience | None = None
    claim_assessments: tuple[ClaimAssessment, ...] = ()
    issue_matches: tuple[IssueMatch, ...] = ()
    premises: tuple[PremiseCheck, ...] = ()
    propositions: PropositionGroups = Field(default_factory=PropositionGroups)
    provisions: tuple[Provision, ...] = ()
    authorities: tuple[AuthorityMetadata, ...] = ()
    forms: tuple[Form, ...] = ()
    deadline_results: tuple[DeadlineCheckResult, ...] = ()
    covered_items: tuple[NonEmptyText, ...] = ()
    coverage_limits: tuple[NonEmptyText, ...] = ()
    unresolved_branches: tuple[NonEmptyText, ...] = ()
    adjacent_issue_ids: tuple[RecordId, ...] = ()
    continuation_issue_ids: tuple[RecordId, ...] = ()
    edge_truncated_issue_ids: tuple[RecordId, ...] = ()
    grounding_truncated_issue_ids: tuple[RecordId, ...] = ()
    claim_search_truncated: bool = False
    as_of_dates: tuple[date, ...] = ()
    verified_on_dates: tuple[date, ...] = ()
    truncated: bool = False
    legal_information_notice: LegalInformationNotice = LEGAL_INFORMATION_NOTICE

    @model_validator(mode="after")
    def check_assessment_membership(self) -> Self:
        proposition_values = (
            self.propositions.governing
            + self.propositions.supporting
            + self.propositions.limiting
            + self.propositions.contrary
            + self.propositions.exception
            + self.propositions.context
        )
        premise_by_id = {item.premise_id: item for item in self.premises}
        included_premise_ids = set(premise_by_id)
        available = {
            BasisKind.PREMISE: {
                item.premise_id
                for item in self.premises
                if item.verification_status is VerificationStatus.VERIFIED
            },
            BasisKind.DEADLINE: {
                item.formula_id
                for item in self.deadline_results
                if item.status is DeadlineResultStatus.CALCULATED
                and item.formula_id is not None
            },
        }
        for assessment in self.claim_assessments:
            for basis in assessment.basis:
                if basis.record_id not in available[basis.kind]:
                    raise ValueError(
                        f"claim basis {basis.kind.value}:{basis.record_id} is not "
                        "included in the packet"
                    )
                if basis.kind is BasisKind.PREMISE:
                    premise = premise_by_id[basis.record_id]
                    if assessment.determination is not premise.determination:
                        raise ValueError(
                            f"claim determination does not match premise "
                            f"{premise.premise_id}"
                        )
                    resolved = {
                        item.fact_key: item.resolved_value
                        for item in assessment.resolved_conditions
                    }
                    missing_conditions = {
                        condition.fact_key
                        for condition in premise.conditions
                        if condition.fact_key not in resolved
                    }
                    if missing_conditions:
                        raise ValueError(
                            "claim assessment has unresolved premise conditions: "
                            + ", ".join(sorted(missing_conditions))
                        )
                    mismatched_conditions = {
                        condition.fact_key
                        for condition in premise.conditions
                        if not json_scalars_equal(
                            resolved[condition.fact_key],
                            condition.expected_value,
                        )
                    }
                    if mismatched_conditions:
                        raise ValueError(
                            "claim assessment does not satisfy premise conditions: "
                            + ", ".join(sorted(mismatched_conditions))
                        )
            missing_candidates = (
                set(assessment.candidate_premise_ids) - included_premise_ids
            )
            if missing_candidates:
                raise ValueError(
                    "candidate premise ids are not included in the packet: "
                    + ", ".join(sorted(missing_candidates))
                )
        proposition_ids = tuple(item.proposition_id for item in proposition_values)
        if len(set(proposition_ids)) != len(proposition_ids):
            raise ValueError("a proposition cannot appear in more than one packet role")
        return self


class IssueExplorationResult(ContractModel):
    issue: IssueRoom
    adjacent_issues: tuple[IssueRoom, ...] = ()
    rule_groups: tuple[RuleGroupMetadata, ...] = ()
    propositions: PropositionGroups = Field(default_factory=PropositionGroups)
    provisions: tuple[Provision, ...] = ()
    authorities: tuple[AuthorityMetadata, ...] = ()
    forms: tuple[Form, ...] = ()
    continuation_issue_ids: tuple[RecordId, ...] = ()
    edge_truncated_issue_ids: tuple[RecordId, ...] = ()
    grounding_truncated_issue_ids: tuple[RecordId, ...] = ()
    truncated: bool = False
    legal_information_notice: LegalInformationNotice = LEGAL_INFORMATION_NOTICE


class JourneyEdge(ContractModel):
    source_issue_id: RecordId
    relation: PalaceRelation
    target_issue_id: RecordId


class GroundedJourneyRoom(ContractModel):
    issue: IssueRoom
    propositions: PropositionGroups = Field(default_factory=PropositionGroups)
    provision_ids: tuple[RecordId, ...] = ()
    form_ids: tuple[RecordId, ...] = ()


class IssueJourneyResult(ContractModel):
    root_issue_id: RecordId
    rooms: tuple[GroundedJourneyRoom, ...]
    edges: tuple[JourneyEdge, ...] = ()
    provisions: tuple[Provision, ...] = ()
    authorities: tuple[AuthorityMetadata, ...] = ()
    forms: tuple[Form, ...] = ()
    continuation_issue_ids: tuple[RecordId, ...] = ()
    edge_truncated_issue_ids: tuple[RecordId, ...] = ()
    grounding_truncated_issue_ids: tuple[RecordId, ...] = ()
    truncated: bool = False
    legal_information_notice: LegalInformationNotice = LEGAL_INFORMATION_NOTICE


class NearbyRuleHeading(ContractModel):
    provision_id: RecordId
    pinpoint: NonEmptyText
    title: NonEmptyText
    status: ProvisionStatus
    official_locator: HttpUrl


class RuleNavigationChoice(ContractModel):
    provision_id: RecordId
    pinpoint: NonEmptyText
    heading: NonEmptyText | None = None
    status: ProvisionStatus | None = None
    official_locator: HttpUrl | None = None


class RuleNavigation(ContractModel):
    prefix: RuleNumber
    choices: Annotated[
        tuple[RuleNavigationChoice, ...],
        Field(min_length=1, max_length=20),
    ]
    truncated: bool = False


class RuleConfirmationResult(ContractModel):
    unresolved_reference: NonEmptyText | None = None
    provision: Provision | None = None
    rule_group: CatalogRuleGroup | None = None
    rule_navigation: RuleNavigation | None = None
    subdivisions: tuple[Provision, ...] = ()
    subdivisions_truncated: bool = False
    nearby_rules: tuple[NearbyRuleHeading, ...] = Field(
        default=(),
        description=(
            "Up to six neighboring headings in the same official Rule group, "
            "in source order. Retrieve a heading's provision_id with "
            "get_authority to read its text; proximity does not establish relevance."
        ),
    )
    nearby_rules_truncated: bool = False
    authority: AuthorityMetadata
    propositions: PropositionGroups = Field(default_factory=PropositionGroups)
    issue_ids: tuple[RecordId, ...] = ()
    confirms_application: Literal[False] = False
    legal_information_notice: LegalInformationNotice = LEGAL_INFORMATION_NOTICE

    @model_validator(mode="after")
    def check_exact_result(self) -> Self:
        result_count = sum(
            item is not None
            for item in (self.provision, self.rule_group, self.rule_navigation)
        )
        if result_count != 1:
            raise ValueError(
                "Rule confirmation requires one exact result or navigation result"
            )
        return self


class AuthorityResult(ContractModel):
    authority: AuthorityMetadata
    provisions: tuple[Provision, ...] = ()
    missing_provision_ids: tuple[RecordId, ...] = ()
    matched_provision_ids: tuple[RecordId, ...] = ()
    propositions: PropositionGroups = Field(default_factory=PropositionGroups)
    total_provisions: Annotated[int, Field(ge=0)]
    truncated: bool
    legal_information_notice: LegalInformationNotice = LEGAL_INFORMATION_NOTICE
