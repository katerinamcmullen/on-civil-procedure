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


def test_rule_27_counterclaim_delivery_new_party_service_and_proof_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When is an existing-party counterclaim delivered, and after a new-party "
        "counterclaim is issued, who receives it and earlier pleadings, when is "
        "proof filed, and which main-action defendant still needs personal service?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.counterclaim-delivery-new-party-service-and-proof",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-27.04"
    }
    statements = _governing_text(packet)
    assert "before the counterclaiming defendant is noted in default" in statements
    assert "all earlier main-action pleadings" in statements
    assert "within thirty days after issuance" in statements
    assert "filed with proof of service" in statements
    assert "personal service or an authorized alternative" in statements
    assert "whether or not already noted in default" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_27_counterclaim_defence_and_reply_periods_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When must an existing party defend a counterclaim, how do the Ontario, "
        "Canada or US, and elsewhere periods apply to a new defendant, when is "
        "the defence combined with a reply, and when is a reply to it due?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.counterclaim-defence-and-reply-periods",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-27.05",
        "provision.rules-27.06",
    }
    statements = _governing_text(packet)
    assert "existing main-action party" in statements and "twenty days" in statements
    assert "reply and defence to counterclaim" in statements
    assert "forty days" in statements and "united states" in statements
    assert "sixty days" in statements and "anywhere else" in statements
    assert "reply to a defence to counterclaim" in statements
    assert "within ten days" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_27_add_counterclaim_by_amending_defence_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "A defence was already delivered without a counterclaim. How can it be "
        "amended to counterclaim only against existing parties versus a new "
        "nonparty, how is the amendment marked, and how may others respond?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.counterclaim-added-by-amending-defence",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-26.02",
        "provision.rules-26.03",
        "provision.rules-26.05",
        "provision.rules-27.07",
    }
    statements = _governing_text(packet)
    assert "only existing main-action parties" in statements
    assert "rules 26.02 and 26.03" in statements
    assert "new nonparty" in statements and "court leave" in statements
    assert "registrar issue" in statements
    assert "whichever period is longer" in statements
    assert "amended wording must be underlined" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_27_service_journey_reaches_response_and_response_context(
    ontario_registry: Path,
) -> None:
    service = "issue.counterclaim-delivery-new-party-service-and-proof"
    response = "issue.counterclaim-defence-and-reply-periods"
    intent = "issue.notice-of-intent-for-new-counterclaim-defendant-or-third-party"
    default = "issue.default-rules-for-counterclaims-crossclaims-and-third-party-claims"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, service, max_depth=1)

    assert {room.issue.issue_id for room in journey.rooms} == {
        service,
        response,
        intent,
        default,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (service, PalaceRelation.PREREQUISITE_FOR, response),
        (response, PalaceRelation.AFFECTS, intent),
        (response, PalaceRelation.AFFECTS, default),
    }
    assert {
        "provision.rules-27.04",
        "provision.rules-27.05",
        "provision.rules-27.06",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_27_late_counterclaim_journey_traverses_rule_26_and_initial_route(
    ontario_registry: Path,
) -> None:
    amendment = "issue.counterclaim-added-by-amending-defence"
    initial = "issue.counterclaim-document-and-new-party-issuance"
    amended_service = "issue.amended-pleading-service-and-originating-process-branches"
    amended_response = "issue.amended-pleading-response-and-trial-record-exception"
    counterclaim_service = "issue.counterclaim-delivery-new-party-service-and-proof"
    counterclaim_response = "issue.counterclaim-defence-and-reply-periods"

    with Registry.open(ontario_registry) as registry:
        amendment_journey = explore_issue_journey(registry, amendment, max_depth=2)
        initial_journey = explore_issue_journey(registry, initial, max_depth=2)

    room_ids = {
        room.issue.issue_id
        for journey in (amendment_journey, initial_journey)
        for room in journey.rooms
    }
    assert {
        amendment,
        initial,
        amended_service,
        amended_response,
        counterclaim_service,
        counterclaim_response,
    } <= room_ids
    assert {
        (amendment, PalaceRelation.AFFECTS, initial),
        (amendment, PalaceRelation.PREREQUISITE_FOR, amended_service),
        (
            amended_service,
            PalaceRelation.PREREQUISITE_FOR,
            amended_response,
        ),
        (initial, PalaceRelation.PREREQUISITE_FOR, counterclaim_service),
        (
            counterclaim_service,
            PalaceRelation.PREREQUISITE_FOR,
            counterclaim_response,
        ),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for journey in (amendment_journey, initial_journey)
        for edge in journey.edges
    }
    assert {
        "provision.rules-26.04",
        "provision.rules-26.05",
        "provision.rules-27.02",
        "provision.rules-27.03",
        "provision.rules-27.04",
        "provision.rules-27.05",
        "provision.rules-27.06",
        "provision.rules-27.07",
    } <= {
        provision.provision_id
        for journey in (amendment_journey, initial_journey)
        for provision in journey.provisions
    }


def test_rule_27_service_response_and_amendment_provisions_are_confirmable(
    ontario_registry: Path,
) -> None:
    expected = {"27.04", "27.05", "27.06", "27.07"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
