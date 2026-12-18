from __future__ import annotations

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

RULE_75_2_ROOMS = {
    "issue.court-ordered-estate-mediation-scope-and-designated-parties": {
        "75.2.01",
        "75.2.02",
    },
    "issue.court-ordered-estate-mediation-directions": {"75.2.03"},
    "issue.court-ordered-estate-mediator-selection": {"75.2.04"},
    "issue.estate-mediation-statements-and-preparation": {
        "24.1.10",
        "75.1.08",
        "75.2.05",
    },
    "issue.estate-mediation-attendance-and-settlement-authority": {
        "24.1.11",
        "75.1.09",
        "75.2.06",
    },
    "issue.estate-mediation-noncompliance-remedies": {
        "75.1.10",
        "75.2.07",
    },
    "issue.estate-mediation-confidentiality": {
        "24.1.14",
        "75.1.11",
        "75.2.08",
    },
    "issue.estate-mediation-report-and-agreement": {
        "24.1.15",
        "75.1.12",
        "75.2.09",
    },
    "issue.unresolved-estate-mediation-next-steps": {
        "75.1.12",
        "75.2.09",
    },
    "issue.additional-estate-mediation-session": {
        "24.1.16",
        "75.1.13",
        "75.2.10",
    },
}


def test_rule_75_2_packets_reuse_shared_mediation_behavior_without_forms(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_75_2_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 75.2 court-ordered estate mediation",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_75_2_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(
        not packet.forms and not packet.deadline_results for packet in packets.values()
    )

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in (packet.propositions.governing + packet.propositions.context)
    ).casefold()
    assert "court directs mediation" in statements
    assert "requires to attend" in statements
    assert "no motion is required" in statements
    assert "not without the mediator’s prior consent" in statements
    assert "at least seven days" in statements
    assert "throughout the session" in statements
    assert "applicant must seek further directions within 15 days" in statements
    assert "without-prejudice settlement discussions" in statements
    assert "applicant files that report" in statements
    assert "as though no agreement existed" in statements
    assert "necessary modifications" in statements


def test_rule_75_2_journey_reuses_common_session_and_outcome_rooms(
    ontario_registry: Path,
) -> None:
    scope = "issue.court-ordered-estate-mediation-scope-and-designated-parties"
    directions = "issue.court-ordered-estate-mediation-directions"
    mediator = "issue.court-ordered-estate-mediator-selection"
    statements = "issue.estate-mediation-statements-and-preparation"
    attendance = "issue.estate-mediation-attendance-and-settlement-authority"
    noncompliance = "issue.estate-mediation-noncompliance-remedies"
    outcome = "issue.estate-mediation-report-and-agreement"
    unresolved = "issue.unresolved-estate-mediation-next-steps"
    estate_directions = "issue.contentious-estate-directions"

    with Registry.open(ontario_registry) as registry:
        setup = explore_issue_journey(registry, scope, max_depth=3)
        session = explore_issue_journey(registry, mediator, max_depth=3)
        ending = explore_issue_journey(registry, outcome, max_depth=2)

    assert {scope, directions, mediator, statements} <= {
        room.issue.issue_id for room in setup.rooms
    }
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, directions),
        (directions, PalaceRelation.PREREQUISITE_FOR, mediator),
        (mediator, PalaceRelation.PREREQUISITE_FOR, statements),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in setup.edges
    }
    assert {mediator, statements, attendance, noncompliance, outcome} <= {
        room.issue.issue_id for room in session.rooms
    }
    assert {outcome, unresolved, estate_directions} <= {
        room.issue.issue_id for room in ending.rooms
    }
    assert (
        outcome,
        PalaceRelation.ALTERNATIVE_TO,
        unresolved,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in ending.edges
    }


def test_every_live_rule_75_2_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("75.2")
        confirmations = [
            confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        ]

    assert len(confirmations) == 10
    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing or result.propositions.context
        for result in confirmations
    )
