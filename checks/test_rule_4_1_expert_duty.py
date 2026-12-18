from __future__ import annotations

from datetime import date
from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation


def test_expert_duty_is_grounded(ontario_registry: Path) -> None:
    issue_id = "issue.expert-evidence-duty"
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=issue_id,
                query="expert independence and duty",
            ),
        )

    assert {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in packet.provisions
    } == {"4.1.01", "53.03"}
    assert {authority.authority_id for authority in packet.authorities} == {
        "authority.rules-of-civil-procedure"
    }
    assert packet.covered_items and packet.coverage_limits
    assert {(form.form_number, form.effective_on) for form in packet.forms} == {
        ("53", date(2024, 12, 1)),
        ("53", date(2026, 9, 1)),
    }
    assert not packet.deadline_results

    statements = " ".join(
        proposition.statement for proposition in packet.propositions.governing
    ).casefold()
    assert "fair, objective, non-partisan" in statements
    assert "area of expertise" in statements
    assert "additional assistance the court may reasonably require" in statements
    assert "prevails over any obligation owed to the party" in statements


def test_expert_duty_journey_reaches_report_and_testimony_rules(
    ontario_registry: Path,
) -> None:
    duty = "issue.expert-evidence-duty"
    reports = "issue.expert-reports-and-testimony"
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, duty, max_depth=1)

    assert {duty, reports} <= {room.issue.issue_id for room in journey.rooms}
    assert (
        duty,
        PalaceRelation.PREREQUISITE_FOR,
        reports,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_rule_4_1_live_catalog_is_fully_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("4.1")
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    live = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None
        and provision.catalog.status.value == "in_force"
    }
    grounded = {
        number
        for number, result in confirmations.items()
        if result.issue_ids and result.propositions.governing
    }

    assert live == {"4.1.01"}
    assert grounded == live
