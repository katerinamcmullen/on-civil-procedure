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


def test_rule_26_amendment_permission_and_leave_test_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Can a party amend before pleadings close without leave if no party is "
        "changed, amend with everyone's filed consent, or obtain leave unless "
        "uncompensable prejudice would result?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.pleading-amendment-permission-and-leave-test",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-26.01",
        "provision.rules-26.02",
    }
    statements = _governing_text(packet)
    assert "at any stage" in statements
    assert "costs or an adjournment" in statements
    assert "before pleadings close" in statements
    assert "addition, deletion, or substitution" in statements
    assert "consent of all parties" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_26_amendment_marking_and_filed_copy_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "How is an amendment shown on the filed pleading, when is a fresh "
        "amended copy required, what does the registrar note, and how are "
        "second or later amendments underlined?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.pleading-amendment-marking-and-filed-copy",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-26.03"
    }
    statements = _governing_text(packet)
    assert "face of the filed copy" in statements
    assert "fresh copy" in statements and "original pleading's date" in statements
    assert "date and authority" in statements
    assert "additional underline" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_26_amended_pleading_service_routes_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Who must promptly receive an amended pleading, when is proof of "
        "service filed, and how is an amended originating process served on a "
        "party who responded versus an opposite party who did not?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.amended-pleading-service-and-originating-process-branches",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-26.04"
    }
    statements = _governing_text(packet)
    assert "served forthwith on every current party" in statements
    assert "proof of service" in statements and "filed forthwith" in statements
    assert "responded to the original" in statements
    assert "personal service or an authorized alternative" in statements
    assert "whether or not noted in default" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_26_amended_response_and_trial_exception_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "After an amended pleading is served, when is the response due, what "
        "does a prior responder's silence mean, and what is skipped when an "
        "amendment is made on the trial record?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.amended-pleading-response-and-trial-record-exception",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-26.05",
        "provision.rules-26.06",
    }
    statements = _governing_text(packet)
    assert "whichever period is longer" in statements
    assert "deemed to rely on the original response" in statements
    assert "at trial on the face of the record" in statements
    assert "no order need be taken out" in statements
    assert "need not be filed or served" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_26_journey_runs_from_permission_through_response_and_context(
    ontario_registry: Path,
) -> None:
    permission = "issue.pleading-amendment-permission-and-leave-test"
    marking = "issue.pleading-amendment-marking-and-filed-copy"
    service = "issue.amended-pleading-service-and-originating-process-branches"
    response = "issue.amended-pleading-response-and-trial-record-exception"
    close = "issue.pleading-delivery-periods-and-close"
    parties = "issue.party-lineup-correction-and-consent"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, permission, max_depth=3)

    assert {room.issue.issue_id for room in journey.rooms} == {
        permission,
        marking,
        service,
        response,
        close,
        parties,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (permission, PalaceRelation.PREREQUISITE_FOR, marking),
        (marking, PalaceRelation.PREREQUISITE_FOR, service),
        (service, PalaceRelation.PREREQUISITE_FOR, response),
        (permission, PalaceRelation.AFFECTS, close),
        (permission, PalaceRelation.AFFECTS, parties),
        (response, PalaceRelation.AFFECTS, close),
    }
    assert {f"provision.rules-26.{number:02d}" for number in range(1, 7)} <= {
        provision.provision_id for provision in journey.provisions
    }
    assert {item.authority_id for item in journey.authorities} == {
        "authority.limitations-act-2002",
        "authority.rules-of-civil-procedure"
    }


def test_every_live_rule_26_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("26")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(confirmations) == 6
    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
