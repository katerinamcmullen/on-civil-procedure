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

REQUEST = "issue.request-to-admit-scope-and-service"
RESPONSE = "issue.request-to-admit-response-deemed-admission-and-costs"
WITHDRAWAL = "issue.admission-withdrawal-by-consent-or-court-leave"
ORDER = "issue.order-on-admission-and-deemed-undertaking"


@pytest.mark.parametrize(
    ("query", "issue_id", "provisions", "fragments"),
    (
        (
            "What may one party ask another to admit about a fact or document, "
            "what does authenticity include, and when must a copy accompany it?",
            REQUEST,
            {"51.01", "51.02"},
            ("true copy", "proceeding only", "where practicable"),
        ),
        (
            "A request to admit was served but the response came after twenty "
            "days and did not specifically deny or explain a refusal. What is "
            "deemed admitted, and can later proof affect costs?",
            RESPONSE,
            {"51.03", "51.04"},
            ("within twenty days", "deemed", "costs discretion"),
        ),
        (
            "May a party withdraw an admission made in a request response, a "
            "deemed admission, or an admission in a pleading without consent?",
            WITHDRAWAL,
            {"23.06", "51.05"},
            ("response to a request", "deemed", "court leave"),
        ),
        (
            "Can an affidavit or discovery admission support an order before "
            "other questions are decided, including in another proceeding, and "
            "what deemed undertaking limit applies?",
            ORDER,
            {"51.06"},
            ("same or another proceeding", "without awaiting", "rule 30.1"),
        ),
    ),
)
def test_rule_51_queries_retrieve_then_ground(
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

    assert {
        item.provision_id.removeprefix("provision.rules-") for item in packet.provisions
    } == provisions
    groups = packet.propositions
    propositions = groups.governing + groups.limiting + groups.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_post_set_down_room_retrieves_rule_51_request_as_context(
    ontario_registry: Path,
) -> None:
    root = "issue.discovery-after-setting-down"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, root, max_depth=1)

    assert {root, REQUEST} <= {room.issue.issue_id for room in journey.rooms}
    assert "provision.rules-51.02" in {
        item.provision_id for item in journey.provisions
    }


def test_rule_51_request_journey_reaches_response_and_later_routes(
    ontario_registry: Path,
) -> None:
    costs = "issue.costs-discretion-and-factors"
    undertaking = "issue.deemed-undertaking-discovery-use"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, REQUEST, max_depth=3)

    assert {REQUEST, RESPONSE, WITHDRAWAL, ORDER, costs, undertaking} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (REQUEST, PalaceRelation.PREREQUISITE_FOR, RESPONSE),
        (RESPONSE, PalaceRelation.PREREQUISITE_FOR, WITHDRAWAL),
        (RESPONSE, PalaceRelation.PREREQUISITE_FOR, ORDER),
        (RESPONSE, PalaceRelation.AFFECTS, costs),
        (ORDER, PalaceRelation.AFFECTS, undertaking),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-51.01",
        "provision.rules-51.02",
        "provision.rules-51.03",
        "provision.rules-51.04",
        "provision.rules-51.05",
        "provision.rules-51.06",
        "provision.rules-57.01",
    } <= {item.provision_id for item in journey.provisions}


def test_every_live_rule_51_heading_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("51")
        results = {
            item.provision_id: confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        }

    assert len(group.provisions) == 6
    assert len(results) == 6
    assert all(result.issue_ids for result in results.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        or result.propositions.context
        for result in results.values()
    )
