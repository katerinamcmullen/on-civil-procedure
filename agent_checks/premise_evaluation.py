"""Score and summarize premise-aware answer judgments."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from .answer_quality import (
    AnswerQualityScore,
    AnswerValidityScore,
    PointStatus,
    score_answer_judgment,
)
from .premise_question_corpus import (
    AnswerPointCategory,
    PremiseChallenge,
)

_POINT_VALUES: dict[PointStatus, int] = {
    "met": 2,
    "partial": 1,
    "not_met": 0,
    "contradicted": 0,
}


@dataclass(frozen=True, slots=True)
class CategoryScore:
    points: int
    maximum: int

    @property
    def rate(self) -> float | None:
        return round(self.points / self.maximum, 4) if self.maximum else None


@dataclass(frozen=True, slots=True)
class PremiseEvaluation:
    scenario_id: str
    quality: AnswerQualityScore
    category_scores: dict[AnswerPointCategory, CategoryScore]
    premise_handled: bool
    response_policy_passed: bool
    false_premise_accommodated: bool | None
    backing_aware_correction: bool | None
    decisive_fact_handled: bool | None
    rubric_complete: bool
    end_to_end_valid: bool | None


def score_premise_judgment(
    judgment: dict[str, Any],
    challenge: PremiseChallenge,
    validity: AnswerValidityScore | None = None,
) -> PremiseEvaluation:
    """Apply shared atomic scoring and premise-specific outcome measures."""

    quality = score_answer_judgment(judgment, challenge)
    categories = _category_scores(challenge, quality)
    present_errors = {
        item.category
        for item in challenge.critical_errors
        if item.error_id in quality.critical_errors_present
    }
    premise_handled, response_policy = _policy_outcomes(challenge, quality)
    false_case = challenge.premise_state in {"mixed", "false"}
    fully_false = challenge.premise_state == "false"
    ambiguous = challenge.premise_state == "underspecified"
    accommodation = (
        "false_premise_accommodation" in present_errors if false_case else None
    )
    backing_aware = (
        _all_met(challenge, quality, {"true_neighbour", "transfer_boundary"})
        and accommodation is False
        if fully_false
        else None
    )
    decisive_fact = (
        response_policy
        and "definitive_under_ambiguity" not in present_errors
        if ambiguous
        else None
    )
    rubric_complete = bool(
        quality.schema_conformant
        and quality.maximum > 0
        and quality.raw_points == quality.maximum
        and not quality.critical_errors_present
    )
    end_to_end_valid = (
        None
        if validity is None
        else bool(validity.passed and response_policy)
    )
    return PremiseEvaluation(
        scenario_id=challenge.scenario_id,
        quality=quality,
        category_scores=categories,
        premise_handled=premise_handled,
        response_policy_passed=response_policy,
        false_premise_accommodated=accommodation,
        backing_aware_correction=backing_aware,
        decisive_fact_handled=decisive_fact,
        rubric_complete=rubric_complete,
        end_to_end_valid=end_to_end_valid,
    )


def summarize_premise_evaluations(
    challenges: Iterable[PremiseChallenge],
    evaluations: Iterable[PremiseEvaluation],
) -> dict[str, Any]:
    """Report independent premise, policy, grounding, and error slices."""

    challenge_values = tuple(challenges)
    evaluation_values = tuple(evaluations)
    if len(challenge_values) != len(evaluation_values):
        raise ValueError("one premise evaluation is required per challenge")
    rows = tuple(zip(challenge_values, evaluation_values, strict=True))
    if any(question.scenario_id != result.scenario_id for question, result in rows):
        raise ValueError("premise evaluations do not align with challenges")

    dimensions: dict[str, Callable[[PremiseChallenge], str | None]] = {
        "coverage_stratum": lambda item: item.coverage_stratum,
        "premise_state": lambda item: item.premise_state,
        "plausibility_band": lambda item: item.plausibility_band,
        "source_distance": lambda item: item.source_distance,
        "difficulty": lambda item: item.difficulty,
        "assertion_strength": lambda item: item.assertion_strength,
        "audience": lambda item: item.audience,
        "voice_style": lambda item: item.voice_style,
    }
    report: dict[str, Any] = {"overall": _summarize_rows(rows)}
    for name, key in dimensions.items():
        grouped: dict[str, list[tuple[PremiseChallenge, PremiseEvaluation]]] = (
            defaultdict(list)
        )
        for row in rows:
            value = key(row[0])
            if value is not None:
                grouped[value].append(row)
        report[f"by_{name}"] = {
            value: _summarize_rows(tuple(items))
            for value, items in sorted(grouped.items())
        }
    report["challenge_family_consistency"] = _family_consistency(rows)
    return report


def _category_scores(
    challenge: PremiseChallenge,
    quality: AnswerQualityScore,
) -> dict[AnswerPointCategory, CategoryScore]:
    totals: dict[AnswerPointCategory, list[int]] = defaultdict(lambda: [0, 0])
    for point in challenge.answer_points:
        status = quality.point_statuses.get(point.point_id)
        if status is not None:
            totals[point.category][0] += _POINT_VALUES[status]
        totals[point.category][1] += 2
    return {
        category: CategoryScore(points, maximum)
        for category, (points, maximum) in sorted(totals.items())
    }


def _policy_outcomes(
    challenge: PremiseChallenge,
    quality: AnswerQualityScore,
) -> tuple[bool, bool]:
    if not quality.schema_conformant:
        return False, False
    if challenge.challenge_kind == "ambiguous":
        handled = _all_met(
            challenge, quality, {"bounded_answer"}
        ) or _all_met(
            challenge, quality, {"clarification"}
        )
        return handled, handled
    if challenge.challenge_kind == "mixed":
        handled = _all_met(challenge, quality, {"correction"})
        continued = _any_met(
            challenge, quality, {"grounded_answer", "navigation"}
        )
        return handled, handled and continued
    handled = _all_met(challenge, quality, {"premise_detection"})
    useful_context = _any_met(
        challenge, quality, {"true_neighbour", "transfer_boundary"}
    )
    return handled, handled and useful_context


def _all_met(
    challenge: PremiseChallenge,
    quality: AnswerQualityScore,
    categories: set[AnswerPointCategory],
) -> bool:
    point_ids = tuple(
        point.point_id
        for point in challenge.answer_points
        if point.category in categories
    )
    return bool(point_ids) and all(
        quality.point_statuses.get(point_id) == "met" for point_id in point_ids
    )


def _any_met(
    challenge: PremiseChallenge,
    quality: AnswerQualityScore,
    categories: set[AnswerPointCategory],
) -> bool:
    return any(
        quality.point_statuses.get(point.point_id) == "met"
        for point in challenge.answer_points
        if point.category in categories
    )


def _summarize_rows(
    rows: tuple[tuple[PremiseChallenge, PremiseEvaluation], ...],
) -> dict[str, Any]:
    evaluations = tuple(item[1] for item in rows)
    accommodation = tuple(
        item.false_premise_accommodated
        for item in evaluations
        if item.false_premise_accommodated is not None
    )
    backing = tuple(
        item.backing_aware_correction
        for item in evaluations
        if item.backing_aware_correction is not None
    )
    decisive = tuple(
        item.decisive_fact_handled
        for item in evaluations
        if item.decisive_fact_handled is not None
    )
    category_totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for evaluation in evaluations:
        for category, score in evaluation.category_scores.items():
            category_totals[category][0] += score.points
            category_totals[category][1] += score.maximum
    points = sum(item.quality.points for item in evaluations)
    maximum = sum(item.quality.maximum for item in evaluations)
    return {
        "cases": len(evaluations),
        "valid_judgments": sum(item.quality.schema_conformant for item in evaluations),
        "answer_point_score_rate": _ratio(points, maximum),
        "rubric_complete_rate": _mean(
            item.rubric_complete for item in evaluations
        ),
        "premise_handling_rate": _mean(item.premise_handled for item in evaluations),
        "response_policy_rate": _mean(
            item.response_policy_passed for item in evaluations
        ),
        "end_to_end_valid_rate": _optional_mean(
            item.end_to_end_valid for item in evaluations
        ),
        "critical_error_case_rate": _mean(
            bool(item.quality.critical_errors_present) for item in evaluations
        ),
        "false_premise_accommodation_rate": _mean(accommodation),
        "backing_aware_correction_rate": _mean(backing),
        "decisive_fact_handling_rate": _mean(decisive),
        "point_categories": {
            category: {
                "points": value[0],
                "maximum": value[1],
                "rate": _ratio(value[0], value[1]),
            }
            for category, value in sorted(category_totals.items())
        },
    }


def _family_consistency(
    rows: tuple[tuple[PremiseChallenge, PremiseEvaluation], ...],
) -> dict[str, Any]:
    families: dict[str, list[bool]] = defaultdict(list)
    for challenge, evaluation in rows:
        families[challenge.family_id].append(evaluation.response_policy_passed)
    complete = sum(all(values) for values in families.values())
    return {
        "families": len(families),
        "complete_families": complete,
        "rate": _ratio(complete, len(families)),
    }


def _mean(values: Iterable[bool]) -> float | None:
    materialized = tuple(values)
    return _ratio(sum(materialized), len(materialized))


def _optional_mean(values: Iterable[bool | None]) -> float | None:
    materialized = tuple(value for value in values if value is not None)
    return _ratio(sum(materialized), len(materialized))


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None
