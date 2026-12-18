from __future__ import annotations

from pathlib import Path

import pytest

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

DOCUMENTS = "issue.pretrial-documents-and-costs"
CASE = "issue.rule-50-case-conference-route-agenda-and-powers"


@pytest.mark.parametrize(
    ("query", "issue_id", "provisions", "fragments"),
    (
        (
            "Which intended trial documents including expert reports go to the "
            "pre-trial presider, and when can party conduct cause immediate costs?",
            DOCUMENTS,
            {"provision.rules-50.11", "provision.rules-50.12"},
            ("medical and expert reports", "assessed", "immediate payment"),
        ),
        (
            "How is a Rule 50 case conference directed and attended, what does "
            "it do with issues and timetables, and which powers need notice or consent?",
            CASE,
            {"provision.rules-50.13"},
            (
                "at any time",
                "continuous telephone",
                "review or amend",
                "interlocutory relief",
            ),
        ),
    ),
)
def test_rule_50_remaining_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provisions: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=issue_id,
                query=query,
                max_adjacent_rooms=10,
            ),
        )

    assert {item.provision_id for item in packet.provisions} == provisions
    groups = packet.propositions
    propositions = groups.governing + groups.limiting + groups.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_50_remaining_journeys_reuse_experts_costs_timetable_and_relief(
    ontario_registry: Path,
) -> None:
    attendance = "issue.pretrial-attendance-authority-and-agenda"
    orders = "issue.pretrial-orders-timetable-and-binding-effect"
    experts = "issue.expert-reports-and-testimony"
    assessment = "issue.costs-assessment-initiation"
    timetable = "issue.timetable-amendment-and-noncompliance"
    relief = "issue.interlocutory-injunction-or-mandatory-order-motion-route"

    with Registry.open(ontario_registry) as registry:
        pretrial = explore_issue_journey(registry, attendance, max_depth=1)
        case = explore_issue_journey(registry, CASE, max_depth=1)

    assert {attendance, orders, DOCUMENTS, experts, assessment} <= {
        room.issue.issue_id for room in pretrial.rooms
    }
    assert {
        (attendance, PalaceRelation.PREREQUISITE_FOR, DOCUMENTS),
        (DOCUMENTS, PalaceRelation.AFFECTS, experts),
        (DOCUMENTS, PalaceRelation.AFFECTS, assessment),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in pretrial.edges
    }
    assert {
        CASE,
        timetable,
        relief,
        "issue.case-management-conferences",
        "issue.action-pretrial-conference-scheduling",
    } <= {room.issue.issue_id for room in case.rooms}
    assert {
        "provision.rules-3.04",
        "provision.rules-40.01",
        "provision.rules-50.02",
        "provision.rules-50.11",
        "provision.rules-50.12",
        "provision.rules-50.13",
        "provision.rules-53.03",
        "provision.rules-58.04",
        "provision.rules-77.08",
    } <= {
        item.provision_id for journey in (pretrial, case) for item in journey.provisions
    }


def test_every_live_rule_50_heading_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("50")
        results = {
            item.provision_id: confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        }

    assert len(group.provisions) == 14
    assert len(results) == 14
    assert all(result.issue_ids for result in results.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        or result.propositions.context
        for result in results.values()
    )
