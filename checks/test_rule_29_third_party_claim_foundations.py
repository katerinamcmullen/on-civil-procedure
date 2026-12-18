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


def test_rule_29_third_party_claim_availability_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When may a defendant bring a third party claim against a nonparty for "
        "all or part of the plaintiff's claim, independent relief from the same "
        "or a related transaction, or to bind the nonparty on an issue?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-claim-availability-and-scope",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.01"
    }
    statements = _governing_text(packet)
    assert "person who is not a party to the action" in statements
    assert "all or part of the plaintiff's claim" in statements
    assert "independent claim for damages or other relief" in statements
    assert "main action or a related transaction or occurrence" in statements
    assert "bound by the determination of an issue" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_third_party_claim_issuance_timing_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When can a third party claim be issued after the defendant's defence, "
        "before default, after the plaintiff's reply, or later with consent or "
        "leave that must be granted unless the plaintiff is prejudiced?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-claim-issuance-timing-and-late-route",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.02"
    }
    statements = _governing_text(packet)
    assert "within ten days after the defendant delivers a defence" in statements
    assert "before the defendant is noted in default" in statements
    assert "within ten days after the plaintiff delivers a reply" in statements
    assert "plaintiff's consent" in statements
    assert "court must grant unless the plaintiff would be prejudiced" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_third_party_claim_service_and_prior_pleadings_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "After issuance, how is the third party personally served with all "
        "earlier main and related-claim pleadings within thirty days, and how "
        "are the other main-action parties served in the same period?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-claim-service-and-prior-pleadings",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.02"
    }
    statements = _governing_text(packet)
    assert "personal service or an authorized alternative" in statements
    assert "all previously delivered pleadings" in statements
    assert "main action and every listed related-claim route" in statements
    assert "within thirty days after issuance" in statements
    assert "every other main-action party" in statements
    assert "personal service is unnecessary" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_third_party_defence_and_reply_periods_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "How long does a third party served in Ontario, elsewhere in Canada or "
        "the United States, or anywhere else have to defend, and when is an "
        "optional reply to that third party defence due?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-defence-and-reply-periods",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.03",
        "provision.rules-29.04",
    }
    statements = _governing_text(packet)
    assert "twenty days" in statements and "ontario service" in statements
    assert "forty days" in statements and "united states" in statements
    assert "sixty days" in statements and "anywhere else" in statements
    assert "notice-of-intent and late-defence routes" in statements
    assert "reply to a third party defence" in statements
    assert "within ten days after service" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_foundation_journey_reaches_service_and_response_periods(
    ontario_registry: Path,
) -> None:
    scope = "issue.third-party-claim-availability-and-scope"
    issuance = "issue.third-party-claim-issuance-timing-and-late-route"
    service = "issue.third-party-claim-service-and-prior-pleadings"
    response = "issue.third-party-defence-and-reply-periods"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, scope, max_depth=3)

    assert {room.issue.issue_id for room in journey.rooms} == {
        scope,
        issuance,
        service,
        response,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (scope, PalaceRelation.PREREQUISITE_FOR, issuance),
        (issuance, PalaceRelation.PREREQUISITE_FOR, service),
        (service, PalaceRelation.PREREQUISITE_FOR, response),
    }
    assert {
        "provision.rules-29.01",
        "provision.rules-29.02",
        "provision.rules-29.03",
        "provision.rules-29.04",
    } == {provision.provision_id for provision in journey.provisions}


def test_rule_29_foundation_provisions_have_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"29.01", "29.02", "29.03", "29.04"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
