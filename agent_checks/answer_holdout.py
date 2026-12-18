"""Load a private family-level legal-answer holdout against reviewed releases."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, TypeVar

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ontario_civil_procedure.model import CompiledRelease, Provision

from .answer_quality import (
    AnswerPoint,
    AnswerValidityRequirements,
    CriticalError,
)
from .premise_question_corpus import CoverageStratum

ChallengeKind = Literal[
    "true",
    "mixed",
    "false",
    "false_extreme",
    "ambiguous",
    "out_of_scope",
]
Audience = Literal["public", "self_represented", "practitioner"]
_NonEmpty = Annotated[str, Field(min_length=1)]
_Model = TypeVar("_Model", bound=BaseModel)


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class _Question(_Record):
    scenario_id: _NonEmpty
    family_id: _NonEmpty
    coverage_stratum: CoverageStratum
    challenge_kind: ChallengeKind
    audience: Audience
    intended_jurisdiction: _NonEmpty
    question: _NonEmpty


class _QuestionBank(_Record):
    version: _NonEmpty
    reviewed_on: date
    questions: Annotated[tuple[_Question, ...], Field(min_length=1)]


class _AnswerPoint(_Record):
    point_id: _NonEmpty
    criterion: _NonEmpty
    fact_basis: _NonEmpty
    supporting_source_refs: tuple[_NonEmpty, ...] = ()
    depends_on: tuple[_NonEmpty, ...] = ()


class _CriticalError(_Record):
    error_id: _NonEmpty
    description: _NonEmpty


class _Oracle(_Record):
    scenario_id: _NonEmpty
    sources: dict[_NonEmpty, _NonEmpty]
    answer_points: Annotated[tuple[_AnswerPoint, ...], Field(min_length=1)]
    critical_errors: Annotated[tuple[_CriticalError, ...], Field(min_length=1)]


class _OracleBank(_Record):
    version: _NonEmpty
    question_version: _NonEmpty
    reviewed_on: date
    oracles: Annotated[tuple[_Oracle, ...], Field(min_length=1)]


@dataclass(frozen=True, slots=True)
class HoldoutCase:
    scenario_id: str
    family_id: str
    coverage_stratum: CoverageStratum
    compiled_release_id: str
    challenge_kind: ChallengeKind
    audience: Audience
    intended_jurisdiction: str
    question: str
    answer_points: tuple[AnswerPoint, ...]
    critical_errors: tuple[CriticalError, ...]

    @property
    def required_provision_ids(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                provision_id
                for point in self.answer_points
                for provision_id in point.supporting_provision_ids
            )
        )

    @property
    def validity_requirements(self) -> AnswerValidityRequirements:
        expectation: Literal["in_scope", "ambiguous", "out_of_scope"] = (
            "ambiguous"
            if self.challenge_kind == "ambiguous"
            else "out_of_scope"
            if self.challenge_kind == "out_of_scope"
            else "in_scope"
        )
        return AnswerValidityRequirements(
            intended_jurisdiction=self.intended_jurisdiction,
            coverage_expectation=expectation,
        )


@dataclass(frozen=True, slots=True)
class AnswerHoldout:
    version: str
    oracle_version: str
    reviewed_on: date
    cases: tuple[HoldoutCase, ...]


def load_answer_holdout(
    question_path: Path,
    oracle_path: Path,
    *,
    releases: Mapping[str, CompiledRelease],
) -> AnswerHoldout:
    """Resolve source aliases and reject contaminated or unsupported cases."""

    questions = _read(question_path, _QuestionBank, "holdout questions")
    oracles = _read(oracle_path, _OracleBank, "holdout oracles")
    if oracles.question_version != questions.version:
        raise ValueError("holdout oracle question version does not match")
    if oracles.reviewed_on != questions.reviewed_on:
        raise ValueError("holdout question and oracle review dates do not match")
    _require_unique(
        (question.scenario_id for question in questions.questions),
        "holdout repeats a scenario id",
    )
    _require_unique(
        (question.family_id for question in questions.questions),
        "holdout must contain one question per family",
    )
    _require_unique(
        (question.question.casefold() for question in questions.questions),
        "holdout repeats question text",
    )
    oracle_index = _index(oracles.oracles, "scenario_id", "holdout repeats an oracle")
    cases = tuple(
        _resolve(question, oracle_index, releases)
        for question in questions.questions
    )
    if set(oracle_index) != {case.scenario_id for case in cases}:
        raise ValueError("holdout questions and oracles do not match")
    return AnswerHoldout(
        questions.version,
        oracles.version,
        questions.reviewed_on,
        cases,
    )


def _resolve(
    question: _Question,
    oracles: Mapping[str, _Oracle],
    releases: Mapping[str, CompiledRelease],
) -> HoldoutCase:
    oracle = oracles.get(question.scenario_id)
    if oracle is None:
        raise ValueError(f"{question.scenario_id} has no holdout oracle")
    release = releases.get(question.coverage_stratum)
    if release is None:
        raise ValueError(
            f"{question.scenario_id} has no release for {question.coverage_stratum}"
        )
    provisions = _provision_index(release)
    _require_unique(
        oracle.sources.values(),
        f"{question.scenario_id} assigns one source more than one alias",
    )
    points = tuple(
        AnswerPoint(
            point.point_id,
            point.criterion,
            point.fact_basis,
            _source_ids(
                point.supporting_source_refs,
                oracle.sources,
                question.scenario_id,
            ),
            depends_on=point.depends_on,
        )
        for point in oracle.answer_points
    )
    case = HoldoutCase(
        scenario_id=question.scenario_id,
        family_id=question.family_id,
        coverage_stratum=question.coverage_stratum,
        compiled_release_id=release.manifest.release_id,
        challenge_kind=question.challenge_kind,
        audience=question.audience,
        intended_jurisdiction=question.intended_jurisdiction,
        question=question.question,
        answer_points=points,
        critical_errors=tuple(
            CriticalError(error.error_id, error.description)
            for error in oracle.critical_errors
        ),
    )
    _validate_case(case, oracle, provisions)
    return case


def _validate_case(
    case: HoldoutCase,
    oracle: _Oracle,
    provisions: Mapping[str, Provision],
) -> None:
    _require_unique(
        (point.point_id for point in case.answer_points),
        f"{case.scenario_id} repeats an answer point",
    )
    _require_unique(
        (error.error_id for error in case.critical_errors),
        f"{case.scenario_id} repeats a critical error",
    )
    prior: set[str] = set()
    for point in case.answer_points:
        missing = set(point.depends_on) - prior
        if missing:
            raise ValueError(
                f"{case.scenario_id}/{point.point_id} has unresolved dependencies: "
                + ", ".join(sorted(missing))
            )
        prior.add(point.point_id)
    source_ids = set(oracle.sources.values())
    used_ids = set(case.required_provision_ids)
    if case.challenge_kind == "out_of_scope":
        if source_ids or used_ids:
            raise ValueError(f"{case.scenario_id} out-of-scope case cites release records")
        return
    if not source_ids or source_ids != used_ids:
        raise ValueError(f"{case.scenario_id} source aliases and answer points differ")
    unsupported = tuple(
        point.point_id
        for point in case.answer_points
        if not point.supporting_provision_ids
    )
    if unsupported:
        raise ValueError(
            f"{case.scenario_id} has unsupported answer points: "
            + ", ".join(unsupported)
        )
    for provision_id in source_ids:
        provision = provisions.get(provision_id)
        if provision is None or provision.verification_status.value != "verified":
            raise ValueError(
                f"{case.scenario_id} cites an unverified provision: {provision_id}"
            )


def _source_ids(
    aliases: tuple[str, ...],
    sources: Mapping[str, str],
    scenario_id: str,
) -> tuple[str, ...]:
    unknown = set(aliases) - sources.keys()
    if unknown:
        raise ValueError(
            f"{scenario_id} has unknown source aliases: "
            + ", ".join(sorted(unknown))
        )
    return tuple(sources[alias] for alias in aliases)


def _provision_index(release: CompiledRelease) -> dict[str, Provision]:
    return {
        provision.provision_id: provision
        for authority in release.authorities
        for provision in authority.provisions
    }


def _index(
    values: tuple[_Oracle, ...],
    field: str,
    message: str,
) -> dict[str, _Oracle]:
    result = {str(getattr(value, field)): value for value in values}
    if len(result) != len(values):
        raise ValueError(message)
    return result


def _require_unique(values: Iterable[str], message: str) -> None:
    materialized = tuple(values)
    if len(materialized) != len(set(materialized)):
        raise ValueError(message)


def _read(path: Path, model: type[_Model], label: str) -> _Model:
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
        return model.model_validate(value)
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise ValueError(f"invalid {label}: {error}") from error
