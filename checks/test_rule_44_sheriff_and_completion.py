from __future__ import annotations

from pathlib import Path

import pytest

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
        AnalysisRequest(issue_id=issue_id, query=query, max_adjacent_rooms=10),
    )


def _all_propositions(packet: GroundedPacket):
    groups = packet.propositions
    return (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )


@pytest.mark.parametrize(
    ("query", "issue_id", "provision_id", "proposition_ids", "fragments"),
    (
        (
            "Before and after enforcing an interim property order, how does the "
            "sheriff verify security, serve the order, seek directions if danger "
            "prevents compliance, and report within ten days?",
            "issue.interim-recovery-sheriff-enforcement-and-reporting",
            "provision.rules-44.07",
            {
                "proposition.sheriff-verifies-interim-recovery-security-before-"
                "enforcement",
                "proposition.sheriff-serves-interim-recovery-order-at-recovery-"
                "or-as-soon-after-as-possible",
                "proposition.unable-or-dangerous-interim-recovery-allows-"
                "sheriff-directions-motion",
                "proposition.sheriff-interim-recovery-report-identifies-results-"
                "and-failures-within-ten-days",
            },
            ("every security", "as soon afterward as possible", "reason for failure"),
        ),
        (
            "If the defendant prevents sheriff recovery, can other personal "
            "property of equal value be given to the plaintiff and held until "
            "the original property is surrendered?",
            "issue.prevented-interim-recovery-and-substituted-property",
            "provision.rules-44.08",
            {
                "proposition.prevented-recovery-may-trigger-equal-value-"
                "substituted-property-order",
                "proposition.plaintiff-holds-substituted-property-until-original-"
                "is-surrendered",
            },
            ("prevented recovery", "up to", "until the defendant surrenders"),
        ),
    ),
)
def test_rule_44_sheriff_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision_id: str,
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(registry, query, issue_id)

    assert {item.provision_id for item in packet.provisions} == {provision_id}
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_interim_recovery_enforcement_journey_reaches_directions_and_substitution(
    ontario_registry: Path,
) -> None:
    disposition = (
        "issue.interim-personal-property-noticed-and-without-notice-disposition"
    )
    sheriff = "issue.interim-recovery-sheriff-enforcement-and-reporting"
    substitute = "issue.prevented-interim-recovery-and-substituted-property"
    directions = "issue.sheriff-enforcement-directions-motion"
    time = "issue.computation-and-extension-of-time"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, disposition, max_depth=2)

    assert {disposition, sheriff, substitute, directions, time} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (disposition, PalaceRelation.PREREQUISITE_FOR, sheriff),
        (sheriff, PalaceRelation.PREREQUISITE_FOR, substitute),
        (sheriff, PalaceRelation.AFFECTS, directions),
        (sheriff, PalaceRelation.AFFECTS, time),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-44.03",
        "provision.rules-44.07",
        "provision.rules-44.08",
        "provision.rules-60.17",
    } <= {item.provision_id for item in journey.provisions}


def test_every_live_rule_44_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("44")
        results = tuple(
            confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        )

    assert len(results) == 8
    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)
