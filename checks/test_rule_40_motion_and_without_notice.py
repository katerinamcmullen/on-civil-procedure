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
    ("query", "issue_id", "provision_id", "proposition_ids", "fragments"),
    (
        (
            "How does a party to a pending or intended proceeding obtain an "
            "interlocutory injunction or mandatory order under Rule 40.01?",
            "issue.interlocutory-injunction-or-mandatory-order-motion-route",
            "provision.rules-40.01",
            {
                "proposition.interlocutory-injunction-or-mandatory-order-uses-"
                "judge-motion-route"
            },
            ("pending or intended proceeding", "motion to a judge"),
        ),
        (
            "How long can an injunction granted without notice last, when must "
            "an extension motion notify affected parties, and when can service "
            "evasion or exceptional circumstances permit another ten days, "
            "apart from the excluded labour-dispute injunction motions?",
            "issue.without-notice-interlocutory-order-duration-and-extension",
            "provision.rules-40.02",
            {
                "proposition.without-notice-interlocutory-order-cannot-exceed-ten-days",
                "proposition.interlocutory-order-extension-ordinarily-needs-"
                "notice-to-every-affected-party",
                "proposition.service-evasion-or-exceptional-circumstances-may-"
                "permit-without-notice-extension",
                "proposition.without-notice-interlocutory-order-extension-"
                "cannot-exceed-ten-days",
            },
            (
                "labour-dispute injunction motions excluded",
                "no more than ten days",
                "every party affected",
                "evaded service",
            ),
        ),
    ),
)
def test_rule_40_foundation_queries_retrieve_then_ground(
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


def test_rule_40_01_and_40_02_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        results = tuple(confirm_rule(registry, number) for number in ("40.01", "40.02"))

    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)
    assert results[1].propositions.limiting
    assert results[1].propositions.exception
