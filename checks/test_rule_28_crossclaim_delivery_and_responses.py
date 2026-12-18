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


def test_rule_28_crossclaim_delivery_leave_and_service_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When is a defence and crossclaim delivered before default, when must "
        "later leave be granted unless the plaintiff is prejudiced, and which "
        "nonresponding co-defendant still needs personal service?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-delivery-leave-and-protected-service",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-28.04"
    }
    statements = _governing_text(packet)
    assert "within the main-action defence period" in statements
    assert "before the crossclaiming defendant is noted in default" in statements
    assert "must grant leave unless the plaintiff would be prejudiced" in statements
    assert "ordinarily need not be served personally" in statements
    assert "notice of intent to defend" in statements
    assert "main-action defence" in statements
    assert "whether or not already noted in default" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_crossclaim_defence_period_and_exception_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When is a defence to crossclaim due, and when can a co-defendant skip "
        "it for only the listed contribution or indemnity claim by relying on "
        "the same main-action defence facts without a surprise matter?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-defence-period-and-deemed-response-exception",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-28.05"
    }
    statements = _governing_text(packet)
    assert "within twenty days after service" in statements
    assert "only the listed statutory contribution or indemnity claim" in statements
    assert "already delivered a main-action defence" in statements
    assert "different version of the facts" in statements
    assert "take the crossclaiming defendant by surprise" in statements
    assert "deemed to deny" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_crossclaim_defence_content_and_binding_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "May a defendant to a crossclaim also defend the plaintiff's claim "
        "against the crossclaiming defendant, what separate pleading part is "
        "required, and what discovery, trial, appeal, and binding consequences follow?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-defence-content-main-claim-rights-and-binding",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-28.06"
    }
    statements = _governing_text(packet)
    assert "defend against the crossclaim" in statements
    assert "any defence open to the crossclaiming defendant" in statements
    assert "separate part" in statements
    assert "discovery, trial, and appeal" in statements
    assert "whether or not" in statements and "bound by any order" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_crossclaim_default_judgment_route_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "If a defendant is noted in default on a crossclaim, may the "
        "crossclaiming defendant obtain judgment immediately, or only at the "
        "main-action trial or on motion to a judge?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-default-judgment-route",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-28.07"
    }
    statements = _governing_text(packet)
    assert "noted in default in respect of the crossclaim" in statements
    assert "only at the trial of the main action" in statements
    assert "on motion to a judge" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_two_crossclaim_reply_branches_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What are the two ten-day reply routes after a defence to crossclaim: "
        "the plaintiff replying to the separate defence against its claim, and "
        "the crossclaiming defendant replying to the defence to crossclaim?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-two-reply-branches",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-28.06",
        "provision.rules-28.08",
    }
    statements = _governing_text(packet)
    assert "plaintiff's reply" in statements
    assert "defence to the plaintiff's claim" in statements
    assert "crossclaiming defendant's reply" in statements
    assert "defence to crossclaim" in statements
    assert statements.count("within ten days after service") == 2
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_initial_crossclaim_journey_branches_at_defence_or_default(
    ontario_registry: Path,
) -> None:
    document = "issue.crossclaim-document-and-commencement-by-delivery"
    delivery = "issue.crossclaim-delivery-leave-and-protected-service"
    defence = "issue.crossclaim-defence-period-and-deemed-response-exception"
    content = "issue.crossclaim-defence-content-main-claim-rights-and-binding"
    default = "issue.crossclaim-default-judgment-route"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, document, max_depth=3)

    assert {document, delivery, defence, content, default} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (document, PalaceRelation.PREREQUISITE_FOR, delivery),
        (delivery, PalaceRelation.PREREQUISITE_FOR, defence),
        (defence, PalaceRelation.PREREQUISITE_FOR, content),
        (defence, PalaceRelation.ALTERNATIVE_TO, default),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-28.02",
        "provision.rules-28.04",
        "provision.rules-28.05",
        "provision.rules-28.06",
        "provision.rules-28.07",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_28_defence_content_journey_reaches_both_reply_branches(
    ontario_registry: Path,
) -> None:
    content = "issue.crossclaim-defence-content-main-claim-rights-and-binding"
    replies = "issue.crossclaim-two-reply-branches"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, content, max_depth=1)

    assert {room.issue.issue_id for room in journey.rooms} == {content, replies}
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {(content, PalaceRelation.PREREQUISITE_FOR, replies)}
    assert {
        "provision.rules-28.06",
        "provision.rules-28.08",
    } == {provision.provision_id for provision in journey.provisions}


def test_rule_28_delivery_through_reply_provisions_are_confirmable(
    ontario_registry: Path,
) -> None:
    expected = {"28.04", "28.05", "28.06", "28.07", "28.08"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
