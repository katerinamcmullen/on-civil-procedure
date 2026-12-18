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


def test_rule_25_pleading_sequence_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "Which pleadings make up an action, counterclaim, crossclaim, or third "
        "party claim, and can another pleading follow a reply without consent "
        "or leave?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.pleading-sequence-and-post-reply-permission",
        )

    statements = _governing_text(packet)
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-25.01"
    }
    assert "statement of claim, statement of defence, and any reply" in statements
    assert "consent of the opposite party or court leave" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_25_pleading_form_and_service_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "How should pleading paragraphs be numbered, who receives every "
        "pleading, and must a newly added party get the earlier pleadings?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.pleading-form-service-and-added-parties",
        )

    statements = _governing_text(packet)
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-25.02",
        "provision.rules-25.03",
    }
    assert "paragraphs numbered consecutively" in statements
    assert "every opposite party" in statements
    assert "all previously delivered pleadings" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_25_delivery_periods_and_close_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "A defence was served. When is a reply due, what changes if the "
        "defendant counterclaimed, and when are pleadings closed if another "
        "defendant did not defend?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.pleading-delivery-periods-and-close",
        )

    statements = _governing_text(packet)
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-25.04",
        "provision.rules-25.05",
    }
    assert "reply is due within ten days" in statements
    assert "reply and defence to counterclaim" in statements
    assert "every defaulting defendant has been noted in default" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_25_foundation_journey_reaches_close_and_downstream_context(
    ontario_registry: Path,
) -> None:
    sequence = "issue.pleading-sequence-and-post-reply-permission"
    form_service = "issue.pleading-form-service-and-added-parties"
    close = "issue.pleading-delivery-periods-and-close"
    discovery_plan = "issue.discovery-plan-requirements"
    parties = "issue.parties-and-joinder"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, sequence, max_depth=3)

    assert {
        sequence,
        form_service,
        close,
        discovery_plan,
        parties,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (sequence, PalaceRelation.PREREQUISITE_FOR, form_service),
        (form_service, PalaceRelation.PREREQUISITE_FOR, close),
        (close, PalaceRelation.PREREQUISITE_FOR, discovery_plan),
        (form_service, PalaceRelation.AFFECTS, parties),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {f"provision.rules-25.{number:02d}" for number in range(1, 6)} <= {
        provision.provision_id for provision in journey.provisions
    }
    assert {item.authority_id for item in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_rule_25_foundation_provisions_have_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    expected = {f"25.{number:02d}" for number in range(1, 6)}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
