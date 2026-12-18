from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    GroundedPacket,
    analyze_ontario_civil_procedure,
)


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
    ("query", "issue_id", "provision_ids", "proposition_ids", "fragments"),
    (
        (
            "Does Rule 41 include a receiver and manager, and how is a receiver "
            "appointed in a pending or intended proceeding?",
            "issue.receiver-definition-and-appointment-route",
            {"provision.rules-41.01", "provision.rules-41.02"},
            {
                "proposition.rule-41-receiver-includes-receiver-and-manager",
                "proposition.receiver-appointment-uses-judge-motion-in-pending-"
                "or-intended-proceeding",
            },
            ("receiver and manager", "motion to a judge"),
        ),
        (
            "What must a receiver appointment order say about identity, "
            "security, manager powers, directions and terms, and what may it "
            "refer under Rule 54?",
            "issue.receiver-appointment-order-and-reference",
            {"provision.rules-41.03", "provision.rules-41.04"},
            {
                "proposition.receiver-order-names-appointee-and-sets-or-refers-"
                "security",
                "proposition.receiver-order-states-manager-status-powers-"
                "directions-and-terms",
                "proposition.receiver-order-may-refer-all-or-part-of-"
                "receivership-conduct",
            },
            ("amount and terms", "also manager", "all or part"),
        ),
    ),
)
def test_rule_41_appointment_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision_ids: set[str],
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(registry, query, issue_id)

    assert {item.provision_id for item in packet.provisions} == provision_ids
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_41_01_to_41_04_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        results = tuple(
            confirm_rule(registry, f"41.0{number}") for number in range(1, 5)
        )

    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)
