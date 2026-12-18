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

DELIVERY = "issue.jury-notice-delivery-and-trial-scope"
STRIKING = "issue.jury-notice-striking-and-trial-judge-discretion"


@pytest.mark.parametrize(
    ("query", "issue_id", "provision_id", "fragments"),
    (
        (
            "Can a party require fact issues or damages to go to a jury by "
            "delivering notice before pleadings close?",
            DELIVERY,
            "provision.rules-47.01",
            ("issues of fact", "damages", "before pleadings close"),
        ),
        (
            "Can a noncompliant jury notice be struck, who decides whether a "
            "jury is inappropriate, and what if an earlier motion was refused?",
            STRIKING,
            "provision.rules-47.02",
            ("not delivered in accordance", "made to a judge", "proper case"),
        ),
    ),
)
def test_rule_47_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision_id: str,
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

    assert {item.provision_id for item in packet.provisions} == {provision_id}
    groups = packet.propositions
    propositions = groups.governing + groups.limiting + groups.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_47_journey_connects_pleadings_motions_and_rule_76(
    ontario_registry: Path,
) -> None:
    close = "issue.pleading-delivery-periods-and-close"
    restriction = "issue.simplified-procedure-jury-restriction-and-exception"
    motions = "issue.motions-and-applications"
    reentry = "issue.simplified-procedure-entry-reentry-and-abandonment"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, DELIVERY, max_depth=1)

    assert {DELIVERY, STRIKING, close, restriction, motions, reentry} == {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (DELIVERY, PalaceRelation.PREREQUISITE_FOR, STRIKING),
        (DELIVERY, PalaceRelation.AFFECTS, close),
        (DELIVERY, PalaceRelation.AFFECTS, restriction),
        (STRIKING, PalaceRelation.AFFECTS, motions),
        (STRIKING, PalaceRelation.AFFECTS, reentry),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-25.05",
        "provision.rules-47.01",
        "provision.rules-47.02",
        "provision.rules-76.02",
        "provision.rules-76.02.1",
    } <= {item.provision_id for item in journey.provisions}


def test_every_live_rule_47_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("47")
        results = {
            item.provision_id: confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        }

    assert set(results) == {"provision.rules-47.01", "provision.rules-47.02"}
    assert all(result.issue_ids for result in results.values())
    assert all(result.propositions.governing for result in results.values())
