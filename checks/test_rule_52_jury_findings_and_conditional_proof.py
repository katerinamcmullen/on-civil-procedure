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

PRESENTATION = "issue.jury-trial-presentation-order"
FINDINGS = "issue.jury-findings-retrial-and-verdict-recording"
LATER_PROOF = "issue.conditional-proof-after-material-omission"


@pytest.mark.parametrize(
    ("query", "issue_id", "provisions", "fragments"),
    (
        (
            "The jury disagreed and gave incomplete conflicting answers. When "
            "may another jury retry unresolved claims, when is dismissal or "
            "partial judgment required, and where is the verdict recorded?",
            FINDINGS,
            {"52.08", "52.09"},
            ("another jury", "must dismiss", "trial record"),
        ),
        (
            "At trial a material document was not proved by mistake. Can the "
            "trial continue subject to later proof, and what happens to a jury "
            "verdict or judgment if proof is never made?",
            LATER_PROOF,
            {"52.10"},
            ("later proof", "takes effect", "opposite party"),
        ),
    ),
)
def test_rule_52_findings_and_later_proof_queries_retrieve_then_ground(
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


def test_rule_52_jury_journey_reaches_outcomes_endorsement_and_exhibits(
    ontario_registry: Path,
) -> None:
    endorsement = "issue.order-effect-and-endorsement"
    exhibits = "issue.trial-exhibits"
    jury_scope = "issue.jury-notice-delivery-and-trial-scope"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, PRESENTATION, max_depth=1)

    assert {
        PRESENTATION,
        FINDINGS,
        LATER_PROOF,
        endorsement,
        exhibits,
        jury_scope,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (PRESENTATION, PalaceRelation.PREREQUISITE_FOR, FINDINGS),
        (PRESENTATION, PalaceRelation.PREREQUISITE_FOR, LATER_PROOF),
        (FINDINGS, PalaceRelation.AFFECTS, endorsement),
        (LATER_PROOF, PalaceRelation.AFFECTS, endorsement),
        (LATER_PROOF, PalaceRelation.AFFECTS, exhibits),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-47.01",
        "provision.rules-52.04",
        "provision.rules-52.07",
        "provision.rules-52.08",
        "provision.rules-52.09",
        "provision.rules-52.10",
        "provision.rules-59.02",
    } <= {item.provision_id for item in journey.provisions}


def test_every_live_rule_52_heading_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("52")
        results = {
            item.provision_id: confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        }

    assert len(group.provisions) == 10
    assert len(results) == 10
    assert all(result.issue_ids for result in results.values())
    assert all(
        result.propositions.governing
        or result.propositions.supporting
        or result.propositions.limiting
        or result.propositions.contrary
        or result.propositions.exception
        or result.propositions.context
        for result in results.values()
    )
