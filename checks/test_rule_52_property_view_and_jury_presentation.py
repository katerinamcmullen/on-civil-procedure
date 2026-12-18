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

VIEW = "issue.trial-or-appeal-property-view"
PRESENTATION = "issue.jury-trial-presentation-order"


@pytest.mark.parametrize(
    ("query", "issue_id", "provision", "fragments"),
    (
        (
            "May a judge or jury at trial, or a court hearing an appeal, view "
            "property in question or the place where the cause arose, and who "
            "must be present?",
            VIEW,
            "provision.rules-52.05",
            ("court hearing an appeal", "place where", "parties or their lawyers"),
        ),
        (
            "In a jury trial, what is the order of plaintiff and defendant "
            "openings, evidence, reply and closings, and when may the judge "
            "reverse or otherwise direct it?",
            PRESENTATION,
            "provision.rules-52.07",
            ("with leave", "proper plaintiff reply", "reverse presentation order"),
        ),
    ),
)
def test_rule_52_view_and_presentation_queries_retrieve_then_ground(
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


def test_rule_52_view_and_presentation_journeys_reuse_existing_context(
    ontario_registry: Path,
) -> None:
    inspection = "issue.property-inspection-order"
    jury_scope = "issue.jury-notice-delivery-and-trial-scope"

    with Registry.open(ontario_registry) as registry:
        view = explore_issue_journey(registry, VIEW, max_depth=1)
        presentation = explore_issue_journey(registry, PRESENTATION, max_depth=1)

    assert {VIEW, inspection} <= {room.issue.issue_id for room in view.rooms}
    assert {PRESENTATION, jury_scope} <= {
        room.issue.issue_id for room in presentation.rooms
    }
    assert (VIEW, PalaceRelation.AFFECTS, inspection) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in view.edges
    }
    assert (PRESENTATION, PalaceRelation.AFFECTS, jury_scope) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in presentation.edges
    }
    assert {"provision.rules-32.01", "provision.rules-52.05"} <= {
        item.provision_id for item in view.provisions
    }
    assert {"provision.rules-47.01", "provision.rules-52.07"} <= {
        item.provision_id for item in presentation.provisions
    }


def test_rule_52_view_and_presentation_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        results = {ref: confirm_rule(registry, ref) for ref in ("52.05", "52.07")}

    assert all(result.issue_ids for result in results.values())
    assert all(result.propositions.governing for result in results.values())
