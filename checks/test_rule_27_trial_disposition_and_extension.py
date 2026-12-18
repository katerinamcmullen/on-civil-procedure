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


def test_rule_27_joint_or_separate_trial_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Is a counterclaim normally tried with the main action, and when may "
        "the court order separate trials or make the counterclaim proceed as "
        "a separate action because of complication, delay, or prejudice?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.counterclaim-joint-or-separate-trial",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-27.08"
    }
    statements = _governing_text(packet)
    assert "tried at the trial of the main action" in statements
    assert "unduly complicate or delay" in statements
    assert "undue prejudice" in statements
    assert "separate trials" in statements
    assert "proceed as a separate action" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_27_disposition_stays_balance_and_costs_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What may the court do when the main claim is undisputed but a "
        "counterclaim remains, when the counterclaim is undisputed, or when "
        "both succeed but one leaves a balance, including execution and costs?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.counterclaim-disposition-stays-balance-and-costs",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-27.09"
    }
    statements = _governing_text(packet)
    assert "does not dispute the main-action claim" in statements
    assert "does not dispute the counterclaim" in statements
    assert "with or without a stay of execution" in statements
    assert "judgment for the balance" in statements
    assert "dismiss the smaller claim" in statements
    assert "costs" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_27_related_claim_counterclaim_extension_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Do the counterclaim rules also let a defendant to a counterclaim, a "
        "defendant to a crossclaim, or a third party assert a counterclaim, "
        "and if so how do Rules 27.01 through 27.09 apply?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.counterclaims-by-related-claim-defendants-and-third-parties",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-27.10"
    }
    statements = _governing_text(packet)
    assert "defendant to a counterclaim" in statements
    assert "defendant to a crossclaim" in statements
    assert "third party" in statements
    assert "rules 27.01 through 27.09" in statements
    assert "necessary modifications" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_27_response_journey_reaches_trial_and_disposition_routes(
    ontario_registry: Path,
) -> None:
    response = "issue.counterclaim-defence-and-reply-periods"
    trial = "issue.counterclaim-joint-or-separate-trial"
    disposition = "issue.counterclaim-disposition-stays-balance-and-costs"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, response, max_depth=2)

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert {response, trial, disposition} <= room_ids
    assert {
        (response, PalaceRelation.PREREQUISITE_FOR, trial),
        (trial, PalaceRelation.AFFECTS, disposition),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-27.05",
        "provision.rules-27.06",
        "provision.rules-27.08",
        "provision.rules-27.09",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_27_extension_journey_reenters_bounded_counterclaim_route(
    ontario_registry: Path,
) -> None:
    extension = "issue.counterclaims-by-related-claim-defendants-and-third-parties"
    scope = "issue.counterclaim-scope-and-additional-defendants"
    document = "issue.counterclaim-document-and-new-party-issuance"
    service = "issue.counterclaim-delivery-new-party-service-and-proof"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, extension, max_depth=3)

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert {extension, scope, document, service} <= room_ids
    assert {
        (extension, PalaceRelation.PREREQUISITE_FOR, scope),
        (scope, PalaceRelation.PREREQUISITE_FOR, document),
        (document, PalaceRelation.PREREQUISITE_FOR, service),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-27.01",
        "provision.rules-27.02",
        "provision.rules-27.03",
        "provision.rules-27.04",
        "provision.rules-27.10",
    } <= {provision.provision_id for provision in journey.provisions}


def test_every_live_rule_27_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("27")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(confirmations) == 10
    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
