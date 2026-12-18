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

RULE_9_ROOMS = {
    "issue.estate-trust-representative-proceedings-and-party-joinder": {"9.01"},
    "issue.litigation-administrator-for-estate-without-personal-representative": {
        "9.02"
    },
    "issue.improperly-constituted-estate-proceeding-reconstitution": {"9.03"},
    "issue.estate-reconstitution-stay-dismissal-and-terms": {"9.03"},
}


def test_rule_9_packets_preserve_representation_and_reconstitution_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_9_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="estate or trust representation under Rule 9",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_9_ROOMS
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
            packet.propositions.governing + packet.propositions.exception
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "without joining the beneficiaries as parties" in statements
    assert "establishing or contesting will validity" in statements
    assert "does not consent to join as plaintiff or applicant" in statements
    assert "beneficiary, creditor, or other interested person" in statements
    assert "has no executor or administrator" in statements
    assert "has no effect on the administrator personally" in statements
    assert "properly constituted from its commencement" in statements
    assert "naming the wrong personal representative" in statements
    assert "died before commencement is not a nullity" in statements
    assert "reconstitution by analogy to rule 9.03" in statements
    assert "within a reasonable time" in statements
    assert "dealt with in good faith while unaware" in statements


def test_rule_9_journey_reaches_administrator_reconstitution_and_terms(
    ontario_registry: Path,
) -> None:
    root = "issue.estate-trust-representative-proceedings-and-party-joinder"
    administrator = (
        "issue.litigation-administrator-for-estate-without-personal-representative"
    )
    reconstitution = "issue.improperly-constituted-estate-proceeding-reconstitution"
    terms = "issue.estate-reconstitution-stay-dismissal-and-terms"

    with Registry.open(ontario_registry) as registry:
        overview = explore_issue(registry, root)
        journey = explore_issue_journey(registry, reconstitution, max_depth=1)

    assert {administrator, reconstitution} <= {
        room.issue_id for room in overview.adjacent_issues
    }
    assert {reconstitution, terms} <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (reconstitution, PalaceRelation.PREREQUISITE_FOR, terms) in edges


def test_every_live_rule_9_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("9")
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

    assert len(live) == 3
    assert len(group.provisions) == 3
    assert grounded == live
