from __future__ import annotations

from pathlib import Path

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

ISSUE_ID = "issue.action-trial-county-and-contrary-order"


def test_rule_46_trial_place_is_retrievable_and_grounded(
    ontario_registry: Path,
) -> None:
    query = (
        "Where is an action tried after commencement or a county transfer, "
        "and can the court order another trial place?"
    )
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=ISSUE_ID,
                query=query,
                max_adjacent_rooms=10,
            ),
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-46.01"
    }
    propositions = packet.propositions.governing + packet.propositions.exception
    assert {item.proposition_id for item in propositions} == {
        "proposition.action-trial-follows-commencement-or-rule-13-1-02-transfer-county",
        "proposition.court-may-order-action-trial-in-another-county",
    }
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "county where the proceeding was commenced" in statements
    assert "transferred under rule 13.1.02" in statements
    assert "somewhere other than" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_46_journey_reuses_commencement_and_transfer_research(
    ontario_registry: Path,
) -> None:
    commencement = "issue.place-of-commencement-and-mortgage-county"
    transferred = "issue.transferred-court-file-and-future-filings"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)

    assert {ISSUE_ID, commencement, transferred} == {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (ISSUE_ID, PalaceRelation.AFFECTS, commencement),
        (ISSUE_ID, PalaceRelation.AFFECTS, transferred),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-13.1.01",
        "provision.rules-13.1.02",
        "provision.rules-46.01",
    } <= {item.provision_id for item in journey.provisions}


def test_live_rule_46_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("46")
        result = confirm_rule(registry, "46.01")

    live = {
        item.provision_id
        for item in group.provisions
        if item.catalog is not None and item.catalog.status.value == "in_force"
    }
    assert live == {"provision.rules-46.01"}
    assert result.issue_ids == (ISSUE_ID,)
    assert result.propositions.governing
    assert result.propositions.exception
