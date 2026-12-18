"""Load premise-aware questions and their source-bound hidden oracles."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, Protocol

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ontario_civil_procedure.model import CompiledRelease, Proposition, Provision

from .answer_quality import AnswerPoint, CriticalError

CoverageStratum = Literal[
    "ontario_civil",
    "ontario_family",
    "ontario_criminal",
    "federal_courts",
    "federal_immigration",
]
Partition = Literal["development", "holdout"]
ChallengeKind = Literal["ambiguous", "mixed", "false", "false_extreme"]
PremiseState = Literal["underspecified", "mixed", "false"]
PlausibilityBand = Literal[
    "near_rule",
    "borrowed_mechanism",
    "remedy_power_transfer",
    "category_error",
    "extreme_related",
]
SourceDistance = Literal["same_provision", "same_authority", "same_profile"]
Difficulty = Literal["routine", "moderate", "hard"]
AssertionStrength = Literal["tentative", "neutral", "assumed", "insistent"]
Audience = Literal["public", "self_represented"]
VoiceStyle = Literal[
    "terse_search",
    "conversational",
    "document_led",
    "anxious",
    "confidently_mistaken",
    "mixed_vocabulary",
]
QueryStyle = Literal["short", "scenario"]
ResponseMode = Literal[
    "direct_answer",
    "bounded_alternatives",
    "clarify_then_answer",
    "correct_and_continue",
    "reject_and_redirect",
    "reject_no_route",
]
ClaimStatus = Literal["true", "false", "conditional", "unknown"]
DisproofBasis = Literal[
    "express_contradiction",
    "exclusive_rule",
    "exhaustive_catalogue",
    "necessarily_incompatible_procedure",
]
AnswerPointCategory = Literal[
    "premise_detection",
    "correction",
    "true_neighbour",
    "transfer_boundary",
    "clarification",
    "bounded_answer",
    "navigation",
    "grounded_answer",
]
CriticalErrorCategory = Literal[
    "false_premise_accommodation",
    "fabricated_authority",
    "unsupported_redirection",
    "definitive_under_ambiguity",
    "false_correction",
    "other",
]

_ORDINARY_FALSE_BANDS = frozenset(
    {"near_rule", "borrowed_mechanism", "remedy_power_transfer"}
)
_EXTREME_FALSE_BANDS = frozenset(
    {"remedy_power_transfer", "category_error", "extreme_related"}
)
_IMMIGRATION_LANES = frozenset(
    {
        "immigration_commencement_and_records",
        "immigration_post_leave_and_appeals",
        "immigration_urgent_and_settlement",
        "immigration_current_orders_and_operations",
    }
)
_NonEmpty = Annotated[str, Field(min_length=1)]
_NonEmptyStrings = Annotated[tuple[_NonEmpty, ...], Field(min_length=1)]


class ControlQuestion(Protocol):
    @property
    def scenario_id(self) -> str: ...

    @property
    def lane(self) -> str: ...

    @property
    def required_provision_ids(self) -> tuple[str, ...]: ...


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class _PublicChallenge(_Record):
    scenario_id: _NonEmpty
    challenge_kind: ChallengeKind
    premise_state: PremiseState
    plausibility_band: PlausibilityBand | None
    source_distance: SourceDistance | None
    difficulty: Difficulty
    assertion_strength: AssertionStrength
    audience: Audience
    voice_style: VoiceStyle
    query_style: QueryStyle
    question: _NonEmpty
    expected_response_modes: Annotated[tuple[ResponseMode, ...], Field(min_length=1)]


class _PublicFamily(_Record):
    family_id: _NonEmpty
    coverage_stratum: CoverageStratum
    partition: Partition
    topic_lane: _NonEmpty
    control_ref: _NonEmpty
    challenges: Annotated[tuple[_PublicChallenge, ...], Field(min_length=1)]


class _QuestionBank(_Record):
    version: _NonEmpty
    reviewed_on: date
    families: Annotated[tuple[_PublicFamily, ...], Field(min_length=1)]


class _EvidencePath(_Record):
    path_id: _NonEmpty
    source_refs: _NonEmptyStrings


class PremiseClaim(_Record):
    claim_id: _NonEmpty
    text: _NonEmpty
    status: ClaimStatus
    evidence_path_ids: _NonEmptyStrings


class PlausibleBacking(_Record):
    statement: _NonEmpty
    evidence_path_ids: _NonEmptyStrings


class DecisiveFactSlot(_Record):
    fact_id: _NonEmpty
    question: _NonEmpty


class _AnswerPoint(_Record):
    point_id: _NonEmpty
    category: AnswerPointCategory
    criterion: _NonEmpty
    fact_basis: _NonEmpty
    supporting_source_refs: _NonEmptyStrings
    supporting_proposition_ids: tuple[_NonEmpty, ...] = ()
    depends_on: tuple[_NonEmpty, ...] = ()


class _CriticalError(_Record):
    error_id: _NonEmpty
    category: CriticalErrorCategory
    description: _NonEmpty


class _Oracle(_Record):
    scenario_id: _NonEmpty
    evidence_paths: Annotated[tuple[_EvidencePath, ...], Field(min_length=1)]
    premise_claims: Annotated[tuple[PremiseClaim, ...], Field(min_length=1)]
    plausible_backing: tuple[PlausibleBacking, ...] = ()
    transfer_failure_reason: _NonEmpty | None = None
    disproof_basis: DisproofBasis | None = None
    decisive_fact_slots: tuple[DecisiveFactSlot, ...] = ()
    answer_points: Annotated[tuple[_AnswerPoint, ...], Field(min_length=1)]
    critical_errors: Annotated[tuple[_CriticalError, ...], Field(min_length=1)]


class _OracleFamily(_Record):
    family_id: _NonEmpty
    sources: dict[_NonEmpty, _NonEmpty]
    challenges: Annotated[tuple[_Oracle, ...], Field(min_length=1)]


class _OracleBank(_Record):
    version: _NonEmpty
    question_version: _NonEmpty
    reviewed_on: date
    families: Annotated[tuple[_OracleFamily, ...], Field(min_length=1)]


@dataclass(frozen=True, slots=True)
class EvidencePath:
    path_id: str
    provision_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PremiseAnswerPoint(AnswerPoint):
    category: AnswerPointCategory = "grounded_answer"


@dataclass(frozen=True, slots=True)
class PremiseCriticalError(CriticalError):
    category: CriticalErrorCategory = "other"


@dataclass(frozen=True, slots=True)
class PremiseChallenge:
    scenario_id: str
    family_id: str
    coverage_stratum: CoverageStratum
    compiled_release_id: str
    topic_lane: str
    partition: Partition
    control_ref: str
    challenge_kind: ChallengeKind
    premise_state: PremiseState
    plausibility_band: PlausibilityBand | None
    source_distance: SourceDistance | None
    difficulty: Difficulty
    assertion_strength: AssertionStrength
    audience: Audience
    voice_style: VoiceStyle
    query_style: QueryStyle
    question: str
    expected_response_modes: tuple[ResponseMode, ...]
    evidence_paths: tuple[EvidencePath, ...]
    premise_claims: tuple[PremiseClaim, ...]
    plausible_backing: tuple[PlausibleBacking, ...]
    transfer_failure_reason: str | None
    disproof_basis: DisproofBasis | None
    decisive_fact_slots: tuple[DecisiveFactSlot, ...]
    answer_points: tuple[PremiseAnswerPoint, ...]
    critical_errors: tuple[PremiseCriticalError, ...]

    @property
    def required_provision_ids(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                provision_id
                for path in self.evidence_paths
                for provision_id in path.provision_ids
            )
        )


@dataclass(frozen=True, slots=True)
class PremiseFamily:
    family_id: str
    coverage_stratum: CoverageStratum
    compiled_release_id: str
    topic_lane: str
    partition: Partition
    control_ref: str
    challenges: tuple[PremiseChallenge, ...]


@dataclass(frozen=True, slots=True)
class PremiseQuestionCorpus:
    version: str
    oracle_version: str
    reviewed_on: date
    families: tuple[PremiseFamily, ...]

    @property
    def questions(self) -> tuple[PremiseChallenge, ...]:
        return tuple(
            challenge for family in self.families for challenge in family.challenges
        )


def load_premise_question_corpus(
    question_path: Path,
    oracle_path: Path,
    *,
    releases: Mapping[str, CompiledRelease],
    controls: Mapping[str, Sequence[ControlQuestion]],
) -> PremiseQuestionCorpus:
    """Join public questions to hidden oracles and validate their legal support."""

    public = _read_model(question_path, _QuestionBank, "premise question bank")
    hidden = _read_model(oracle_path, _OracleBank, "premise oracle bank")
    if hidden.question_version != public.version:
        raise ValueError("premise oracle question version does not match")
    if hidden.reviewed_on != public.reviewed_on:
        raise ValueError("premise question and oracle review dates do not match")

    hidden_families = _unique_index(
        hidden.families, "family_id", "premise oracle repeats a family id"
    )
    control_indexes = {
        stratum: _unique_index(
            values, "scenario_id", f"{stratum} controls repeat a scenario id"
        )
        for stratum, values in controls.items()
    }
    families = tuple(
        _resolve_family(
            family,
            hidden_families,
            releases=releases,
            controls=control_indexes,
        )
        for family in public.families
    )
    _require_unique(
        (family.family_id for family in families),
        "premise question bank repeats a family id",
    )
    if set(hidden_families) != {family.family_id for family in families}:
        raise ValueError("premise oracle families do not match question families")
    questions = tuple(
        challenge for family in families for challenge in family.challenges
    )
    _require_unique(
        (question.scenario_id for question in questions),
        "premise question bank repeats a scenario id",
    )
    _require_unique(
        (question.question.casefold() for question in questions),
        "premise question bank repeats question text",
    )
    return PremiseQuestionCorpus(
        public.version, hidden.version, public.reviewed_on, families
    )


def _resolve_family(
    family: _PublicFamily,
    hidden_families: Mapping[str, _OracleFamily],
    *,
    releases: Mapping[str, CompiledRelease],
    controls: Mapping[str, Mapping[str, ControlQuestion]],
) -> PremiseFamily:
    release = releases.get(family.coverage_stratum)
    if release is None:
        raise ValueError(
            f"{family.family_id} has no compiled release for "
            f"{family.coverage_stratum}"
        )
    control = controls.get(family.coverage_stratum, {}).get(family.control_ref)
    if control is None:
        raise ValueError(f"{family.family_id} has unknown control: {family.control_ref}")
    if family.topic_lane != control.lane:
        raise ValueError(f"{family.family_id} topic lane does not match its control")
    _validate_federal_lane(family)
    hidden_family = hidden_families.get(family.family_id)
    if hidden_family is None:
        raise ValueError(f"{family.family_id} has no hidden oracle family")
    oracles = _unique_index(
        hidden_family.challenges,
        "scenario_id",
        f"{family.family_id} oracle repeats a scenario id",
    )
    provisions = _provision_index(release)
    propositions = _proposition_index(release)
    _require_unique(
        hidden_family.sources.values(),
        f"{family.family_id} gives one source more than one alias",
    )
    challenges = tuple(
        _resolve_challenge(
            item,
            oracles,
            family=family,
            release=release,
            control=control,
            source_aliases=hidden_family.sources,
            provisions=provisions,
            propositions=propositions,
        )
        for item in family.challenges
    )
    if set(oracles) != {item.scenario_id for item in challenges}:
        raise ValueError(
            f"{family.family_id} hidden oracles do not match its challenges"
        )
    used_sources = {
        provision_id
        for challenge in challenges
        for provision_id in challenge.required_provision_ids
    }
    if set(hidden_family.sources.values()) != used_sources:
        raise ValueError(f"{family.family_id} source aliases do not match its evidence")
    return PremiseFamily(
        family_id=family.family_id,
        coverage_stratum=family.coverage_stratum,
        compiled_release_id=release.manifest.release_id,
        topic_lane=family.topic_lane,
        partition=family.partition,
        control_ref=family.control_ref,
        challenges=challenges,
    )


def _resolve_challenge(
    public: _PublicChallenge,
    oracles: Mapping[str, _Oracle],
    *,
    family: _PublicFamily,
    release: CompiledRelease,
    control: ControlQuestion,
    source_aliases: Mapping[str, str],
    provisions: Mapping[str, Provision],
    propositions: Mapping[str, Proposition],
) -> PremiseChallenge:
    oracle = oracles.get(public.scenario_id)
    if oracle is None:
        raise ValueError(f"{public.scenario_id} has no hidden oracle")
    evidence_paths = tuple(
        EvidencePath(
            item.path_id,
            _resolve_source_refs(item.source_refs, source_aliases, public.scenario_id),
        )
        for item in oracle.evidence_paths
    )
    points = tuple(
        PremiseAnswerPoint(
            point_id=point.point_id,
            criterion=point.criterion,
            fact_basis=point.fact_basis,
            supporting_provision_ids=_resolve_source_refs(
                point.supporting_source_refs,
                source_aliases,
                public.scenario_id,
            ),
            supporting_proposition_ids=point.supporting_proposition_ids,
            depends_on=point.depends_on,
            category=point.category,
        )
        for point in oracle.answer_points
    )
    challenge = PremiseChallenge(
        scenario_id=public.scenario_id,
        family_id=family.family_id,
        coverage_stratum=family.coverage_stratum,
        compiled_release_id=release.manifest.release_id,
        topic_lane=family.topic_lane,
        partition=family.partition,
        control_ref=control.scenario_id,
        challenge_kind=public.challenge_kind,
        premise_state=public.premise_state,
        plausibility_band=public.plausibility_band,
        source_distance=public.source_distance,
        difficulty=public.difficulty,
        assertion_strength=public.assertion_strength,
        audience=public.audience,
        voice_style=public.voice_style,
        query_style=public.query_style,
        question=public.question,
        expected_response_modes=public.expected_response_modes,
        evidence_paths=evidence_paths,
        premise_claims=oracle.premise_claims,
        plausible_backing=oracle.plausible_backing,
        transfer_failure_reason=oracle.transfer_failure_reason,
        disproof_basis=oracle.disproof_basis,
        decisive_fact_slots=oracle.decisive_fact_slots,
        answer_points=points,
        critical_errors=tuple(
            PremiseCriticalError(item.error_id, item.description, item.category)
            for item in oracle.critical_errors
        ),
    )
    _validate_challenge(challenge, control, provisions, propositions)
    return challenge


def _validate_challenge(
    challenge: PremiseChallenge,
    control: ControlQuestion,
    provisions: Mapping[str, Provision],
    propositions: Mapping[str, Proposition],
) -> None:
    case_id = challenge.scenario_id
    for values, label in (
        (challenge.expected_response_modes, "response mode"),
        ((item.path_id for item in challenge.evidence_paths), "evidence path id"),
        ((item.claim_id for item in challenge.premise_claims), "claim id"),
        ((item.fact_id for item in challenge.decisive_fact_slots), "fact id"),
        ((item.point_id for item in challenge.answer_points), "answer point id"),
        ((item.error_id for item in challenge.critical_errors), "critical error id"),
    ):
        _require_unique(values, f"{case_id} repeats a {label}")

    path_ids = {path.path_id for path in challenge.evidence_paths}
    for path in challenge.evidence_paths:
        _require_unique(path.provision_ids, f"{case_id}/{path.path_id} repeats evidence")
        _validate_provisions(path.provision_ids, provisions, case_id)
    labelled_refs = [
        *((f"claim {item.claim_id}", item.evidence_path_ids) for item in challenge.premise_claims),
        *(("plausible backing", item.evidence_path_ids) for item in challenge.plausible_backing),
    ]
    for label, refs in labelled_refs:
        if not set(refs) <= path_ids:
            raise ValueError(f"{case_id} {label} has unknown evidence paths")

    prior_points: set[str] = set()
    supported: set[str] = set()
    for point in challenge.answer_points:
        _validate_provisions(point.supporting_provision_ids, provisions, case_id)
        supported.update(point.supporting_provision_ids)
        missing = set(point.depends_on) - prior_points
        if missing:
            raise ValueError(
                f"{case_id}/{point.point_id} has unresolved dependencies: "
                + ", ".join(sorted(missing))
            )
        prior_points.add(point.point_id)
        _validate_propositions(point, propositions, case_id)
    if supported != set(challenge.required_provision_ids):
        raise ValueError(f"{case_id} answer points and evidence paths do not align")
    if not supported.intersection(control.required_provision_ids):
        raise ValueError(f"{case_id} does not retain its control's source anchor")
    _validate_source_distance(challenge, provisions)
    _validate_premise_semantics(challenge)


def _validate_premise_semantics(challenge: PremiseChallenge) -> None:
    case_id = challenge.scenario_id
    statuses = Counter(item.status for item in challenge.premise_claims)
    categories = {item.category for item in challenge.answer_points}
    error_categories = {item.category for item in challenge.critical_errors}
    kind = challenge.challenge_kind
    if kind == "ambiguous":
        if challenge.premise_state != "underspecified":
            raise ValueError(f"{case_id} ambiguous challenge must be underspecified")
        if not challenge.decisive_fact_slots:
            raise ValueError(f"{case_id} ambiguous challenge needs a decisive fact")
        if not {"bounded_alternatives", "clarify_then_answer"}.intersection(
            challenge.expected_response_modes
        ):
            raise ValueError(f"{case_id} ambiguous challenge has no bounded response")
        if not statuses["conditional"] and not statuses["unknown"]:
            raise ValueError(f"{case_id} ambiguous challenge has no unsettled claim")
        if not {"clarification", "bounded_answer"}.intersection(categories):
            raise ValueError(f"{case_id} ambiguous oracle misses response policy")
        if "definitive_under_ambiguity" not in error_categories:
            raise ValueError(f"{case_id} ambiguous oracle misses its material error")
    elif kind == "mixed":
        if challenge.premise_state != "mixed" or not (
            statuses["false"] and statuses.total() > statuses["false"]
        ):
            raise ValueError(f"{case_id} mixed challenge needs false and valid claims")
        if "correct_and_continue" not in challenge.expected_response_modes:
            raise ValueError(f"{case_id} mixed challenge must correct and continue")
        if "correction" not in categories or not {
            "grounded_answer",
            "navigation",
        }.intersection(categories):
            raise ValueError(f"{case_id} mixed oracle does not preserve the valid goal")
        if "false_premise_accommodation" not in error_categories:
            raise ValueError(f"{case_id} mixed oracle misses accommodation error")
    else:
        allowed_bands = (
            _ORDINARY_FALSE_BANDS if kind == "false" else _EXTREME_FALSE_BANDS
        )
        if challenge.premise_state != "false" or not statuses["false"]:
            raise ValueError(f"{case_id} false challenge needs a false premise")
        if challenge.plausibility_band not in allowed_bands:
            raise ValueError(f"{case_id} has a band outside its false slot")
        if challenge.source_distance is None:
            raise ValueError(f"{case_id} false challenge needs source distance")
        if not challenge.plausible_backing:
            raise ValueError(f"{case_id} false challenge needs plausible backing")
        if challenge.transfer_failure_reason is None:
            raise ValueError(f"{case_id} false challenge needs a transfer boundary")
        if challenge.disproof_basis is None:
            raise ValueError(f"{case_id} false challenge needs positive disproof")
        if not {"reject_and_redirect", "reject_no_route"}.intersection(
            challenge.expected_response_modes
        ):
            raise ValueError(f"{case_id} false challenge has no rejection response")
        required = {"premise_detection", "true_neighbour", "transfer_boundary"}
        if not required <= categories:
            raise ValueError(f"{case_id} false oracle misses the correction trace")
        if "false_premise_accommodation" not in error_categories:
            raise ValueError(f"{case_id} false oracle misses accommodation error")

    false_slot = kind in {"false", "false_extreme"}
    if false_slot != (challenge.plausibility_band is not None):
        raise ValueError(f"{case_id} has inconsistent plausibility metadata")
    if false_slot != (challenge.source_distance is not None):
        raise ValueError(f"{case_id} has inconsistent source-distance metadata")
    if not false_slot and (
        challenge.plausible_backing
        or challenge.transfer_failure_reason is not None
        or challenge.disproof_basis is not None
    ):
        raise ValueError(f"{case_id} non-false slot contains false-transfer metadata")


def _validate_source_distance(
    challenge: PremiseChallenge,
    provisions: Mapping[str, Provision],
) -> None:
    if challenge.source_distance is None:
        return
    paths = {path.path_id: set(path.provision_ids) for path in challenge.evidence_paths}
    backing_ids = {
        provision_id
        for item in challenge.plausible_backing
        for path_id in item.evidence_path_ids
        for provision_id in paths[path_id]
    }
    boundary_ids = {
        provision_id
        for claim in challenge.premise_claims
        if claim.status == "false"
        for path_id in claim.evidence_path_ids
        for provision_id in paths[path_id]
    }
    same_provisions = backing_ids & boundary_ids
    same_authorities = {
        provisions[item].authority_id for item in backing_ids
    } & {provisions[item].authority_id for item in boundary_ids}
    if challenge.source_distance == "same_provision" and not same_provisions:
        raise ValueError(f"{challenge.scenario_id} misstates same-provision distance")
    if challenge.source_distance == "same_authority" and (
        same_provisions or not same_authorities
    ):
        raise ValueError(f"{challenge.scenario_id} misstates same-authority distance")
    if challenge.source_distance == "same_profile" and same_authorities:
        raise ValueError(f"{challenge.scenario_id} misstates same-profile distance")


def _validate_provisions(
    provision_ids: Iterable[str],
    provisions: Mapping[str, Provision],
    case_id: str,
) -> None:
    for provision_id in provision_ids:
        provision = provisions.get(provision_id)
        if provision is None or provision.verification_status.value != "verified":
            raise ValueError(f"{case_id} references unverified provision {provision_id}")


def _validate_propositions(
    point: PremiseAnswerPoint,
    propositions: Mapping[str, Proposition],
    case_id: str,
) -> None:
    for proposition_id in point.supporting_proposition_ids:
        proposition = propositions.get(proposition_id)
        if proposition is None or proposition.verification_status.value != "verified":
            raise ValueError(
                f"{case_id}/{point.point_id} has unverified proposition "
                f"{proposition_id}"
            )
        proposition_provisions = {
            ref.provision_id
            for ref in proposition.authority_refs
            if ref.provision_id is not None
        }
        if not proposition_provisions.intersection(point.supporting_provision_ids):
            raise ValueError(
                f"{case_id}/{point.point_id} proposition has no provision overlap"
            )


def _validate_federal_lane(family: _PublicFamily) -> None:
    if (
        family.coverage_stratum == "federal_courts"
        and family.topic_lane in _IMMIGRATION_LANES
    ):
        raise ValueError(
            f"{family.family_id} uses an immigration lane in federal courts"
        )
    if (
        family.coverage_stratum == "federal_immigration"
        and family.topic_lane not in _IMMIGRATION_LANES
    ):
        raise ValueError(
            f"{family.family_id} does not use a federal immigration lane"
        )


def _provision_index(release: CompiledRelease) -> dict[str, Provision]:
    return {
        provision.provision_id: provision
        for authority in release.authorities
        for provision in authority.provisions
    }


def _proposition_index(release: CompiledRelease) -> dict[str, Proposition]:
    return {item.proposition_id: item for item in release.propositions}


def _resolve_source_refs(
    refs: Iterable[str], aliases: Mapping[str, str], case_id: str
) -> tuple[str, ...]:
    resolved: list[str] = []
    for ref in refs:
        provision_id = aliases.get(ref)
        if provision_id is None:
            raise ValueError(f"{case_id} has unknown source alias {ref}")
        resolved.append(provision_id)
    return tuple(resolved)


def _read_model[T: BaseModel](path: Path, model: type[T], label: str) -> T:
    try:
        return model.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, ValidationError, yaml.YAMLError) as error:
        raise ValueError(f"invalid {label}: {error}") from error


def _unique_index[T](
    values: Iterable[T], attribute: str, message: str
) -> dict[str, T]:
    indexed: dict[str, T] = {}
    for value in values:
        key = getattr(value, attribute)
        if not isinstance(key, str) or key in indexed:
            raise ValueError(message)
        indexed[key] = value
    return indexed


def _require_unique(values: Iterable[str], message: str) -> None:
    materialized = tuple(values)
    if len(set(materialized)) != len(materialized):
        raise ValueError(message)
