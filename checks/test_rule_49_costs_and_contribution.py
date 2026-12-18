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
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

COSTS = "issue.settlement-offer-cost-consequences-and-comparison"
MULTIPLE = "issue.multiple-defendant-settlement-offer-costs"
CONTRIBUTION = "issue.defendant-offer-to-contribute-and-costs-treatment"
DISCRETION = "issue.written-settlement-offer-costs-discretion"


@pytest.mark.parametrize(
    ("query", "issue_id", "provision", "fragments"),
    (
        (
            "How do timely unaccepted plaintiff and defendant offers change "
            "partial or substantial indemnity costs after comparison with judgment?",
            COSTS,
            "provision.rules-49.10",
            ("substantial-indemnity", "defendant receives", "bears the burden"),
        ),
        (
            "When alleged joint liability and contribution rights involve many "
            "defendants, which complete-claim offers receive Rule 49.10 costs?",
            MULTIPLE,
            "provision.rules-49.11",
            ("all defendants", "nonjoining-defendant costs", "whole offer"),
        ),
        (
            "May one jointly liable defendant offer another a settlement "
            "contribution, and can it support costs, indemnity, or both?",
            CONTRIBUTION,
            "provision.rules-49.12",
            ("serve another", "indemnify", "rules 49.04"),
        ),
        (
            "May the court consider any written settlement offer, its date, and "
            "terms when exercising costs discretion despite Rule 49.10?",
            DISCRETION,
            "provision.rules-49.13",
            ("any written", "its date", "costs discretion"),
        ),
    ),
)
def test_rule_49_cost_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision: str,
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=issue_id,
                query=query,
                max_adjacent_rooms=10,
            ),
        )

    assert {item.provision_id for item in packet.provisions} == {provision}
    groups = packet.propositions
    propositions = groups.governing + groups.limiting + groups.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_49_cost_journey_retrieves_multiple_defendant_cost_routes(
    ontario_registry: Path,
) -> None:
    factors = "issue.costs-discretion-and-factors"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, COSTS, max_depth=3)

    assert {
        COSTS,
        MULTIPLE,
        factors,
    } <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (COSTS, PalaceRelation.PREREQUISITE_FOR, MULTIPLE) in edges
    assert (COSTS, PalaceRelation.AFFECTS, factors) in edges
    assert {
        "provision.rules-49.10",
        "provision.rules-49.11",
        "provision.rules-57.01",
    } <= {item.provision_id for item in journey.provisions}


def test_rule_49_contribution_offer_retrieves_its_incorporated_costs_context(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CONTRIBUTION, max_depth=1)

    assert {
        CONTRIBUTION,
        DISCRETION,
        "issue.settlement-offer-timing-withdrawal-and-expiry",
        "issue.settlement-offer-without-prejudice-and-court-disclosure",
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        "provision.rules-49.04",
        "provision.rules-49.05",
        "provision.rules-49.06",
        "provision.rules-49.12",
        "provision.rules-49.13",
    } <= {item.provision_id for item in journey.provisions}


def test_rule_49_cost_headings_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    refs = ("49.10", "49.11", "49.12", "49.13")
    with Registry.open(ontario_registry) as registry:
        results = {ref: confirm_rule(registry, ref) for ref in refs}

    assert all(result.issue_ids for result in results.values())
    assert all(result.propositions.governing for result in results.values())
