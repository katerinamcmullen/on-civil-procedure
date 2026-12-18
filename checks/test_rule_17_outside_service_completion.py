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

RULE_17_LATER_ROOMS = {
    "issue.service-outside-non-convention-state-manner": {"17.05"},
    "issue.service-outside-convention-state-manner": {"17.05"},
    "issue.service-outside-ontario-proof-routes": {"17.05"},
    "issue.outside-service-set-aside-or-stay-motion-and-grounds": {"17.06"},
    "issue.outside-service-validation-and-no-jurisdictional-submission": {"17.06"},
}


def test_rule_17_later_packets_preserve_manner_proof_and_challenge_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_17_LATER_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="outside service manner proof challenge under Rules 17.05 and 17.06",
                    max_adjacent_rooms=8,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_17_LATER_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(not packet.forms for packet in packets.values())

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
    assert "jurisdiction that is not a contracting state" in statements
    assert "method permitted by the law where service occurs" in statements
    assert "reasonably be expected" in statements
    assert "1965 hague convention" in statements
    assert "through that state's central authority" in statements
    assert "convention that the ontario rules would also permit" in statements
    assert "ontario rules proof method" in statements
    assert "proof method permitted where service occurs" in statements
    assert "before delivering a defence" in statements
    assert "set aside the service and any authorizing order" in statements
    assert "ontario is not a convenient forum" in statements
    assert "leave would appropriately have been granted" in statements
    assert "not by itself a submission" in statements


def test_rule_17_journey_traverses_manner_proof_challenge_and_validation(
    ontario_registry: Path,
) -> None:
    materials = "issue.service-outside-ontario-process-content-and-companion-materials"
    non_convention = "issue.service-outside-non-convention-state-manner"
    convention = "issue.service-outside-convention-state-manner"
    proof = "issue.service-outside-ontario-proof-routes"
    challenge = "issue.outside-service-set-aside-or-stay-motion-and-grounds"
    validation = "issue.outside-service-validation-and-no-jurisdictional-submission"
    forum = "issue.jurisdiction-and-forum"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, materials, max_depth=3)

    assert {
        materials,
        non_convention,
        convention,
        proof,
        challenge,
        validation,
        forum,
    } <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (
        materials,
        PalaceRelation.PREREQUISITE_FOR,
        non_convention,
    ) in edges
    assert (materials, PalaceRelation.PREREQUISITE_FOR, convention) in edges
    assert (non_convention, PalaceRelation.ALTERNATIVE_TO, convention) in edges
    assert (non_convention, PalaceRelation.PREREQUISITE_FOR, proof) in edges
    assert (convention, PalaceRelation.PREREQUISITE_FOR, proof) in edges
    assert (non_convention, PalaceRelation.PREREQUISITE_FOR, challenge) in edges
    assert (convention, PalaceRelation.PREREQUISITE_FOR, challenge) in edges
    assert (challenge, PalaceRelation.PREREQUISITE_FOR, validation) in edges
    assert (challenge, PalaceRelation.AFFECTS, forum) in edges


def test_every_live_rule_17_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("17")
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

    assert len(live) == 6
    assert not revoked
    assert grounded == live
