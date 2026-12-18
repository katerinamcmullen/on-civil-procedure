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


def test_rule_29_third_party_main_action_defence_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When may a third party defend the plaintiff's main-action claim, what "
        "defences and discovery, trial, and appeal rights follow, when are that "
        "defence and the plaintiff's reply due, and is the third party bound either way?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-main-action-defence-rights-and-binding",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.05"
    }
    statements = _governing_text(packet)
    assert "where appropriate" in statements
    assert "any defence open to the defendant" in statements
    assert "discovery, trial, and appeal" in statements
    assert "within the rule 29.03 period" in statements
    assert "plaintiff's reply" in statements and "within ten days" in statements
    assert "whether or not" in statements and "bound by any order" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_effect_after_third_party_defence_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "After a third party defence is delivered, which later main-action "
        "documents must be served, when does consent or default judgment need "
        "notice, and what discovery rights arise with a related crossclaim?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.effects-after-third-party-defence",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.06"
    }
    statements = _governing_text(packet)
    assert "all subsequent main-action documents" in statements
    assert "judgment by consent" in statements
    assert "after the defendant is noted in default" in statements
    assert "only on notice to the third party" in statements
    assert "also crossclaimed against a co-defendant" in statements
    assert "same discovery rights from each other" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_third_party_default_judgment_route_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "If a third party is noted in default, can the defendant obtain "
        "judgment immediately, or only at the main-action trial or on motion "
        "to a judge?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.third-party-default-judgment-route",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.07"
    }
    statements = _governing_text(packet)
    assert "third party has been noted in default" in statements
    assert "only at the trial of the main action" in statements
    assert "on motion to a judge" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_response_journey_branches_to_participation_effects_and_default(
    ontario_registry: Path,
) -> None:
    response = "issue.third-party-defence-and-reply-periods"
    participation = "issue.third-party-main-action-defence-rights-and-binding"
    effects = "issue.effects-after-third-party-defence"
    default = "issue.third-party-default-judgment-route"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, response, max_depth=1)

    assert {room.issue.issue_id for room in journey.rooms} == {
        response,
        participation,
        effects,
        default,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (response, PalaceRelation.PREREQUISITE_FOR, participation),
        (response, PalaceRelation.PREREQUISITE_FOR, effects),
        (response, PalaceRelation.ALTERNATIVE_TO, default),
    }
    assert {
        "provision.rules-29.03",
        "provision.rules-29.04",
        "provision.rules-29.05",
        "provision.rules-29.06",
        "provision.rules-29.07",
    } == {provision.provision_id for provision in journey.provisions}


def test_rule_29_participation_and_default_provisions_are_confirmable(
    ontario_registry: Path,
) -> None:
    expected = {"29.05", "29.06", "29.07"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
