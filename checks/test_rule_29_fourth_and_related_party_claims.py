from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    GroundedPacket,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation


def _retrieve_then_ground(
    registry: Registry,
    query: str,
    issue_id: str,
) -> GroundedPacket:
    return analyze_ontario_civil_procedure(
        registry,
        AnalysisRequest(
            issue_id=issue_id,
            query=query,
            max_adjacent_rooms=10,
        ),
    )


def _governing_text(packet: GroundedPacket) -> str:
    return " ".join(
        proposition.statement for proposition in packet.propositions.governing
    ).casefold()


def test_rule_29_fourth_and_subsequent_claim_availability_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "May a third party bring a fourth party claim against someone not "
        "already in the third party claim, may later parties do the same, and "
        "how do Rules 29.01 through 29.10 apply with necessary modifications?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.fourth-and-subsequent-party-claim-availability",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.11",
        "provision.rules-29.12",
    }
    statements = _governing_text(packet)
    assert "person not already a party to the third party claim" in statements
    assert "proper subject of a third party claim" in statements
    assert "rules 29.01 through 29.10" in statements
    assert "fourth or subsequent party" in statements
    assert "necessary modifications" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_fourth_party_service_exceptions_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When does a fourth party who is already in the main action avoid "
        "personal service or earlier pleadings, and which nonresponding main "
        "defendant still needs personal or alternative service despite default?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.fourth-party-service-and-prior-pleading-exceptions",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.11"
    }
    statements = _governing_text(packet)
    assert "already a main-action party" in statements
    assert "ordinarily need not receive personal service" in statements
    assert "notice of intent to defend" in statements
    assert "whether or not already noted in default" in statements
    assert "already a party to any listed main or related claim" in statements
    assert "previously delivered pleadings need not accompany service" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_related_claim_third_party_extension_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Do Rules 29.01 through 29.12 let a defendant to a counterclaim or a "
        "defendant to a crossclaim assert a third party claim with necessary "
        "modifications?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-claims-by-related-claim-defendants",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.13"
    }
    statements = _governing_text(packet)
    assert "rules 29.01 through 29.12" in statements
    assert "defendant to a counterclaim" in statements
    assert "defendant to a crossclaim" in statements
    assert "necessary modifications" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_third_and_subsequent_party_file_number_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What court file number is assigned to third, fourth, and later party "
        "claims, and is a suffix letter added to the main-action number?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-and-subsequent-party-claim-file-number",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.14"
    }
    statements = _governing_text(packet)
    assert "same file number as the main action" in statements
    assert "followed by a suffix letter" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_fourth_party_journey_branches_to_special_and_ordinary_routes(
    ontario_registry: Path,
) -> None:
    extension = "issue.fourth-and-subsequent-party-claim-availability"
    scope = "issue.third-party-claim-availability-and-scope"
    issuance = "issue.third-party-claim-issuance-timing-and-late-route"
    service = "issue.third-party-claim-service-and-prior-pleadings"
    exceptions = "issue.fourth-party-service-and-prior-pleading-exceptions"
    file_number = "issue.third-and-subsequent-party-claim-file-number"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, extension, max_depth=3)

    assert {extension, scope, issuance, service, exceptions, file_number} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (extension, PalaceRelation.PREREQUISITE_FOR, scope),
        (extension, PalaceRelation.PREREQUISITE_FOR, exceptions),
        (scope, PalaceRelation.PREREQUISITE_FOR, issuance),
        (issuance, PalaceRelation.PREREQUISITE_FOR, service),
        (extension, PalaceRelation.AFFECTS, file_number),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-29.01",
        "provision.rules-29.02",
        "provision.rules-29.11",
        "provision.rules-29.12",
        "provision.rules-29.14",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_29_related_claim_journey_reenters_bounded_third_party_route(
    ontario_registry: Path,
) -> None:
    extension = "issue.third-party-claims-by-related-claim-defendants"
    scope = "issue.third-party-claim-availability-and-scope"
    issuance = "issue.third-party-claim-issuance-timing-and-late-route"
    service = "issue.third-party-claim-service-and-prior-pleadings"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, extension, max_depth=3)

    assert {extension, scope, issuance, service} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (extension, PalaceRelation.PREREQUISITE_FOR, scope),
        (scope, PalaceRelation.PREREQUISITE_FOR, issuance),
        (issuance, PalaceRelation.PREREQUISITE_FOR, service),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-29.01",
        "provision.rules-29.02",
        "provision.rules-29.13",
    } <= {provision.provision_id for provision in journey.provisions}


def test_every_live_rule_29_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("29")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(confirmations) == 14
    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
