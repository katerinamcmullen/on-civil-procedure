from __future__ import annotations

from pathlib import Path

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

RULE_15_LATER_ROOMS = {
    "issue.lawyer-removal-motion-notice-and-disability-prerequisite": {"15.04"},
    "issue.lawyer-removal-confidential-materials-and-client-service": {"15.04"},
    "issue.lawyer-removal-proof-order-content-and-final-service": {"15.04"},
    "issue.post-removal-corporate-representation-and-noncompliance": {"15.04"},
    "issue.post-removal-disability-or-representative-party-compliance": {"15.04"},
    "issue.post-removal-other-client-choice-and-noncompliance": {"15.04"},
    "issue.lawyer-of-record-continuing-duty-after-removal-motion": {"15.05"},
    "issue.ceased-practice-document-service-or-directions": {"15.06"},
    "issue.out-of-province-lawyer-conduct-directions": {"15.07"},
}


def test_rule_15_later_packets_preserve_removal_and_remaining_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_15_LATER_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="lawyer removal and later representation under Rule 15",
                    max_adjacent_rooms=9,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_15_LATER_ROOMS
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
    assert "notice to every other party" in statements
    assert "motion record need not be served" in statements
    assert "moved under subrule 7.03.1 (1)" in statements
    assert "privileged or potentially prejudicial" in statements
    assert "do not form part of the court file" in statements
    assert "rule 16.03 alternative" in statements
    assert "children's lawyer for a minor" in statements
    assert "public guardian and trustee for a non-minor" in statements
    assert "proof that every other party received notice" in statements
    assert "last known or service address" in statements
    assert "subrules (12) and (13) for a corporation" in statements
    assert "as soon as possible serve every other party" in statements
    assert "within 30 days after service of a removal order" in statements
    assert "granting leave for non-lawyer representation" in statements
    assert "dismiss its proceeding or strike out its defence" in statements
    assert "move for directions or request a case conference" in statements
    assert "no party may take another step" in statements
    assert "externally defined minor-claim category" in statements
    assert "notice of intention to act in person" in statements
    assert "subrules 15.04 (6), (7) if applicable" in statements
    assert "last known address or move for directions" in statements
    assert "lawyer from another province" in statements


def test_rule_15_removal_journey_crosses_service_and_client_outcomes(
    ontario_registry: Path,
) -> None:
    motion = "issue.lawyer-removal-motion-notice-and-disability-prerequisite"
    confidential = "issue.lawyer-removal-confidential-materials-and-client-service"
    proof = "issue.lawyer-removal-proof-order-content-and-final-service"
    corporation = "issue.post-removal-corporate-representation-and-noncompliance"
    disability = "issue.post-removal-disability-or-representative-party-compliance"
    other = "issue.post-removal-other-client-choice-and-noncompliance"
    continuing = "issue.lawyer-of-record-continuing-duty-after-removal-motion"
    pleadings = "issue.pleadings-and-default"
    appeals = "issue.appeals-and-review"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, motion, max_depth=3)

    assert {
        motion,
        confidential,
        proof,
        corporation,
        disability,
        other,
        continuing,
        pleadings,
        appeals,
    } <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (
        motion,
        PalaceRelation.PREREQUISITE_FOR,
        confidential,
    ) in edges
    assert (
        confidential,
        PalaceRelation.PREREQUISITE_FOR,
        proof,
    ) in edges
    assert (
        proof,
        PalaceRelation.PREREQUISITE_FOR,
        corporation,
    ) in edges
    assert (
        proof,
        PalaceRelation.PREREQUISITE_FOR,
        disability,
    ) in edges
    assert (
        proof,
        PalaceRelation.PREREQUISITE_FOR,
        other,
    ) in edges
    assert (
        proof,
        PalaceRelation.PREREQUISITE_FOR,
        continuing,
    ) in edges
    assert (
        corporation,
        PalaceRelation.AFFECTS,
        pleadings,
    ) in edges
    assert (
        corporation,
        PalaceRelation.AFFECTS,
        appeals,
    ) in edges


def test_rule_15_representation_journey_and_specialized_children_are_navigable(
    ontario_registry: Path,
) -> None:
    required = "issue.required-lawyer-self-representation-and-limited-scope"
    change = "issue.party-changes-lawyer-or-elects-self-representation"
    removal = "issue.lawyer-removal-motion-notice-and-disability-prerequisite"
    ceased = "issue.ceased-practice-document-service-or-directions"
    outside = "issue.out-of-province-lawyer-conduct-directions"

    with Registry.open(ontario_registry) as registry:
        root_journey = explore_issue_journey(registry, required, max_depth=2)
        required_overview = explore_issue(registry, required)
        change_overview = explore_issue(registry, change)

    assert {required, change} <= {room.issue.issue_id for room in root_journey.rooms}
    assert outside in {room.issue_id for room in required_overview.adjacent_issues}
    assert {removal, ceased} <= {
        room.issue_id for room in change_overview.adjacent_issues
    }


def test_every_live_rule_15_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("15")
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

    assert len(live) == 8
    assert not revoked
    assert grounded == live
