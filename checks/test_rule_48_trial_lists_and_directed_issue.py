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

LISTS = "issue.jury-nonjury-and-speedy-trial-lists"
CARRYOVER = "issue.trial-list-carryover-and-relisting-after-strike"
SETTLEMENT = "issue.settlement-notification-to-registrar"
DIRECTED = "issue.directed-trial-of-issue-rule-48-route"


@pytest.mark.parametrize(
    ("query", "issue_id", "provisions", "fragments"),
    (
        (
            "Which lists hold jury, non-jury, and speedy-trial actions, and "
            "what happens at the next jury sitting outside Toronto?",
            LISTS,
            {"provision.rules-48.08", "provision.rules-48.09"},
            ("jury-actions trial list", "outside toronto", "speedy-trial list"),
        ),
        (
            "What happens to traversed or remaining actions on the next list, "
            "and whose leave restores an action struck from the trial list?",
            CARRYOVER,
            {"provision.rules-48.10", "provision.rules-48.11"},
            ("keep the same order", "leave of a judge", "leave of the court"),
        ),
        (
            "Who must promptly tell the registrar an action settled and confirm "
            "it in writing if the action was never put on a trial list?",
            SETTLEMENT,
            {"provision.rules-48.12"},
            ("every party", "confirm it in writing", "whether or not"),
        ),
        (
            "Do the Rule 48 listing steps apply when the court directs trial of "
            "an issue in another proceeding, and can the court order otherwise?",
            DIRECTED,
            {"provision.rules-48.13"},
            ("any proceeding", "directs trial", "orders otherwise"),
        ),
    ),
)
def test_rule_48_list_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provisions: set[str],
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

    assert {item.provision_id for item in packet.provisions} == provisions
    propositions = packet.propositions.governing + packet.propositions.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_48_trial_list_journey_branches_to_lists_carryover_and_settlement(
    ontario_registry: Path,
) -> None:
    placement = "issue.trial-list-placement-readiness-and-progression"
    jury = "issue.jury-notice-delivery-and-trial-scope"
    expedited = "issue.motion-disposition-and-expedited-proceeding"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, placement, max_depth=2)

    assert {placement, LISTS, CARRYOVER, SETTLEMENT, jury, expedited} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (placement, PalaceRelation.PREREQUISITE_FOR, LISTS) in edges
    assert (placement, PalaceRelation.AFFECTS, SETTLEMENT) in edges
    assert (LISTS, PalaceRelation.PREREQUISITE_FOR, CARRYOVER) in edges
    assert (LISTS, PalaceRelation.AFFECTS, jury) in edges
    assert (LISTS, PalaceRelation.AFFECTS, expedited) in edges
    assert {
        "provision.rules-37.13",
        "provision.rules-47.01",
        "provision.rules-48.05",
        "provision.rules-48.07",
        "provision.rules-48.08",
        "provision.rules-48.09",
        "provision.rules-48.10",
        "provision.rules-48.11",
        "provision.rules-48.12",
    } <= {item.provision_id for item in journey.provisions}


def test_rule_48_list_and_directed_issue_headings_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    refs = ("48.08", "48.09", "48.10", "48.11", "48.12", "48.13")
    with Registry.open(ontario_registry) as registry:
        results = {ref: confirm_rule(registry, ref) for ref in refs}

    assert all(result.issue_ids for result in results.values())
    assert all(result.propositions.governing for result in results.values())
