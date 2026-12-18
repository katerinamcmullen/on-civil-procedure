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


def test_rule_27_counterclaim_scope_and_joined_defendant_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What rights or claims may a defendant assert against the plaintiff by "
        "counterclaim, including contribution or indemnity, and may a necessary "
        "or proper person be joined as another counterclaim defendant?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.counterclaim-scope-and-additional-defendants",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-27.01"
    }
    statements = _governing_text(packet)
    assert "any right or claim against the plaintiff" in statements
    assert "contribution or indemnity" in statements
    assert "necessary or proper party" in statements
    assert "whether or not already in the main action" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_27_counterclaim_document_and_new_party_issuance_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Must a counterclaim be in the statement of defence, and if it adds a "
        "new nonparty defendant, when must that combined pleading be issued, "
        "when is leave needed, and must it have a second proceeding title?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.counterclaim-document-and-new-party-issuance",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-14.01",
        "provision.rules-27.02",
        "provision.rules-27.03",
    }
    statements = _governing_text(packet)
    assert "same document as the statement of defence" in statements
    assert "statement of defence and counterclaim" in statements
    assert "must be issued" in statements
    assert "before the defendant is noted in default" in statements
    assert "later issuance requires court leave" in statements
    assert "second title of proceeding" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_27_foundation_journey_reaches_issuance_service_and_context(
    ontario_registry: Path,
) -> None:
    scope = "issue.counterclaim-scope-and-additional-defendants"
    issuance = "issue.counterclaim-document-and-new-party-issuance"
    parties = "issue.party-lineup-correction-and-consent"
    commencement = "issue.originating-process-commencement-exceptions-and-later-facts"
    service = "issue.counterclaim-delivery-new-party-service-and-proof"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, scope, max_depth=2)

    assert {room.issue.issue_id for room in journey.rooms} >= {
        scope,
        issuance,
        service,
        parties,
        commencement,
    }
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, issuance),
        (issuance, PalaceRelation.PREREQUISITE_FOR, service),
        (scope, PalaceRelation.AFFECTS, parties),
        (issuance, PalaceRelation.AFFECTS, commencement),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-5.04",
        "provision.rules-14.01",
        "provision.rules-27.01",
        "provision.rules-27.02",
        "provision.rules-27.03",
        "provision.rules-27.04",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_27_foundation_provisions_have_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"27.01", "27.02", "27.03"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
