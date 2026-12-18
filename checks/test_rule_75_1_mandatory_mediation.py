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

RULE_75_1_ROOMS = {
    "issue.mandatory-estate-mediation-scope-and-definitions": {
        "75.1.02",
        "75.1.03",
    },
    "issue.mandatory-estate-mediation-exemption": {"75.1.04"},
    "issue.mandatory-estate-mediation-directions": {"75.1.05"},
    "issue.mandatory-estate-mediator-eligibility": {"75.1.06"},
    "issue.mandatory-estate-mediator-choice-assignment-and-notice": {"75.1.07"},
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


def test_rule_75_1_packets_ground_mediation_route_without_form_records(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_75_1_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 75.1 mandatory estate mediation",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_75_1_ROOMS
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
        for proposition in (
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ).casefold()
    assert "toronto on or after september 1, 1999" in statements
    assert "not by itself enough" in statements
    assert "within 30 days after the last day" in statements
    assert "at least 20 days notice" in statements
    assert "at least seven days" in statements
    assert "first 30 minutes" in statements
    assert "within 15 days" in statements
    assert "without-prejudice settlement discussions" in statements
    assert "must be signed" in statements
    assert "latest applicable event" in statements
    assert "at any stage" in statements


def test_rule_75_1_journeys_cover_selection_session_and_outcome_forks(
    ontario_registry: Path,
) -> None:
    scope = "issue.mandatory-estate-mediation-scope-and-definitions"
    directions = "issue.mandatory-estate-mediation-directions"
    eligibility = "issue.mandatory-estate-mediator-eligibility"
    choice = "issue.mandatory-estate-mediator-choice-assignment-and-notice"
    statements = "issue.estate-mediation-statements-and-preparation"
    attendance = "issue.estate-mediation-attendance-and-settlement-authority"
    noncompliance = "issue.estate-mediation-noncompliance-remedies"
    outcome = "issue.estate-mediation-report-and-agreement"
    unresolved = "issue.unresolved-estate-mediation-next-steps"
    additional = "issue.additional-estate-mediation-session"
    estate_directions = "issue.contentious-estate-directions"
    exemption = "issue.mandatory-estate-mediation-exemption"

    with Registry.open(ontario_registry) as registry:
        setup = explore_issue_journey(registry, scope, max_depth=3)
        scope_exceptions = explore_issue_journey(registry, scope, max_depth=1)
        session = explore_issue_journey(registry, choice, max_depth=3)
        retry = explore_issue_journey(registry, additional, max_depth=3)

    assert {scope, directions, eligibility, choice} <= {
        room.issue.issue_id for room in setup.rooms
    }
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, directions),
        (directions, PalaceRelation.PREREQUISITE_FOR, eligibility),
        (eligibility, PalaceRelation.PREREQUISITE_FOR, choice),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in setup.edges
    }
    assert exemption in {room.issue.issue_id for room in scope_exceptions.rooms}
    assert (
        exemption,
        PalaceRelation.EXCEPTION_TO,
        scope,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in scope_exceptions.edges
    }
    assert {choice, statements, attendance, noncompliance, outcome} <= {
        room.issue.issue_id for room in session.rooms
    }
    assert {
        (choice, PalaceRelation.PREREQUISITE_FOR, statements),
        (statements, PalaceRelation.PREREQUISITE_FOR, attendance),
        (statements, PalaceRelation.PREREQUISITE_FOR, noncompliance),
        (attendance, PalaceRelation.PREREQUISITE_FOR, outcome),
        (attendance, PalaceRelation.PREREQUISITE_FOR, noncompliance),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in session.edges
    }
    assert {additional, unresolved, estate_directions} <= {
        room.issue.issue_id for room in retry.rooms
    }
    assert (
        additional,
        PalaceRelation.REMEDY_FOR,
        unresolved,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in retry.edges
    }


def test_every_live_rule_75_1_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("75.1")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    live = {
        provision.provision_id
        for provision in group.provisions
        if provision.catalog is not None
        and provision.catalog.status.value == "in_force"
    }
    grounded = {
        provision_id
        for provision_id, result in confirmations.items()
        if result.issue_ids
        and (
            result.propositions.governing
            or result.propositions.limiting
            or result.propositions.exception
            or result.propositions.context
        )
    }

    assert grounded == live
    assert confirmations["provision.rules-75.1.01"].issue_ids == ()
    assert confirmations["provision.rules-75.1.14"].issue_ids == ()
