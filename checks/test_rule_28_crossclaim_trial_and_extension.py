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


def test_rule_28_crossclaim_trial_timing_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Is a crossclaim tried at the main-action trial, immediately after it, "
        "or on another schedule if the court orders otherwise?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-trial-timing",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-28.09"
    }
    statements = _governing_text(packet)
    assert "at or immediately after the trial of the main action" in statements
    assert "unless the court orders otherwise" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_plaintiff_prejudice_or_delay_protection_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "How is a plaintiff protected from prejudice or unnecessary delay "
        "caused by a crossclaim, including terms or a separate-action order, "
        "and what injustice limit protects the crossclaim parties?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaim-plaintiff-prejudice-or-delay-protection",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-28.10"
    }
    statements = _governing_text(packet)
    assert "not be prejudiced or unnecessarily delayed" in statements
    assert "on the plaintiff's motion" in statements
    assert "order or impose terms" in statements
    assert "proceed as a separate action" in statements
    assert "without injustice to the crossclaim parties" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_related_claim_crossclaim_extension_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Do Rules 28.01 through 28.10 also govern a crossclaim between "
        "co-defendants to a counterclaim or between third parties to a third "
        "party claim, and how are they modified?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.crossclaims-between-related-claim-defendants",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-28.11"
    }
    statements = _governing_text(packet)
    assert "rules 28.01 through 28.10" in statements
    assert "co-defendants to a counterclaim" in statements
    assert "third parties to a third party claim" in statements
    assert "necessary modifications" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_28_post_reply_journey_reaches_trial_and_plaintiff_protection(
    ontario_registry: Path,
) -> None:
    replies = "issue.crossclaim-two-reply-branches"
    trial = "issue.crossclaim-trial-timing"
    protection = "issue.crossclaim-plaintiff-prejudice-or-delay-protection"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, replies, max_depth=2)

    assert {room.issue.issue_id for room in journey.rooms} == {
        replies,
        trial,
        protection,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (replies, PalaceRelation.PREREQUISITE_FOR, trial),
        (trial, PalaceRelation.PREREQUISITE_FOR, protection),
    }
    assert {
        "provision.rules-28.06",
        "provision.rules-28.08",
        "provision.rules-28.09",
        "provision.rules-28.10",
    } == {provision.provision_id for provision in journey.provisions}


def test_rule_28_extension_journey_reenters_bounded_crossclaim_route(
    ontario_registry: Path,
) -> None:
    extension = "issue.crossclaims-between-related-claim-defendants"
    scope = "issue.crossclaim-availability-and-scope"
    document = "issue.crossclaim-document-and-commencement-by-delivery"
    delivery = "issue.crossclaim-delivery-leave-and-protected-service"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, extension, max_depth=3)

    assert {extension, scope, document, delivery} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (extension, PalaceRelation.PREREQUISITE_FOR, scope),
        (scope, PalaceRelation.PREREQUISITE_FOR, document),
        (document, PalaceRelation.PREREQUISITE_FOR, delivery),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-14.01",
        "provision.rules-28.01",
        "provision.rules-28.02",
        "provision.rules-28.04",
        "provision.rules-28.11",
    } <= {provision.provision_id for provision in journey.provisions}


def test_every_live_rule_28_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("28")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(confirmations) == 11
    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
