from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
    search_palace,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_5_ROOMS = {
    "issue.claim-joinder-and-capacities": {"5.01"},
    "issue.permissive-party-joinder": {"5.02"},
    "issue.necessary-party-joinder": {"5.03"},
    "issue.party-lineup-correction-and-consent": {"5.04"},
    "issue.relief-from-complicated-or-prejudicial-joinder": {"5.05"},
}


def test_rule_5_packets_preserve_each_joinder_branch(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_5_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="claims and parties in one proceeding",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
            if provision.authority_id == "authority.rules-of-civil-procedure"
        }
        for issue_id, packet in packets.items()
    } == RULE_5_ROOMS
    assert {
        authority.authority_id
        for authority in packets[
            "issue.party-lineup-correction-and-consent"
        ].authorities
    } == {
        "authority.limitations-act-2002",
        "authority.rules-of-civil-procedure",
    }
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
    assert "any claims that claimant has against an opposite party" in statements
    assert "sue in different capacities" in statements
    assert "represented by the same lawyer of record" in statements
    assert "even without another factual connection" in statements
    assert "effective and complete adjudication" in statements
    assert "assignment is absolute and not merely by way of charge" in statements
    assert "will not consent to join as claimant" in statements
    assert "misjoinder or non-joinder does not defeat" in statements
    assert "could not be compensated by costs or an adjournment" in statements
    assert "consent is filed" in statements
    assert "unduly complicate or delay" in statements
    assert "bound by that hearing's findings" in statements


def test_rule_5_journeys_connect_joinder_to_correction_and_relief(
    ontario_registry: Path,
) -> None:
    claims = "issue.claim-joinder-and-capacities"
    permissive = "issue.permissive-party-joinder"
    necessary = "issue.necessary-party-joinder"
    correction = "issue.party-lineup-correction-and-consent"
    relief = "issue.relief-from-complicated-or-prejudicial-joinder"

    with Registry.open(ontario_registry) as registry:
        claim_journey = explore_issue_journey(registry, claims, max_depth=1)
        permissive_journey = explore_issue_journey(
            registry,
            permissive,
            max_depth=1,
        )
        necessary_journey = explore_issue_journey(
            registry,
            necessary,
            max_depth=2,
        )

    assert {claims, permissive} <= {room.issue.issue_id for room in claim_journey.rooms}
    assert {permissive, necessary, relief} <= {
        room.issue.issue_id for room in permissive_journey.rooms
    }
    assert {necessary, correction, relief} <= {
        room.issue.issue_id for room in necessary_journey.rooms
    }
    assert (
        necessary,
        PalaceRelation.PREREQUISITE_FOR,
        correction,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in necessary_journey.edges
    }
    assert (
        correction,
        PalaceRelation.PREREQUISITE_FOR,
        relief,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in necessary_journey.edges
    }


def test_every_live_rule_5_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("5")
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

    assert live == {"5.01", "5.02", "5.03", "5.04", "5.05"}
    assert grounded == live


def test_expired_claim_search_distinguishes_new_party_from_name_correction(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "After the limitation period expired, may a claimant substitute a new "
            "defendant, or only correct a company's mistaken name?",
            limit=5,
        )
    assert "issue.party-lineup-correction-and-consent" in {
        hit.issue_id for hit in result.hits[:3]
    }
    correction_hit = next(
        hit
        for hit in result.hits
        if hit.issue_id == "issue.party-lineup-correction-and-consent"
    )
    assert (
        PalaceRelation.PREREQUISITE_FOR,
        "issue.relief-from-complicated-or-prejudicial-joinder",
    ) in {
        (edge.relation, edge.target_id) for edge in correction_hit.issue_routes
    }
    assert {
        provision_id
        for reference in correction_hit.source_references
        for provision_id in reference.provision_ids
    } == {
        "provision.rules-5.04",
        "provision.limitations-act-2002-21",
    }
