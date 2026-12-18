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

PURPOSE = "issue.rule-50-purpose-and-application-pretrial-direction"
SCHEDULING = "issue.action-pretrial-conference-scheduling"
MATERIALS = "issue.pretrial-readiness-certificate-and-brief"


@pytest.mark.parametrize(
    ("query", "issue_id", "provisions", "fragments"),
    (
        (
            "What settlement and efficient disposition purposes do Rule 50 "
            "conferences serve, and who can direct an application pre-trial?",
            PURPOSE,
            {"provision.rules-50.01", "provision.rules-50.03"},
            ("settle any or all issues", "orderly", "application"),
        ),
        (
            "Who schedules an action pre-trial within 180 days after set-down, "
            "and how does the 30-to-120-day trial window work?",
            SCHEDULING,
            {"provision.rules-50.02"},
            ("one hundred eighty days", "one hundred twenty", "march 31, 2022"),
        ),
        (
            "When are the expert readiness certificate and concise pre-trial "
            "brief due, including after rescheduling or a report extension?",
            MATERIALS,
            {"provision.rules-50.03.1", "provision.rules-50.04"},
            ("thirty days", "rescheduled", "five days", "nonargumentative"),
        ),
    ),
)
def test_rule_50_scheduling_queries_retrieve_then_ground(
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
    propositions = groups.governing + groups.limiting + groups.context
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_50_scheduling_journey_reuses_trial_time_expert_and_separate_issue_paths(
    ontario_registry: Path,
) -> None:
    placement = "issue.trial-list-placement-readiness-and-progression"
    time = "issue.computation-and-extension-of-time"
    experts = "issue.expert-reports-and-testimony"
    separate = "issue.separate-issue-hearing"

    with Registry.open(ontario_registry) as registry:
        purpose_journey = explore_issue_journey(registry, PURPOSE, max_depth=1)
        scheduling_journey = explore_issue_journey(
            registry,
            SCHEDULING,
            max_depth=1,
        )

    assert {PURPOSE, SCHEDULING} <= {
        room.issue.issue_id for room in purpose_journey.rooms
    }
    assert {SCHEDULING, MATERIALS, placement, time, experts, separate} <= {
        room.issue.issue_id for room in scheduling_journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for journey in (purpose_journey, scheduling_journey)
        for edge in journey.edges
    }
    assert (PURPOSE, PalaceRelation.AFFECTS, SCHEDULING) in edges
    assert (SCHEDULING, PalaceRelation.PREREQUISITE_FOR, MATERIALS) in edges
    assert (SCHEDULING, PalaceRelation.AFFECTS, placement) in edges
    assert (MATERIALS, PalaceRelation.AFFECTS, experts) in edges
    assert {
        "provision.rules-3.01",
        "provision.rules-6.1.01",
        "provision.rules-48.05",
        "provision.rules-48.07",
        "provision.rules-50.01",
        "provision.rules-50.02",
        "provision.rules-50.03",
        "provision.rules-50.03.1",
        "provision.rules-50.04",
        "provision.rules-53.03",
    } <= {
        item.provision_id
        for journey in (purpose_journey, scheduling_journey)
        for item in journey.provisions
    }


def test_rule_50_scheduling_headings_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    refs = ("50.01", "50.02", "50.03", "50.03.1", "50.04")
    with Registry.open(ontario_registry) as registry:
        results = {ref: confirm_rule(registry, ref) for ref in refs}

    assert all(result.issue_ids for result in results.values())
    assert all(
        result.propositions.governing or result.propositions.context
        for result in results.values()
    )
