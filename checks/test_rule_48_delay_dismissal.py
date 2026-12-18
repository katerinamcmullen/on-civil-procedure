from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

THRESHOLDS = "issue.registrar-delay-dismissal-thresholds-and-exceptions"
HEARING = "issue.delay-dismissal-consent-timetable-and-status-hearing"
EFFECTS = "issue.registrar-delay-dismissal-service-effects-and-set-aside"


@pytest.mark.parametrize(
    ("query", "issue_id", "fragments"),
    (
        (
            "When does the registrar dismiss an action at five years or two "
            "years after strike-off, and which list, class, disability, or court "
            "order exceptions prevent it?",
            THRESHOLDS,
            ("fifth anniversary", "two years after strike-off", "under disability"),
        ),
        (
            "How can an all-party timetable filed thirty days before expiry "
            "avoid dismissal, and what can happen at a status hearing if the "
            "parties do not consent?",
            HEARING,
            (
                "at least thirty days",
                "status hearing",
                "show why dismissal should not follow",
            ),
        ),
        (
            "Who receives a registrar delay-dismissal order, what Rule 24 "
            "effects follow, and how can it be set aside under Rule 37.14?",
            EFFECTS,
            ("serve", "except subrule 24.04 (1.1)", "set aside through rule 37.14"),
        ),
    ),
)
def test_rule_48_delay_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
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

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-48.14"
    }
    groups = packet.propositions
    propositions = groups.governing + groups.limiting + groups.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_48_delay_journey_reuses_rule_24_rule_3_and_rule_37_paths(
    ontario_registry: Path,
) -> None:
    rule_24 = "issue.action-delay-dismissal-availability-and-mandatory-threshold"
    timetable = "issue.timetable-amendment-and-noncompliance"
    challenge = "issue.motion-order-challenge-eligibility-and-timing"

    with Registry.open(ontario_registry) as registry:
        overview = explore_issue(registry, THRESHOLDS)
        threshold_journey = explore_issue_journey(
            registry,
            THRESHOLDS,
            max_depth=2,
        )
        hearing_journey = explore_issue_journey(registry, HEARING, max_depth=1)

    assert HEARING in {room.issue_id for room in overview.adjacent_issues}
    assert {
        THRESHOLDS,
        EFFECTS,
        rule_24,
        challenge,
        "issue.counterclaim-election-after-action-delay-dismissal",
        "issue.crossclaim-and-third-party-effect-after-action-delay-dismissal",
        "issue.delay-dismissal-subsequent-action-and-unpaid-costs-stay",
    } <= {room.issue.issue_id for room in threshold_journey.rooms}
    assert {HEARING, timetable, "issue.case-management-conferences"} <= {
        room.issue.issue_id for room in hearing_journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for journey in (threshold_journey, hearing_journey)
        for edge in journey.edges
    }
    assert (THRESHOLDS, PalaceRelation.PREREQUISITE_FOR, EFFECTS) in edges
    assert (THRESHOLDS, PalaceRelation.AFFECTS, rule_24) in edges
    assert (HEARING, PalaceRelation.AFFECTS, timetable) in edges
    assert (EFFECTS, PalaceRelation.PREREQUISITE_FOR, challenge) in edges
    assert {
        "provision.rules-3.04",
        "provision.rules-24.01",
        "provision.rules-24.03",
        "provision.rules-24.04",
        "provision.rules-24.05",
        "provision.rules-37.14",
        "provision.rules-48.14",
        "provision.rules-77.08",
    } <= {
        item.provision_id
        for journey in (threshold_journey, hearing_journey)
        for item in journey.provisions
    }


def test_every_live_rule_48_heading_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("48")
        results = {
            item.provision_id: confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        }

    assert len(group.provisions) == 15
    assert len(results) == 13
    assert all(result.issue_ids for result in results.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in results.values()
    )
