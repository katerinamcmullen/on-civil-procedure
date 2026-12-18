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


def test_rule_29_third_party_claim_trial_listing_and_timing_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "After third party pleadings close, when is the claim listed for trial "
        "as an action, where is it placed relative to the main action, and when "
        "is it tried unless the court orders otherwise?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-claim-trial-listing-and-timing",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.08"
    }
    statements = _governing_text(packet)
    assert "after third-party-claim pleadings close" in statements
    assert "listed for trial as an action" in statements
    assert "without undue delay" in statements
    assert "immediately after the main action" in statements
    assert "at or immediately after the main-action trial" in statements
    assert "unless the court orders otherwise" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_third_party_plaintiff_protection_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "How is a plaintiff protected from prejudice or unnecessary delay by a "
        "third party claim, including terms or a separate-action order, and "
        "what injustice limit protects the defendant and third party?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-claim-plaintiff-prejudice-or-delay-protection",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.09"
    }
    statements = _governing_text(packet)
    assert "not be prejudiced or unnecessarily delayed" in statements
    assert "on the plaintiff's motion" in statements
    assert "order or impose terms" in statements
    assert "proceed as a separate action" in statements
    assert "without injustice to the defendant or third party" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_third_party_procedural_directions_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Can any party affected by a third party claim move for directions on "
        "a procedural matter that the civil rules do not otherwise provide for?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-claim-procedural-directions",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.10"
    }
    statements = _governing_text(packet)
    assert "any party affected by a third party claim" in statements
    assert "move for directions" in statements
    assert "matter of procedure" in statements
    assert "not otherwise provided for" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_post_defence_journey_reaches_trial_protection_and_directions(
    ontario_registry: Path,
) -> None:
    effects = "issue.effects-after-third-party-defence"
    trial = "issue.third-party-claim-trial-listing-and-timing"
    protection = "issue.third-party-claim-plaintiff-prejudice-or-delay-protection"
    directions = "issue.third-party-claim-procedural-directions"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, effects, max_depth=2)

    assert {room.issue.issue_id for room in journey.rooms} == {
        effects,
        trial,
        protection,
        directions,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (effects, PalaceRelation.PREREQUISITE_FOR, trial),
        (trial, PalaceRelation.PREREQUISITE_FOR, protection),
        (protection, PalaceRelation.AFFECTS, directions),
    }
    assert {
        "provision.rules-29.06",
        "provision.rules-29.08",
        "provision.rules-29.09",
        "provision.rules-29.10",
    } == {provision.provision_id for provision in journey.provisions}


def test_rule_29_trial_and_direction_provisions_are_confirmable(
    ontario_registry: Path,
) -> None:
    expected = {"29.08", "29.09", "29.10"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
