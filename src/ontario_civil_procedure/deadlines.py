"""Stateless evaluation of accepted deadline formulas."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta

from ._json_scalar import json_scalars_equal
from .model import (
    CalculationCalendar,
    CountingConvention,
    DeadlineFormula,
    Direction,
    JsonScalar,
    RollRule,
    VerifiedRecord,
)
from .packets import (
    DeadlineCheckResult,
    DeadlineConditionResult,
    DeadlineResultStatus,
    DeadlineStep,
    DeadlineStepKind,
    VerificationStamp,
)
from .registry import Registry


def check_deadline(
    registry: Registry,
    formula_id: str,
    *,
    trigger_date: date | None,
    inputs: Mapping[str, JsonScalar] | None = None,
) -> DeadlineCheckResult:
    """Evaluate one exact formula or return why no date was determined."""

    formula = registry.deadline(formula_id)
    values = inputs or {}
    conditions = _resolved_conditions(formula, values)
    missing = _missing_inputs(formula, values)
    if trigger_date is None:
        missing = (formula.trigger_date_input, *missing)
    if missing:
        return _refusal(
            formula.deadline_id,
            conditions,
            unresolved_inputs=missing,
            reason="The formula's required inputs were not all supplied.",
        )
    if any(not condition.applies for condition in conditions):
        return _refusal(
            formula.deadline_id,
            conditions,
            reason="The supplied facts do not satisfy this formula's branch.",
        )
    if not formula.calculation_allowed:
        return _refusal(
            formula.deadline_id,
            conditions,
            reason="This formula is not accepted for calculation.",
        )
    if formula.counting_convention is not CountingConvention.CALENDAR_DAYS:
        return _refusal(
            formula.deadline_id,
            conditions,
            reason="This counting convention is not implemented.",
        )

    assert trigger_date is not None
    calendar = registry.calendar(formula.calendar_id)
    if not _covered(calendar, trigger_date):
        return _refusal(
            formula.deadline_id,
            conditions,
            reason="The trigger date falls outside the verified calendar.",
        )

    direction = 1 if formula.direction is Direction.AFTER else -1
    counted_date = trigger_date + timedelta(days=direction * formula.offset)
    if not _covered(calendar, counted_date):
        return _refusal(
            formula.deadline_id,
            conditions,
            reason="The counted date falls outside the verified calendar.",
        )
    steps = [
        DeadlineStep(
            operation=DeadlineStepKind.COUNT,
            input_date=trigger_date,
            output_date=counted_date,
            detail=(
                f"Exclude the trigger date and count {formula.offset} calendar "
                f"days {formula.direction.value}."
            ),
        )
    ]

    final_date = counted_date
    roll_direction = {
        RollRule.NONE: 0,
        RollRule.NEXT_BUSINESS_DAY: 1,
        RollRule.PREVIOUS_BUSINESS_DAY: -1,
    }[formula.roll_rule]
    while roll_direction and _non_business(calendar, final_date):
        next_date = final_date + timedelta(days=roll_direction)
        if not _covered(calendar, next_date):
            return _refusal(
                formula.deadline_id,
                conditions,
                reason="Rolling the deadline would leave the verified calendar.",
            )
        holiday = final_date in calendar.non_business_dates
        steps.append(
            DeadlineStep(
                operation=(
                    DeadlineStepKind.SKIP_HOLIDAY
                    if holiday
                    else DeadlineStepKind.SKIP_WEEKEND
                ),
                input_date=final_date,
                output_date=next_date,
                detail=(
                    "Move past a recorded holiday."
                    if holiday
                    else "Move past a weekend day."
                ),
            )
        )
        final_date = next_date

    return DeadlineCheckResult(
        status=DeadlineResultStatus.CALCULATED,
        formula_id=formula.deadline_id,
        governing_refs=formula.governing_refs,
        proposition_ids=formula.proposition_ids,
        trigger_kind=formula.trigger_kind,
        trigger_date=trigger_date,
        conditions_considered=conditions,
        offset=formula.offset,
        direction=formula.direction,
        counting_convention=formula.counting_convention,
        roll_rule=formula.roll_rule,
        calendar_id=formula.calendar_id,
        calendar=calendar,
        final_date=final_date,
        steps=tuple(steps),
        verification=_verification(registry, formula),
    )


def _refusal(
    formula_id: str,
    conditions: tuple[DeadlineConditionResult, ...],
    *,
    reason: str,
    unresolved_inputs: tuple[str, ...] = (),
) -> DeadlineCheckResult:
    return DeadlineCheckResult(
        status=DeadlineResultStatus.NOT_DETERMINED,
        formula_id=formula_id,
        conditions_considered=conditions,
        unresolved_inputs=unresolved_inputs,
        candidate_formula_ids=(formula_id,),
        reasons=(reason,),
    )


def _covered(calendar: CalculationCalendar, value: date) -> bool:
    return calendar.starts_on <= value <= calendar.ends_on


def _non_business(calendar: CalculationCalendar, value: date) -> bool:
    return (
        value.weekday() in calendar.weekend_days or value in calendar.non_business_dates
    )


def _resolved_conditions(
    formula: DeadlineFormula,
    values: Mapping[str, JsonScalar],
) -> tuple[DeadlineConditionResult, ...]:
    results: list[DeadlineConditionResult] = []
    for condition in formula.conditions:
        if condition.fact_key not in values:
            continue
        applies = json_scalars_equal(
            values[condition.fact_key],
            condition.expected_value,
        )
        results.append(
            DeadlineConditionResult(
                condition_key=condition.fact_key,
                resolved_value=values[condition.fact_key],
                applies=applies,
                effect=(
                    "The formula condition is satisfied."
                    if applies
                    else "The formula condition is not satisfied."
                ),
            )
        )
    return tuple(results)


def _missing_inputs(
    formula: DeadlineFormula,
    values: Mapping[str, JsonScalar],
) -> tuple[str, ...]:
    required = (
        *formula.required_inputs,
        *(condition.fact_key for condition in formula.conditions),
    )
    return tuple(dict.fromkeys(key for key in required if key not in values))


def _verification(
    registry: Registry,
    formula: DeadlineFormula,
) -> tuple[VerificationStamp, ...]:
    records: list[tuple[str, VerifiedRecord]] = [
        (formula.deadline_id, formula),
    ]
    calendar = registry.calendar(formula.calendar_id)
    records.append((formula.calendar_id, calendar))
    records.extend(
        (proposition_id, registry.proposition(proposition_id))
        for proposition_id in formula.proposition_ids
    )
    records.extend(
        (
            anchor.provision_id or anchor.authority_id,
            (
                registry.provision(anchor.provision_id)
                if anchor.provision_id is not None
                else registry.authority(anchor.authority_id)
            ),
        )
        for anchor in formula.governing_refs
    )
    records.extend(
        (
            anchor.provision_id or anchor.authority_id,
            (
                registry.provision(anchor.provision_id)
                if anchor.provision_id is not None
                else registry.authority(anchor.authority_id)
            ),
        )
        for anchor in calendar.governing_refs
    )
    seen: set[str] = set()
    stamps: list[VerificationStamp] = []
    for record_id, record in records:
        if record_id in seen:
            continue
        seen.add(record_id)
        stamps.append(
            VerificationStamp(
                record_id=record_id,
                as_of_date=record.as_of_date,
                verified_on=record.verified_on,
                verification_status=record.verification_status,
                official_source=record.official_source,
            )
        )
    return tuple(stamps)
