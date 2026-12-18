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

RULE_77_ROOMS = {
    "issue.civil-case-management-purpose-and-responsibility": {"77.01"},
    "issue.civil-case-management-application-and-exclusions": {"77.02"},
    "issue.civil-case-management-defined-terms": {"77.03"},
    "issue.civil-case-management-powers": {"77.04"},
    "issue.civil-case-management-assignment-and-criteria": {"77.05"},
    "issue.individual-judicial-case-management": {"77.06"},
    "issue.case-managed-motions": {"77.07"},
    "issue.case-management-conferences": {"77.08"},
    "issue.former-case-management-transition": {"77.09"},
}


def test_rule_77_packets_ground_behavior_without_forms_or_calculations(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_77_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 77 civil case management",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_77_ROOMS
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
    assert "demonstrating a need for court intervention" in statements
    assert "greater share of responsibility" in statements
    assert "ottawa, toronto, or essex" in statements
    assert "certified as class proceedings" in statements
    assert "notice of appearance" in statements
    assert "set aside a registrar's order" in statements
    assert "on or after the first defence is filed" in statements
    assert "substantial delay" in statements
    assert "unless every party gives written consent" in statements
    assert "with or without supporting material" in statements
    assert "must address costs" in statements
    assert "no formal order need be prepared" in statements
    assert "at any time convene a case conference" in statements
    assert "remain in force" in statements


def test_rule_77_journeys_connect_application_assignment_and_management(
    ontario_registry: Path,
) -> None:
    purpose = "issue.civil-case-management-purpose-and-responsibility"
    scope = "issue.civil-case-management-application-and-exclusions"
    assignment = "issue.civil-case-management-assignment-and-criteria"
    powers = "issue.civil-case-management-powers"
    individual = "issue.individual-judicial-case-management"
    motions = "issue.case-managed-motions"
    conferences = "issue.case-management-conferences"
    transition = "issue.former-case-management-transition"

    with Registry.open(ontario_registry) as registry:
        entry = explore_issue_journey(registry, purpose, max_depth=3)
        management = explore_issue_journey(registry, assignment, max_depth=2)
        historical = explore_issue_journey(registry, transition, max_depth=1)

    assert {purpose, scope, assignment, powers, individual, conferences} <= {
        room.issue.issue_id for room in entry.rooms
    }
    assert {assignment, powers, individual, motions, conferences} <= {
        room.issue.issue_id for room in management.rooms
    }
    assert {
        (purpose, PalaceRelation.PREREQUISITE_FOR, scope),
        (scope, PalaceRelation.PREREQUISITE_FOR, assignment),
        (assignment, PalaceRelation.PREREQUISITE_FOR, powers),
        (assignment, PalaceRelation.PREREQUISITE_FOR, individual),
        (assignment, PalaceRelation.PREREQUISITE_FOR, conferences),
        (individual, PalaceRelation.PREREQUISITE_FOR, motions),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in entry.edges + management.edges
    }
    assert {transition, scope} <= {room.issue.issue_id for room in historical.rooms}
    assert (
        transition,
        PalaceRelation.EXCEPTION_TO,
        scope,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in historical.edges
    }


def test_every_live_rule_77_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("77")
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
        if result.issue_ids
        and (
            result.propositions.governing
            or result.propositions.limiting
            or result.propositions.exception
            or result.propositions.context
        )
    }

    assert len(live) == 9
    assert len(group.provisions) == 9
    assert grounded == live
