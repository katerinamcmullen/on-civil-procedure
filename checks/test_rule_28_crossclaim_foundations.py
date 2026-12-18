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


def test_rule_28_crossclaim_availability_and_scope_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When may a defendant crossclaim against a co-defendant for all or "
        "part of the plaintiff's claim, an independent claim arising from the "
        "same or a related transaction, contribution, or to bind an issue?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-availability-and-scope",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-28.01"
    }
    statements = _governing_text(packet)
    assert "all or part of the plaintiff's claim" in statements
    assert "independent claim for damages or other relief" in statements
    assert "main action or a related transaction or occurrence" in statements
    assert "bound by the determination of an issue" in statements
    assert "listed statutory contribution claim" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_crossclaim_document_and_commencement_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Must a crossclaim be included in the same statement of defence, what "
        "is the combined document called, and does it begin by delivery rather "
        "than issuance when it is between existing defendants?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-document-and-commencement-by-delivery",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-14.01",
        "provision.rules-28.02",
    }
    statements = _governing_text(packet)
    exceptions = " ".join(
        proposition.statement for proposition in packet.propositions.exception
    ).casefold()
    assert "same document as the statement of defence" in statements
    assert "statement of defence and crossclaim" in statements
    assert "crossclaim" in exceptions
    assert "delivery of the containing pleading without issuance" in exceptions
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_add_crossclaim_by_amending_defence_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "A statement of defence was already delivered without a crossclaim. "
        "How is it amended to add one under Rule 26, how is the amendment "
        "marked, and how may the other parties respond?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-added-by-amending-defence",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-26.02",
        "provision.rules-26.03",
        "provision.rules-26.05",
        "provision.rules-28.03",
    }
    statements = _governing_text(packet)
    assert "delivered defence omitted a crossclaim" in statements
    assert "rules 26.02 and 26.03" in statements
    assert "whichever period is longer" in statements
    assert "amended wording must be underlined" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_amendment_journey_traverses_initial_and_rule_26_routes(
    ontario_registry: Path,
) -> None:
    amendment = "issue.crossclaim-added-by-amending-defence"
    initial = "issue.crossclaim-document-and-commencement-by-delivery"
    delivery = "issue.crossclaim-delivery-leave-and-protected-service"
    service = "issue.amended-pleading-service-and-originating-process-branches"
    response = "issue.amended-pleading-response-and-trial-record-exception"
    commencement = "issue.originating-process-commencement-exceptions-and-later-facts"

    with Registry.open(ontario_registry) as registry:
        amendment_journey = explore_issue_journey(registry, amendment, max_depth=2)
        initial_journey = explore_issue_journey(registry, initial, max_depth=1)

    assert {amendment, initial, delivery, service, response, commencement} <= {
        room.issue.issue_id
        for journey in (amendment_journey, initial_journey)
        for room in journey.rooms
    }
    assert {
        (amendment, PalaceRelation.AFFECTS, initial),
        (amendment, PalaceRelation.PREREQUISITE_FOR, service),
        (initial, PalaceRelation.PREREQUISITE_FOR, delivery),
        (service, PalaceRelation.PREREQUISITE_FOR, response),
        (initial, PalaceRelation.AFFECTS, commencement),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for journey in (amendment_journey, initial_journey)
        for edge in journey.edges
    }
    assert {
        "provision.rules-14.01",
        "provision.rules-26.04",
        "provision.rules-26.05",
        "provision.rules-28.02",
        "provision.rules-28.03",
        "provision.rules-28.04",
    } <= {
        provision.provision_id
        for journey in (amendment_journey, initial_journey)
        for provision in journey.provisions
    }


def test_rule_28_foundation_provisions_have_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"28.01", "28.02", "28.03"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
