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

RULE_6_ROOMS = {
    "issue.proceeding-consolidation-and-coordinated-hearings": {"6.01", "6.02"},
    "issue.separate-issue-hearing": {"6.1.01"},
}


def test_rules_6_and_6_1_packets_preserve_coordination_and_separation(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_6_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="coordinate proceedings or hear an issue separately",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_6_ROOMS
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
        for proposition in packet.propositions.governing
    ).casefold()
    assert "two or more proceedings are pending" in statements
    assert "same time or one immediately after another" in statements
    assert "asserted as a counterclaim" in statements
    assert "dispensing with service of a notice of listing" in statements
    assert "presiding at the hearing retains discretion" in statements
    assert "party's motion with or without the other parties' consent" in statements
    assert "clearly severable issues" in statements
    assert "risk of inconsistent factual findings" in statements
    assert "effects on a counterclaim, crossclaim" in statements
    assert "current procedural stage" in statements


def test_hearing_structure_rooms_each_return_complete_governing_grounding(
    ontario_registry: Path,
) -> None:
    joinder_relief = "issue.relief-from-complicated-or-prejudicial-joinder"
    consolidation = "issue.proceeding-consolidation-and-coordinated-hearings"
    separation = "issue.separate-issue-hearing"

    with Registry.open(ontario_registry) as registry:
        journeys = {
            issue_id: explore_issue_journey(registry, issue_id, max_depth=0)
            for issue_id in (joinder_relief, consolidation, separation)
        }

    assert {
        issue_id: {
            provision.provision_id for provision in journey.provisions
        }
        for issue_id, journey in journeys.items()
    } == {
        joinder_relief: {"provision.rules-5.05"},
        consolidation: {"provision.rules-6.01", "provision.rules-6.02"},
        separation: {"provision.rules-6.1.01"},
    }


def test_every_live_rule_6_and_6_1_provision_is_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        groups = {number: registry.rule_group(number) for number in ("6", "6.1")}
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for group in groups.values()
            for provision in group.provisions
        }

    live = {
        provision.provision_id.removeprefix("provision.rules-")
        for group in groups.values()
        for provision in group.provisions
        if provision.catalog is not None
        and provision.catalog.status.value == "in_force"
    }
    grounded = {
        number
        for number, result in confirmations.items()
        if result.issue_ids and result.propositions.governing
    }

    assert live == {"6.01", "6.02", "6.1.01"}
    assert grounded == live
