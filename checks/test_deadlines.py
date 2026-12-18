from datetime import date
from pathlib import Path

from ontario_civil_procedure import Registry
from ontario_civil_procedure.experimental import check_deadline


def test_twenty_day_defence_period_rolls_when_day_twenty_is_a_holiday(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = check_deadline(
            registry,
            "deadline.statement-of-defence-ontario-service",
            trigger_date=date(2026, 6, 11),
            inputs={
                "service-location": "ontario",
                "notice-of-intent-delivered": False,
                "prescribed-time-modified": False,
            },
        )

    assert result.status.value == "calculated"
    assert result.final_date == date(2026, 7, 2)
    assert tuple(step.operation.value for step in result.steps) == (
        "count",
        "skip_holiday",
    )
    assert result.verification
    assert result.calendar is not None
    assert result.calendar.calendar_id == "calendar.ontario-rules-2026"
    assert result.calendar.non_business_dates
    assert result.calendar.governing_refs[0].provision_id == "provision.rules-1.03"


def test_defence_formula_does_not_guess_an_unresolved_branch(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        missing_fact = check_deadline(
            registry,
            "deadline.statement-of-defence-ontario-service",
            trigger_date=date(2026, 6, 11),
            inputs={
                "service-location": "ontario",
                "prescribed-time-modified": False,
            },
        )
        wrong_branch = check_deadline(
            registry,
            "deadline.statement-of-defence-ontario-service",
            trigger_date=date(2026, 6, 11),
            inputs={
                "service-location": "ontario",
                "notice-of-intent-delivered": True,
                "prescribed-time-modified": False,
            },
        )

    assert missing_fact.final_date is None
    assert missing_fact.unresolved_inputs == ("notice-of-intent-delivered",)
    assert wrong_branch.final_date is None
    assert any(
        condition.condition_key == "notice-of-intent-delivered"
        and not condition.applies
        for condition in wrong_branch.conditions_considered
    )


def test_boolean_deadline_conditions_do_not_accept_numeric_facts(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = check_deadline(
            registry,
            "deadline.statement-of-defence-ontario-service",
            trigger_date=date(2026, 6, 11),
            inputs={
                "service-location": "ontario",
                "notice-of-intent-delivered": 0,
                "prescribed-time-modified": 0,
            },
        )

    assert result.status.value == "not_determined"
    assert result.final_date is None
    conditions = {
        condition.condition_key: condition.applies
        for condition in result.conditions_considered
    }
    assert conditions == {
        "service-location": True,
        "notice-of-intent-delivered": False,
        "prescribed-time-modified": False,
    }
