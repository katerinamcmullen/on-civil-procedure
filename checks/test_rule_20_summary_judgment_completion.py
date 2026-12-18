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

RULE_20_LATER_ROOMS = {
    "issue.summary-judgment-trial-order-facts-and-expedited-route": {"20.05"},
    "issue.summary-judgment-trial-discovery-and-motion-directions": {"20.05"},
    "issue.summary-judgment-trial-witness-and-expert-directions": {"20.05"},
    "issue.summary-judgment-trial-management-payment-and-security-directions": {
        "20.05"
    },
    "issue.summary-judgment-improper-use-costs-sanctions": {"20.06"},
    "issue.summary-judgment-does-not-bar-other-relief": {"20.07"},
    "issue.summary-judgment-enforcement-stay-pending-other-issues": {"20.08"},
    "issue.summary-judgment-for-counterclaims-crossclaims-and-third-party-claims": {
        "20.09"
    },
}


def test_rule_20_later_packets_preserve_trial_and_postjudgment_branches(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_20_LATER_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="summary judgment trial and later Rule 20 routes",
                    max_adjacent_rooms=8,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_20_LATER_ROOMS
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

    propositions = [
        proposition
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "granted only in part" in statements
    assert "proceed to trial expeditiously" in statements
    assert "deemed established at trial" in statements
    assert "affidavits of documents" in statements
    assert "establish a discovery plan" in statements
    assert "motion evidence" in statements
    assert "examination under rule 36" in statements
    assert "written witness-evidence summary" in statements
    assert "video conference" in statements
    assert "experts to meet without prejudice" in statements
    assert "each party bears its own costs" in statements
    assert "concise written opening summaries" in statements
    assert "payment into court" in statements
    assert "security-for-costs order" in statements
    assert "defendant is deemed noted in default" in statements
    assert "substantial indemnity basis" in statements
    assert "same defendant for other relief" in statements
    assert "stay enforcement on terms that are just" in statements
    assert "counterclaims, crossclaims, and third party claims" in statements


def test_rule_20_trial_journey_traverses_management_and_context_rooms(
    ontario_registry: Path,
) -> None:
    framing = "issue.summary-judgment-trial-order-facts-and-expedited-route"
    discovery = "issue.summary-judgment-trial-discovery-and-motion-directions"
    witness = "issue.summary-judgment-trial-witness-and-expert-directions"
    management = (
        "issue.summary-judgment-trial-management-payment-and-security-directions"
    )
    discovery_root = "issue.discovery-and-documentary-production"
    trial_root = "issue.trial-and-evidence"
    default_relief = "issue.setting-aside-noting-default-and-consent-defence"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, framing, max_depth=3)

    assert {
        framing,
        discovery,
        witness,
        management,
        discovery_root,
        trial_root,
        default_relief,
    } <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (framing, PalaceRelation.PREREQUISITE_FOR, discovery) in edges
    assert (discovery, PalaceRelation.PREREQUISITE_FOR, witness) in edges
    assert (witness, PalaceRelation.PREREQUISITE_FOR, management) in edges
    assert (discovery, PalaceRelation.AFFECTS, discovery_root) in edges
    assert (witness, PalaceRelation.AFFECTS, trial_root) in edges
    assert (management, PalaceRelation.AFFECTS, default_relief) in edges


def test_rule_20_later_routes_connect_to_costs_relief_stay_and_related_claims(
    ontario_registry: Path,
) -> None:
    availability = "issue.summary-judgment-movants-timing-and-scope"
    sanctions = "issue.summary-judgment-improper-use-costs-sanctions"
    costs = "issue.costs-discretion-and-factors"
    other_relief = "issue.summary-judgment-does-not-bar-other-relief"
    stay = "issue.summary-judgment-enforcement-stay-pending-other-issues"
    enforcement = "issue.stay-effect-and-enforcement"

    with Registry.open(ontario_registry) as registry:
        start_journey = explore_issue_journey(
            registry,
            availability,
            max_depth=1,
        )
        relief_journey = explore_issue_journey(
            registry,
            other_relief,
            max_depth=1,
        )

    assert {availability, sanctions, costs} <= {
        room.issue.issue_id for room in start_journey.rooms
    }
    start_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in start_journey.edges
    }
    assert (availability, PalaceRelation.PREREQUISITE_FOR, sanctions) in start_edges
    assert (sanctions, PalaceRelation.AFFECTS, costs) in start_edges

    assert {other_relief, stay, enforcement} <= {
        room.issue.issue_id for room in relief_journey.rooms
    }
    relief_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in relief_journey.edges
    }
    assert (other_relief, PalaceRelation.PREREQUISITE_FOR, stay) in relief_edges
    assert (stay, PalaceRelation.AFFECTS, enforcement) in relief_edges


def test_every_live_rule_20_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("20")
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
    revoked = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None and provision.catalog.status.value == "revoked"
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
    assert not revoked
    assert grounded == live
